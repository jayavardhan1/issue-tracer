"""Pick which playbook (which phases, in which order) to run for a reported issue. No AI here."""

FULL_CHECK = "full-check"


def _all_phases(cfg):
    return [p["name"] for p in (cfg.get("phases") or [])]


def _all_optional(cfg):
    """Phases optional in any playbook, so the full check treats them the same way."""
    out = []
    for pb in (cfg.get("playbooks") or {}).values():
        for name in pb.get("optional") or []:
            if name not in out:
                out.append(name)
    return out


def _known(cfg, names):
    """Keep only phase names that exist in the YAML, in the playbook's order."""
    valid = set(_all_phases(cfg))
    return [n for n in names if n in valid]


def pick_playbook(cfg, issue, override=None):
    """Return (name, phases, ask, optional).

    - override: a playbook name the user chose (safest when routing is unsure).
    - otherwise: count keyword hits in the issue text; most hits wins; a tie runs the full check.
    - no hits or empty issue: the built-in full check over every phase.
    """
    playbooks = cfg.get("playbooks") or {}
    full = (FULL_CHECK, _all_phases(cfg), "Check every phase of the workflow.", _all_optional(cfg))

    if override:
        if override == FULL_CHECK:
            return full
        if override not in playbooks:
            raise ValueError(f"Unknown playbook '{override}'. Known: {[FULL_CHECK, *playbooks]}")
        pb = playbooks[override]
        return override, _known(cfg, pb.get("phases") or []), pb.get("ask", ""), pb.get("optional") or []

    text = (issue or "").lower()
    scores = {name: sum(1 for word in pb.get("match") or [] if word.lower() in text)
              for name, pb in playbooks.items()}
    top = max(scores.values(), default=0)
    winners = [n for n, s in scores.items() if s == top]

    if top == 0 or len(winners) > 1:              # no match, or a tie: don't guess, check everything
        return full
    best = winners[0]
    pb = playbooks[best]
    phases = _known(cfg, pb.get("phases") or [])
    if not phases:                                # playbook points only at unknown phases
        return full
    return best, phases, pb.get("ask", ""), pb.get("optional") or []
