"""The sync and the setting AUTO_CONTACT_NEW_NDRS. "Sync now" once opened a conversation for every NDR although automatic contact
was off: the endpoint asked for contact by itself, and that beat the setting. The setting is now the limit for everybody."""
import asyncio

import pytest
from sqlalchemy import func, select

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.models.entities import Action, Conversation, EvalResult, EvalRun, Message, NdrEvent, OptOut, Shipment, VoiceCall
from app.services import conversations as convs
from app.services import jobs
from app.services.tenants import console_tenant, make_client
from tests.conftest import OPS


@pytest.fixture()
def off(monkeypatch):
    monkeypatch.setattr(get_settings(), "auto_contact_new_ndrs", False)


def press(api, query="") -> dict:
    """The button. The test client answers after the background task has ended."""
    assert api.post("/api/sync" + query, headers=OPS).json() == {"started": True}
    status = api.get("/api/sync/status", headers=OPS).json()
    assert status["running"] is False and status["last_error"] is None
    return status["last_result"]


def count(model, *where) -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(model).where(*where))


def rows(*models) -> dict:
    """Every column of every row."""
    with SessionLocal() as db:
        return {m.__tablename__: sorted(repr(tuple(r)) for r in db.execute(select(m.__table__))) for m in models}


def writes(fake) -> dict:
    return {k: v for k, v in fake.write_counts.items() if k[1] != "_reserved"}


def talk(fake, awb, source, *texts) -> str:
    async def go():
        async with make_client("tms_fake_key") as c:
            with SessionLocal() as db:
                conv, _, _ = await convs.start_conversation(db, console_tenant(db), c, awb, source=source)
                for t in texts:
                    await convs.handle_customer_messages(db, conv, [t], c)
                return conv.id
    return asyncio.run(go())


def some_awbs(fake, n):
    seen = [e["awb"] for e in fake.ndrs.values() if e["reason_code"] == "CUSTOMER_NOT_REACHABLE"]
    return list(dict.fromkeys(seen))[:n]


# ------------------------------------------------------------------ off
@pytest.mark.parametrize("query", ["", "?contact_new=false", "?contact_new=true"])
def test_off_means_shipments_are_imported_and_nobody_is_contacted(api, fake, off, query):
    got = press(api, query)
    assert got["seen"] == got["new_ndrs"] == 120 and got["contacted"] == 0
    assert count(NdrEvent) == 120 and count(Shipment) == len({e["awb"] for e in fake.ndrs.values()})
    assert [count(m) for m in (Conversation, Message, Action, VoiceCall)] == [0, 0, 0, 0] and writes(fake) == {}
    m = api.get("/api/metrics/overview").json()
    assert (m["auto_contact"], m["conversations"], m["contacted"], m["not_contacted"]) == (False, 0, 0, 120)


def test_off_also_holds_for_every_other_way_into_the_sync(fake, off):
    for ask in (None, True, False):  # the timer asks for nothing, a script may ask for contact
        assert asyncio.run(jobs.sync_ndrs(contact_new=ask))["contacted"] == 0
    assert count(Conversation) == 0


def test_off_a_webhook_imports_and_contacts_nobody(api, fake, off):
    ndr = next(iter(fake.ndrs.values()))
    assert api.post("/api/webhooks/tms", json={"data": ndr}).json() == {"accepted": True, "new": True}
    assert count(NdrEvent) == 1 and count(Conversation) == 0


def test_off_pressing_again_and_again_changes_nothing(api, fake, off):
    press(api)
    before = rows(NdrEvent, Conversation, Message, OptOut, Action)
    for _ in range(3):
        got = press(api)
        assert (got["seen"], got["new_ndrs"], got["contacted"]) == (120, 0, 0)
    assert rows(NdrEvent, Conversation, Message, OptOut, Action) == before


# ------------------------------------------------------------------ on
def test_on_contacts_each_new_customer_once(api, fake):
    got = press(api)
    assert got["new_ndrs"] == got["contacted"] == 120 == count(Conversation, Conversation.source == "live")
    said = count(Message)
    assert press(api)["contacted"] == 0 and count(Conversation) == 120 and count(Message) == said


def test_on_a_sync_can_still_be_asked_to_contact_nobody(api, fake):
    assert press(api, "?contact_new=false")["contacted"] == 0 and count(Conversation) == 0


def test_two_syncs_at_the_same_moment_contact_nobody_twice(fake):
    async def both():
        return await asyncio.gather(jobs.sync_ndrs(), jobs.sync_ndrs())
    got = asyncio.run(both())
    assert sum(g.get("contacted", 0) for g in got) == 120  # whether the second waited, was skipped or ran after the first
    with SessionLocal() as db:
        assert max(db.scalars(select(func.count(Conversation.id)).group_by(Conversation.ndr_event_id))) == 1


# ------------------------------------------------------------------ STOP
@pytest.mark.parametrize("on", [False, True])
def test_a_customer_who_said_stop_is_left_alone_and_not_counted(api, fake, monkeypatch, on):
    monkeypatch.setattr(get_settings(), "auto_contact_new_ndrs", on)
    here, elsewhere = some_awbs(fake, 2)
    cid = talk(fake, here, "live", "STOP")
    with SessionLocal() as db:  # and one who opted out of a parcel we have no conversation for
        db.add(OptOut(tenant_id=console_tenant(db).id, phone_hash=f"awb:{elsewhere}", awb=elsewhere)); db.commit()
    stops, said, sent = rows(OptOut), count(Message), writes(fake)
    got = press(api)
    assert rows(OptOut) == stops and writes(fake) == sent
    with SessionLocal() as db:
        mine = db.scalars(select(Conversation).join(Shipment, Shipment.id == Conversation.shipment_id).where(Shipment.awb.in_([here, elsewhere]))).all()
        assert db.get(Conversation, cid).state == "OPTED_OUT"
        assert all(c.state == "OPTED_OUT" for c in mine)
        assert [c for c in mine if c.id != cid and (c.last_agent_at or c.messages)] == []  # nothing was said to them
    if on:
        contacted = count(Conversation, Conversation.last_agent_at.is_not(None)) - 1  # the one who had said STOP before
        assert got["contacted"] == contacted == 118 and api.get("/api/metrics/overview").json()["contacted"] == contacted + 1
    else:
        assert got["contacted"] == 0 and count(Message) == said and count(Conversation) == 1


# ------------------------------------------------------------------ what is there stays as it is, each kind by itself
@pytest.mark.parametrize("on", [False, True])
def test_existing_conversations_of_every_kind_stay_untouched(api, fake, monkeypatch, on):
    monkeypatch.setattr(get_settings(), "auto_contact_new_ndrs", on)
    kinds = dict(zip(("live", "simulator", "eval", "demo"), some_awbs(fake, 4)))
    ids = {k: talk(fake, awb, k, "tomorrow morning", "yes") for k, awb in kinds.items()}
    with SessionLocal() as db:
        run = EvalRun(mode="gold", nlu="rules", status="finished", summary={"passed": 1}); db.add(run); db.flush()
        db.add(EvalResult(run_id=run.id, sample_id="X1", language="en", reason_code="COD_NOT_READY", gold_action="rto", predicted_action="rto", passed=True)); db.commit()

    def kept():
        with SessionLocal() as db:
            talks = [repr(tuple(r)) for r in db.execute(select(Conversation.__table__).where(Conversation.id.in_(ids.values())).order_by(Conversation.id))]
            said = [repr(tuple(r)) for r in db.execute(select(Message.__table__).where(Message.conversation_id.in_(ids.values())).order_by(Message.id))]
            address = [repr(tuple(r)) for r in db.execute(select(Shipment.awb, Shipment.address, Shipment.next_attempt, Shipment.opted_out).where(Shipment.awb.in_(kinds.values())).order_by(Shipment.awb))]
        return talks, said, address, rows(Action, EvalRun, EvalResult, OptOut), writes(fake)

    figures = {s: api.get("/api/metrics/overview", params={"scope": s}).json() for s in ("simulation", "evaluation", "demo")}
    before = kept()
    got = press(api)
    assert kept() == before
    for s, was in figures.items():
        now = api.get("/api/metrics/overview", params={"scope": s}).json()
        assert {k: now[k] for k in ("conversations", "contacted", "rescued", "conversation_sources")} == {k: was[k] for k in ("conversations", "contacted", "rescued", "conversation_sources")} \
            and now["conversations"] == 1, s
    assert count(Conversation, Conversation.source == "live") == (1 + got["contacted"]) and got["contacted"] == (count(NdrEvent) - 4 if on else 0)


def test_off_the_desk_can_still_contact_one_customer_on_purpose(api, fake, off):
    press(api)
    awb = some_awbs(fake, 1)[0]
    r = api.post(f"/api/shipments/{awb}/conversation", headers=OPS)
    assert r.status_code == 200 and r.json()["created"] and count(Conversation) == 1
    press(api)
    assert count(Conversation) == 1


def test_off_the_sync_still_brings_new_states_from_the_tms(api, fake, off):
    press(api)
    ndr = next(iter(fake.ndrs.values()))
    ndr["courier_remark"] = "second attempt failed"
    extra = {**ndr, "ndr_id": "NDRNEW1", "attempt_no": 2}
    fake.ndrs["NDRNEW1"] = extra
    got = press(api)
    assert got["new_ndrs"] == 1 and got["contacted"] == 0 and count(NdrEvent) == 121 and count(Conversation) == 0
