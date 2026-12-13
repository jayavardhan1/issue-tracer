"""Everything about reading live configuration values from the configuration service."""
import json
import re
import shlex

from core.eureka import service_url

_NAME = re.compile(r"^[\w.\-]+$")


def _parse(raw):
    """Turn a config-service response into a plain value string.

    JSON like {"name": "region", "value": "GLOBAL", ...} becomes "GLOBAL";
    other JSON is kept compact; plain text is stripped of quotes.
    """
    raw = raw.strip()
    if raw.startswith("<"):
        return "ERROR: HTML response (login or error page), not a config value"
    try:
        data = json.loads(raw)
    except ValueError:
        return raw.strip('"')
    for _ in range(5):                                  # unwrap {"value": {"current": "GLOBAL"}}
        if isinstance(data, dict):
            key = next((k for k in ("value", "current") if k in data), None)
            if key is None:
                break
            data = data[key]
        else:
            break
    if data is None:
        return "ERROR: no value"
    if isinstance(data, (str, int, float, bool)):
        return str(data)
    return json.dumps(data, separators=(",", ":"))[:500]


def read_config(run, cfg):
    """Read each parameter listed in config_params, found through Eureka.

    Returns {"Namespace.param": value}. Problems are returned as values starting with "ERROR:"
    so the run continues and the model (and you) can see what could not be read.
    """
    try:
        base = service_url(run, cfg["eureka"], cfg["config_service"])   # one lookup per run
    except Exception as e:
        return {"error": f"Could not find {cfg.get('config_service')} in Eureka: {e}"}

    params = cfg.get("config_params") or {}
    if not params:
        return {"error": "config_params is missing from the feature YAML"}

    values = {}
    for namespace, names in params.items():
        for name in names:
            key = f"{namespace}.{name}"
            if not (_NAME.match(str(namespace)) and _NAME.match(str(name))):
                values[key] = "ERROR: invalid namespace or parameter name"
                continue
            url = shlex.quote(f"{base}/namespaces/{namespace}/parameters/{name}")
            try:
                out = run(f"curl -sf -m 5 {url}")      # -f: HTTP errors fail instead of returning a body
                values[key] = _parse(out)[:500] if out.strip() else "ERROR: empty response"
            except Exception as e:
                values[key] = f"ERROR: {str(e)[:200]}"
    return values


def region_status(values, supported=("GLOBAL",), unsupported=("CHINA",)):
    """Exact region check done by code: YES, NO or UNKNOWN (never guessed from a substring)."""
    raw = next((str(v) for k, v in values.items() if k.lower().endswith(".region")), "")
    region = _parse(raw).strip().upper() if raw else ""
    if not region or region.startswith("ERROR"):
        return "UNKNOWN (region not read)", region
    if region in supported:
        return "YES", region
    if region in unsupported:
        return "NO", region
    return f"UNKNOWN (unexpected region {region[:40]})", region
