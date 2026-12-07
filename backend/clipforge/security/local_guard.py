"""Which requests the single-person Windows app (local mode) answers.

Local mode has no sign-in: any browser that asks gets the owner's session. It listens on
127.0.0.1 only, but that alone does not keep other websites out. A page on
``attacker.example`` can re-point its own domain at 127.0.0.1 (DNS rebinding) and then call
the API as a same-origin page, reading the session's security token from the answer.

Such requests still name the attacker's domain: in ``Host`` when they reach the API port
directly, and in ``X-Forwarded-Host`` when they come through the web app (its proxy sets that
header from the browser's ``Host`` and replaces any value the browser sent). So local mode
answers only requests addressed to this computer by a loopback name, and refuses changes
whose ``Origin`` is another site.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Mapping
from urllib.parse import urlsplit

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def _host_name(value: str) -> str:
    """``localhost:3000`` → ``localhost``; ``[::1]:3000`` → ``::1``; lower case, no trailing dot."""
    value = value.strip().lower()
    if value.startswith("["):
        end = value.find("]")
        return value[1:end] if end > 0 else ""
    if value.count(":") == 1:  # name:port (a bare IPv6 address has several colons)
        value = value.split(":", 1)[0]
    return value.rstrip(".")


def is_loopback_host(value: str) -> bool:
    """True for ``localhost`` and loopback IP addresses (127.0.0.0/8, ::1), with or without a port."""
    name = _host_name(value)
    if name == "localhost":
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False


def request_problem(headers: Mapping[str, str], method: str) -> str | None:
    """Why a local-mode request must be refused, or None when it is addressed to this computer."""
    host = headers.get("host", "")
    if not is_loopback_host(host):
        return f"Host {host!r} is not this computer"
    forwarded = headers.get("x-forwarded-host")
    if forwarded is not None:
        for part in forwarded.split(","):
            if not is_loopback_host(part):
                return f"forwarded host {part.strip()!r} is not this computer"
    origin = headers.get("origin")
    if origin is not None and method.upper() not in SAFE_METHODS:
        parts = urlsplit(origin)
        if parts.scheme not in ("http", "https") or not parts.netloc or not is_loopback_host(parts.netloc):
            return f"a change requested by another site ({origin!r})"
    return None
