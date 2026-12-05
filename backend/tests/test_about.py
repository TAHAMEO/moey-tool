"""Settings → About: version and the people who made CLIPFORGE."""

from __future__ import annotations


def test_about_names_the_creators_and_version(owner_client):
    body = owner_client.get("/api/about").json()
    assert body["name"] == "CLIPFORGE" and body["creators"] == ["Abdul Ahad", "Taha Amin"]
    assert body["version"]  # "development" here; the Windows app reads app/VERSION


def test_about_needs_a_sign_in(client):
    assert client.get("/api/about").status_code in (401, 403)
