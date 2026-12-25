"""Dashboard figures follow the filters, and demo records stay apart from customers, the TMS and the background jobs."""
import asyncio
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.main import app
from app.models.entities import ApiLog, Conversation, Message, NdrEvent, OptOut, Shipment, utcnow
from app.services import demo, jobs

OPS = {"X-Ops-Token": get_settings().ops_token}


@pytest.fixture()
def api(fake):
    with TestClient(app) as c:
        yield c


def synced() -> None:
    asyncio.run(jobs.sync_ndrs(contact_new=False))


def imported(limit=None, rows=None) -> demo.Report:
    with SessionLocal() as db:
        return asyncio.run(demo.import_demo(db, rows or demo.load_demo(), apply=True, limit=limit))


def test_every_ndr_figure_follows_the_filters(api, fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "tms_api_key", fake.api_key)
    synced()
    events = list(fake.ndrs.values())
    ov = api.get("/api/metrics/overview").json()
    assert (ov["total_ndr"], ov["not_contacted"], ov["conversations"]) == (len(events), len(events), 0)
    for key, of in (("brand", lambda e: e["brand"]), ("language", lambda e: e["customer"].get("preferred_language") or "unknown")):
        for value in {of(e) for e in events}:
            want = sum(of(e) == value for e in events)
            assert api.get("/api/metrics/overview", params={key: value}).json()["total_ndr"] == want
            reasons = api.get("/api/metrics/breakdowns", params={key: value}).json()["reasons_all_ndrs"]
            assert sum(reasons.values()) == want
            assert api.get("/api/shipments", params={key: value}).json()["total"] == want  # the list and the tile agree


def test_uncontacted_ndrs_are_live_but_belong_to_no_channel(api, fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "tms_api_key", fake.api_key)
    synced()
    awb = next(iter(fake.shipments))
    api.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": fake.api_key})

    def total(**q):
        return api.get("/api/metrics/overview", params=q if "source" in q else {"scope": "all", **q}).json()
    assert total()["conversation_sources"] == {"eval": 1}
    assert total(source="live")["total_ndr"] == len(fake.ndrs) - 1 == total(source="live")["not_contacted"]
    assert total(source="eval")["total_ndr"] == 1 and total(source="eval")["not_contacted"] == 0
    assert total(channel="web")["total_ndr"] == 1 and total(channel="whatsapp")["total_ndr"] == 0


def test_the_date_range_applies_to_ndrs_and_to_the_conversation_list(api, fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "tms_api_key", fake.api_key)
    synced()
    imported(limit=2)
    with SessionLocal() as db:
        for e in db.scalars(select(NdrEvent)):
            e.attempted_at = utcnow() - timedelta(days=40)
        first = db.get(NdrEvent, db.scalar(select(func.min(NdrEvent.id))))
        first.attempted_at = utcnow() - timedelta(days=2)
        old = db.scalars(select(Conversation)).first()
        old.created_at = utcnow() - timedelta(days=40)
        db.commit()

    def total(path, key, **q):
        return api.get(path, params=q).json()[key]
    assert total("/api/metrics/overview", "total_ndr", days=7) == 1  # one failed this week
    assert total("/api/metrics/overview", "total_ndr", days=7, scope="demo") == 1  # one contacted this week
    assert total("/api/conversations", "total", days=7, scope="demo") == 1
    assert total("/api/conversations", "total", scope="demo") == 2


def test_the_same_job_twice_adds_nothing(api, fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "tms_api_key", fake.api_key)
    first, second = (asyncio.run(jobs.sync_ndrs(contact_new=False)) for _ in range(2))
    assert first == {"seen": len(fake.ndrs), "new_ndrs": len(fake.ndrs), "contacted": 0, "invalid": 0, "closed_imported": 0}
    assert second == {**first, "new_ndrs": 0}


# --------------------------------------------------------------- demo records
def test_the_whole_demo_set_plays_as_labelled_and_only_once(api, fake):
    rep = imported()
    assert (rep.created, rep.problems) == (324, [])
    again = imported()
    assert (again.created, again.already_there) == (0, 324)
    with SessionLocal() as db:
        c = demo.census(db)
        assert c["conversations_by_source"] == {"demo": 324} and c["shipments"] == c["ndr_events"] == 324
        assert c["duplicate_awbs"] == c["shipments_without_ndr"] == c["demo_outside_its_tenant"] == 0
        assert db.scalar(select(func.count(ApiLog.id))) == 0  # nothing in System Logs looks like a TMS call
        assert all(a.startswith("DEMO-") for a in db.scalars(select(Shipment.awb)))
    assert fake.calls == []
    ov = api.get("/api/metrics/overview").json()
    assert ov["total_ndr"] == ov["conversations"] == ov["rescued"] == 0  # never in the normal view
    assert api.get("/api/conversations").json()["total"] == api.get("/api/shipments").json()["total"] == 0
    assert api.get("/api/shipments", params={"origin": "demo"}).json()["total"] == 324
    ov = api.get("/api/metrics/overview", params={"scope": "demo"}).json()
    assert ov["conversation_sources"] == {"demo": 324} and ov["median_minutes_to_resolve"] is None
    real = api.get("/api/metrics/business").json()
    assert real["conversations"] == 0 and {m["status"] for m in real["metrics"]} == {"NOT_YET_MEASURABLE"}


def test_a_dry_run_writes_nothing(fake):
    with SessionLocal() as db:
        rep = asyncio.run(demo.import_demo(db, demo.load_demo(), apply=False))
        assert (rep.planned, rep.created, demo.census(db)["shipments"]) == (324, 0, 0)


def test_removal_takes_out_demo_records_and_nothing_else(api, fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "tms_api_key", fake.api_key)
    synced()
    with SessionLocal() as db:
        before = demo.census(db)
    rows = [r for r in demo.load_demo() if r["conversation_id"].startswith("SYN")]
    imported(rows=rows)
    with SessionLocal() as db:
        assert demo.remove_demo(db) == 24
        assert demo.census(db) == before and db.scalar(select(func.count(OptOut.id))) == 0
    assert imported(rows=rows).problems == []  # an old STOP does not linger


def test_no_job_and_no_button_touches_a_demo_record(api, fake):
    rows = [r for r in demo.load_demo() if r["conversation_id"] in ("SYN001", "SYN005", "SYN013")]  # hand-off, open, re-attempt
    assert imported(rows=rows).created == 3
    with SessionLocal() as db:
        for c in db.scalars(select(Conversation)):
            c.last_agent_at = utcnow() - timedelta(days=3)
        db.commit()
        cid, n = db.scalar(select(Conversation.id)), db.scalar(select(func.count(Message.id)))
        awb = db.scalar(select(Shipment.awb))
    assert asyncio.run(jobs.follow_up_silent_customers()) == asyncio.run(jobs.refresh_reattempt_outcomes()) == 0
    assert asyncio.run(jobs.recover_pending_writes()) == 0
    calls = [(f"conversations/{cid}/{p}", b) for p, b in (
        ("takeover", {}), ("resume", {}), ("operator-message", {"text": "hi"}), ("actions", {"action": "rto"}),
        ("simulate/customer", {"text": "yes"}), ("simulate/silence", {}))] + [(f"shipments/{awb}/refresh", {})]
    for path, body in calls:
        assert api.post(f"/api/{path}", json=body, headers=OPS).status_code == 409, path
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Message.id))) == n
    assert fake.calls == []


def test_the_public_demo_key_opens_nothing_through_the_evaluator_api(api, fake):
    """The key is a constant in this repository, so it must be worth nothing."""
    imported(rows=[r for r in demo.load_demo() if r["conversation_id"] == "SYN005"])
    with SessionLocal() as db:
        cid, n = db.scalar(select(Conversation.id)), db.scalar(select(func.count(Message.id)))
        awb = db.scalar(select(Shipment.awb))
    assert api.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": demo.DEMO_KEY}).status_code in (401, 404, 409)
    assert api.post(f"/api/eval/conversations/{cid}/messages", json={"messages": [{"text": "yes"}]}).status_code == 404
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Message.id))) == n
    assert not any(fake.write_counts.values())


@pytest.mark.parametrize("change, why", [
    ({"conversation_id": "CONV001"}, "duplicate"), ({"reason_code": "OTHER"}, "reason"), ({"language": "fr"}, "language"),
    ({"customer_turns": ["call me on 9876543210"]}, "personal"), ({"customer_turns": ["write to a.b@example.com"]}, "personal"),
    ({"synthetic": False}, "synthetic"), ({"conversation_id": "../x"}, "invalid id")])
def test_an_unusable_row_stops_the_whole_import(change, why):
    rows = demo.load_demo()
    rows[-1] = {**rows[-1], **change}
    with pytest.raises(demo.DemoDataError, match=why):
        demo.check_rows(rows)


def test_an_unexpected_result_is_not_kept(fake):
    row = next(r for r in demo.load_demo() if r["conversation_id"] == "CONV001")
    rep = imported(rows=[{**row, "gold": {"action": "rto"}}])
    assert rep.created == 0 and len(rep.problems) == 1
    with SessionLocal() as db:
        assert demo.census(db)["shipments"] == 0
