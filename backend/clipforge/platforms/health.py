"""When a connected account's sign-in runs out (0.8.1), so CLIPFORGE can say so days before a post fails."""

from __future__ import annotations

from datetime import datetime, timedelta

from ..db.base import utcnow
from ..db.models import SocialAccount
from . import zernio

#: Warn this many days ahead. Google's "testing" sign-ins last only seven days, so later there.
WARN_DAYS = {"youtube": 2, "google_drive": 2}
DEFAULT_WARN_DAYS = 7


def sign_in_ends(account: SocialAccount) -> datetime | None:
    """None: it doesn't run out by itself, or renews itself long before."""
    if zernio.is_via(account):
        return None  # Zernio renews the platform's sign-in
    if account.platform == "instagram":
        return account.token_expires_at  # 60 days; renewed from the tenth-last day on
    return zernio.parse_time((account.meta or {}).get("sign_in_ends"))


def ends_soon(account: SocialAccount, now: datetime | None = None) -> datetime | None:
    """The date, when it is close enough to tell the owner."""
    ends = sign_in_ends(account)
    now = now or utcnow()
    days = WARN_DAYS.get(account.platform, DEFAULT_WARN_DAYS)
    return ends if account.status == "connected" and ends is not None and ends < now + timedelta(days=days) else None
