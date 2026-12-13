"""Validate system.yaml + feature YAML at startup, so a typo fails loudly instead of silently.

(The earlier "behavior" vs "behaviour" typo disabled every rule without any error. This catches it.)
"""
import re

_NAME = re.compile(r"^[\w.\-]+$")
LAYERS = {"UI", "BACKEND", "HARDWARE"}


def validate_config(cfg):
    """Return (errors, warnings). Errors should stop the run; warnings are printed."""
    errors, warnings = [], []

    for key in ("host", "user", "log_path", "eureka", "config_service"):
        if not cfg.get(key) or str(cfg.get(key)).startswith("<"):
            errors.append(f"system.yaml: '{key}' is missing or still a placeholder")
    if "{service}" not in str(cfg.get("log_path", "")):
        errors.append("system.yaml: log_path must contain {service}")

    if "behavior" in cfg:
        errors.append("feature YAML: found 'behavior'; the code reads 'behaviour' (British spelling)")
    for key in ("feature", "services", "keywords", "flow", "behaviour", "instructions"):
        if not cfg.get(key):
            errors.append(f"feature YAML: '{key}' is missing or empty")

    services = cfg.get("services") or {}
    for svc, layer in services.items():
        if not _NAME.match(str(svc)):
            errors.append(f"services: invalid name {svc!r}")
        if layer not in LAYERS:
            errors.append(f"services: {svc} layer must be one of {sorted(LAYERS)}, got {layer!r}")
        if not (cfg.get("keywords") or {}).get(svc):
            warnings.append(f"keywords: service {svc} has no keywords, so only its errors will be kept")

    for rule in cfg.get("behaviour") or []:
        if not isinstance(rule, dict) or not rule.get("name") or not rule.get("rule"):
            errors.append(f"behaviour: every entry needs 'name' and 'rule': {str(rule)[:60]}")

    if not cfg.get("phases"):
        warnings.append("phases: none defined, so --mode phased cannot run")
    if not cfg.get("playbooks"):
        warnings.append("playbooks: none defined, so phased mode always runs the full check")
    phase_names = []
    for p in cfg.get("phases") or []:
        name = p.get("name")
        phase_names.append(name)
        if not p.get("start"):
            errors.append(f"phases: {name} has no start markers")
        for svc in p.get("services") or []:
            if svc not in services:
                errors.append(f"phases: {name} uses service {svc!r} which is not in services")
        if not p.get("check"):
            warnings.append(f"phases: {name} has no 'check' text for the phase review")

    for pb_name, pb in (cfg.get("playbooks") or {}).items():
        for ph in (pb or {}).get("phases", []) + (pb or {}).get("optional", []):
            if ph not in phase_names:
                errors.append(f"playbooks: {pb_name} refers to unknown phase {ph!r}")

    for ns, names in (cfg.get("config_params") or {}).items():
        for n in [ns, *names]:
            if not _NAME.match(str(n)):
                errors.append(f"config_params: invalid name {n!r}")

    return errors, warnings
