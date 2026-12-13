"""Shared test helpers: synthetic logs and a fake model, so tests never need Ollama or SSH."""
import json
import os
import sys
from types import SimpleNamespace

import pytest
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
FEATURE = os.path.join(ROOT, "features", "implant-cooldown.yaml")


@pytest.fixture
def cfg():
    with open(FEATURE, encoding="utf-8") as f:
        return yaml.safe_load(f)


@pytest.fixture
def raw():
    """A two-task exam: SAR params, exam start, task load, two scans, one cooldown, an NPE, exam end."""
    return {
        "implant": ["2026-12-13/10:00:00.100 INFO calling getSarParameters"],
        "sar": ["2026-12-13/10:00:00.200 INFO getSarParameters ImplantWaitTime=10 region=GLOBAL",
                "2026-12-13/10:02:10.000 INFO getCoolingTime coolingTime=120"],
        "exam": ["2026-12-13/10:01:00.000 INFO startExam examParameters set"],
        "patient": ["2026-12-13/10:01:00.500 INFO getScanTimingData active=120 idle=30",
                    "2026-12-13/10:09:00.000 INFO storeExamScanTimingData saved"],
        "execution-control": [
            "2026-12-13/10:01:00.300 INFO ExecutionTimer.init isTimerInitializationPending=true",
            "2026-12-13/10:01:30.000 INFO initializeTimers",
            "2026-12-13/10:02:00.000 INFO state PRESCANNING",
            "2026-12-13/10:02:20.000 INFO startCoolDownPhase",
            "2026-12-13/10:03:00.000 INFO state PRESCANNING",
            "2026-12-13/10:03:05.000 ERROR NullPointerException in startTimerThread",
            "2026-12-13/10:08:59.000 INFO stopScanTimer"],
    }


def reply(obj):
    """Shape of an ollama.chat response: resp.message.content holds the JSON text."""
    return SimpleNamespace(message=SimpleNamespace(content=json.dumps(obj)))


class FakeChat:
    """Answers per phase from a dict; answers synthesis with a canned verdict; records calls."""

    def __init__(self, phase_answers=None, verdict=None, fail_on=()):
        self.phase_answers = phase_answers or {}
        self.verdict = verdict
        self.fail_on = set(fail_on)
        self.calls = []

    def __call__(self, model, messages, format=None, options=None, think=None, **kw):
        title = (format or {}).get("title")
        self.calls.append(title)
        if title == "PhaseFinding":
            system = messages[0]["content"]
            phase = system.split("Phase being judged: ")[1].split("\n")[0]
            if phase in self.fail_on:
                raise ConnectionError("Ollama not reachable")
            answer = self.phase_answers.get(phase, {"correct": "YES", "anomaly": "", "evidence": []})
            return reply({"phase": phase, "happened": True, **answer})
        return reply(self.verdict)


@pytest.fixture
def fake_chat():
    return FakeChat
