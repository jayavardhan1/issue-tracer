"""Where can a fault sit? In the first phase, before it, between two phases, in a phase the
playbook skips, or nowhere visible (the workflow just stops). Each case must reach the verdict."""
from core.checks import PRE_PHASE, run_checks
from core.inspect_capture import distinct_errors, marker_hits
from core.logtime import merge_services
from core.phases import build_phases, format_facts
from core.router import pick_playbook
from core.synthesize import synthesize

ALL = ["exam-open", "exam-start", "task-load", "scan", "cooldown", "exam-end"]
CFG_ERR = "2026-12-13/10:00:00.250 ERROR ConfigReadException: cannot parse MROC.cfg line 14"
GAP_ERR = "2026-12-13/10:00:40.000 ERROR PatientNotFoundException: no timing file for patient"


def clean(raw):
    """The shared fixture without its scan error, so each test adds exactly one fault."""
    raw["execution-control"] = [l for l in raw["execution-control"] if "NullPointer" not in l]
    return raw


def test_error_in_first_phase_stops_there_with_one_model_call(cfg, raw, fake_chat):
    raw = clean(raw)
    raw["sar"].insert(1, CFG_ERR)
    chat = fake_chat({"exam-open": {"correct": "NO", "anomaly": "MROC.cfg unreadable", "evidence": [CFG_ERR]}})
    report = build_phases(raw, cfg)
    findings = run_checks(cfg, report, ALL, {}, "implant mode disabled", "", chat=chat, stop_at_first_fault=True)
    assert [f.phase for f in findings] == ["exam-open"]
    assert findings[0].correct == "NO" and findings[0].evidence == [CFG_ERR]
    assert chat.calls == ["PhaseFinding"]                    # later phases cost nothing


def test_first_phase_logged_by_two_services_counts_once(cfg, raw):
    report = build_phases(clean(raw), cfg)                   # implant AND sar both log getSarParameters
    assert report.phases[0].count == 1


def test_error_before_the_first_step_is_kept_as_a_finding(cfg, raw, fake_chat):
    raw = clean(raw)
    raw["implant"] = []
    raw["sar"] = ["2026-12-13/09:59:59.000 ERROR ConfigReadException: cannot parse MROC.cfg line 14"]
    report = build_phases(raw, cfg)
    findings = run_checks(cfg, report, ALL, {}, "", "", chat=fake_chat())
    assert findings[0].phase == PRE_PHASE and findings[0].correct == "UNCLEAR"
    assert "ConfigReadException" in findings[0].evidence[0]
    assert len(findings) > 2                                 # and the walk still continues


def test_pre_step_error_can_be_quoted_in_the_verdict(cfg, raw, fake_chat):
    raw = clean(raw)
    raw["implant"] = []
    line = "2026-12-13/09:59:59.000 ERROR ConfigReadException: cannot parse MROC.cfg line 14"
    raw["sar"] = [line]
    report = build_phases(raw, cfg)
    verdict = {"summary": "SAR could not read MROC.cfg.", "explanation": "x", "verdict": "BACKEND",
               "is_defect": True, "faulty_service": "sar", "evidence": [line], "confidence": "HIGH",
               "user_message": "x"}
    chat = fake_chat(verdict=verdict)
    findings = run_checks(cfg, report, ALL, {}, "", "", chat=chat)
    result = synthesize(cfg, findings, format_facts(report), {}, "", chat=chat)
    assert result.evidence == [line]
    assert result.confidence == "MEDIUM"          # no phase was judged NO, so never HIGH


def test_error_between_two_phases_reaches_the_running_phase(cfg, raw, fake_chat):
    raw = clean(raw)
    raw["patient"].insert(0, GAP_ERR)                        # after exam-open, before exam-start
    report = build_phases(raw, cfg)
    assert report.first_error[0] == "exam-open"
    findings = run_checks(cfg, report, ALL, {}, "", "", chat=fake_chat())   # model wrongly says YES
    first = findings[0]
    assert first.correct == "UNCLEAR" and GAP_ERR in first.evidence
    assert "first error" in first.anomaly


def test_model_is_told_the_first_error_is_in_its_phase(cfg, raw):
    raw = clean(raw)
    raw["patient"].insert(0, GAP_ERR)
    seen = []

    def chat(model, messages, **kw):
        seen.append(messages[1]["content"])
        raise ConnectionError("stop here")

    findings = run_checks(cfg, build_phases(raw, cfg), ["exam-open"], {}, "", "", chat=chat)
    assert "first error of the whole capture is inside this phase" in seen[0]
    assert GAP_ERR in findings[0].evidence                   # kept even when the model call fails


def test_error_in_a_phase_the_playbook_skips_is_still_checked(cfg, raw, fake_chat):
    raw = clean(raw)
    raw["patient"].insert(0, "2026-12-13/10:01:00.400 ERROR EM_TPS_RTP_INVALID_FILE checksum mismatch in timing file")
    name, phases, ask, optional = pick_playbook(cfg, "scan aborted")
    assert name == "scan-aborted" and "exam-start" not in phases
    findings = run_checks(cfg, build_phases(raw, cfg), phases, {}, "scan aborted", ask,
                          optional=optional, chat=fake_chat())
    assert [f.phase for f in findings][0] == "exam-start"    # added in workflow order, before scan
    assert any("EM_TPS_RTP_INVALID_FILE" in e for e in findings[0].evidence)


def test_silent_stop_between_phases_names_the_last_step(cfg, raw, fake_chat):
    raw = {"implant": raw["implant"], "sar": raw["sar"][:1], "exam": raw["exam"],
           "patient": raw["patient"][:1], "execution-control": raw["execution-control"][:1]}
    findings = run_checks(cfg, build_phases(raw, cfg), ALL, {}, "", "", optional=["cooldown"], chat=fake_chat())
    task_load = next(f for f in findings if f.phase == "task-load")
    assert task_load.correct == "UNCLEAR" and "stopped after exam-start" in task_load.anomaly


def test_no_without_evidence_does_not_stop_the_walk(cfg, raw, fake_chat):
    chat = fake_chat({"exam-open": {"correct": "NO", "anomaly": "looks wrong", "evidence": []}})
    findings = run_checks(cfg, build_phases(clean(raw), cfg), ALL, {}, "", "", chat=chat)
    assert findings[0].correct == "UNCLEAR" and len(findings) == len(ALL)


def test_whole_workflow_flag_turns_a_missing_first_step_into_skipped(cfg, raw, fake_chat):
    raw = clean(raw)
    for svc in raw:
        raw[svc] = [l for l in raw[svc] if "getSarParameters" not in l]
    report = build_phases(raw, cfg)
    default = run_checks(cfg, report, ALL, {}, "", "", chat=fake_chat())
    assert default[0].correct == "UNCLEAR" and "never ran" in default[0].anomaly
    strict = run_checks(cfg, report, ALL, {}, "", "", chat=fake_chat(), whole_workflow=True,
                        stop_at_first_fault=True)
    assert [f.phase for f in strict] == ["exam-open"] and strict[0].correct == "NO"


def test_changed_value_is_shown_to_the_phase_where_it_changed(cfg, raw):
    raw = clean(raw)
    raw["execution-control"].insert(3, "2026-12-13/10:02:05.000 INFO getScanTiming ImplantWaitTime=5")
    prompts = {}

    def chat(model, messages, **kw):
        prompts[messages[0]["content"].split("Phase being judged: ")[1].split("\n")[0]] = messages[1]["content"]
        raise ConnectionError("stop here")

    run_checks(cfg, build_phases(raw, cfg), ALL, {}, "", "", chat=chat)
    assert "ImplantWaitTime changed across hops" in prompts["scan"]
    assert "changed across hops" not in prompts["exam-start"]


def test_empty_capture_gives_one_clear_finding_and_no_model_call(cfg, fake_chat):
    chat = fake_chat()
    findings = run_checks(cfg, build_phases({"sar": [], "patient": []}, cfg), ALL, {}, "", "", chat=chat)
    assert len(findings) == 1 and "No workflow step" in findings[0].anomaly
    assert chat.calls == []


def test_excluded_harmless_line_is_never_the_first_error(cfg, raw):
    raw = clean(raw)
    raw["sar"].insert(0, "2026-12-13/09:59:58.000 ERROR CoilService: No resource found to be deleted")
    report = build_phases(raw, cfg)
    assert report.first_error is None and report.pre_errors == []


def test_entry_and_exit_logs_of_one_call_count_as_one_start(cfg, raw):
    raw = clean(raw)
    raw["sar"] = ["2026-12-13/10:00:00.200 INFO Enter getSarParameters",
                  "2026-12-13/10:00:00.210 INFO Exit getSarParameters"] + raw["sar"][1:]
    assert build_phases(raw, cfg).phases[0].count == 1


def test_phase_with_one_service_and_one_marker_still_collects_other_services(cfg, raw):
    raw = clean(raw)
    for p in cfg["phases"]:
        if p["name"] == "exam-start":
            p["services"], p["start"] = ["exam"], ["startExam"]
    report = build_phases(raw, cfg)
    exam_start = report.phases[1]
    assert exam_start.count == 1
    assert {svc for svc, _ in exam_start.lines} == {"exam", "patient", "execution-control"}
    assert all(p.count for p in report.phases)               # the rest of the workflow is unaffected


def test_few_phases_found_adds_a_marker_warning(cfg, raw):
    raw = {"implant": raw["implant"], "sar": raw["sar"][:1]}
    assert "Marker warning: only 1 of 6" in format_facts(build_phases(raw, cfg))


# Lines in the shape of the real system logs (thread, service id, logger, " - ", message).
REAL = "2026-12-13/13:36:{:02d}.241 [http-nio-127.0.0.1-auto-1-exec-4][exam-v1:fdb85923171b8340:3825bc89] {} c.g.m.Util - {}"
NOISE = REAL.format(2, "ERROR", "Parameter dataType not present ImplantDeviceInfo,ImplantDeviceArrayParameter")


def test_early_no_does_not_hide_the_deciding_phase(cfg, raw, fake_chat):
    """A routine ERROR makes an early phase NO; the scan phase must still be checked."""
    chat = fake_chat({"exam-start": {"correct": "NO", "anomaly": "errors at start",
                                     "evidence": ["2026-12-13/10:01:00.000 INFO startExam examParameters set"]}})
    findings = run_checks(cfg, build_phases(clean(raw), cfg), ALL, {}, "cooldown did not start", "", chat=chat)
    assert [f.phase for f in findings] == ALL and findings[1].correct == "NO"


def test_continuation_lines_do_not_raise_a_timestamp_warning():
    lines = [REAL.format(1, "INFO", "status {")] + ['  "field": 1,'] * 40 + ["}"]
    _, ratios = merge_services({"execution-control": lines})
    assert ratios["execution-control"] == 0.0


def test_unknown_timestamp_format_is_still_reported():
    _, ratios = merge_services({"exam": ["13.12.2026 13:36:02 INFO a", "13.12.2026 13:36:03 INFO b"]})
    assert ratios["exam"] == 1.0


def test_marker_hits_counts_lines_per_marker_and_service(cfg, raw):
    rows = {(phase, marker, svc): count for phase, marker, svc, count, _ in marker_hits(clean(raw), cfg)}
    assert rows[("exam-open", "getSarParameters", "implant")] == 1
    assert rows[("scan", "PRESCANNING", "execution-control")] == 2
    assert rows[("cooldown", "COOLING_STARTED", "execution-control")] == 0


def test_distinct_errors_groups_noise_and_suggests_an_exclude_piece(cfg):
    raw = {"exam": [NOISE, NOISE.replace(":02.", ":05."), REAL.format(3, "INFO", "fine")],
           "sar": [REAL.format(10, "ERROR", "Fetching of parameter from Configuration service failed 404 null")]}
    rows = distinct_errors(raw, cfg)
    assert rows[0][:3] == ("exam", 2, "Parameter dataType not present")
    assert rows[1][2] == "Fetching of parameter from Configuration"
    cfg["exclude"].append("Parameter dataType not present")
    assert [r[0] for r in distinct_errors(raw, cfg)] == ["sar"]
