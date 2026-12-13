"""End to end: main.py --replay in phased and one-shot mode, with the model faked."""
import glob
import json
import os

import main
from tests.conftest import FEATURE


def make_capture(tmp_path, raw, cid="2026-12-13_101500"):
    folder = tmp_path / "captures" / cid
    folder.mkdir(parents=True)
    data = {"issue": "Cooldown did not start between tasks", "config": {"Host.region": "GLOBAL"},
            "lines": raw, "verdict": None}
    (folder / "capture.json").write_text(json.dumps(data), encoding="utf-8")
    return cid


def test_replay_phased_end_to_end(tmp_path, monkeypatch, raw, fake_chat):
    monkeypatch.chdir(tmp_path)
    cid = make_capture(tmp_path, raw)
    npe = "2026-12-13/10:03:05.000 ERROR NullPointerException in startTimerThread"
    chat = fake_chat(
        phase_answers={"scan": {"correct": "NO", "anomaly": "timer crashed", "evidence": [npe]}},
        verdict={"summary": "Scan started twice; the second start crashed in startTimerThread.",
                 "explanation": "NullPointerException in execution-control.", "verdict": "BACKEND",
                 "is_defect": True, "faulty_service": "execution-control", "evidence": [npe],
                 "confidence": "HIGH", "user_message": "Defect in execution-control timer thread."})
    monkeypatch.setattr(main, "make_chat", lambda: chat)

    result = main.main(["--replay", cid, "--mode", "phased", "--feature", FEATURE, "--stop-at-first-fault"])

    assert result.verdict == "BACKEND" and result.confidence == "HIGH" and result.evidence == [npe]
    assert chat.calls.count("PhaseFinding") == 4 and chat.calls[-1] == "Verdict"   # stopped at scan
    out = glob.glob(str(tmp_path / "captures" / cid / "replay_phased_*.json"))
    assert len(out) == 1
    saved = json.loads(open(out[0], encoding="utf-8").read())
    assert saved["findings"][-1]["phase"] == "scan"
    original = json.loads((tmp_path / "captures" / cid / "capture.json").read_text())
    assert original["verdict"] is None                       # replay never overwrites the original


def test_replay_oneshot_still_works(tmp_path, monkeypatch, raw, fake_chat):
    monkeypatch.chdir(tmp_path)
    cid = make_capture(tmp_path, raw)
    chat = fake_chat(verdict={"summary": "ok", "explanation": "ok", "verdict": "NO_ISSUE", "is_defect": False,
                              "faulty_service": "none", "evidence": ["made up"], "confidence": "HIGH",
                              "user_message": "ok"})
    monkeypatch.setattr(main, "make_chat", lambda: chat)
    result = main.main(["--replay", cid, "--feature", FEATURE])
    assert chat.calls == ["Verdict"]
    assert result.evidence == [] and result.confidence == "LOW"    # invented evidence caught
