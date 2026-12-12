"""Safe URL ingestion: SSRF-resistant validation and download (Part 22).

* Only ``http``/``https``; no credentials in URLs; restricted ports.
* Every hostname is resolved and **all** addresses must be globally routable —
  loopback, private, link-local (incl. cloud metadata 169.254.169.254),
  CGNAT, multicast, reserved and IPv4-mapped forms are rejected.
* The connection is pinned to the validated IP (Host header + TLS SNI keep the
  original name), which defeats DNS-rebinding between check and use.
* Redirects are followed manually, re-validating every hop, with a hop limit.
* Size, time and content-type limits are enforced while streaming.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import socket
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

from ..config import get_settings

ALLOWED_SCHEMES = {"http", "https"}
ALLOWED_PORTS = {80, 443, 8080, 8443}
BLOCKED_HOST_SUFFIXES = (".local", ".internal", ".localhost", ".localdomain", ".home.arpa", ".lan")
BLOCKED_HOSTS = {"localhost", "metadata", "metadata.google.internal", "instance-data"}
MEDIA_CONTENT_TYPES = (
    "video/",
    "audio/",
    "application/octet-stream",
    "binary/octet-stream",
    "application/mp4",
    "application/x-matroska",
)
USER_AGENT = "CLIPFORGE-AI/0.1 (+media-ingest)"


class UnsafeURLError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class FetchError(RuntimeError):
    def __init__(self, code: str, message: str, *, status: int | None = None):
        super().__init__(message)
        self.code = code
        self.status = status


@dataclass
class ValidatedTarget:
    url: str
    scheme: str
    host: str
    port: int
    addresses: list[str]
    allowlisted: bool = False


def _is_public_ip(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return _is_public_ip(str(ip.ipv4_mapped))
        if ip.sixtofour is not None:
            return _is_public_ip(str(ip.sixtofour))
        if ip.teredo is not None:
            return False
    return bool(
        ip.is_global
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_private
        and not ip.is_unspecified
    )


def _resolve(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise UnsafeURLError("dns_failure", f"Could not resolve host {host!r}") from exc
    addresses: list[str] = []
    for family, _type, _proto, _canon, sockaddr in infos:
        if family in (socket.AF_INET, socket.AF_INET6):
            addresses.append(sockaddr[0].split("%", 1)[0])
    if not addresses:
        raise UnsafeURLError("dns_failure", f"No addresses for host {host!r}")
    return list(dict.fromkeys(addresses))


def validate_url(url: str, *, allow_private_hosts: list[str] | None = None) -> ValidatedTarget:
    if not isinstance(url, str) or len(url) > 4096:
        raise UnsafeURLError("invalid", "URL is missing or too long")
    if any(ord(ch) < 0x20 for ch in url):
        raise UnsafeURLError("invalid", "URL contains control characters")
    parts = urlsplit(url.strip())
    scheme = (parts.scheme or "").lower()
    if scheme not in ALLOWED_SCHEMES:
        raise UnsafeURLError("scheme", f"Only http and https links are accepted (got {scheme or 'none'!r})")
    if parts.username or parts.password:
        raise UnsafeURLError("credentials", "Links with embedded credentials are not accepted")
    host = (parts.hostname or "").rstrip(".").lower()
    if not host:
        raise UnsafeURLError("invalid", "URL has no host")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise UnsafeURLError("invalid", "Host name is not valid") from exc
    try:
        port = parts.port or (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise UnsafeURLError("invalid", "Invalid port") from exc

    settings = get_settings()
    allowlist = set(allow_private_hosts or [])
    if not settings.is_production:
        allowlist |= set(settings.ssrf_private_allowlist)
    allowlisted = host in allowlist

    if not allowlisted:
        if port not in ALLOWED_PORTS:
            raise UnsafeURLError("port", f"Port {port} is not allowed")
        if host in BLOCKED_HOSTS or host.endswith(BLOCKED_HOST_SUFFIXES):
            raise UnsafeURLError("blocked_host", "Internal host names are not allowed")

    try:
        literal = ipaddress.ip_address(host.strip("[]"))
        addresses = [str(literal)]
    except ValueError:
        addresses = _resolve(host, port)

    if not allowlisted:
        for address in addresses:
            if not _is_public_ip(address):
                raise UnsafeURLError(
                    "private_address", "Links to private, local or internal network addresses are blocked"
                )

    normalized = urlunsplit((scheme, parts.netloc, parts.path or "/", parts.query, ""))
    return ValidatedTarget(normalized, scheme, host, port, addresses, allowlisted)


@dataclass
class FetchResult:
    path: Path
    size: int
    content_type: str
    final_url: str
    sha256: str
    redirects: int


def _pinned_request_args(target: ValidatedTarget) -> tuple[str, dict, dict]:
    parts = urlsplit(target.url)
    ip = target.addresses[0]
    ip_host = f"[{ip}]" if ":" in ip else ip
    default_port = 443 if target.scheme == "https" else 80
    netloc = ip_host if target.port == default_port else f"{ip_host}:{target.port}"
    pinned_url = urlunsplit((parts.scheme, netloc, parts.path or "/", parts.query, ""))
    host_header = target.host if target.port == default_port else f"{target.host}:{target.port}"
    headers = {"Host": host_header, "User-Agent": USER_AGENT, "Accept": "*/*"}
    extensions = {"sni_hostname": target.host} if target.scheme == "https" else {}
    return pinned_url, headers, extensions


def safe_download(
    url: str,
    dest: Path,
    *,
    max_bytes: int | None = None,
    timeout_s: float = 600.0,
    max_redirects: int = 5,
    allowed_content_types: tuple[str, ...] = MEDIA_CONTENT_TYPES,
    allow_private_hosts: list[str] | None = None,
    extra_headers: dict[str, str] | None = None,
    allowed_redirect_hosts: set[str] | None = None,
    on_progress: Callable[[int, int | None], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
    resume: bool = False,
) -> FetchResult:
    """Download ``url`` to ``dest`` under SSRF, size, time and type limits.

    ``on_progress(bytes_done, bytes_total_or_None)`` is called about twice a second. ``cancelled()`` is
    asked as the data arrives (several times a second): when it says True the download stops with
    ``FetchError("cancelled")`` and what arrived stays in ``dest.part``. ``resume=True`` continues such a
    part when the server sends the rest of the same file (an HTTP range, checked against the ETag or
    Last-Modified it gave before); otherwise the download starts again. Any other error removes the part."""
    settings = get_settings()
    max_bytes = max_bytes or settings.max_download_mb * 1024 * 1024
    deadline = time.monotonic() + timeout_s
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    meta = dest.with_suffix(dest.suffix + ".part.json")
    have, validator = _kept_part(tmp, meta, url) if resume else (0, None)
    if not have:
        tmp.unlink(missing_ok=True)
        meta.unlink(missing_ok=True)
    try:
        return _fetch(url, dest, tmp, meta, have, validator, max_bytes=max_bytes, deadline=deadline,
                      max_redirects=max_redirects, allowed_content_types=allowed_content_types,
                      allow_private_hosts=allow_private_hosts, extra_headers=extra_headers,
                      allowed_redirect_hosts=allowed_redirect_hosts, on_progress=on_progress, cancelled=cancelled)
    except FetchError as exc:
        if exc.code != "cancelled":
            tmp.unlink(missing_ok=True)
            meta.unlink(missing_ok=True)
        raise
    except Exception:
        tmp.unlink(missing_ok=True)
        meta.unlink(missing_ok=True)
        raise


def _kept_part(tmp: Path, meta: Path, url: str) -> tuple[int, str | None]:
    """The size of a part kept from an earlier, stopped download of ``url``, and the validator the
    server gave for it; (0, None) when there is none or it cannot be continued safely."""
    try:
        saved = json.loads(meta.read_text(encoding="utf-8"))
        size = tmp.stat().st_size
    except (OSError, ValueError):
        return 0, None
    if saved.get("url") != url or not saved.get("validator") or size <= 0:
        return 0, None
    return size, str(saved["validator"])


def _range_start(content_range: str | None) -> int | None:
    match = re.match(r"bytes (\d+)-\d+/(?:\d+|\*)", (content_range or "").strip())
    return int(match.group(1)) if match else None


def _range_total(content_range: str | None) -> int | None:
    match = re.match(r"bytes \d+-\d+/(\d+)", (content_range or "").strip())
    return int(match.group(1)) if match else None


def _fetch(url: str, dest: Path, tmp: Path, meta: Path, have: int, validator: str | None, *, max_bytes: int,
           deadline: float, max_redirects: int, allowed_content_types: tuple[str, ...],
           allow_private_hosts: list[str] | None, extra_headers: dict[str, str] | None,
           allowed_redirect_hosts: set[str] | None, on_progress: Callable[[int, int | None], None] | None,
           cancelled: Callable[[], bool] | None) -> FetchResult:
    current = url
    redirects = 0

    with httpx.Client(timeout=httpx.Timeout(30.0, connect=15.0), follow_redirects=False, trust_env=True) as client:
        while True:
            target = validate_url(current, allow_private_hosts=allow_private_hosts)
            if redirects and allowed_redirect_hosts is not None and target.host not in allowed_redirect_hosts:
                raise FetchError("redirect_host", f"Redirect to unexpected host {target.host!r} refused")
            pinned_url, headers, extensions = _pinned_request_args(target)
            if extra_headers:
                headers.update(extra_headers)
            if have and validator:
                headers["Range"] = f"bytes={have}-"
                headers["If-Range"] = validator  # the rest only if it is still the same file
            with client.stream("GET", pinned_url, headers=headers, extensions=extensions) as response:
                if response.status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get("location")
                    if not location:
                        raise FetchError("redirect", "Redirect without location", status=response.status_code)
                    redirects += 1
                    if redirects > max_redirects:
                        raise FetchError("too_many_redirects", "Too many redirects")
                    current = urljoin(target.url, location)
                    continue
                if response.status_code in (401, 403):
                    raise FetchError("access_denied", "The server refused access to this file", status=response.status_code)
                if response.status_code == 404:
                    raise FetchError("not_found", "The file was not found", status=404)
                if response.status_code == 416 and have:  # the kept part can't be continued: start again
                    have, validator = 0, None
                    tmp.unlink(missing_ok=True)
                    meta.unlink(missing_ok=True)
                    continue
                if response.status_code >= 400:
                    raise FetchError("http_error", f"Server answered HTTP {response.status_code}", status=response.status_code)

                content_type = response.headers.get("content-type", "application/octet-stream").split(";")[0].strip().lower()
                if allowed_content_types and not content_type.startswith(allowed_content_types):
                    raise FetchError("content_type", f"Link does not point to a media file (content type {content_type})")
                continuing = bool(have) and response.status_code == 206 and \
                    _range_start(response.headers.get("content-range")) == have
                if not continuing:
                    have = 0  # a whole file (the server can't send a part, or the file changed)
                declared = response.headers.get("content-length")
                if declared and declared.isdigit() and have + int(declared) > max_bytes:
                    raise FetchError("too_large", "File exceeds the configured download limit")

                digest = hashlib.sha256()
                if continuing:
                    with open(tmp, "rb") as kept:
                        for block in iter(lambda: kept.read(1024 * 1024), b""):
                            digest.update(block)
                size = have
                total = (_range_total(response.headers.get("content-range")) if continuing else None) or \
                    (have + int(declared) if declared and declared.isdigit() else None)
                etag = response.headers.get("etag") or ""
                mark = etag if etag and not etag.startswith("W/") else response.headers.get("last-modified")
                if mark:  # lets a stopped download continue later (resume=True)
                    meta.write_text(json.dumps({"url": url, "validator": mark}), encoding="utf-8")
                else:
                    meta.unlink(missing_ok=True)
                reported = 0.0
                with open(tmp, "ab" if continuing else "wb") as handle:
                    # The data as it arrives (up to 64 KB at a time), so a stop is noticed at once.
                    for chunk in response.iter_bytes():
                        if cancelled is not None and cancelled():
                            raise FetchError("cancelled", "Download stopped")
                        size += len(chunk)
                        if size > max_bytes:
                            raise FetchError("too_large", "File exceeds the configured download limit")
                        if time.monotonic() > deadline:
                            raise FetchError("timeout", "Download took too long")
                        digest.update(chunk)
                        handle.write(chunk)
                        if on_progress is not None and time.monotonic() - reported >= 0.5:
                            reported = time.monotonic()
                            on_progress(size, total)
                if on_progress is not None:
                    on_progress(size, total or size)
                tmp.replace(dest)
                meta.unlink(missing_ok=True)
                return FetchResult(dest, size, content_type, target.url, digest.hexdigest(), redirects)


def safe_head(url: str, *, allow_private_hosts: list[str] | None = None, timeout_s: float = 15.0) -> dict:
    """Validate and probe a URL without downloading the body."""
    target = validate_url(url, allow_private_hosts=allow_private_hosts)
    pinned_url, headers, extensions = _pinned_request_args(target)
    with httpx.Client(timeout=timeout_s, follow_redirects=False, trust_env=True) as client:
        response = client.head(pinned_url, headers=headers, extensions=extensions)
        if response.status_code in (405, 501):
            headers["Range"] = "bytes=0-0"
            response = client.get(pinned_url, headers=headers, extensions=extensions)
    return {
        "status": response.status_code,
        "content_type": response.headers.get("content-type", "").split(";")[0].strip().lower(),
        "content_length": response.headers.get("content-length"),
        "location": response.headers.get("location"),
        "host": target.host,
    }
