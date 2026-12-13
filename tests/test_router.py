from core.router import FULL_CHECK, pick_playbook


def test_matches_cooldown_not_started(cfg):
    name, phases, ask, optional = pick_playbook(cfg, "Cooldown did not start between the two tasks")
    assert name == "cooldown-not-started"
    assert phases[-1] == "cooldown" and "cooldown" in optional and ask


def test_most_hits_wins(cfg):
    name, *_ = pick_playbook(cfg, "scan aborted, I had to cancel it")
    assert name == "scan-aborted"


def test_no_match_or_empty_runs_full_check(cfg):
    for issue in ("", None, "something odd happened"):
        name, phases, *_ = pick_playbook(cfg, issue)
        assert name == FULL_CHECK
        assert phases == [p["name"] for p in cfg["phases"]]


def test_override_wins_over_text(cfg):
    name, phases, *_ = pick_playbook(cfg, "scan aborted", override="implant-mode-disabled")
    assert name == "implant-mode-disabled" and phases == ["exam-open", "exam-start"]


def test_unknown_override_is_rejected(cfg):
    import pytest
    with pytest.raises(ValueError):
        pick_playbook(cfg, "", override="nope")
