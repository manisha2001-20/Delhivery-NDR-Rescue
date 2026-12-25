"""Each shipment is linked to its own NDR and conversation, has one workflow status and one prepared next action."""
import asyncio
from collections import Counter

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.main import app
from app.models.entities import Conversation, Message, NdrEvent, Shipment, Tenant, TimelineEvent
from app.services import conversations as convs
from app.services import demo, jobs, workflow
from app.services.actions import is_suppressed
from app.services.tenants import get_or_create_tenant, make_client

OPS = {"X-Ops-Token": get_settings().ops_token}


@pytest.fixture()
def api(fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "tms_api_key", fake.api_key)
    asyncio.run(jobs.sync_ndrs(contact_new=False))
    with TestClient(app) as c:
        yield c


def start(api, awb):
    return api.post(f"/api/shipments/{awb}/conversation", headers=OPS)


def say(api, cid, text):
    assert api.post(f"/api/conversations/{cid}/simulate/customer", json={"text": text}, headers=OPS).status_code == 200


def status(api, awb):
    return api.get(f"/api/shipments/{awb}").json()["workflow"]


def pages(api, **q):
    items, page = [], 1
    while True:
        r = api.get("/api/shipments", params={**q, "page": page, "page_size": 50}).json()
        items += r["items"]
        if not r["items"]:
            assert len(items) == r["total"] == len({i["ndr_id"] for i in items})  # every record once, on some page
            return items
        page += 1


def by_reason(fake, reason, n=0):
    return [e["awb"] for e in fake.ndrs.values() if e["reason_code"] == reason][n]


def test_every_shipment_is_linked_to_its_own_ndr(api, fake):
    with SessionLocal() as db:
        got = {ndr: awb for ndr, awb in db.execute(select(NdrEvent.ndr_id, Shipment.awb).join(Shipment, Shipment.id == NdrEvent.shipment_id))}
    assert got == {e["ndr_id"]: e["awb"] for e in fake.ndrs.values()}
    s = api.get("/api/workflow/summary").json()
    assert s["shipments"] == s["matched_to_ndr"] == s["eligible"] == s["without_conversation"] == 120
    assert s["connected"] == {"operational": 0, "simulation": 0, "evaluation": 0} and set(s["links"].values()) == {0}
    assert s["eligible_by_reason"] == Counter(e["reason_code"] for e in fake.ndrs.values())


def test_a_shipment_without_a_conversation_says_so(api, fake):
    items = pages(api)
    assert {(i["workflow"], i["state"], i["conversation_id"], i["next_action"]) for i in items} \
        == {("AWAITING_CONTACT", "NOT_CONTACTED", None, "contact_customer")}
    assert {i["latest_action"]["kind"] for i in items} == {"IMPORTED"}
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Conversation.id))) == 0


def test_the_status_follows_the_conversation(api, fake):
    awb = by_reason(fake, "CUSTOMER_NOT_REACHABLE")
    cid = start(api, awb).json()["conversation_id"]
    p = status(api, awb)
    assert (p["status"], p["next_action"], p["blocked_by"]) == ("AWAITING_RESPONSE", "send_reminder", "has_conversation") and p["due_at"]
    say(api, cid, "deliver tomorrow evening")
    assert (status(api, awb)["status"], status(api, awb)["next_action"]) == ("CONVERSATION_STARTED", "wait_for_confirmation")
    say(api, cid, "yes")
    assert (status(api, awb)["status"], status(api, awb)["next_action"]) == ("RESOLVED", "none")

    awb = by_reason(fake, "CUSTOMER_REFUSED")
    cid = start(api, awb).json()["conversation_id"]
    say(api, cid, "I never ordered this. Cancel it.")
    say(api, cid, "yes, return it")
    assert status(api, awb)["status"] == "RTO_CONFIRMED"

    awb = by_reason(fake, "ADDRESS_ISSUE")
    cid = start(api, awb).json()["conversation_id"]
    api.post(f"/api/conversations/{cid}/takeover", json={}, headers=OPS)
    assert (status(api, awb)["status"], status(api, awb)["next_action"]) == ("ESCALATED", "desk_reply")

    awb = by_reason(fake, "COD_NOT_READY")
    cid = start(api, awb).json()["conversation_id"]
    say(api, cid, "STOP")
    assert (status(api, awb)["status"], status(api, awb)["next_action"]) == ("OPTED_OUT", "never_contact")

    s = api.get("/api/workflow/summary").json()
    want = {"RESOLVED": 1, "RTO_CONFIRMED": 1, "ESCALATED": 1, "OPTED_OUT": 1, "AWAITING_CONTACT": 116}
    assert {k: v for k, v in s["statuses"]["operational"].items() if v} == want
    assert s["connected"]["operational"] == 4 and s["without_conversation"] == 116
    for st, n in want.items():  # each filter gives the counted records, over all pages
        assert {i["workflow"] for i in pages(api, workflow=st, scope="operational")} == {st}
        assert len(pages(api, workflow=st, scope="operational")) == n


def test_the_agent_prepares_the_next_step_and_sends_nothing(api, fake):
    before = len(fake.calls)
    for reason, offers in workflow.OFFERS.items():
        e = next(e for e in fake.ndrs.values() if e["reason_code"] == reason)
        p = status(api, e["awb"])
        assert p["eligible"] and p["next_action"] == "contact_customer" and p["starts"] in ("desk", "automatic")
        assert p["offers"] == offers and e["brand"] in p["message_preview"]
        assert e["customer"]["name"].split()[0] not in p["message_preview"]  # masked without the desk token
        assert p["language"] == (e["customer"].get("preferred_language") or "en")
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Message.id))) == db.scalar(select(func.count(TimelineEvent.id))) == 0
    assert len(fake.calls) == before


def test_stop_blocks_every_shipment_of_that_customer(api, fake):
    with SessionLocal() as db:
        a, b = db.scalars(select(Shipment).order_by(Shipment.id).limit(2)).all()
        b.customer_id = a.customer_id
        db.commit()
        a, b = a.awb, b.awb
    say(api, start(api, a).json()["conversation_id"], "STOP")
    p = status(api, b)
    assert (p["status"], p["eligible"], p["blocked_by"], p["message_preview"]) == ("OPTED_OUT", False, "opted_out", None)
    r = start(api, b)
    assert r.status_code == 409 and "STOP" in r.json()["detail"]
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Conversation.id))) == 1


@pytest.mark.parametrize("scope", ["phone", "shipment"])
def test_the_opt_out_shown_is_the_opt_out_enforced(api, fake, monkeypatch, scope):
    """The list uses SQL, the send gate its own function: they must agree on every shipment."""
    monkeypatch.setattr(get_settings(), "opt_out_scope", scope)
    with SessionLocal() as db:
        a, b, *_ = db.scalars(select(Shipment).order_by(Shipment.id)).all()
        b.customer_id = a.customer_id
        db.commit()
        a = a.awb
    say(api, start(api, a).json()["conversation_id"], "STOP")
    with SessionLocal() as db:
        shown = dict(db.execute(workflow.with_conversation(select(Shipment.awb, workflow._suppressed()).select_from(NdrEvent))).tuples().all())
        enforced = {s.awb: is_suppressed(db, db.get(Tenant, s.tenant_id), s, scope) for s in db.scalars(select(Shipment))}
    assert {k: bool(v) for k, v in shown.items()} == enforced and sum(enforced.values()) == (2 if scope == "phone" else 1)


def test_a_closed_ndr_is_never_contacted(api, fake):
    awb = next(iter(fake.shipments))  # closed in the TMS after our last sync: found out before the message goes out
    fake.shipments[awb]["status"] = "REATTEMPT_SCHEDULED"
    fake._close(awb)
    assert start(api, awb).status_code == 409
    p = status(api, awb)
    assert (p["status"], p["eligible"], p["blocked_by"]) == ("RESOLVED", False, "closed")
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Conversation.id))) == db.scalar(select(func.count(Message.id))) == 0


def test_an_older_ndr_of_the_same_shipment_is_not_contacted(api, fake):
    e = next(iter(fake.ndrs.values()))
    fake.add_ndr({**e, "ndr_id": "NDRSECOND0001", "attempt_no": 3})
    asyncio.run(jobs.sync_ndrs(contact_new=False))
    rows = {i["ndr_id"]: i for i in pages(api, search=e["awb"])}
    assert (rows[e["ndr_id"]]["workflow"], rows[e["ndr_id"]]["blocked_by"]) == ("NDR_DETECTED", "newer_ndr")
    assert rows["NDRSECOND0001"]["workflow"] == "AWAITING_CONTACT"
    s = api.get("/api/workflow/summary").json()
    assert s["shipments"] == s["eligible"] == 120


def test_ten_starts_at_once_make_one_conversation(api, fake):
    awb = next(iter(fake.shipments))

    async def one():
        with SessionLocal() as db:
            tenant = db.scalar(select(Tenant).where(Tenant.is_console.is_(True)))
            async with make_client(fake.api_key) as client:
                conv, _, created = await convs.start_conversation(db, tenant, client, awb, source="live")
                return conv.id, created

    async def many():
        return await asyncio.gather(*(one() for _ in range(10)))
    got = asyncio.run(many())
    assert len({cid for cid, _ in got}) == 1 and sum(created for _, created in got) == 1
    assert api.get("/api/workflow/summary").json()["links"]["ndrs_with_two_conversations"] == 0


def test_evaluation_and_demo_records_stay_apart(api, fake):
    awb = next(iter(fake.shipments))
    api.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": fake.api_key})
    with SessionLocal() as db:
        asyncio.run(demo.import_demo(db, demo.load_demo(), apply=True, limit=3))
    s = api.get("/api/workflow/summary").json()
    assert (s["shipments"], s["connected"], s["eligible"]) == (120, {"operational": 0, "simulation": 0, "evaluation": 1}, 119)
    assert sum(s["statuses"]["operational"].values()) == 119 and sum(s["statuses"]["evaluation"].values()) == 1
    assert len(pages(api, scope="operational")) == 119 and len(pages(api, scope="demo")) == 3
    d = pages(api, scope="demo")[0]
    assert d["blocked_by"] == "demo" and start(api, d["awb"]).status_code in (404, 409)


def test_an_evaluators_own_account_is_not_the_desks_work(api, fake):
    with SessionLocal() as db:
        other = get_or_create_tenant(db, "tms_someone_else", label="eval")
        s = db.scalar(select(Shipment).order_by(Shipment.id))
        ndr = db.scalar(select(NdrEvent).where(NdrEvent.shipment_id == s.id))
        s.tenant_id = ndr.tenant_id = other.id
        db.commit()
        assert workflow.block_of(db, ndr) == "other_account"


def test_the_queue_puts_the_last_chances_first(api, fake):
    q = pages(api, workflow="AWAITING_CONTACT", sort="priority")
    keys = [(-i["attempt_no"], i["attempted_at"]) for i in q]
    assert len(q) == 120 and keys == sorted(keys)


def test_a_broken_link_would_be_reported(api, fake):
    a, b = list(fake.shipments)[:2]
    start(api, a)
    with SessionLocal() as db:
        db.scalar(select(Conversation)).shipment_id = db.scalar(select(Shipment.id).where(Shipment.awb == b))
        db.commit()
    assert api.get("/api/workflow/summary").json()["links"]["conversations_on_another_shipment"] == 1


def test_whatsapp_and_voice_are_off_without_credentials_and_permission(api, fake, monkeypatch):
    awb = next(iter(fake.shipments))
    assert status(api, awb)["channels"] == {"web_chat": True, "whatsapp": False, "voice": False}
    s = get_settings()
    monkeypatch.setattr(s, "voice_provider", "simulated")
    assert status(api, awb)["channels"]["voice"] is False
    for k in ("whatsapp_access_token", "whatsapp_phone_number_id", "whatsapp_app_secret", "whatsapp_verify_token"):
        monkeypatch.setattr(s, k, "x" * 40)
    assert status(api, awb)["channels"]["whatsapp"] is False  # credentials alone are not enough: no recipient is allowed
