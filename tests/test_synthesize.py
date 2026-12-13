from core.checks import PhaseFinding
from core.synthesize import synthesize

FACTS = ("Workflow checklist (found by code, always correct):\n"
         "- scan: YES, started 2x, first at 10:02\n"
         "- cooldown: NOT FOUND in the logs\n"
         "First error: none found")
EVID = "2026-12-13/10:02:10.000 INFO getCoolingTime coolingTime=0"
FINDINGS = [PhaseFinding(phase="scan", happened=True, correct="YES", anomaly="", evidence=[EVID])]


def verdict(**over):
    v = {"summary": "Scan ran twice. Cooldown did not start because the cooling time was 0.",
         "explanation": "SAR returned coolingTime=0.", "verdict": "EXPECTED_BEHAVIOUR",
         "is_defect": False, "faulty_service": "none", "evidence": [EVID],
         "confidence": "HIGH", "user_message": "Expected: cooling time was 0."}
    v.update(over)
    return v


def test_clean_verdict_keeps_high_confidence(cfg, fake_chat):
    v = synthesize(cfg, FINDINGS, FACTS, {}, "", chat=fake_chat(verdict=verdict()))
    assert v.confidence == "HIGH" and v.evidence == [EVID]


def test_evidence_not_in_findings_is_dropped(cfg, fake_chat):
    v = synthesize(cfg, FINDINGS, FACTS, {}, "", chat=fake_chat(verdict=verdict(evidence=[EVID, "made up line"])))
    assert v.evidence == [EVID] and v.confidence == "LOW"


def test_defect_without_evidence_is_low(cfg, fake_chat):
    v = synthesize(cfg, FINDINGS, FACTS, {}, "", chat=fake_chat(
        verdict=verdict(verdict="BACKEND", is_defect=True, evidence=[])))
    assert v.confidence == "LOW"


def test_summary_contradicting_checklist_is_low(cfg, fake_chat):
    v = synthesize(cfg, FINDINGS, FACTS, {}, "", chat=fake_chat(
        verdict=verdict(summary="Cooldown started and completed normally.")))
    assert v.confidence == "LOW"
    v = synthesize(cfg, FINDINGS, FACTS, {}, "", chat=fake_chat(
        verdict=verdict(summary="The scan was skipped.")))
    assert v.confidence == "LOW"


def test_model_failure_returns_unknown(cfg):
    def broken(**kw):
        raise TimeoutError("no answer")
    v = synthesize(cfg, FINDINGS, FACTS, {}, "", chat=broken)
    assert v.verdict == "UNKNOWN" and v.confidence == "LOW"
