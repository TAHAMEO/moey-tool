"""Every request saves its changes before its answer is sent (``Depends(get_db, scope="function")``).

Found on real Windows: the desktop app signed a client in (new session + cookie) and the very next request
was refused with "Please sign in", because FastAPI's default runs a dependency's clean-up (our commit)
only after the answer has gone out."""

from __future__ import annotations

import re
from pathlib import Path

from sqlalchemy import func, select

from clipforge.db.base import session_scope
from clipforge.db.models import User, UserSession


def test_the_new_owner_and_session_are_saved_before_the_answer_goes_out(app):
    from fastapi.testclient import TestClient

    seen: dict = {}

    async def watching(scope, receive, send):
        async def send_and_look(message):
            if message["type"] == "http.response.start" and scope.get("path") == "/api/auth/setup":
                with session_scope() as db:  # another connection, at the moment the answer starts
                    seen["users"] = db.execute(select(func.count()).select_from(User)).scalar_one()
                    seen["sessions"] = db.execute(select(func.count()).select_from(UserSession)).scalar_one()
            await send(message)

        await app(scope, receive, send_and_look)

    with TestClient(watching) as client:
        res = client.post("/api/auth/setup", json={"email": "owner@example.com", "password": "Correct-Horse-42"})
        assert res.status_code == 200, res.text
        assert seen == {"users": 1, "sessions": 1}
        # ...so the cookie works on the very next request.
        assert client.get("/api/auth/me").json()["email"] == "owner@example.com"


def test_every_route_commits_before_answering():
    routes = Path(__file__).resolve().parents[1] / "clipforge" / "api"
    late = [f"{path.relative_to(routes)}:{n}" for path in routes.rglob("*.py")
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if re.search(r"Depends\(get_db\)", line)]
    assert late == [], f'use Depends(get_db, scope="function"): {late}'
