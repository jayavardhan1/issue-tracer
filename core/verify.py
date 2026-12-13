"""Guardrail: check the model's quoted evidence really exists in the captured logs."""
from core.logtime import parse_stamp, sanitize

MIN_QUOTE = 30          # shorter quotes like "[sar] ERROR" would match almost anything


def _clean(quote):
    text = quote.split("] ", 1)[-1] if quote.startswith("[") else quote   # drop our [service] tag
    if text.endswith(")") and " (x" in text:                             # drop our "(xN)" repeat tag
        text = text[: text.rfind(" (x")]
    return text.strip()


def verify_evidence(evidence, raw_lines_by_service):
    """Split the model's quoted lines into (found, missing).

    A quote counts as found only if it is at least MIN_QUOTE characters, the WHOLE quote appears
    inside one real captured line (so a real line with invented words appended is rejected), and,
    when the quote carries a timestamp, that line has the same timestamp.
    """
    all_lines = [sanitize(l) for lines in raw_lines_by_service.values() for l in lines]
    found, missing = [], []
    for quote in evidence:
        text = sanitize(_clean(quote))
        stamp = parse_stamp(text)
        ok = len(text) >= MIN_QUOTE and any(
            text in line and (stamp is None or parse_stamp(line) == stamp) for line in all_lines
        )
        (found if ok else missing).append(quote)
    return found, missing


def check_faulty_service(verdict, services):
    """faulty_service must be one of the configured services (or 'none' when there is no fault).

    A class name like 'c.g.m...ScanningTaskDeleteAction' is mapped to the service named inside it
    if possible; otherwise a fault verdict loses confidence.
    """
    fs = (verdict.faulty_service or "").strip()
    if fs in services or (fs.lower() == "none" and verdict.verdict not in ("UI", "BACKEND", "HARDWARE")):
        return verdict
    match = next((s for s in services if s.lower() in fs.lower()), None)
    if match:
        verdict.faulty_service = match
    elif verdict.verdict in ("UI", "BACKEND", "HARDWARE"):
        verdict.confidence = "LOW"
    return verdict
