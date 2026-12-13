"""Step 4 of the phased pipeline: one final call turns the phase findings into a Verdict.

The model sees the short findings, the code facts and the config, never the raw logs,
so this call stays small. Code then checks the answer against the facts.
"""
import json
import re

import ollama

from core.analyze import Verdict, as_text, build_system_prompt, call_structured
from core.verify import check_faulty_service

SYNTH_RULES = (
    "You receive per-phase findings from earlier checks, not raw logs.\n"
    "- Base the verdict on the findings and the code facts.\n"
    "- Quote evidence only from the evidence lines inside the findings, copied exactly.\n"
    "- Answer the reported issue: weigh most the phase where the reported behaviour is decided.\n"
    "- The first phase with correct = NO is usually where the fault started, but only if its anomaly "
    "can explain the reported issue. A NO about something unrelated is background noise: say so.\n"
    "- If the deciding phase is YES or shows expected behaviour, the verdict is NO_ISSUE or "
    "EXPECTED_BEHAVIOUR even when an unrelated phase is NO.\n"
    "- A finding named before-first-step holds errors logged before the first workflow step. "
    "Such an error can be the root cause of everything after it.\n"
    "- A finding saying the workflow stopped after a phase means the fault is at the end of that phase "
    "or in the handoff to the next one.\n"
    "- Outside the capture window means unknown, not skipped.\n"
)

CHECK_LINE = re.compile(r"^- (\S+): (YES|NOT FOUND)(?! IN)", re.M)   # "not in capture window" is unknown, skipped
NEGATION = re.compile(r"\b(not|never|didn't|wasn't|no)\b", re.I)


def _checklist(facts):
    """Read {phase: True/False} back from the facts text written by core.phases.format_facts."""
    return {name: status == "YES" for name, status in CHECK_LINE.findall(facts or "")}


def _contradicts(summary, checklist):
    """Heuristic: does the summary say a phase ran when code found it missing, or the reverse?

    Only looks right after the phase name ("cooldown did not start", "scan was skipped",
    "cooldown started"), so a sentence like "cooldown did not start after the scan"
    is not read as a claim about the scan.
    """
    text = (summary or "").lower()
    for name, ran in checklist.items():
        for n in {name.lower(), name.lower().replace("-", " ")}:
            n = re.escape(n)
            said_missing = re.search(
                rf"\bno\s+{n}(?![-\w])(?=\s*(?:$|[.,;:!]|phase|step|ran|happened|started|occurred))|\b{n}(?![-\w])\s+(?:phase\s+)?(?:was\s+|were\s+|did\s+|is\s+)?"
                rf"(?:not|never|missing|skipped)\b", text)
            if ran and said_missing:
                return True
            if not ran:
                for m in re.finditer(rf"\b{n}(?![-\w])\s+(?:phase\s+)?(?:\w+\s+){{0,2}}?"
                                     rf"(?:happened|ran|started|completed|occurred|executed)\b", text):
                    before = text[max(0, m.start() - 4):m.start()]
                    if not NEGATION.search(m.group(0)) and "no " not in before:
                        return True
    return False


def _failed(reason):
    return Verdict(summary="Synthesis failed.", explanation=reason[:500], verdict="UNKNOWN",
                   is_defect=False, faulty_service="none", evidence=[], confidence="LOW",
                   user_message="Automatic analysis failed; check the phase findings above.")


def synthesize(cfg, findings, facts, config_values, issue, chat=None, model="gemma4"):
    """Return a Verdict. Never raises: a failed call becomes an UNKNOWN verdict."""
    chat = chat or ollama.chat
    findings_json = json.dumps([f.model_dump() for f in findings], separators=(",", ":"))
    user_msg = (f"System config:\n{as_text(config_values)}\n\n{facts}\n\n"
                f"Reported issue: {issue or 'none, just check the workflow'}\n\n"
                f"Phase findings (JSON):\n{findings_json}")
    messages = [{"role": "system", "content": build_system_prompt(cfg) + "\n" + SYNTH_RULES},
                {"role": "user", "content": user_msg}]
    try:
        verdict = call_structured(chat, model, messages, Verdict, num_ctx=16384, num_predict=1500)
    except Exception as e:
        return _failed(f"Model call failed: {e}")

    # Guardrail 1: evidence may only come from the findings.
    allowed = [e for f in findings for e in f.evidence]
    kept = [e for e in verdict.evidence
            if len(e.strip()) >= 30 and any(e.strip() in a for a in allowed)]   # no invented suffixes
    if len(kept) < len(verdict.evidence):
        verdict.confidence = "LOW"
    verdict.evidence = kept

    # Guardrail 2: a real fault needs evidence.
    if (verdict.is_defect or verdict.verdict in ("UI", "BACKEND", "HARDWARE")) and not kept:
        verdict.confidence = "LOW"

    # Guardrail 2b: no phase was clearly judged wrong, so a fault verdict cannot be a confident one.
    is_fault = verdict.is_defect or verdict.verdict in ("UI", "BACKEND", "HARDWARE")
    if is_fault and verdict.confidence == "HIGH" and not any(f.correct == "NO" for f in findings):
        verdict.confidence = "MEDIUM"

    # Guardrail 3: faulty_service must be a configured service.
    check_faulty_service(verdict, list(cfg.get("services") or {}))

    # Guardrail 4: the summary must not contradict the code checklist.
    if _contradicts(verdict.summary, _checklist(facts)):
        verdict.confidence = "LOW"

    return verdict
