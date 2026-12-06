from __future__ import annotations

import pytest

from tests.conftest import OWNER_EMAIL, OWNER_PASSWORD


def test_first_run_setup_flow(client):
    # No setup code outside production unless the installer set one (test_the_owner_account_needs_...).
    assert client.get("/api/auth/status").json() == {"setup_required": True, "local": False,
                                                      "setup_code_required": False}
    weak = client.post("/api/auth/setup", json={"email": OWNER_EMAIL, "password": "short"})
    assert weak.status_code == 400 and weak.json()["error"]["code"] == "weak_password"
    ok = client.post("/api/auth/setup", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD})
    assert ok.status_code == 200
    body = ok.json()
    assert body["role"] == "owner" and body["csrf_token"]
    assert "cf_session" in client.cookies
    assert client.get("/api/auth/status").json() == {"setup_required": False, "local": False,
                                                      "setup_code_required": False}
    again = client.post("/api/auth/setup", json={"email": "x@example.com", "password": OWNER_PASSWORD})
    assert again.status_code == 409


def test_login_logout_and_csrf(owner_client):
    me = owner_client.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["email"] == OWNER_EMAIL
    csrf = owner_client.headers.pop("x-csrf-token")
    blocked = owner_client.post("/api/control/pause")
    assert blocked.status_code == 403 and blocked.json()["error"]["code"] == "csrf"
    owner_client.headers["x-csrf-token"] = csrf
    assert owner_client.post("/api/control/pause").status_code == 200
    assert owner_client.post("/api/auth/logout").status_code == 200
    assert owner_client.get("/api/auth/me").status_code == 401


def test_wrong_password_and_lockout(client, owner_client):
    owner_client.post("/api/auth/logout")
    for _ in range(8):
        response = client.post("/api/auth/login", json={"email": OWNER_EMAIL, "password": "Wrong-Password-1"})
        assert response.status_code == 401
    locked = client.post("/api/auth/login", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD})
    assert locked.status_code == 429  # correct password is refused while locked out


def test_session_cookie_flags(client):
    response = client.post("/api/auth/setup", json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD})
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie


def test_roles_enforced(owner_client, client):
    created = owner_client.post("/api/auth/users", json={"email": "viewer@example.com", "password": "Viewer-Pass-77", "role": "viewer"})
    assert created.status_code == 200
    owner_client.post("/api/auth/logout")
    login = client.post("/api/auth/login", json={"email": "viewer@example.com", "password": "Viewer-Pass-77"})
    client.headers["x-csrf-token"] = login.json()["csrf_token"]
    assert client.get("/api/providers").status_code == 200  # viewers can read
    denied = client.post("/api/providers", json={"provider_type": "ollama", "base_url": "http://127.0.0.1:1/v1"})
    assert denied.status_code == 403


def test_security_headers(client):
    response = client.get("/api/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "default-src 'none'" in response.headers["content-security-policy"]


def test_audit_log_records_auth_events(owner_client):
    rows = owner_client.get("/api/audit").json()
    assert any(r["action"] == "auth.setup_owner" for r in rows)


def test_client_ip_cannot_be_forged_through_forwarded_header(app, client):
    """Only the right-most X-Forwarded-For entry (appended by the trusted proxy) counts;
    a value the client puts in the header itself must not become its recorded address."""
    from fastapi import Request

    from clipforge.api.deps import client_ip

    def ip_for(header: str | None, hops: int) -> str | None:
        app.state.trusted_proxy_hops = hops
        headers = [(b"x-forwarded-for", header.encode())] if header else []
        scope = {"type": "http", "headers": headers, "client": ("10.0.0.5", 1234), "app": app}
        return client_ip(Request(scope))

    try:
        assert ip_for("6.6.6.6, 203.0.113.9", 1) == "203.0.113.9"   # forged left part ignored
        assert ip_for("203.0.113.9", 1) == "203.0.113.9"             # what Caddy sends
        assert ip_for(None, 1) == "10.0.0.5"                          # direct connection
        assert ip_for("6.6.6.6, 198.51.100.1, 203.0.113.9", 2) == "198.51.100.1"
        assert ip_for("6.6.6.6", 0) == "10.0.0.5"                     # header ignored entirely
    finally:
        app.state.trusted_proxy_hops = 1


@pytest.fixture
def server_install(monkeypatch):
    """A fresh production server: the owner account must be created with the installer's setup code."""
    from fastapi.testclient import TestClient

    from clipforge.api.app import create_app
    from clipforge.config import get_settings

    def make(**env):
        for key, value in {"CLIPFORGE_ENV": "production", "CLIPFORGE_COOKIE_SECURE": "false", **env}.items():
            monkeypatch.setenv(key, value)
        get_settings.cache_clear()
        return TestClient(create_app())

    yield make
    get_settings.cache_clear()


def test_the_owner_account_needs_the_installers_setup_code(server_install):
    client = server_install(CLIPFORGE_SETUP_TOKEN="code-from-install-sh")
    assert client.get("/api/auth/status").json() == {"setup_required": True, "local": False,
                                                      "setup_code_required": True}
    owner = {"email": OWNER_EMAIL, "password": OWNER_PASSWORD}
    for code in (None, "", "guess"):
        refused = client.post("/api/auth/setup", json={**owner, **({"setup_code": code} if code is not None else {})})
        assert refused.status_code == 403 and refused.json()["error"]["code"] == "setup_code"
    assert client.get("/api/auth/status").json()["setup_required"] is True  # nobody got in
    ok = client.post("/api/auth/setup", json={**owner, "setup_code": " code-from-install-sh "})
    assert ok.status_code == 200, ok.text
    assert client.get("/api/auth/status").json()["setup_required"] is False
    # Once the owner exists the code opens nothing: setup is simply done.
    again = client.post("/api/auth/setup", json={"email": "x@example.com", "password": OWNER_PASSWORD,
                                                  "setup_code": "code-from-install-sh"})
    assert again.status_code == 409


def test_a_server_without_an_installer_code_makes_one(server_install, capsys):
    from clipforge import cli
    from clipforge.config import get_settings

    client = server_install()
    assert client.get("/api/auth/status").json()["setup_code_required"] is True
    path = get_settings().data_dir / "setup-code.txt"
    code = path.read_text().strip()
    assert len(code) >= 20 and (path.stat().st_mode & 0o777) == 0o600
    assert cli.main(["setup-code"]) == 0 and capsys.readouterr().out.strip() == code
    owner = {"email": OWNER_EMAIL, "password": OWNER_PASSWORD}
    assert client.post("/api/auth/setup", json=owner).status_code == 403
    assert client.post("/api/auth/setup", json={**owner, "setup_code": code}).status_code == 200
    path.unlink()
