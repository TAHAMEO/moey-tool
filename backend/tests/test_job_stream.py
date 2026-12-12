"""0.8 A: job cards are kept current by one live stream per tab, and the log is read from a cursor."""

from __future__ import annotations

import json

from clipforge.db.base import session_scope
from clipforge.jobs import queue


def test_one_stream_brings_every_job_change(owner_client, monkeypatch):
    from clipforge.api.routes import jobs as routes

    monkeypatch.setattr(routes, "STREAM_TICK_S", 0.1)
    monkeypatch.setattr(routes, "STREAM_MAX_S", 4.0)
    with session_scope() as db:
        active = queue.enqueue(db, "test.stream", {}).id
        workflow = queue.enqueue(db, "test.stream", {}).id
        child = queue.enqueue(db, "test.stream.part", {}, parent_id=workflow).id
    batches: list[list[dict]] = []
    with owner_client.stream("GET", "/api/jobs/stream") as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        assert "no-transform" in response.headers["cache-control"]  # never held back by compression
        for line in response.iter_lines():
            if not line.startswith("data: "):
                continue
            batches.append(json.loads(line[len("data: "):]))
            ids = {job["id"] for job in batches[-1]}
            if len(batches) == 1:
                # The first message: every unfinished top-level job, so a card is current at once.
                assert {str(active), str(workflow)} <= ids and str(child) not in ids
                queue.set_progress(child, progress=0.5, label="Making clip 1 of 2")
            elif str(workflow) in ids:
                break  # the part moved, so its workflow (what the card shows) was sent again
    assert any(job["id"] == str(workflow) for batch in batches[1:] for job in batch)
    assert all("eta" in job and "status" in job for batch in batches for job in batch)


def test_the_log_is_read_from_a_cursor_and_a_card_can_skip_it(owner_client):
    with session_scope() as db:
        job_id = queue.enqueue(db, "test.cursor", {}).id
    full = owner_client.get(f"/api/jobs/{job_id}").json()
    assert [e["message"] for e in full["events"]] == ["Queued test.cursor"] and full["events"][0]["id"]
    cursor = full["events"][-1]["at"]
    queue.set_progress(job_id, message="Downloading", stage="acquire")
    newer = owner_client.get(f"/api/jobs/{job_id}", params={"after": cursor}).json()
    assert [e["message"] for e in newer["events"]] == ["Downloading"]
    bare = owner_client.get(f"/api/jobs/{job_id}", params={"events": "false"}).json()
    assert bare["events"] == [] and bare["status"] == "queued" and "eta" in bare and "step" in bare


def test_the_stream_needs_a_signed_in_user(client):
    assert client.get("/api/jobs/stream").status_code == 401
