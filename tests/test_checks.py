from core.checks import run_checks
from core.phases import build_phases

ALL = ["exam-open", "exam-start", "task-load", "scan", "cooldown", "exam-end"]


def test_stops_at_first_failure(cfg, raw, fake_chat):
    chat = fake_chat({"scan": {"correct": "NO", "anomaly": "timer thread crashed",
                               "evidence": ["2026-12-13/10:03:05.000 ERROR NullPointerException in startTimerThread"]}})
    findings = run_checks(cfg, build_phases(raw, cfg), ALL, {}, "issue", "ask", chat=chat, stop_at_first_fault=True)
    assert [f.phase for f in findings] == ["exam-open", "exam-start", "task-load", "scan"]
    assert findings[-1].correct == "NO" and findings[-1].evidence    # real evidence kept


def test_invented_evidence_downgrades_to_unclear(cfg, raw, fake_chat):
    chat = fake_chat({"exam-open": {"correct": "NO", "anomaly": "x", "evidence": [
        "[sar] 2026-12-13/10:00:00.200 ERROR getSarParameters failed reading MROC.cfg"]}})
    f = run_checks(cfg, build_phases(raw, cfg), ["exam-open"], {}, "", "", chat=chat)[0]
    assert f.correct == "UNCLEAR" and f.evidence == []


def test_model_failure_becomes_unclear_and_continues(cfg, raw, fake_chat):
    chat = fake_chat(fail_on={"exam-start"})
    findings = run_checks(cfg, build_phases(raw, cfg), ["exam-open", "exam-start", "task-load"], {}, "", "", chat=chat)
    assert [f.correct for f in findings][:3] == ["YES", "UNCLEAR", "YES"]
    assert findings[3].phase == "scan"          # holds the capture's first error, so it is added to the walk
    assert "failed" in findings[1].anomaly.lower()


def test_missing_required_phase_with_later_phase_is_no_and_stops(cfg, raw, fake_chat):
    raw["execution-control"] = [l for l in raw["execution-control"] if "initializeTimers" not in l]
    chat = fake_chat()
    findings = run_checks(cfg, build_phases(raw, cfg), ALL, {}, "", "", chat=chat, stop_at_first_fault=True)
    assert findings[-1].phase == "task-load"
    assert findings[-1].happened is False and findings[-1].correct == "NO"
    assert "task-load" not in chat.calls                     # no model call for a missing phase


def test_missing_optional_phase_is_unclear_and_continues(cfg, raw, fake_chat):
    raw["execution-control"] = [l for l in raw["execution-control"] if "startCoolDownPhase" not in l]
    findings = run_checks(cfg, build_phases(raw, cfg), ALL, {}, "", "", optional=["cooldown"], chat=fake_chat())
    cooldown = next(f for f in findings if f.phase == "cooldown")
    assert cooldown.happened is False and cooldown.correct == "UNCLEAR"
    assert findings[-1].phase == "exam-end"


def test_model_cannot_claim_a_missing_phase_ran(cfg, raw, fake_chat):
    raw = {"implant": raw["implant"], "sar": raw["sar"][:1]}       # capture ends after exam-open
    findings = run_checks(cfg, build_phases(raw, cfg), ["exam-open", "exam-start"], {}, "", "", chat=fake_chat())
    assert findings[0].happened is True
    assert findings[1].happened is False and findings[1].correct == "UNCLEAR"


def test_capture_starting_mid_workflow_is_not_a_skipped_phase(cfg, raw, fake_chat):
    """Capture started after exam-open: that phase is outside the window, not 'skipped'."""
    for svc in raw:
        raw[svc] = [l for l in raw[svc] if "getSarParameters" not in l]
    chat = fake_chat()
    findings = run_checks(cfg, build_phases(raw, cfg), ALL, {}, "", "", chat=chat)
    assert findings[0].phase == "exam-open" and findings[0].correct == "UNCLEAR"
    assert "capture" in findings[0].anomaly.lower()
    assert len(findings) > 1                                  # it carried on to the later phases
