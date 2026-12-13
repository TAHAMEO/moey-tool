"""0.8 L: the Undo in change toasts puts back exactly what the change replaced (where the API alone couldn't)."""

from __future__ import annotations

from sqlalchemy import select

from clipforge.db.base import session_scope
from clipforge.db.models import KnowledgeItem, Strategy
from clipforge.learning import engine


def _knowledge(status: str = "single_source", confidence: float = 0.55) -> str:
    with session_scope() as db:
        item = KnowledgeItem(topic="shorts", question="How long should a Short be?", answer="20-45 seconds.",
                             confidence=confidence, verification_status=status, evidence=[])
        db.add(item)
        db.flush()
        return str(item.id)


def test_marking_an_answer_wrong_can_be_undone(owner_client):
    item_id = _knowledge()
    wrong = owner_client.patch(f"/api/knowledge/{item_id}", json={"status": "rejected"})
    assert wrong.status_code == 200, wrong.text
    assert wrong.json()["confidence"] == 0.0

    undone = owner_client.post(f"/api/knowledge/{item_id}/undo")
    assert undone.status_code == 200, undone.text
    assert undone.json() == {"id": item_id, "verification_status": "single_source", "confidence": 0.55}
    with session_scope() as db:
        evidence = db.get(KnowledgeItem, item_id).evidence
        assert [e["type"] for e in evidence] == ["owner_review_undone"]  # the review stays on record, marked undone

    # One review, one undo: a second press has nothing left to put back.
    again = owner_client.post(f"/api/knowledge/{item_id}/undo")
    assert again.status_code == 404


def test_undo_puts_back_the_latest_review_only(owner_client):
    item_id = _knowledge(confidence=0.4)
    owner_client.patch(f"/api/knowledge/{item_id}", json={"status": "verified"})  # 0.4 -> 0.9
    owner_client.patch(f"/api/knowledge/{item_id}", json={"status": "rejected"})  # 0.9 -> 0.0
    undone = owner_client.post(f"/api/knowledge/{item_id}/undo").json()
    assert undone["verification_status"] == "verified" and undone["confidence"] == 0.9


def test_make_active_can_be_undone(owner_client):
    with session_scope() as db:
        v1 = engine.ensure_default_strategy(db)
        v2 = Strategy(version=v1.version + 1, name="Shorter clips", status="experiment", params={}, parent_id=v1.id)
        db.add(v2)
        db.flush()
        ids = str(v1.id), str(v2.id)
        v1_activated = v1.activated_at

    made = owner_client.post(f"/api/learning/strategies/{ids[1]}/activate")
    assert made.status_code == 200, made.text
    previous = made.json()["previous"]
    assert {p["id"]: p["status"] for p in previous} == {ids[0]: "active", ids[1]: "experiment"}
    with session_scope() as db:
        assert db.get(Strategy, ids[0]).status == "retired" and db.get(Strategy, ids[1]).status == "active"

    restored = owner_client.post("/api/learning/strategies/restore", json={"states": previous})
    assert restored.status_code == 200, restored.text
    with session_scope() as db:
        first, second = db.get(Strategy, ids[0]), db.get(Strategy, ids[1])
        assert (first.status, second.status) == ("active", "experiment")  # not "retired": exactly as before
        assert second.activated_at is None
        assert (first.activated_at is None) == (v1_activated is None)
        assert db.execute(select(Strategy).where(Strategy.status == "active")).scalars().all() == [first]


def test_restore_keeps_one_strategy_active(owner_client):
    with session_scope() as db:
        v1 = engine.ensure_default_strategy(db)
        v2 = Strategy(version=v1.version + 1, name="B", status="candidate", params={})
        v3 = Strategy(version=v1.version + 2, name="C", status="candidate", params={})
        db.add_all([v2, v3])
        db.flush()
        ids = str(v1.id), str(v2.id), str(v3.id)
    both = owner_client.post("/api/learning/strategies/restore",
                             json={"states": [{"id": ids[1], "status": "active"}, {"id": ids[2], "status": "active"}]})
    assert both.status_code == 422
    # Another strategy was made active after the change being undone: the restored one takes over.
    owner_client.post(f"/api/learning/strategies/{ids[2]}/activate")
    owner_client.post("/api/learning/strategies/restore", json={"states": [{"id": ids[1], "status": "active"}]})
    with session_scope() as db:
        active = db.execute(select(Strategy).where(Strategy.status == "active")).scalars().all()
        assert [str(s.id) for s in active] == [ids[1]]
