"""Everything about finding services through Eureka."""
import json
import re
import shlex

_NAME = re.compile(r"^[\w.\-]+$")


def service_url(run, eureka, app):
    """Ask Eureka where a service runs; return its localhost URL on the target machine.

    Only instances with status UP are used, and the enabled port (http or https) is chosen.
    """
    if not _NAME.match(app):
        raise ValueError(f"Invalid service name: {app!r}")
    out = run(f"curl -sf -m 5 -H 'Accept: application/json' {shlex.quote(f'{eureka}/apps/{app}')}")
    try:
        instances = json.loads(out)["application"]["instance"]
    except (ValueError, KeyError, TypeError) as e:
        raise RuntimeError(f"Unexpected Eureka response for {app}: {out[:300] or '(empty)'}") from e
    if isinstance(instances, dict):
        instances = [instances]

    up = [i for i in instances if str(i.get("status", "UP")).upper() == "UP"]
    if not up:
        raise RuntimeError(f"No UP instance of {app} in Eureka ({len(instances)} registered)")
    inst = up[0]

    def enabled(port):
        return port and str(port.get("@enabled", "true")).lower() == "true"

    if enabled(inst.get("port")):
        return f"http://localhost:{inst['port']['$']}"
    if enabled(inst.get("securePort")):
        return f"https://localhost:{inst['securePort']['$']}"
    raise RuntimeError(f"{app} has no enabled port in Eureka")
