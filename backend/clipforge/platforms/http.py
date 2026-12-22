"""HTTP helper for official platform APIs: retries with exponential backoff + jitter."""

from __future__ import annotations

import logging
import random
import time
from typing import Any

import httpx

from ..ingestion.urls import display_name

log = logging.getLogger(__name__)

RETRY_STATUS = {429, 500, 502, 503, 504}


class PlatformError(RuntimeError):
    def __init__(self, platform: str, message: str, *, status: int | None = None, reason: str | None = None,
                 retryable: bool = False, payload: Any = None):
        super().__init__(message)
        self.platform = platform
        self.status = status
        self.reason = reason
        self.retryable = retryable
        self.payload = payload


#: PlatformError reasons that mean the platform refused the stored sign-in itself.
SIGN_IN_REASONS = ("token", "reauth", "access_token_invalid")


def sign_in_refused(exc: PlatformError) -> bool:
    """The platform refused the stored sign-in (revoked, expired or not valid): only reconnecting fixes it.
    A missing permission (403) is not this: the sign-in works, it just can't do everything."""
    return str(exc.reason or "") in SIGN_IN_REASONS or exc.status == 401


#: PlatformError reason: a request that creates something (a post, a Pin) may or may not have gone
#: through. Check the platform before sending it again, or it may be posted twice.
UNKNOWN_OUTCOME = "unknown_outcome"

#: Failures that happen before a request leaves this computer: sending it again is always safe.
_NEVER_SENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout, httpx.UnsupportedProtocol)


def request(platform: str, method: str, url: str, *, max_attempts: int = 5, timeout: float = 60.0,
            retry_on: set[int] = RETRY_STATUS, idempotent: bool = True, **kwargs) -> httpx.Response:
    """Send a request to a platform's API, trying again (with backoff and jitter) when the
    connection fails or the answer is a status in ``retry_on``.

    ``idempotent=False`` is for a request that creates something each time it is sent (a post, a
    Pin). It is sent again only when it certainly did nothing: no connection was made, or the
    platform refused it with 429. When the answer is lost (a timeout, a dropped connection) or is a
    server error, it may have gone through, so it raises PlatformError(reason=UNKNOWN_OUTCOME)
    instead, and the caller looks on the platform before trying again.
    """
    delay = 1.0
    last_exc: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            with httpx.Client(timeout=httpx.Timeout(timeout, connect=15.0)) as client:
                response = client.request(method, url, **kwargs)
        except _NEVER_SENT as exc:
            last_exc = exc
            if attempt == max_attempts:
                raise PlatformError(platform, f"Could not reach {display_name(platform)}. Check the internet connection and try again ({exc.__class__.__name__}).", retryable=True) from exc
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_exc = exc
            if not idempotent:
                raise PlatformError(platform, f"{platform.title()} did not answer ({exc.__class__.__name__}), so it may "
                                    "have gone through", reason=UNKNOWN_OUTCOME, retryable=True) from exc
            if attempt == max_attempts:
                raise PlatformError(platform, f"Could not reach {display_name(platform)}. Check the internet connection and try again ({exc.__class__.__name__}).", retryable=True) from exc
        else:
            if not idempotent and response.status_code >= 500:
                raise PlatformError(platform, f"{platform.title()} answered with an error ({response.status_code}), so it "
                                    "may have gone through", status=response.status_code, reason=UNKNOWN_OUTCOME,
                                    retryable=True)
            if response.status_code not in retry_on or attempt == max_attempts:
                return response
            retry_after = response.headers.get("retry-after")
            if retry_after and retry_after.isdigit():
                delay = max(delay, float(retry_after))
            log.warning("%s %s -> %s; retrying (attempt %d)", platform, url.split("?")[0], response.status_code, attempt)
        time.sleep(min(60.0, delay) * (0.75 + random.random() / 2))
        delay *= 2
    raise PlatformError(platform, f"Request failed: {last_exc}", retryable=True)


def google_error(response: httpx.Response) -> PlatformError:
    try:
        error = response.json().get("error", {})
    except ValueError:
        error = {}
    reasons = [e.get("reason") for e in error.get("errors", []) if isinstance(e, dict)] if isinstance(error, dict) else []
    reason = reasons[0] if reasons else (error.get("status") if isinstance(error, dict) else None)
    message = error.get("message") if isinstance(error, dict) else str(error)
    retryable = response.status_code in RETRY_STATUS or reason in ("backendError", "rateLimitExceeded", "userRateLimitExceeded")
    return PlatformError("youtube", f"YouTube API error {response.status_code}: {message or response.text[:300]}",
                         status=response.status_code, reason=reason, retryable=retryable, payload=error)


def meta_error(response: httpx.Response) -> PlatformError:
    try:
        error = response.json().get("error", {})
    except ValueError:
        error = {}
    code = error.get("code")
    message = error.get("message") or response.text[:300]
    # Meta: 190 invalid/expired token, 10/200-299 permission, 4/17/32/613 rate limits, 2/1 transient.
    retryable = code in (1, 2, 4, 17, 32, 341, 613) or response.status_code >= 500
    reason = "token" if code == 190 else "permission" if code in (10,) or (isinstance(code, int) and 200 <= code < 300) else str(code)
    return PlatformError("instagram", f"Instagram API error {response.status_code}: {message}", status=response.status_code,
                         reason=reason, retryable=retryable, payload=error)
