"""Test harness: real PostgreSQL (clipforge_test), real Redis, real FFmpeg.

External platforms are never mocked into "success": tests that need real
credentials are skipped with an explicit BLOCKED reason. Contract tests use
local fake servers that implement documented API behaviour and are marked
``contract``.
"""

from __future__ import annotations

import base64
import os
import secrets
import sys
import tempfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="clipforge-test-"))
os.environ.setdefault("CLIPFORGE_ENV", "test")
os.environ.setdefault(
    "CLIPFORGE_DATABASE_URL", "postgresql+psycopg://clipforge:clipforge_dev_pw@127.0.0.1:5432/clipforge_test"
)
os.environ.setdefault("CLIPFORGE_REDIS_URL", "redis://127.0.0.1:6379/15")
os.environ.setdefault("CLIPFORGE_DATA_DIR", str(_TMP / "data"))
os.environ.setdefault("CLIPFORGE_MASTER_KEY", base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())
os.environ.setdefault("CLIPFORGE_SSRF_PRIVATE_ALLOWLIST", "127.0.0.1,localhost")
os.environ.setdefault("CLIPFORGE_LOG_LEVEL", "WARNING")
os.environ["MEM0_TELEMETRY"] = "False"
os.environ.setdefault("CLIPFORGE_SHARED_RELAY_CHECK", "false")  # no internet in tests: treat the shared page as online
os.environ.setdefault("CLIPFORGE_LOCAL_AI_AUTOCONNECT", "false")  # never pick up an Ollama running on the test machine
# Update checks (services/updates.py) never reach GitHub or PyPI from a test: tests/test_updates.py serves both.
os.environ.setdefault("CLIPFORGE_UPDATE_URL", "http://127.0.0.1:9/no-update-checks-in-tests")
os.environ.setdefault("CLIPFORGE_PYPI_URL", "http://127.0.0.1:9/no-pypi-in-tests")

# Shared real model files (downloaded once into the dev data dir) are reused.
_DEV_MODELS = Path(__file__).resolve().parents[2] / "var" / "models"
if _DEV_MODELS.exists():
    (_TMP / "data").mkdir(parents=True, exist_ok=True)
    link = _TMP / "data" / "models"
    if not link.exists():
        link.symlink_to(_DEV_MODELS)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text

from clipforge.config import get_settings
from clipforge.db.base import get_engine, session_scope


def _mediapipe_problem() -> str | None:
    from clipforge.media import models

    return models.mediapipe_runtime_problem()


def pytest_report_header(config):
    problem = _mediapipe_problem()
    if problem:
        return [f"WARNING: MediaPipe can't run here: {problem}",
                "         Tests that find faces or match text by meaning will fail."]
    return None


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    # Failures caused by the machine, not the code, say so where they are read: at the end.
    problem = _mediapipe_problem()
    if problem and exitstatus != 0:
        terminalreporter.write_sep("=", "MediaPipe can't run on this machine", red=True)
        terminalreporter.write_line(problem)
        terminalreporter.write_line("Face-detection and text-meaning tests fail without it (the Docker image has it).")


def _migrate() -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    engine = get_engine()
    with engine.begin() as conn:
        # Drop tables (not the schema): the app role may not re-create the
        # pgvector extension, which an administrator installs once.
        tables = [r[0] for r in conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public'"))]
        if tables:
            conn.execute(text("DROP TABLE " + ", ".join(f'"{t}"' for t in tables) + " CASCADE"))
    command.upgrade(cfg, "head")


@pytest.fixture(scope="session", autouse=True)
def _database():
    get_settings.cache_clear()
    # The session rebuilds the schema, so two sessions on the same test database would break each
    # other. Hold an advisory lock for the whole session (autocommit: no transaction stays open).
    guard = get_engine().connect().execution_options(isolation_level="AUTOCOMMIT")
    if not guard.execute(text("SELECT pg_try_advisory_lock(7231001)")).scalar():
        guard.close()
        pytest.exit("Another test session is using the test database; run one session at a time.", returncode=3)
    _migrate()
    yield
    guard.close()


APP_TABLES_SQL = """
SELECT tablename FROM pg_tables WHERE schemaname='public'
AND tablename NOT IN ('alembic_version')
"""


@pytest.fixture(autouse=True)
def _no_real_language_model_downloads(monkeypatch):
    """(0.8) Urdu speech uses its own model by default, downloaded (3.2 GB) the first time a job needs it. No
    test downloads it for real: its file addresses point nowhere unless a test serves the files itself."""
    import huggingface_hub

    monkeypatch.setattr(huggingface_hub, "hf_hub_url",
                        lambda repo, name, revision=None, **_: "http://127.0.0.1:9/no-model-downloads-in-tests")


@pytest.fixture(autouse=True)
def _clean_tables():
    engine = get_engine()
    with engine.begin() as conn:
        # A session leaked by an earlier test (open transaction, nobody to close it) would make the
        # TRUNCATE wait forever. End such leftovers, and fail fast instead of hanging if anything
        # still holds a lock.
        conn.execute(text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = current_database() "
                          "AND pid <> pg_backend_pid() AND state = 'idle in transaction' "
                          "AND state_change < now() - interval '2 seconds'"))
        conn.execute(text("SET LOCAL lock_timeout = '30s'"))
        tables = [r[0] for r in conn.execute(text(APP_TABLES_SQL))]
        if tables:
            conn.execute(text("TRUNCATE " + ", ".join(f'"{t}"' for t in tables) + " CASCADE"))
    from clipforge.services import redis_client

    client = redis_client.get_redis()
    if client is not None:
        client.flushdb()
    redis_client._local_counters.clear()
    yield


@pytest.fixture
def db():
    with session_scope() as session:
        yield session


@pytest.fixture
def app():
    from clipforge.api.app import create_app

    return create_app()


@pytest.fixture
def client(app):
    from fastapi.testclient import TestClient

    with TestClient(app) as test_client:
        yield test_client


OWNER_EMAIL = "owner@example.com"
OWNER_PASSWORD = "Correct-Horse-42"


@pytest.fixture
def owner_client(client):
    response = client.post("/api/auth/setup", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD})
    assert response.status_code == 200, response.text
    client.headers["x-csrf-token"] = response.json()["csrf_token"]
    return client


# --------------------------------------------------------------- fake platforms
@pytest.fixture
def platforms(monkeypatch):
    """Local fake of YouTube/Drive/OAuth/Instagram APIs for CONTRACT tests."""
    from tests.fakes.platform_server import FakePlatforms

    with FakePlatforms() as fake:
        env = {
            "CLIPFORGE_GOOGLE_API_BASE": fake.base, "CLIPFORGE_GOOGLE_OAUTH_BASE": fake.base,
            "CLIPFORGE_YOUTUBE_OEMBED_URL": f"{fake.base}/oembed", "CLIPFORGE_YOUTUBE_ANALYTICS_BASE": f"{fake.base}/v2",
            "CLIPFORGE_INSTAGRAM_GRAPH_BASE": fake.base, "CLIPFORGE_GOOGLE_CLIENT_ID": "cid",
            "CLIPFORGE_GOOGLE_CLIENT_SECRET": "csecret", "CLIPFORGE_META_APP_ID": "123", "CLIPFORGE_META_APP_SECRET": "msecret",
        }
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        get_settings.cache_clear()
        yield fake
    get_settings.cache_clear()


def connect(platform: str, external_id: str, meta: dict | None = None):
    """Store a connected account with (fake) OAuth tokens, encrypted like real ones."""
    from datetime import timedelta

    from clipforge.db.base import utcnow
    from clipforge.db.models import SocialAccount
    from clipforge.security.crypto import store_secret

    with session_scope() as db:
        account = SocialAccount(platform=platform, external_account_id=external_id, display_name=platform, meta=meta or {})
        db.add(account)
        db.flush()
        tokens = {"access_token": "tok-" + platform, "refresh_token": "ref",
                  "expires_at": (utcnow() + timedelta(days=30)).isoformat()}
        account.secret_id = store_secret(db, f"oauth:{platform}:{account.id}", tokens).id
        return account.id
