"""The single-person Windows app: no sign-in page, the browser on this PC is the owner."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

API = "http://127.0.0.1:38100"


@pytest.fixture
def local_client(monkeypatch):
    from clipforge.api.app import create_app
    from clipforge.config import get_settings

    monkeypatch.setenv("CLIPFORGE_LOCAL_MODE", "true")
    get_settings.cache_clear()
    try:
        # As the browser's requests arrive: through the web app's proxy, which addresses the API by
        # 127.0.0.1 and passes on the browser's own Host as X-Forwarded-Host.
        with TestClient(create_app(), base_url=API, headers={"x-forwarded-host": "localhost:3000"}) as client:
            yield client
    finally:
        monkeypatch.delenv("CLIPFORGE_LOCAL_MODE")
        get_settings.cache_clear()


def test_no_sign_in_needed(local_client):
    status = local_client.get("/api/auth/status").json()
    assert status == {"setup_required": False, "local": True}
    me = local_client.get("/api/auth/me")
    assert me.status_code == 200, me.text
    body = me.json()
    assert body["role"] == "owner" and body["local"] is True
    # The session works for changes (with its security token) like any signed-in session.
    local_client.headers["x-csrf-token"] = body["csrf_token"]
    assert local_client.get("/api/projects").status_code == 200
    # A second visit is the same person, not a new owner.
    again = local_client.get("/api/auth/me").json()
    assert again["id"] == body["id"]
    other_browser = TestClient(local_client.app, base_url="http://localhost:3000")
    assert other_browser.get("/api/auth/me").json()["id"] == body["id"]


def test_changes_still_need_the_security_token(local_client):
    local_client.get("/api/auth/me")
    response = local_client.post("/api/batches", json={"name": "x"})
    assert response.status_code == 403


def test_server_installs_still_require_sign_in(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/status").json()["local"] is False


def test_other_websites_cannot_take_over(local_client):
    """DNS rebinding: a site re-points its own domain at 127.0.0.1 and calls the API as itself."""
    # Straight to the API port: the browser sends the attacker's domain as Host.
    direct = TestClient(local_client.app, base_url="http://attacker.example:38100")
    response = direct.get("/api/auth/me")
    assert response.status_code == 403 and response.json()["error"]["code"] == "not_this_computer"
    assert "csrf_token" not in response.text and "set-cookie" not in response.headers
    # Through the web app's port: its proxy passes the browser's Host on as X-Forwarded-Host.
    proxied = TestClient(local_client.app, base_url=API, headers={"x-forwarded-host": "attacker.example:3000"})
    assert proxied.get("/api/auth/me").status_code == 403
    assert proxied.get("/api/projects").status_code == 403
    assert direct.get("/api/health/ready").status_code == 403


def test_changes_from_another_site_are_refused(local_client):
    token = local_client.get("/api/auth/me").json()["csrf_token"]
    local_client.headers["x-csrf-token"] = token
    ok = local_client.post("/api/batches", json={"name": "mine"}, headers={"origin": "http://localhost:3000"})
    assert ok.status_code != 403, ok.text
    for origin in ("http://attacker.example", "null"):
        refused = local_client.post("/api/batches", json={"name": "theirs"}, headers={"origin": origin})
        assert refused.status_code == 403 and refused.json()["error"]["code"] == "not_this_computer"


def test_this_computer_under_any_loopback_name(local_client):
    for base, forwarded in (("http://localhost:38100", None), ("http://[::1]:38100", "[::1]:3000"),
                            (API, "127.0.0.1:3000"), (API, "LOCALHOST:3000")):
        headers = {"x-forwarded-host": forwarded} if forwarded else {}
        client = TestClient(local_client.app, base_url=base, headers=headers)
        assert client.get("/api/auth/me").status_code == 200, (base, forwarded)


def test_loopback_names():
    from clipforge.security.local_guard import is_loopback_host

    assert all(is_loopback_host(h) for h in ("localhost", "localhost:3000", "127.0.0.1:38100", "127.8.9.1",
                                              "[::1]:3000", "::1", "localhost."))
    assert not any(is_loopback_host(h) for h in ("attacker.example", "localhost.attacker.example",
                                                  "127.0.0.1.nip.io", "0.0.0.0", "10.0.0.5:3000", "[::ffff:7f00:1]",
                                                  "", "[::1"))
