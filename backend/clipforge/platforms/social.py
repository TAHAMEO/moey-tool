"""Shared OAuth plumbing for TikTok and Facebook (one pattern, like Instagram's):

* ``start``: a single-use, user-bound ``state`` (15 minutes) that also tells the HTTPS relay page
  where to forward on this computer (``<provider>.<random>.l3000`` = http://localhost:3000);
* ``take_state``: the callback checks and consumes it;
* ``save_account``: tokens stored encrypted on a ``SocialAccount`` (one row per account, so several
  accounts per platform can be connected);
* ``api_error``: platform error bodies turned into PlatformError with a reason the publisher
  understands (``token`` → reconnect, ``quota`` → try later, retryable → retry).
"""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.base import utcnow
from ..db.models import OAuthState, Secret, SocialAccount
from ..security.crypto import delete_secret, read_secret_json, store_secret, update_secret
from . import apps
from .http import RETRY_STATUS, PlatformError


def relay_target_code(target: str) -> str:
    from urllib.parse import urlsplit

    parts = urlsplit(target)
    return f"{'l' if parts.hostname == 'localhost' else 'i'}{parts.port or 80}"


def app_or_fail(db: Session, provider: str) -> apps.OAuthApp:
    app = apps.oauth_app(db, provider)
    if app is None:
        label = apps.SOCIAL_APPS[provider]["label"]
        raise PlatformError(provider, f"{label} sign-in isn't set up yet. Set it up once in Settings → Accounts.",
                            reason="not_configured")
    return app


def start(db: Session, provider: str, user_id: uuid.UUID, authorize_url: str, params: dict[str, str], *,
          origin: str | None = None, verifier: str | None = None) -> str:
    app = app_or_fail(db, provider)
    redirect, target, problem = apps.oauth_redirect(app, origin)
    if problem:
        raise PlatformError(provider, problem, reason="redirect")
    state = f"{provider}.{secrets.token_urlsafe(24)}" + (f".{relay_target_code(target)}" if target else "")
    db.add(OAuthState(state=state, provider=provider, user_id=user_id, redirect_uri=redirect, code_verifier=verifier))
    return f"{authorize_url}?{urlencode({**params, 'redirect_uri': redirect, 'state': state})}"


def take_state(db: Session, provider: str, state: str, user_id: uuid.UUID) -> OAuthState:
    row = db.get(OAuthState, state) if state else None
    if row is None or row.provider != provider or row.user_id != user_id \
            or row.created_at < utcnow() - timedelta(minutes=15):
        raise PlatformError(provider, "This sign-in link expired or was not started from this account. Please try again.")
    db.delete(row)
    return row


def expires(seconds: Any, default: int) -> str:
    return (utcnow() + timedelta(seconds=int(seconds or default))).isoformat()


def save_account(db: Session, *, platform: str, external_id: str, display_name: str, tokens: dict,
                 scopes: list[str], meta: dict) -> SocialAccount:
    account = db.execute(select(SocialAccount).where(SocialAccount.platform == platform,
                                                     SocialAccount.external_account_id == external_id)).scalar_one_or_none()
    if account is None:
        account = SocialAccount(platform=platform, external_account_id=external_id)
        db.add(account)
        db.flush()
    if account.secret_id:
        delete_secret(db, account.secret_id)
    account.secret_id = store_secret(db, f"oauth:{platform}:{account.id}", tokens, hint="oauth tokens").id
    account.display_name = display_name[:200]
    account.scopes = scopes
    account.status = "connected"
    merged = {**(account.meta or {}), **meta}
    if isinstance(merged.get("last_test"), dict) and not merged["last_test"].get("ok"):
        merged.pop("last_test")  # reconnected: a failed test from before is out of date
    account.meta = merged
    if tokens.get("expires_at"):
        account.token_expires_at = datetime.fromisoformat(tokens["expires_at"])
    return account


def tokens(db: Session, account: SocialAccount) -> dict:
    return read_secret_json(db, account.secret_id)


def update_tokens(db: Session, account: SocialAccount, data: dict) -> None:
    update_secret(db, db.get(Secret, account.secret_id), data, hint="oauth tokens")
    if data.get("expires_at"):
        account.token_expires_at = datetime.fromisoformat(data["expires_at"])


def needs_refresh(data: dict, *, margin: timedelta) -> bool:
    at = data.get("expires_at")
    return not at or datetime.fromisoformat(at) - utcnow() < margin


def api_error(provider: str, response: httpx.Response, *, token_codes: tuple[str, ...] = (),
              quota_codes: tuple[str, ...] = ()) -> PlatformError:
    """A platform's error body as PlatformError (reason ``token`` = reconnect, ``quota`` = later)."""
    try:
        body = response.json()
    except ValueError:
        body = {}
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict):
        code = str(error.get("code") or error.get("type") or "")
        message = error.get("message") or error.get("error_user_msg") or response.text[:300]
    else:
        code = str(body.get("code") or error or "") if isinstance(body, dict) else ""
        message = (body.get("message") or body.get("error_description") if isinstance(body, dict) else "") or response.text[:300]
    reason = ("token" if response.status_code == 401 or code in token_codes
              else "quota" if response.status_code == 429 or code in quota_codes else code or None)
    retryable = response.status_code in RETRY_STATUS and reason != "quota"
    label = apps.SOCIAL_APPS.get(provider, {}).get("label", provider.title())
    return PlatformError(provider, f"{label} API error {response.status_code}: {message}", status=response.status_code,
                         reason=reason, retryable=retryable, payload=body)
