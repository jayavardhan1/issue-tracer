"""Look inside a saved capture to tune a feature YAML: where do the markers hit, which errors are there?

Used by validate.py. No AI in this file.
"""
import re
from collections import Counter

from core.logtime import is_error

_VARIABLE = re.compile(r"[0-9a-fA-F]{8,}|\d+")


def marker_hits(raw, cfg):
    """For every phase start marker: how many lines contain it, per service the phase looks in.

    Returns rows of (phase, marker, service, count, first_line). A count of 0 everywhere means
    the marker text does not exist in this capture.
    """
    rows = []
    for phase in cfg.get("phases") or []:
        services = phase.get("services") or list(raw)
        for marker in phase.get("start") or []:
            pattern = re.compile(rf"(?<![\w]){re.escape(marker)}(?![\w])")
            for service in services:
                hits = [l for l in raw.get(service, []) if pattern.search(l)]
                rows.append((phase["name"], marker, service, len(hits), hits[0][:200] if hits else ""))
    return rows


def _message(line):
    """The part of a log line after the logger name ('... ERROR c.g.Foo - message')."""
    return line.split(" - ", 1)[1] if " - " in line else line


def _exclude_piece(message):
    """A short, stable piece of the message to paste into `exclude` (stops before any number or id)."""
    words = []
    for word in message.split():
        if _VARIABLE.search(word) or len(" ".join(words + [word])) > 45:
            break
        words.append(word)
    return " ".join(words) if len(words) >= 2 else message[:45].strip()


def distinct_errors(raw, cfg):
    """Group the error lines of a capture by message, ignoring numbers and ids.

    Returns rows of (service, count, exclude_piece, example), most frequent first.
    Lines already matched by the YAML's exclude list are left out.
    """
    exclude = [e.lower() for e in (cfg.get("exclude") or [])]
    groups, examples = Counter(), {}
    for service, lines in raw.items():
        for line in lines:
            if not is_error(line) or any(e in line.lower() for e in exclude):
                continue
            message = _message(line).strip()
            key = (service, _VARIABLE.sub("#", message)[:80])
            groups[key] += 1
            examples.setdefault(key, message)
    return [(service, count, _exclude_piece(examples[(service, key)]), examples[(service, key)][:160])
            for (service, key), count in groups.most_common()]
