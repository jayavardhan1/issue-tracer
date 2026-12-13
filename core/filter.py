"""Keep only the log lines that matter for the feature."""
import re

from core.logtime import is_error

_LEADING_STAMP = re.compile(r"^\[?\d{4}-\d{2}-\d{2}[ T/]\d{2}:\d{2}:\d{2}[.,]\d{3}\]?\s*")


def filter_lines(lines_by_service, keywords, exclude=None):
    """Keep lines that contain a keyword (case-insensitive) or are real errors; drop excluded noise.

    Only CONSECUTIVE identical lines are collapsed (shown once with "(xN)"), so repeated real
    events, such as cooldown starting twice in one exam, stay visible as separate lines.
    """
    exclude = [e.lower() for e in (exclude or [])]
    result = {}
    for service, lines in lines_by_service.items():
        words = [w.lower() for w in keywords.get(service, [])]
        kept, counts, last_body = [], [], None
        for line in lines:
            low = line.lower()
            if any(e in low for e in exclude) or not (any(w in low for w in words) or is_error(line)):
                last_body = None             # another line came in between: not consecutive any more
                continue
            body = _LEADING_STAMP.sub("", line)
            if body == last_body:            # same message straight after itself: count it
                counts[-1] += 1
                continue
            kept.append(line)
            counts.append(1)
            last_body = body
        result[service] = [l if c == 1 else f"{l} (x{c})" for l, c in zip(kept, counts)]
    return result
