"""Use this PC's CLIPFORGE from another PC at home (0.8.0), for PCs that cannot run the video engine
themselves (Windows 7, 8 and 8.1) and for phones.

CLIPFORGE itself keeps listening on 127.0.0.1 only. When the owner turns sharing on, this separate, small
door listens on the home network instead. It lets nobody in without the code shown in Settings, answers
only addresses of a private network, slows down guessing, and passes everything else to the web app as if
it came from this PC. The door closes as soon as sharing is turned off.

Browsers too old for the full interface (Windows 7 stops at Chrome 109 and Firefox 115) get a simple page:
paste a link, pick a template, watch the progress, download the Shorts."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import logging
import os
import re
import secrets
import socket
import time
from pathlib import Path

log = logging.getLogger("clipforge.share")

PORT = 38110
COOKIE = "clipforge_pair"
COOKIE_DAYS = 90
#: Without letters and digits that look alike (0/O, 1/I/L)
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
TRIES, TRIES_WINDOW_S = 6, 300.0
PAGES = Path(__file__).parent / "assets" / "share"
_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding",
        "upgrade", "host", "content-length", "forwarded", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto",
        "x-forwarded-port", "x-real-ip"}
#: The oldest browsers the full interface is made for.
MODERN = {"Chrome": 111, "Firefox": 128}


# ------------------------------------------------------------------ the owner's switch
def state_file(data_dir: Path) -> Path:
    return data_dir / "share.json"


def load(data_dir: Path) -> dict:
    try:
        value = json.loads(state_file(data_dir).read_text(encoding="utf-8"))
        return value if isinstance(value, dict) and value.get("code") and value.get("key") else {"enabled": False}
    except (OSError, ValueError):
        return {"enabled": False}


def save(data_dir: Path, *, enabled: bool, new_code: bool = False) -> dict:
    """Turn sharing on or off. A new code also signs out every paired PC."""
    state = load(data_dir)
    if new_code or not state.get("code"):
        state["code"] = "".join(secrets.choice(ALPHABET) for _ in range(8))
        state["key"] = secrets.token_hex(32)
    state["enabled"] = enabled
    path = state_file(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(state, handle)
    tmp.replace(path)
    return state


def addresses() -> list[str]:
    """This PC's addresses on the home network."""
    found = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))  # a documentation address: nothing is sent, Windows only picks the network
            found.append(probe.getsockname()[0])
    except OSError:
        pass
    try:
        found += [info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    return [a for a in dict.fromkeys(found) if private(a) and not a.startswith("127.")]


def private(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return False
    mapped = getattr(ip, "ipv4_mapped", None)
    ip = mapped or ip
    return ip.is_loopback or ip.is_link_local or (ip.is_private and not ip.is_unspecified)


def ticket(state: dict) -> str:
    return hmac.new(state["key"].encode(), state["code"].encode(), hashlib.sha256).hexdigest()


def clean_code(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", text.upper())[:16]


def old_browser(agent: str) -> bool:
    if "Trident/" in agent or "MSIE " in agent:
        return True
    for name, least in MODERN.items():
        found = re.search(rf"{name}/(\d+)", agent)
        if found:
            return int(found.group(1)) < least
    return False


# ------------------------------------------------------------------ the door
def make_app(data_dir: Path, web_port: int):
    import aiohttp
    from aiohttp import web

    tries: dict[str, list[float]] = {}

    def page(name: str) -> web.Response:
        return web.Response(text=(PAGES / name).read_text(encoding="utf-8"), content_type="text/html",
                            headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff",
                                     "Referrer-Policy": "same-origin"})

    def paired(request: web.Request, state: dict) -> bool:
        return hmac.compare_digest(request.cookies.get(COOKIE, "").encode(), ticket(state).encode())

    def same_site(request: web.Request) -> bool:
        """Changes must come from a page this door served (not from another website's page)."""
        origin = request.headers.get("Origin")
        return origin is None or origin.split("://", 1)[-1].lower() == request.host.lower()

    def address_host(request: web.Request) -> bool:
        """Opened by its address (or this PC's name), so no website can point its own domain here."""
        host = request.host.rsplit(":", 1)[0].strip("[]").lower()
        return private(host) or host in ("localhost", socket.gethostname().lower(), socket.gethostname().lower() + ".local")

    async def handle(request: web.Request) -> web.StreamResponse:
        state = load(data_dir)
        peer = request.remote or ""
        if not state.get("enabled") or not private(peer) or not address_host(request):
            return web.Response(status=403, text="CLIPFORGE is not shared on this network.")
        if request.method not in ("GET", "HEAD", "OPTIONS") and not same_site(request):
            return web.Response(status=403, text="This request came from another website.")
        if request.path == "/pair":
            if request.method != "POST":
                return page("pair.html")
            now = time.monotonic()
            for key in [k for k, v in tries.items() if not v or now - v[-1] > TRIES_WINDOW_S]:
                tries.pop(key, None)
            mine = tries[peer] = [t for t in tries.get(peer, []) if now - t < TRIES_WINDOW_S]
            if len(mine) >= TRIES:
                return web.json_response({"error": "Too many tries. Wait five minutes."}, status=429)
            code = clean_code(str((await request.post()).get("code", "")))
            if not hmac.compare_digest(code.encode(), state["code"].encode()):
                mine.append(now)
                return web.json_response({"error": "That is not the code. It is in Settings on the other PC."}, status=403)
            tries.pop(peer, None)
            answer = web.json_response({"ok": True})
            answer.set_cookie(COOKIE, ticket(state), max_age=COOKIE_DAYS * 86400, httponly=True, samesite="Strict", path="/")
            return answer
        if not paired(request, state):
            if request.path.startswith("/api/"):
                return web.json_response({"error": {"code": "pair", "message": "Enter the code first."}}, status=401)
            return page("pair.html")
        if request.path == "/lite" or (request.path == "/" and old_browser(request.headers.get("User-Agent", ""))):
            return page("lite.html")
        return await forward(request)

    async def forward(request: web.Request) -> web.StreamResponse:
        here = f"localhost:{web_port}"
        headers = {k: v for k, v in request.headers.items() if k.lower() not in _HOP}
        headers["Host"] = here
        if "Origin" in headers:
            headers["Origin"] = f"http://{here}"
        if "Referer" in headers:
            headers["Referer"] = f"http://{here}/"
        cookies = "; ".join(f"{k}={v}" for k, v in request.cookies.items() if k != COOKIE)
        headers.pop("Cookie", None)
        if cookies:
            headers["Cookie"] = cookies
        session: aiohttp.ClientSession = request.app["session"]
        body = request.content if request.body_exists else None
        try:
            async with session.request(request.method, f"http://127.0.0.1:{web_port}{request.raw_path}", headers=headers,
                                       data=body, allow_redirects=False) as reply:
                out = web.StreamResponse(status=reply.status, reason=reply.reason)
                for key, value in reply.headers.items():
                    if key.lower() == "location":
                        value = re.sub(rf"^http://(localhost|127\.0\.0\.1):{web_port}", "", value) or "/"
                    if key.lower() not in _HOP or key.lower() == "content-length":
                        out.headers.add(key, value)
                await out.prepare(request)
                async for chunk in reply.content.iter_chunked(256 * 1024):
                    await out.write(chunk)
                await out.write_eof()
                return out
        except aiohttp.ClientConnectorError:
            return web.Response(status=503, text="CLIPFORGE is starting on the other PC. Try again in a minute.")

    async def on_start(app):
        app["session"] = aiohttp.ClientSession(auto_decompress=False, timeout=aiohttp.ClientTimeout(total=None, connect=15),
                                               cookie_jar=aiohttp.DummyCookieJar(), trust_env=False)

    async def on_stop(app):
        await app["session"].close()

    app = web.Application(client_max_size=64 * 1024)
    app.on_startup.append(on_start)
    app.on_cleanup.append(on_stop)
    app.router.add_route("*", "/{path:.*}", handle)
    return app


def serve(data_dir: Path, web_port: int, port: int = PORT) -> None:
    from aiohttp import web

    logging.basicConfig(level=logging.INFO)
    web.run_app(make_app(data_dir, web_port), host="0.0.0.0", port=port, print=None, access_log=None)
