"""Regression tests for the hard-review findings (each test is one reproduced bug)."""
from core.config_reader import region_status, _parse
from core.filter import filter_lines
from core.logtime import is_error, parse_stamp, merge_services
from core.phases import build_phases
from core.schema import validate_config
from core.timeline import build_timeline
from core.verify import verify_evidence
from core.eureka import service_url
import json, pytest


def test_region_china_with_global_in_allowed_list_is_not_yes():
    v = {"Host.region": '{"name":"region","value":"CHINA","allowed":["GLOBAL","CHINA"]}'}
    assert region_status(v)[0] == "NO"
    assert region_status({"Host.region": "GLOBAL"})[0] == "YES"
    assert region_status({"Host.region": '"global"'})[0] == "YES"
    assert region_status({})[0].startswith("UNKNOWN")
    assert region_status({"Host.region": "ERROR: empty response"})[0].startswith("UNKNOWN")


def test_timeline_keeps_early_root_cause():
    lines = {"sar": ["2026-12-13/10:00:00.000 ERROR Exception reading MROC.cfg"] +
             [f"2026-12-13/10:{1 + i // 60:02d}:{i % 60:02d}.000 INFO " + "x" * 280 for i in range(200)]}
    tl = build_timeline(lines, max_chars=20000)
    assert any("Exception reading MROC.cfg" in l for l in tl)
    assert tl == sorted(tl, key=lambda l: l.split("] ", 1)[1][:23])     # still chronological


def test_filter_keeps_repeated_events_and_counts_consecutive():
    raw = {"execution-control": ["2026-12-13/10:02:00.000 INFO COOLING_STARTED",
                                 "2026-12-13/10:03:00.000 INFO other",
                                 "2026-12-13/10:05:00.000 INFO COOLING_STARTED",
                                 "2026-12-13/10:05:01.000 INFO COOLING_STARTED"]}
    kept = filter_lines(raw, {"execution-control": ["COOLING_STARTED"]})["execution-control"]
    assert len(kept) == 2 and kept[1].endswith("(x2)")


def test_error_detection_ignores_class_names_in_info():
    assert not is_error("2026-12-13/10:00:00.000 INFO ExecutionControlExceptionHandler registered")
    assert not is_error("2026-12-13/10:00:00.000 INFO status=NO_ERROR")
    assert is_error("2026-12-13/10:00:00.000 ERROR boom")
    assert is_error("java.lang.NullPointerException: null")


def test_timestamp_formats_and_merge_order():
    assert parse_stamp("2026-12-13 10:01:00,000 INFO x") == "2026-12-13 10:01:00.000"
    events, ratios = merge_services({"a": ["2026-12-13/10:00:00.100 INFO first"],
                                     "b": ["2026-12-13 10:01:00,000 INFO second"]})
    assert [e[2].split()[-1] for e in events] == ["first", "second"]


CFG = {"services": {"execution-control": "BACKEND", "sar": "BACKEND"},
       "keywords": {"execution-control": ["COOLING"], "sar": []},
       "phases": [{"name": "scan", "services": ["execution-control"], "start": ["handleScanningStateEvent"]},
                  {"name": "cooldown", "services": ["execution-control"], "start": ["COOLING_STARTED"]}],
       "constant_values": ["ImplantWaitTime"]}


def test_marker_prefers_latest_phase_and_whole_words():
    raw = {"execution-control": ["2026-12-13/10:00:00.000 INFO handleScanningStateEvent state=COOLING_STARTED"]}
    r = build_phases(raw, CFG)
    assert r.phases[1].count == 1 and r.phases[0].count == 0


def test_handoff_ignores_nested_json_and_detects_real_change():
    raw = {"sar": ['2026-12-13/10:00:00.000 INFO {"ImplantWaitTime":{"min":1,"max":30}}',
                   "2026-12-13/10:00:01.000 INFO ImplantWaitTime=10"],
           "execution-control": []}
    assert build_phases(raw, CFG).value_issues == []
    raw["sar"].append("2026-12-13/10:00:02.000 INFO ImplantWaitTime=5")
    assert build_phases(raw, CFG).value_issues


def test_verify_rejects_trivial_and_wrong_timestamp_quotes():
    raw = {"sar": ["2026-12-13/10:00:00.000 ERROR Exception reading MROC.cfg at line 3"]}
    found, missing = verify_evidence(["[sar] ERROR",
                                      "[sar] 2026-12-13/10:00:00.000 ERROR Exception reading MROC.cfg at line 3",
                                      "[sar] 2026-12-13/11:00:00.000 ERROR Exception reading MROC.cfg at line 3"], raw)
    assert len(found) == 1 and len(missing) == 2


def test_eureka_picks_up_instance_and_enabled_port():
    doc = {"application": {"instance": [
        {"status": "DOWN", "port": {"$": 8080, "@enabled": "true"}},
        {"status": "UP", "port": {"$": 8080, "@enabled": "false"}, "securePort": {"$": 8443, "@enabled": "true"}}]}}
    assert service_url(lambda cmd: json.dumps(doc), "http://localhost:8761/eureka", "CONFIG") == "https://localhost:8443"
    with pytest.raises(ValueError):
        service_url(lambda cmd: "", "http://x", "a; rm -rf ~")


def test_schema_catches_behavior_typo_and_unknown_phase_service():
    cfg = {"host": "h", "user": "u", "log_path": "/x/{service}.log", "eureka": "e", "config_service": "c",
           "feature": "f", "services": {"sar": "BACKEND"}, "keywords": {"sar": ["x"]}, "flow": "x",
           "behavior": [], "instructions": "x", "phases": [{"name": "p", "start": ["m"], "services": ["exam"]}]}
    errors, _ = validate_config(cfg)
    assert any("behaviour" in e for e in errors) and any("exam" in e for e in errors)
