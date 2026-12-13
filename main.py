"""Run issue-tracer: live on the MRI system, or replayed from a saved capture.

  python main.py                                   live, one-shot (the demo flow)
  python main.py --mode phased                     live, phase by phase
  python main.py --replay 2026-12-13_101500        re-analyse a saved capture, no SSH
  python main.py --replay <id> --mode phased --playbook cooldown-not-started
  python main.py --mode phased --whole-workflow    you started capturing before the first step
"""
import argparse
import json
import os
from datetime import datetime

import ollama
import yaml

import core.analyze as analyze_mod
from core.analyze import AnalysisError, analyze
from core.config_reader import region_status
from core.mask import compile_patterns, mask_line, mask_lines
from core.schema import validate_config
from core.checks import run_checks
from core.filter import filter_lines
from core.phases import build_phases, format_facts
from core.router import pick_playbook
from core.store import load_capture, save_capture, save_verdict, write_json
from core.synthesize import synthesize
from core.verify import check_faulty_service, verify_evidence


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Find where an MRI workflow issue started.")
    p.add_argument("--feature", default="features/implant-cooldown.yaml", help="feature YAML file")
    p.add_argument("--mode", choices=["oneshot", "phased"], default="oneshot")
    p.add_argument("--replay", metavar="CAPTURE_ID", help="analyse a saved capture instead of the live system")
    p.add_argument("--issue", help="issue text (replay: overrides the saved one; live: skips the prompt)")
    p.add_argument("--playbook", help="force a playbook in phased mode (or 'full-check')")
    p.add_argument("--stop-at-first-fault", action="store_true",
                   help="phased mode: stop at the first phase judged wrong (faster; default checks every phase)")
    p.add_argument("--whole-workflow", action="store_true",
                   help="phased mode: the capture covers the workflow from its first step, "
                        "so a missing early step counts as skipped")
    return p.parse_args(argv)


def load_cfg(feature_path, system_path="system.yaml"):
    """Same merge as Capture does, but without opening SSH (used for replays)."""
    system = {}
    if os.path.exists(system_path):
        with open(system_path, encoding="utf-8") as f:
            system = yaml.safe_load(f) or {}
    with open(feature_path, encoding="utf-8") as f:
        feature = yaml.safe_load(f)
    return {**system, **feature}


def add_region_status(config_values):
    """Simple rule checked by code, not the model: is cooldown supported by the region?
    Exact match on the parsed value (GLOBAL -> YES, CHINA -> NO), never a substring guess."""
    status, _ = region_status({k: v for k, v in config_values.items() if k != "cooldown_supported_by_region"})
    config_values["cooldown_supported_by_region"] = status
    return config_values


def check_config(cfg, live):
    """Fail fast on YAML mistakes. Replays skip the machine settings (no SSH needed)."""
    errors, warnings = validate_config(cfg)
    if not live:
        errors = [e for e in errors if not e.startswith("system.yaml")]
    for w in warnings:
        print("Config warning:", w)
    if errors:
        raise SystemExit("Config errors:\n  " + "\n  ".join(errors))


def capture_live(args):
    """Read config, bookmark logs, wait for the user to reproduce, read the new lines, save them."""
    from core.capture import Capture              # imported here so replays never need SSH
    from core.config_reader import read_config

    cfg = load_cfg(args.feature)
    check_config(cfg, live=True)
    cap = Capture(args.feature)
    config_values = add_region_status(read_config(cap._run, cap.cfg))
    print("System config:")
    for key, value in config_values.items():
        print(f"  {key} = {value}")

    issue = args.issue if args.issue is not None else \
        input("\nDescribe the issue (or press Enter to just check the workflow): ")
    issue = mask_line(issue, compile_patterns(cap.cfg))             # the user may type a patient ID
    cap.start()
    input("Now reproduce it on the system, then press Enter here...")
    raw = mask_lines(cap.stop(), compile_patterns(cap.cfg))       # no patient identifiers past this point
    for w in cap.warnings:
        print("Capture warning:", w)
    cid = save_capture(raw, issue, config_values)                # logs safe on disk before any AI
    print("Logs saved:", cid)
    return cap.cfg, raw, issue, config_values, cid


def capture_replay(args):
    cfg = load_cfg(args.feature)
    check_config(cfg, live=False)
    saved = load_capture(args.replay)
    issue = mask_line(args.issue if args.issue is not None else saved.get("issue", ""), compile_patterns(cfg))
    config_values = add_region_status(dict(saved.get("config") or {}))
    print(f"Replaying capture {args.replay} (no SSH).")
    lines = mask_lines(saved["lines"], compile_patterns(cfg))
    return cfg, lines, issue, config_values, args.replay


def make_chat():
    """The model client: the timeout-safe one from core.analyze if it exists, else plain ollama.chat.
    Tests replace this function with a fake, so no Ollama is needed."""
    get_chat = getattr(analyze_mod, "get_chat", None)
    return get_chat() if get_chat else ollama.chat


def run_oneshot(cfg, raw, issue, config_values, facts, chat):
    lines = filter_lines(raw, cfg["keywords"], cfg.get("exclude"))
    for svc, svc_lines in lines.items():
        print(f"{svc}: {len(svc_lines)} lines kept")
    if not any(lines.values()):
        print("No relevant log lines captured. Check the raw logs in the capture folder.")
        return None, []
    print("Analysing (one-shot)...")
    try:
        return analyze(cfg, lines, issue, config_values, model=cfg.get("model", "gemma4"),
                       facts=facts, chat=chat), []
    except AnalysisError as e:
        print(f"Analysis failed: {e}")
        return None, []


def run_phased(cfg, report, issue, config_values, facts, chat, playbook=None, whole_workflow=False,
               stop_at_first_fault=False):
    try:
        name, phases, ask, optional = pick_playbook(cfg, issue, override=playbook)
    except ValueError as e:                        # unknown --playbook: clear message, no traceback
        raise SystemExit(str(e))
    print(f"Playbook: {name} -> {' > '.join(phases)}")

    def show(f):
        line = f"  [{f.phase}] happened={'yes' if f.happened else 'no'} correct={f.correct}"
        print(line + (f"  {f.anomaly[:140]}" if f.anomaly else ""))

    model = cfg.get("model", "gemma4")
    findings = run_checks(cfg, report, phases, config_values, issue, ask,
                          optional=optional, chat=chat, model=model, on_finding=show,
                          whole_workflow=whole_workflow, stop_at_first_fault=stop_at_first_fault)
    print("Synthesising...")
    return synthesize(cfg, findings, facts, config_values, issue, chat=chat, model=model), findings


def save_results(args, cid, result, findings):
    folder = os.path.join("captures", cid)
    if args.replay:
        # Keep the original verdict; write each replay to its own file so runs can be compared.
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        path = os.path.join(folder, f"replay_{args.mode}_{stamp}.json")
        write_json(path, {"mode": args.mode, "issue": args.issue, "verdict": result.model_dump(),
                          "findings": [x.model_dump() for x in findings]})
        return path
    save_verdict(cid, result)
    if findings:
        write_json(os.path.join(folder, "findings.json"), [x.model_dump() for x in findings])
    return os.path.join(folder, "capture.json")


def main(argv=None):
    args = parse_args(argv)
    cfg, raw, issue, config_values, cid = capture_replay(args) if args.replay else capture_live(args)

    report = build_phases(raw, cfg)                               # code-only facts, always first
    facts = format_facts(report)
    print("\n" + facts + "\n")

    chat = make_chat()
    if args.mode == "phased":
        result, findings = run_phased(cfg, report, issue, config_values, facts, chat, args.playbook,
                                      args.whole_workflow, args.stop_at_first_fault)
    else:
        result, findings = run_oneshot(cfg, raw, issue, config_values, facts, chat)
    if result is None:
        return None

    check_faulty_service(result, list(cfg.get("services") or {}))   # must be a real service name
    found, missing = verify_evidence(result.evidence, raw)        # final guardrail on raw logs
    if missing:
        print("\nWARNING: these evidence lines are NOT in the captured logs:")
        for line in missing:
            print("  x", line)
        result.confidence = "LOW"
    result.evidence = found

    print("\nAnswer:    ", result.user_message)
    print("Verdict:   ", result.verdict)
    print("Defect:    ", "YES, needs a developer fix" if result.is_defect else "NO, expected behaviour")
    print("Service:   ", result.faulty_service)
    print("Confidence:", result.confidence)
    print("Summary:   ", result.summary)
    print("Why:       ", result.explanation)
    for line in result.evidence:
        print("  evidence:", line)

    path = save_results(args, cid, result, findings)
    print(f"\nSaved to {path}. Chat about this run: python chat.py {cid}")
    return result


if __name__ == "__main__":
    main()
