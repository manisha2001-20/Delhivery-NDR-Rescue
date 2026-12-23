"""Background jobs: the real-time reminder/hand-off path, recovery of failed TMS writes, and a
scheduler that survives a failing job. These run the production job functions against FakeTms."""
import asyncio
import logging
from datetime import timedelta

from sqlalchemy import select

from app.database.session import SessionLocal
from app.models.entities import Action, Conversation, Message, TimelineEvent, utcnow
from app.services import jobs


def _live_conversations():
    asyncio.run(jobs.sync_ndrs(contact_new=True))
    db = SessionLocal()
    rows = db.scalars(select(Conversation).where(Conversation.source == "live").order_by(Conversation.id)).all()
    return db, rows


def _age(db, conv, minutes):
    conv.last_agent_at = utcnow() - timedelta(minutes=minutes)
    db.commit()


def test_silent_customer_gets_one_reminder_then_a_handoff(api, fake):
    db, rows = _live_conversations()
    conv = rows[0]
    assert conv.state == "WAITING_FOR_CUSTOMER" and conv.reminders_sent == 0
    assert asyncio.run(jobs.follow_up_silent_customers()) == 0  # everyone was just contacted

    _age(db, conv, 121)  # past REMINDER_AFTER_MINUTES (120)
    assert asyncio.run(jobs.follow_up_silent_customers()) == 1  # only the silent one
    db.expire_all()
    assert conv.reminders_sent == 1 and conv.state not in ("HUMAN_HANDOFF", "CLOSED")
    kinds = [e.kind for e in db.scalars(select(TimelineEvent).where(TimelineEvent.conversation_id == conv.id))]
    assert kinds.count("REMINDER") == 1
    assert asyncio.run(jobs.follow_up_silent_customers()) == 0  # the reminder reset the clock

    _age(db, conv, 239)  # not yet past HANDOFF_AFTER_REMINDER_MINUTES (240)
    assert asyncio.run(jobs.follow_up_silent_customers()) == 0
    _age(db, conv, 241)
    assert asyncio.run(jobs.follow_up_silent_customers()) == 1
    db.expire_all()
    assert conv.state == "HUMAN_HANDOFF" and conv.handoff_reason == "no_reply"
    assert conv.reminders_sent == 1  # exactly one reminder, ever
    _age(db, conv, 10_000)
    assert asyncio.run(jobs.follow_up_silent_customers()) == 0  # handed off: never chased again
    outbound = db.scalars(select(Message).where(Message.conversation_id == conv.id, Message.direction == "outbound")).all()
    assert len(outbound) == 2  # the opener and the one reminder; the hand-off itself is silent (desk takes over)
    db.close()


def test_follow_up_skips_replied_desk_owned_opted_out_and_eval_conversations(api, fake):
    # The evaluator conversation is started first: with the same key, a later start would reuse the
    # live conversation the sync created for that NDR (one conversation per NDR and tenant).
    ev = next(e for e in fake.ndrs.values() if e["reason_code"] == "CUSTOMER_NOT_REACHABLE")
    cid = api.post("/api/eval/conversations", json={"awb": ev["awb"], "tms_api_key": "tms_fake_key"}).json()["conversation_id"]
    eid, cid = cid, cid.split(".")[0]  # the evaluation API hands out a signed id; the database uses the plain one
    db, rows = _live_conversations()
    replied, desk, opted = rows[0], rows[1], rows[2]
    for c in (replied, desk, opted):
        c.last_agent_at = utcnow() - timedelta(minutes=500)
    replied.last_customer_at = utcnow() - timedelta(minutes=1)   # the customer spoke last
    desk.mode = "human"                                          # the desk owns it
    opted.state = "OPTED_OUT"                                    # said STOP
    db.commit()
    evc = db.get(Conversation, cid)
    assert evc.source == "eval" and evc.id not in {c.id for c in rows}
    evc.last_agent_at = utcnow() - timedelta(minutes=500)  # evaluators drive silence themselves
    db.commit()
    before = {c.id: db.scalar(select(Message.id).where(Message.conversation_id == c.id).order_by(Message.id.desc()).limit(1))
              for c in (replied, desk, opted, evc)}
    assert asyncio.run(jobs.follow_up_silent_customers()) == 0
    db.expire_all()
    for c in (replied, desk, opted, evc):
        last = db.scalar(select(Message.id).where(Message.conversation_id == c.id).order_by(Message.id.desc()).limit(1))
        assert last == before[c.id], c.id  # nothing was sent
        assert c.reminders_sent == 0
    db.close()


def test_failed_tms_write_is_recovered_by_the_background_job_exactly_once(api, fake):
    ev = next(e for e in fake.ndrs.values() if e["reason_code"] == "COD_NOT_READY"
              and fake.shipments[e["awb"]]["status"] == "NDR" and not fake.shipments[e["awb"]]["opted_out"])
    cid = api.post("/api/eval/conversations", json={"awb": ev["awb"], "tms_api_key": "tms_fake_key"}).json()["conversation_id"]
    eid, cid = cid, cid.split(".")[0]  # the evaluation API hands out a signed id; the database uses the plain one
    api.post(f"/api/eval/conversations/{eid}/messages", json={"messages": [{"text": "I can pay online instead"}]})
    fake.forced = [500] * 20
    r = api.post(f"/api/eval/conversations/{eid}/messages", json={"messages": [{"text": "yes"}]}).json()
    assert r["state"] == "HUMAN_HANDOFF" and fake.shipments[ev["awb"]]["payment_mode"] == "COD"  # no false success
    fake.forced = []
    assert asyncio.run(jobs.recover_pending_writes()) == 1
    assert fake.shipments[ev["awb"]]["payment_mode"] == "PREPAID_PENDING"
    assert asyncio.run(jobs.recover_pending_writes()) == 0  # nothing left to retry, no second write
    db = SessionLocal()
    acts = db.scalars(select(Action).where(Action.conversation_id == cid)).all()
    assert len(acts) == 1 and acts[0].status == "succeeded"
    db.close()


def test_scheduler_runs_each_job_and_survives_a_failing_one(monkeypatch, caplog):
    calls: list[str] = []
    stop = asyncio.Event()

    async def failing_sync(**_):
        calls.append("sync")
        raise RuntimeError("TMS exploded")

    async def follow_up():
        calls.append("follow_up")
        return 0

    async def recover():
        calls.append("recover")
        stop.set()  # end the loop after the second pass
        return 0

    monkeypatch.setattr(jobs, "sync_ndrs", failing_sync)
    monkeypatch.setattr(jobs, "follow_up_silent_customers", follow_up)
    monkeypatch.setattr(jobs, "recover_pending_writes", recover)

    async def refresh():
        calls.append("refresh")
        return 0
    monkeypatch.setattr(jobs, "refresh_reattempt_outcomes", refresh)
    real_wait_for = asyncio.wait_for

    async def short_pause(aw, timeout):  # the 60 s pause between passes, shortened for the test
        return await real_wait_for(aw, timeout=min(timeout, 0.05))

    monkeypatch.setattr(jobs.asyncio, "wait_for", short_pause)
    with caplog.at_level(logging.ERROR, logger="jobs"):
        asyncio.run(jobs.scheduler(stop))
    # pass 1: sync raised, was logged, and stopped that pass; pass 2: sync not due yet, the other jobs ran
    assert calls == ["sync", "follow_up", "recover", "refresh"]
    assert any("background job failed" in r.getMessage() for r in caplog.records)
