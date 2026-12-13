r"""Mask patient identifiers in log lines before they are saved, printed or sent to a model.

Patterns come from system.yaml, so they match your real log format, for example:

mask_patterns:
  - name: PATIENT_ID
    regex: 'patientId=\w+'
  - name: NAME
    regex: 'patientName="[^"]*"'

Each match is replaced by <NAME>, so lines stay readable but carry no identifiers.
"""
import re


def compile_patterns(cfg):
    return [(p["name"], re.compile(p["regex"])) for p in (cfg.get("mask_patterns") or [])]


def mask_line(line, patterns):
    for name, pat in patterns:
        line = pat.sub(f"<{name}>", line)
    return line


def mask_lines(lines_by_service, patterns):
    if not patterns:
        return lines_by_service
    return {svc: [mask_line(l, patterns) for l in lines] for svc, lines in lines_by_service.items()}
