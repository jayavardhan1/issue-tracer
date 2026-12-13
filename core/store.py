"""Save every run to disk: raw logs first, the verdict once the model finishes.

Captures can contain patient data: files are written owner-only where the OS allows,
and the captures/ folder is git-ignored. Delete old captures you no longer need.
"""
import json
import os
import uuid
from datetime import datetime


def _write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    try:
        os.chmod(path, 0o600)           # owner read/write only (no effect on Windows ACLs)
    except OSError:
        pass


def write_json(path, obj):
    """Write JSON with owner-only permissions (used for findings and replay files too)."""
    _write(path, json.dumps(obj, indent=2))


def save_capture(lines, issue, config_values, root="captures"):
    """Step 1: save the raw logs straight away, before any analysis. Returns the capture id."""
    cid = datetime.now().strftime("%Y-%m-%d_%H%M%S") + "_" + uuid.uuid4().hex[:4]
    folder = os.path.join(root, cid)
    os.makedirs(folder, exist_ok=True)
    for service, svc_lines in lines.items():            # one readable .log file per service
        _write(os.path.join(folder, f"{service}.log"), "\n".join(svc_lines))
    data = {"issue": issue, "config": config_values, "lines": lines, "verdict": None}
    _write(os.path.join(folder, "capture.json"), json.dumps(data, indent=2))
    return cid


def save_verdict(cid, verdict, root="captures", extra=None):
    """Step 2: add the verdict (a pydantic model or a plain dict) and optional extras."""
    path = os.path.join(root, cid, "capture.json")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    data["verdict"] = verdict.model_dump() if hasattr(verdict, "model_dump") else verdict
    if extra:
        data.update(extra)
    _write(path, json.dumps(data, indent=2))


def load_capture(cid, root="captures"):
    with open(os.path.join(root, cid, "capture.json"), encoding="utf-8") as f:
        return json.load(f)
