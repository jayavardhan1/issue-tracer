"""Shared log-line helpers: timestamps, merging services into one timeline, error detection.

One place for this logic, so timeline.py and phases.py can never disagree.
"""
import re

# Supported timestamp formats at the start of a line. Each is normalised to
# "YYYY-MM-DD HH:MM:SS.mmm" so plain string sorting is chronological.
_STAMPS = [
    re.compile(r"^(\d{4}-\d{2}-\d{2})/(\d{2}:\d{2}:\d{2})(?:\.(\d{1,6}))?"),        # 2026-12-06/00:06:24.670
    re.compile(r"^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2})(?:[.,](\d{1,6}))?"),   # 2026-12-06 00:06:24,670 / ISO / no ms
    re.compile(r"^\[(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2})(?:[.,](\d{1,6}))?"), # [2026-12-06 00:06:24.670]
]

# A line that begins like a date or time. If such a line has no known stamp, its format is unsupported.
_LOOKS_STAMPED = re.compile(r"^\[?\d{1,4}[-/.:]\d{1,2}[-/.:]")

LEVEL_ERROR = re.compile(r"\b(ERROR|FATAL|SEVERE)\b")
LEVEL_WARN = re.compile(r"\bWARN(ING)?\b")
EXCEPTION = re.compile(r"\b[\w.$]+(Exception|Error)\b(:|\s+at\b|$)")


def parse_stamp(line):
    """Return a sortable timestamp string, or None if the line has no known stamp."""
    for pat in _STAMPS:
        m = pat.match(line)
        if m:
            ms = (m.group(3) or "000")[:3].ljust(3, "0")
            return f"{m.group(1)} {m.group(2)}.{ms}"
    return None


def sanitize(line):
    """Neutralise our prompt delimiters inside log text, so a log line can never 'close' the data block."""
    return line.replace("<<<", "\u2039\u2039\u2039").replace(">>>", "\u203a\u203a\u203a")


def is_error(line):
    """True for real error lines: an error log level, or an exception class with a message/stack."""
    if "NO_ERROR" in line:
        return False
    return bool(LEVEL_ERROR.search(line) or EXCEPTION.search(line))


def is_warn(line):
    return bool(LEVEL_WARN.search(line))


def merge_services(lines_by_service):
    """One chronological list of (stamp, service, line).

    Lines without a stamp (stack traces, wrapped lines, multi-line payloads) borrow the previous
    line's stamp, so they stay next to the line they belong to. That is normal and not counted.
    Returns (events, unknown_format_ratio_by_service): the share of lines that begin like a
    timestamp but in a format this file does not know, or 1.0 when no line of a service has a stamp.
    """
    events, ratios = [], {}
    for service, lines in lines_by_service.items():
        last, missing, total, stamped = "0000-00-00 00:00:00.000", 0, 0, 0
        for line in lines:
            if not line.strip() or line.startswith("---"):
                continue
            total += 1
            stamp = parse_stamp(line)
            if stamp:
                last, stamped = stamp, stamped + 1
            elif _LOOKS_STAMPED.match(line):
                missing += 1
            events.append((last, service, line.rstrip()))
        ratios[service] = 0.0 if not total else 1.0 if not stamped else missing / total
    events.sort(key=lambda e: e[0])          # stable: continuation lines keep their order
    return events, ratios
