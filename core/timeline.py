"""Merge all services' lines into one timeline that fits the model's context window.

Root causes are usually EARLY (the first error), so we never just keep the newest lines.
Priority order inside the character budget:
  0. error lines (earliest first),
  1. up to 3 lines before and after the first error,
  2. phase marker lines (passed in by the caller),
  3. warning lines (newest first),
  4. everything else (newest first), until the budget is used.
The kept lines are then printed in chronological order.
"""
from core.logtime import is_error, is_warn, merge_services, sanitize


def build_timeline(lines_by_service, max_chars=20000, line_len=300, markers=None):
    events, _ = merge_services(lines_by_service)
    rendered = [f"[{svc}] {sanitize(line[:line_len])}" for _, svc, line in events]
    markers = markers or []

    first_err = next((i for i, (_, _, l) in enumerate(events) if is_error(l)), None)
    context = set(range(first_err - 3, first_err + 4)) if first_err is not None else set()

    def priority(i):
        line = events[i][2]
        if is_error(line):
            return 0
        if i in context:
            return 1
        if any(m in line for m in markers):
            return 2
        if is_warn(line):
            return 3
        return 4

    # Errors, context and markers: earliest first. Warnings and the rest: newest first.
    order = sorted(range(len(events)), key=lambda i: (priority(i), -i if priority(i) >= 3 else i))

    chosen, total = set(), 0
    for i in order:
        cost = len(rendered[i]) + 1
        if total + cost > max_chars:
            continue                     # skip this one, a shorter line may still fit
        chosen.add(i)
        total += cost
    return [rendered[i] for i in sorted(chosen)]
