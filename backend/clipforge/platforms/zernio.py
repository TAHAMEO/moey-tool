"""Connect every account at once through Zernio (0.8.1): one sign-in, no API keys and no developer apps.

YouTube, Instagram, TikTok and Facebook only let *registered and reviewed* apps post. Zernio's apps are;
with the owner's own Zernio account CLIPFORGE signs in to it (OAuth with PKCE, a public client: there is
no secret to keep) and the owner then presses "Allow" on each platform's own page. Zernio keeps the
platforms' tokens, CLIPFORGE only keeps the encrypted sign-in to Zernio.

* **Sign-in**: ``start`` -> Zernio's consent page -> ``finish``. The access token lasts an hour, the refresh
  token 30 days and is replaced each time: ``access_token`` renews it in a transaction of its own (so a
  later failure can't lose the new one) and one at a time. CLIPFORGE renews it daily, so it only runs out
  when CLIPFORGE isn't opened for a month.
* **Accounts**: ``open_connection`` gives the platform's sign-in page (or a link for the phone's camera);
  ``sync_accounts`` keeps one ordinary ``SocialAccount`` per connected account (``external_account_id``
  is ``zernio:<id>``), so choosing accounts, schedules, limits and reports work as for any other.
* **Posting**: publishing/zernio_publish.py.

This is optional: accounts connected directly with one's own apps keep working and are never touched.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db.base import session_scope, utcnow
from ..db.models import OAuthState, Secret, SocialAccount
from ..security.crypto import delete_secret, store_secret
from . import apps, social
from .http import PlatformError, request

log = logging.getLogger(__name__)

PLATFORM = "zernio"
PLATFORMS = ("youtube", "instagram", "tiktok", "facebook")
#: One letter per platform: the list travels in the sign-in's address.
LETTERS = {"youtube": "y", "instagram": "i", "tiktok": "t", "facebook": "f"}
PREFIX = "zernio:"
SCOPES = "posts:read posts:write accounts:read accounts:write"
#: 0.8.4: only asked for when the owner connects WhatsApp (messenger/whatsapp.py)
MESSAGES = "messaging:read messaging:write"
CALLBACK = "/api/connections/zernio/callback"
NEXT = "/api/connections/zernio/next"
CLIENT_PURPOSE = "oauth-app:zernio"
PROFILE_NAME = "CLIPFORGE"
REFRESH_DAYS = 30
STATE_TTL = timedelta(minutes=15)
#: Zernio's prices (docs.zernio.com, checked December 2026): shown before anything is connected.
FREE_ACCOUNTS = 2
PRICE_3_TO_10 = 6
PAYMENT_CODES = ("payment_required", "payment_method_required", "card_declined", "usage_limit_reached",
                 "account_deletion_scheduled")
LIMIT_CODES = ("platform_account_limit", "profile_limit_exceeded", "profile_over_limit")
BILLING_URL = "https://zernio.com/dashboard"


def is_via(account: SocialAccount | None) -> bool:
    return account is not None and (account.external_account_id or "").startswith(PREFIX)


def direct():
    """SQL condition: accounts connected directly (they have tokens of their own)."""
    return SocialAccount.external_account_id.not_like(f"{PREFIX}%")


def remote_id(account: SocialAccount) -> str:
    return account.external_account_id.removeprefix(PREFIX)


def encode(platforms: list[str]) -> str:
    return "".join(LETTERS[p] for p in PLATFORMS if p in platforms)


def decode(letters: str) -> list[str]:
    return [p for p in PLATFORMS if LETTERS[p] in (letters or "")]


def monthly_cost(accounts: int) -> int:
    """US dollars a month at Zernio for this many accounts (the app never connects more than ten itself)."""
    return max(0, min(accounts, 10) - FREE_ACCOUNTS) * PRICE_3_TO_10 + max(0, accounts - 10) * 3


# ------------------------------------------------------------------ addresses
def _site() -> str:
    return get_settings().zernio_site_base.rstrip("/")


def _api(path: str) -> str:
    return f"{get_settings().zernio_api_base.rstrip('/')}{path}"


def landing(origin: str | None) -> tuple[str, str, str]:
    """(address the browser uses, address Zernio returns to, short code for it). Zernio accepts
    ``http://127.0.0.1`` with any port for a program on the owner's computer (and https:// addresses);
    the browser may be on ``localhost``, whose sign-in cookie 127.0.0.1 doesn't get, so the callback sends
    it back there first."""
    local = apps.loopback_origin(origin)
    if local:
        port = httpx.URL(local).port or 80
        host = httpx.URL(local).host
        return local, f"http://127.0.0.1:{port}", f"{'l' if host == 'localhost' else 'i'}{port}"
    base = apps.public_origin()
    if base.startswith("https://"):
        return base, base, "p"
    raise PlatformError(PLATFORM, "Connect on the computer CLIPFORGE runs on (open http://localhost there), or use the "
                        "phone code instead.", reason="redirect")


def origin_of(code: str) -> str:
    """The browser's address again, from ``landing``'s short code (only this computer or this server)."""
    if code[:1] in ("l", "i") and code[1:].isdigit() and 0 < int(code[1:]) < 65536:
        return f"http://{'localhost' if code[0] == 'l' else '127.0.0.1'}:{int(code[1:])}"
    return apps.public_origin()


# ------------------------------------------------------------------ errors
def error(response: httpx.Response) -> PlatformError:
    try:
        body = response.json()
    except ValueError:
        body = {}
    detail = body.get("error") if isinstance(body, dict) else None
    detail = detail if isinstance(detail, dict) else {"code": str(detail or ""), "message": ""}
    code, message = str(detail.get("code") or ""), str(detail.get("message") or response.text[:200])
    status = response.status_code
    if code in PAYMENT_CODES or status == 402:
        return PlatformError(PLATFORM, f"Zernio needs a payment card for this: the first {FREE_ACCOUNTS} accounts are free. "
                             f"Add one at {BILLING_URL}, or disconnect an account. ({message[:200]})", status=status,
                             reason="payment", payload=body)
    if code in LIMIT_CODES:
        return PlatformError(PLATFORM, f"Your Zernio plan has no room for another account: {message[:200]}", status=status,
                             reason="payment", payload=body)
    if status == 401 and code not in ("account_disconnected", "token_refresh_failed"):
        return PlatformError(PLATFORM, "The Zernio sign-in stopped working. Sign in again in Settings → Accounts.",
                             status=None, reason="zernio_reauth", payload=body)
    if code in ("account_disconnected", "token_refresh_failed", "account_reconnect_required", "reconnect_required",
                "account_not_found", "account_read_only", "account_not_enabled_for_posting"):
        return PlatformError(PLATFORM, f"This account needs connecting again: {message[:200]}", status=None, reason="token",
                             payload=body)
    if status == 429:
        return PlatformError(PLATFORM, f"Zernio or the platform is limiting requests right now: {message[:200]}",
                             status=status, reason="quota", payload=body)
    return PlatformError(PLATFORM, f"Zernio: {message[:300] or status}", status=status, reason=code or None,
                         retryable=status >= 500 or bool(detail.get("retryable")), payload=body)


# ------------------------------------------------------------------ sign-in
def account(db: Session) -> SocialAccount | None:
    """The owner's sign-in to Zernio itself (one per CLIPFORGE)."""
    return db.execute(select(SocialAccount).where(SocialAccount.platform == PLATFORM)
                      .order_by(SocialAccount.connected_at)).scalars().first()


def _client_id(db: Session, redirect: str, scopes: str = SCOPES) -> str:
    """CLIPFORGE's public client at Zernio, registered by itself the first time (no key, no secret)."""
    saved = apps._saved(db, CLIENT_PURPOSE) or {}
    # For 127.0.0.1 the port may differ from the registered one; anything else must match exactly.
    base = f"http://127.0.0.1{CALLBACK}" if redirect.startswith("http://127.0.0.1") else redirect
    if saved.get("client_id") and saved.get("redirect") == base and saved.get("site") == _site() \
            and set(scopes.split()) <= set(saved.get("scopes", SCOPES).split()) and not _client_doubtful(db):
        return saved["client_id"]
    response = request(PLATFORM, "POST", f"{_site()}/api/oauth/register", timeout=30, max_attempts=3, json={
        "client_name": "CLIPFORGE", "redirect_uris": [base], "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"], "scope": scopes})
    body = _json(response)
    if response.status_code not in (200, 201) or not body.get("client_id"):
        raise PlatformError(PLATFORM, f"Zernio didn't accept CLIPFORGE's registration ({_oauth_message(body, response)}).",
                            status=response.status_code, reason="register")
    _forget_client(db)
    store_secret(db, CLIENT_PURPOSE, {"client_id": body["client_id"], "redirect": base, "site": _site(), "scopes": scopes,
                                      "registration_access_token": body.get("registration_access_token")}, hint="public client")
    return body["client_id"]


def _client_doubtful(db: Session) -> bool:
    """The last sign-in with this registration never came back: Zernio may have dropped it, and then its page only
    shows an error CLIPFORGE can't see. Registering again is free; not more than once in ten minutes."""
    made = db.execute(select(func.max(Secret.created_at)).where(Secret.purpose == CLIENT_PURPOSE)).scalar()
    return made is not None and made < utcnow() - timedelta(minutes=10) and db.execute(
        select(OAuthState.state).where(OAuthState.provider == PLATFORM, OAuthState.created_at > made).limit(1)).scalar() is not None


def _forget_client(db: Session) -> None:
    for row in db.execute(select(Secret).where(Secret.purpose == CLIENT_PURPOSE)).scalars().all():
        delete_secret(db, row.id)


def _json(response: httpx.Response) -> dict:
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _oauth_message(body: dict, response: httpx.Response) -> str:
    return str(body.get("error_description") or body.get("error") or f"error {response.status_code}")[:200]


def start(db: Session, user_id: uuid.UUID, *, origin: str | None, platforms: list[str], messages: bool = False) -> str:
    """Zernio's consent page. The platforms to connect afterwards travel in the state."""
    _browser, returns_to, code = landing(origin)
    redirect = returns_to + CALLBACK
    row = account(db)
    # Signing in again keeps a permission that is in use.
    messages = messages or (row is not None and set(MESSAGES.split()) <= set(row.scopes or []))
    scopes = f"{SCOPES} {MESSAGES}" if messages else SCOPES
    client_id = _client_id(db, redirect, scopes)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    state = f"zernio.{secrets.token_urlsafe(24)}.{code}.{encode(platforms) or '-'}{'w' if messages else ''}"
    db.add(OAuthState(state=state, provider=PLATFORM, user_id=user_id, code_verifier=verifier,
                      redirect_uri=f"{redirect}#{client_id}"))  # the registration may be a newer one by then
    return f"{_site()}/oauth/authorize?" + urlencode({
        "response_type": "code", "client_id": client_id, "redirect_uri": redirect, "scope": scopes, "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})


def read_state(state: str) -> tuple[str, list[str]]:
    """(the browser's address, platforms to connect next) from a state made by ``start``."""
    parts = state.split(".")
    if len(parts) != 4 or parts[0] != PLATFORM:
        return apps.public_origin(), []
    return origin_of(parts[2]), decode(parts[3])


def finish(db: Session, state: str, code: str, issuer: str, user_id: uuid.UUID) -> SocialAccount:
    row = db.get(OAuthState, state) if state else None
    if row is None or row.provider != PLATFORM or row.user_id != user_id or row.created_at < utcnow() - STATE_TTL:
        raise PlatformError(PLATFORM, "This sign-in link expired or was not started from this account. Please try again.")
    db.delete(row)
    if issuer and issuer.rstrip("/") != _site():
        raise PlatformError(PLATFORM, "The sign-in came back from another website, so it was not used. Please try again.")
    redirect, _, client_id = row.redirect_uri.partition("#")
    tokens = _token({"grant_type": "authorization_code", "code": code, "redirect_uri": redirect,
                     "client_id": client_id, "code_verifier": row.code_verifier or ""})
    asked = f"{SCOPES} {MESSAGES}" if state.endswith("w") else SCOPES
    missing = set(asked.split()) - set(str(tokens.get("scope") or asked).split())
    if missing:
        raise PlatformError(PLATFORM, "Zernio was not allowed everything CLIPFORGE needs (posting and accounts). Sign in again "
                            "and leave all the boxes ticked.", reason="scope")
    tokens["client_id"] = client_id
    return social.save_account(db, platform=PLATFORM, external_id="main", display_name="Zernio", tokens=tokens,
                               scopes=str(tokens.get("scope") or asked).split(),
                               meta={"sign_in_ends": tokens["refresh_expires_at"], "profile_id": None})


def _token(data: dict) -> dict:
    # A code works once, so it isn't sent twice. A refresh token may be: for a minute Zernio answers a repeated
    # renewal with the same new tokens.
    response = request(PLATFORM, "POST", f"{_site()}/api/oauth/token", data=data, timeout=30, max_attempts=3,
                       idempotent=data["grant_type"] == "refresh_token")
    body = _json(response)
    if response.status_code != 200 or not body.get("access_token"):
        refused = body.get("error") in ("invalid_grant", "invalid_client", "unauthorized_client")
        raise PlatformError(PLATFORM, f"Zernio refused the sign-in ({_oauth_message(body, response)}).",
                            status=None if refused else response.status_code,
                            reason="zernio_reauth" if refused else "token_error", retryable=not refused)
    return {"access_token": body["access_token"], "refresh_token": body.get("refresh_token"), "scope": body.get("scope"),
            "expires_at": social.expires(body.get("expires_in"), 3600),
            "refresh_expires_at": (utcnow() + timedelta(days=REFRESH_DAYS)).isoformat(), "refreshed_at": utcnow().isoformat()}


def access_token(*, renew: bool = False) -> str:
    """A working access token. Uses its own transaction with the row locked: Zernio replaces the refresh
    token at every renewal, so the new one is saved before anything else can fail, one renewal at a time."""
    refused: PlatformError | None = None
    with session_scope() as db:
        row = db.execute(select(SocialAccount).where(SocialAccount.platform == PLATFORM)
                         .order_by(SocialAccount.connected_at).limit(1).with_for_update()).scalars().first()
        if row is None or not row.secret_id:
            raise PlatformError(PLATFORM, "Sign in to Zernio first (Settings → Accounts → Connect all).", reason="zernio_reauth")
        data = social.tokens(db, row)
        if not renew and not social.needs_refresh(data, margin=timedelta(minutes=2)):
            return data["access_token"]
        try:
            fresh = _token({"grant_type": "refresh_token", "refresh_token": data.get("refresh_token") or "",
                            "client_id": data.get("client_id") or ""})
        except PlatformError as exc:
            if exc.reason != "zernio_reauth":
                raise
            row.status = "reauth_required"
            refused = PlatformError(PLATFORM, "The Zernio sign-in ran out. Sign in again in Settings → Accounts.",
                                    reason="zernio_reauth")
        else:
            data.update({k: v for k, v in fresh.items() if v})
            social.update_tokens(db, row, data)
            row.meta = {**(row.meta or {}), "sign_in_ends": data["refresh_expires_at"]}
            row.status = "connected"
            return data["access_token"]
    raise refused  # after the commit, so "sign in again" stays recorded


def keep_alive() -> None:
    """Renew the sign-in when it is more than a day old (hourly job): it then never reaches its 30 days."""
    with session_scope() as db:
        row = account(db)
        if row is None or row.status != "connected" or not row.secret_id:
            return
        refreshed = social.tokens(db, row).get("refreshed_at")
    if not refreshed or datetime.fromisoformat(refreshed) < utcnow() - timedelta(days=1):
        access_token(renew=True)


def call(method: str, path: str, *, json: dict | None = None, params: dict | None = None, key: str | None = None,
         timeout: float = 60.0, idempotent: bool = True, ok: tuple[int, ...] = (200, 201, 202, 204)) -> dict:
    """One API request as the owner. A sign-in Zernio no longer takes is renewed once, then reported."""
    for attempt in range(2):
        headers = {"Authorization": f"Bearer {access_token(renew=attempt > 0)}"}
        if key:
            headers["Idempotency-Key"] = key
        response = request(PLATFORM, method, _api(path), json=json, params=params, headers=headers, timeout=timeout,
                           max_attempts=4, idempotent=idempotent)
        if response.status_code in ok:
            return _json(response)
        problem = error(response)
        if problem.reason != "zernio_reauth" or attempt:
            break
    if problem.reason == "zernio_reauth":
        with session_scope() as db:
            row = account(db)
            if row is not None:
                row.status = "reauth_required"
    raise problem


# ------------------------------------------------------------------ accounts
def profile_id() -> str:
    """The Zernio profile CLIPFORGE keeps its accounts in: its own, so accounts the owner uses for something
    else in Zernio are never posted to. A plan without room for another profile uses the first one."""
    with session_scope() as db:
        row = account(db)
        known = (row.meta or {}).get("profile_id") if row is not None else None
    if known:
        return str(known)
    listed = call("GET", "/profiles", params={"limit": 100}).get("data") or []
    found = next((p for p in listed if p.get("name") == PROFILE_NAME), None)
    if found is None:
        try:
            found = call("POST", "/profiles", json={"name": PROFILE_NAME}, key=f"clipforge-profile-{uuid.uuid4()}")
        except PlatformError as exc:
            if not listed or exc.reason == "zernio_reauth":
                raise
            found = listed[0]
    with session_scope() as db:
        row = account(db)
        if row is not None:
            row.meta = {**(row.meta or {}), "profile_id": found["id"]}
    return str(found["id"])


def _forget_profile() -> None:
    with session_scope() as db:
        row = account(db)
        if row is not None:
            row.meta = {**(row.meta or {}), "profile_id": None}


def open_connection(platform: str, *, returns_to: str | None = None, phone: bool = False,
                    reconnect: str | None = None) -> dict:
    """Start connecting one account: ``authUrl`` is the platform's own sign-in page; with ``phone`` the
    answer has a short link to show as a QR code (Zernio keeps it for 30 minutes)."""
    forget_leaving()
    body: dict = {"platform": platform, "profileId": profile_id()}
    if reconnect:
        body["reconnectAccountId"] = reconnect
    if phone:
        body["phoneHandoff"] = True
    elif returns_to:
        # Zernio shows its own list when Facebook gives several Pages, then comes back here.
        body.update(redirectUrl=returns_to, hostedSelection=True)
    try:
        return call("POST", "/connections", json=body)
    except PlatformError as exc:
        if exc.reason != "profile_not_found":
            raise
    _forget_profile()  # deleted at Zernio meanwhile
    return call("POST", "/connections", json={**body, "profileId": profile_id()})


def connection(connection_id: str) -> dict:
    return call("GET", f"/connections/{connection_id}")


def choose(connection_id: str, option_ids: list[str]) -> dict:
    return call("POST", f"/connections/{connection_id}/complete", json={"optionIds": option_ids[:25]})


def sync_accounts() -> list[dict]:
    """Bring CLIPFORGE's list in line with Zernio's: new accounts appear, one the platform signed out says
    "reconnect", one removed at Zernio too. Returns what is connected."""
    profile = profile_id()
    remote: dict[str, dict] = {}
    cursor = None
    for _page in range(20):
        body = call("GET", "/accounts", params={"limit": 100, "profileId": profile, **({"cursor": cursor} if cursor else {})})
        remote.update({str(a["id"]): a for a in body.get("data") or [] if a.get("platform") in PLATFORMS and a.get("id")})
        cursor = (body.get("pagination") or {}).get("nextCursor")
        if not cursor:
            break
    out = []
    with session_scope() as db:
        master = account(db)
        leaving = (master.meta or {}).get("leaving") or {} if master is not None else {}
        leaving = {k for k, at in leaving.items() if (parse_time(at) or utcnow()) > utcnow() - timedelta(minutes=5)}
        rows = {remote_id(a): a for a in db.execute(select(SocialAccount).where(
            SocialAccount.external_account_id.like(f"{PREFIX}%"))).scalars()}
        for key, item in remote.items():
            row = rows.get(key)
            if row is None:
                if item.get("status") == "disconnected" or key in leaving:
                    continue  # just disconnected here; Zernio finishes that in the background
                # The same account connected afresh after it was removed at Zernio: its clips keep their account.
                row = next((r for k, r in rows.items() if k not in remote and r.platform == item["platform"]
                            and item.get("platformUserId") and (r.meta or {}).get("platform_id") == item["platformUserId"]), None)
                if row is not None:
                    row.external_account_id = PREFIX + key
            if row is None:
                row = SocialAccount(platform=item["platform"], external_account_id=PREFIX + key, meta={}, scopes=[])
                db.add(row)
            works = item.get("status") == "connected" and not item.get("needsReconnection")
            row.status = "connected" if works else "reauth_required"
            row.display_name = (item.get("displayName") or item.get("username") or item["platform"].title())[:200]
            row.meta = {**(row.meta or {}), "via": PLATFORM, "username": item.get("username"),
                        "avatar_url": item.get("profilePicture"), "profile_url": item.get("profileUrl"), "platform_id": item.get("platformUserId"),
                        "note": None if works else "parked" if item.get("status") == "parked" else "signed_out"}
            db.flush()
            out.append({"id": str(row.id), "platform": row.platform, "display_name": row.display_name, "status": row.status})
        for row in rows.values():
            if remote_id(row) not in remote and row.status == "connected":
                row.status = "reauth_required"
                row.meta = {**(row.meta or {}), "note": "removed"}
    return out


def disconnect(db: Session, row: SocialAccount) -> str | None:
    """Disconnect one account at Zernio (it is then no longer billed there). A problem is returned, not
    raised: the owner's own list must always be editable."""
    try:
        call("DELETE", f"/accounts/{remote_id(row)}", key=f"clipforge-disconnect-{row.id}")
    except PlatformError as exc:
        if exc.reason == "token":  # already gone at Zernio
            return None
        log.warning("Zernio did not confirm disconnecting %s: %s", row.platform, exc)
        return f"Removed here, but Zernio did not confirm it. Check {BILLING_URL} so it isn't billed. ({str(exc)[:160]})"
    return None


def remember_leaving(db: Session, account_id: str) -> None:
    master = account(db)
    if master is not None:
        old = {k: at for k, at in ((master.meta or {}).get("leaving") or {}).items()
               if (parse_time(at) or utcnow()) > utcnow() - timedelta(minutes=5)}
        master.meta = {**(master.meta or {}), "leaving": {**old, account_id: utcnow().isoformat()}}


def forget_leaving() -> None:
    """The owner connects accounts again: one disconnected a moment ago is welcome back."""
    with session_scope() as db:
        master = account(db)
        if master is not None and (master.meta or {}).get("leaving"):
            master.meta = {**master.meta, "leaving": {}}


def revoke(db: Session, row: SocialAccount) -> None:
    try:
        data = social.tokens(db, row)
        request(PLATFORM, "POST", f"{_site()}/api/oauth/revoke", max_attempts=2, timeout=20,
                data={"token": data.get("refresh_token") or "", "token_type_hint": "refresh_token",
                      "client_id": data.get("client_id") or ""})
    except Exception as exc:  # noqa: BLE001 - signing out here must work even when Zernio can't be reached
        log.warning("Signing out at Zernio failed (the sign-in is deleted here anyway): %s", exc)


# ------------------------------------------------------------------ posting
def upload(path: Path, content_type: str, *, cancelled=None) -> str:
    """Send a file to Zernio's storage and return the address a post can use."""
    size = path.stat().st_size
    started = call("POST", "/media/uploads", json={"filename": path.name, "contentType": content_type, "size": size},
                   key=f"clipforge-media-{uuid.uuid4()}")

    def blocks():
        with open(path, "rb") as handle:
            while block := handle.read(1 << 20):
                if cancelled and cancelled():
                    raise PlatformError(PLATFORM, "Publishing cancelled", reason="cancelled")
                yield block

    last: Exception | None = None
    for _attempt in range(3):  # the body is a stream, so ``request`` can't send it again by itself
        try:
            with httpx.Client(timeout=httpx.Timeout(300.0, connect=20.0)) as client:
                sent = client.put(started["uploadUrl"], content=blocks(),
                                  headers={"Content-Type": content_type, "Content-Length": str(size)})
            if sent.status_code in (200, 201, 204):
                break
            last = PlatformError(PLATFORM, f"Zernio's storage refused the video ({sent.status_code}).",
                                 status=None, retryable=True, reason="storage")
            if sent.status_code < 500 and sent.status_code != 429:
                raise last
        except httpx.HTTPError as exc:
            last = PlatformError(PLATFORM, f"The upload was interrupted ({exc.__class__.__name__}).", retryable=True)
    else:
        raise last
    done = call("POST", f"/media/uploads/{started['id']}/complete")
    return done.get("url") or started["url"]


def create_post(body: dict, key: str) -> dict:
    return call("POST", "/posts", json=body, key=key)


def validate(body: dict) -> list[str]:
    """What the platforms would refuse about a post, without making it."""
    answer = call("POST", "/posts/validations", json=body)
    return [str(i.get("message") or "")[:300] for i in answer.get("issues") or [] if i.get("severity") == "error"]


def find_post(external_id: str) -> dict | None:
    """A post CLIPFORGE sent whose answer got lost (looked up before anything is sent again)."""
    found = call("GET", "/posts", params={"externalId": external_id, "limit": 5}).get("data") or []
    return found[0] if found else None


def post(post_id: str) -> dict:
    return call("GET", f"/posts/{post_id}")


def retry_post(post_id: str) -> None:
    call("POST", f"/posts/{post_id}/retries")


def parse_time(value: str | None) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value) if value else None
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC) if parsed is not None and parsed.tzinfo is None else parsed
