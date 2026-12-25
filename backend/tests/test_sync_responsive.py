"""The server answers while a sync runs. Each page of 50 NDRs used to be stored in one go on the event loop: on a small host
that kept every other request waiting for over a second, 40 times in a row, which is how its health check (5 s) can fail and
restart the server in the middle of the sync. A record is stored in one piece; between two records others get their turn."""
import asyncio

import pytest
from sqlalchemy import func, select

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.models.entities import Conversation, NdrEvent, OptOut, Shipment, utcnow
from app.services import jobs
from app.services.ingest import upsert_ndr
from app.services.tenants import console_tenant


async def alongside(work, act=None):
    """Runs the sync, and next to it a request that only wants its turn. Returns the result and how many NDRs were stored
    between two turns, at most."""
    stored, longest, last, done = [0], 0, 0, False
    real = jobs.upsert_ndr

    def counted(*a, **k):
        stored[0] += 1
        return real(*a, **k)
    jobs.upsert_ndr = counted
    try:
        task = asyncio.create_task(work())
        while not done:
            done = task.done()
            longest, last = max(longest, stored[0] - last), stored[0]
            if act and not done:
                act(stored[0])
            await asyncio.sleep(0)
        return await task, longest
    finally:
        jobs.upsert_ndr = real


def total(model) -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(model))


@pytest.mark.parametrize("status", ["open", "closed"])
def test_others_get_their_turn_after_every_record(fake, monkeypatch, status):
    monkeypatch.setattr(get_settings(), "auto_contact_new_ndrs", False)
    monkeypatch.setattr(jobs, "CLOSED_PER_RUN", 1000)
    for e in fake.ndrs.values():
        e["status"] = status
    for expected in (1, 0):  # the first sync stores everything, the next one finds it all known and stores nothing
        got, longest = asyncio.run(alongside(jobs.sync_ndrs))
        assert "error" not in got and longest == expected
    assert total(NdrEvent) == 120


def test_a_second_sync_started_in_between_is_refused(fake):
    async def go():
        first = asyncio.create_task(jobs.sync_ndrs())
        while total(NdrEvent) < 60:
            await asyncio.sleep(0)
        second = await jobs.sync_ndrs()
        return await first, second
    first, second = asyncio.run(go())
    assert second == {"skipped": "sync already running"} and first["contacted"] == 120 == total(Conversation)
    assert jobs.sync_state["running"] is False


def test_a_webhook_in_between_stores_and_contacts_nobody_twice(fake):
    raws = [dict(e) for e in fake.ndrs.values()]
    sent = []

    def webhook(stored):  # announces, ahead of the sync, a record of the page that is being stored
        if stored < 110 and (not sent or sent[-1] < stored):
            sent.append(stored)
            with SessionLocal() as db:
                upsert_ndr(db, console_tenant(db), raws[stored + 5], source="webhook")
    got, _ = asyncio.run(alongside(jobs.sync_ndrs, webhook))
    assert len(sent) > 50 and "error" not in got
    assert total(NdrEvent) == 120 and total(Shipment) == len({e["awb"] for e in raws})
    with SessionLocal() as db:
        assert max(db.scalars(select(func.count(Conversation.id)).group_by(Conversation.ndr_event_id))) == 1


def test_a_stop_that_arrives_during_the_sync_is_obeyed(fake):
    awb = [e["awb"] for e in fake.ndrs.values()][-1]
    said = []

    def stop(stored):
        if stored >= 10 and not said:
            said.append(stored)
            with SessionLocal() as db:
                tenant = console_tenant(db)
                db.add(OptOut(tenant_id=tenant.id, phone_hash=f"awb:{awb}", awb=awb))
                db.commit()
    asyncio.run(alongside(jobs.sync_ndrs, stop))
    assert said and said[0] < 100
    with SessionLocal() as db:
        conv = db.scalars(select(Conversation).join(Shipment, Shipment.id == Conversation.shipment_id).where(Shipment.awb == awb)).all()
        assert conv and all(c.state == "OPTED_OUT" and not c.messages for c in conv)


def test_a_sync_that_breaks_off_can_run_again_and_loses_nothing(fake):
    async def cut():
        task = asyncio.create_task(jobs.sync_ndrs())
        while total(NdrEvent) < 60:
            await asyncio.sleep(0)
        task.cancel()  # the server is stopped in the middle of a page
        with pytest.raises(asyncio.CancelledError):
            await task
    asyncio.run(cut())
    assert jobs.sync_state["running"] is False and 60 <= total(NdrEvent) < 120
    again = asyncio.run(jobs.sync_ndrs())
    assert "error" not in again and total(NdrEvent) == total(Conversation) == 120


# ------------------------------------------------------------------ records without news are passed over, and only those
def stored(fake) -> list[str]:
    """The NDRs that one sync takes through the full way."""
    seen, real = [], jobs.upsert_ndr

    def noted(db, tenant, raw, source="poll"):
        seen.append(raw["ndr_id"])
        return real(db, tenant, raw, source=source)
    jobs.upsert_ndr = noted
    try:
        assert "error" not in asyncio.run(jobs.sync_ndrs())
    finally:
        jobs.upsert_ndr = real
    return seen


def row(ndr_id):
    with SessionLocal() as db:
        ev = db.scalar(select(NdrEvent).where(NdrEvent.ndr_id == ndr_id))
        return ev and (ev.tms_status, ev.shipment.erased_at)


def test_only_news_is_stored(fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "auto_contact_new_ndrs", False)
    ids = list(fake.ndrs)
    assert sorted(stored(fake)) == sorted(ids) and stored(fake) == []
    fake.ndrs["NEW1"] = {**fake.ndrs[ids[0]], "ndr_id": "NEW1", "attempt_no": 2}
    assert stored(fake) == ["NEW1"] and stored(fake) == []
    fake.ndrs[ids[3]]["status"] = "closed"  # closed by another system
    assert stored(fake) == [ids[3]] and row(ids[3])[0] == "closed" and stored(fake) == []


def test_an_invalid_copy_of_a_known_record_is_still_counted(fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "auto_contact_new_ndrs", False)
    stored(fake)
    next(iter(fake.ndrs.values()))["address"] = "not an address"
    assert asyncio.run(jobs.sync_ndrs())["invalid"] == 1


def test_switched_on_later_everybody_without_a_conversation_is_contacted_once(fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "auto_contact_new_ndrs", False)
    asyncio.run(jobs.sync_ndrs())
    assert total(Conversation) == 0
    monkeypatch.setattr(get_settings(), "auto_contact_new_ndrs", True)
    assert asyncio.run(jobs.sync_ndrs())["contacted"] == 120 == total(Conversation)
    assert stored(fake) == [] and total(Conversation) == 120


def test_an_erased_customer_stays_erased(fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "auto_contact_new_ndrs", False)
    asyncio.run(jobs.sync_ndrs())
    first = next(iter(fake.ndrs))
    with SessionLocal() as db:
        ev = db.scalar(select(NdrEvent).where(NdrEvent.ndr_id == first))
        ev.shipment.erased_at, ev.shipment.address = utcnow(), {}
        db.commit()
    assert first in stored(fake)
    with SessionLocal() as db:
        s = db.scalar(select(NdrEvent).where(NdrEvent.ndr_id == first)).shipment
        assert s.erased_at is not None and s.address == {}
