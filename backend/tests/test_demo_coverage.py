"""One simulated conversation per eligible NDR: linked, never twice, no rule relaxed, every write confirmed by the TMS."""
import asyncio
import csv
import io
import random
from datetime import datetime, timedelta
from collections import Counter

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.agents.dates import IST
from app.agents.nlu_rules import classify
from app.core.config import get_settings
from app.database.session import SessionLocal
from app.main import app
from app.models.entities import Action, Conversation, Message, NdrEvent, OptOut, Shipment, VoiceCall, as_utc
from app.services import conversations as convs
from app.services import coverage
from app.services.tenants import console_tenant, make_client

OPS = {"X-Ops-Token": get_settings().ops_token}


@pytest.fixture()
def api(fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "tms_api_key", fake.api_key)
    monkeypatch.setattr(get_settings(), "voice_provider", "none")
    with TestClient(app) as c:
        yield c


def go(fake, **kw):
    async def inner():
        with SessionLocal() as db:
            async with make_client(fake.api_key) as client:
                return await coverage.run(db, console_tenant(db), client, **{"apply": True, **kw})
    return asyncio.run(inner())


def cov(api):
    return api.get("/api/workflow/summary").json()["coverage"]


def test_a_dry_run_starts_nothing(api, fake):
    rep = go(fake, apply=False)
    assert rep.seen == sum(rep.customers.values()) == 120 and rep.created == 0 and not fake.write_counts
    assert (cov(api)["eligible"], cov(api)["conversations"], cov(api)["percent"]) == (120, 0, 0.0)


def test_every_eligible_ndr_gets_one_linked_conversation(api, fake):
    rep = go(fake)
    assert (rep.created, rep.unexpected, dict(rep.skipped)) == (120, [], {})
    with SessionLocal() as db:
        rows = db.execute(select(Conversation, NdrEvent, Shipment).join(NdrEvent, NdrEvent.id == Conversation.ndr_event_id)
                          .join(Shipment, Shipment.id == Conversation.shipment_id)).all()
        assert len(rows) == len({c.id for c, _, _ in rows}) == len({n.id for _, n, _ in rows}) == 120
        for c, n, s in rows:
            assert n.shipment_id == s.id and c.tenant_id == n.tenant_id == s.tenant_id and c.source == "simulator"
            assert fake.ndrs[n.ndr_id]["awb"] == s.awb and fake.ndrs[n.ndr_id]["customer"]["name"] == n.customer_name
        done = {(a.shipment_id, a.type): a for a in db.scalars(select(Action))}
        assert all(a.status == "succeeded" and a.http_status == 200 for a in done.values())
        for c, _, s in rows:  # a finished conversation is backed by the TMS, and by nothing else
            if c.outcome in convs.WRITE_OUTCOMES:
                tms = fake.shipments[s.awb]
                assert (s.id, c.outcome) in done
                assert {"reattempt": tms["status"] == "REATTEMPT_SCHEDULED", "rto": tms["status"] == "RTO_CONFIRMED", "opt_out": tms["opted_out"],
                        "prepaid": tms["payment_mode"].startswith("PREPAID"), "address_update": "Flat" in tms["address"]["line1"]}[c.outcome]
            else:
                assert not [k for k in done if k[0] == s.id]
        assert max(fake.write_counts.values()) == 1 and sum(fake.write_counts.values()) == len(done)
        assert db.scalar(select(func.count(VoiceCall.id))) == 0
    c = cov(api)
    assert (c["shipments"], c["eligible"], c["ineligible"], c["conversations"], c["covered"], c["percent"]) == (120, 120, 0, 120, 120, 100.0)
    assert c["completed"] + c["pending"] + c["escalated"] == 120 and min(c["completed"], c["pending"], c["escalated"]) > 0
    assert (c["duplicates"], c["invalid"], c["eligible_without_demo"]) == (0, 0, 0)
    for group, key in (("resolved", "completed"), ("pending", "pending"), ("escalated", "escalated")):  # the links on the card
        assert api.get("/api/conversations", params={"scope": "simulation", "group": group}).json()["total"] == c[key]
    assert api.get("/api/conversations", params={"scope": "operational"}).json()["total"] == 0


def test_an_opened_conversation_is_the_one_of_its_shipment(api, fake):
    go(fake, limit=40)
    items = api.get("/api/conversations", params={"scope": "simulation", "page_size": 200}).json()["items"]
    assert len(items) == 40
    for i in items:
        d = api.get(f"/api/conversations/{i['id']}").json()
        ship = d["shipment"]
        tms = fake.ndrs[ship["ndr_id"]]
        assert (tms["awb"], tms["reason_code"], tms["attempt_no"]) == (ship["awb"], ship["reason_code"], ship["attempt_no"]) and ship["awb"] == i["awb"]
        assert d["scope"] == "simulation" and d["messages"] and (d["state"], ship["status"]) == (i["state"], fake.shipments[ship["awb"]]["status"])
        assert sum(n for (awb, _), n in fake.write_counts.items() if awb == ship["awb"]) == len(d["actions"])


def test_a_second_run_adds_nothing(api, fake):
    go(fake)
    writes, with_db = dict(fake.write_counts), {}
    with SessionLocal() as db:
        with_db = {m: db.scalar(select(func.count(m.id))) for m in (Conversation, Message, Action, OptOut)}
    rep = go(fake)
    assert (rep.created, rep.finished_now, rep.already_there) == (0, 0, 120) and dict(fake.write_counts) == writes
    with SessionLocal() as db:
        assert {m: db.scalar(select(func.count(m.id))) for m in with_db} == with_db


def test_a_run_that_was_stopped_goes_on_where_it_stopped(api, fake, monkeypatch):
    real, n = convs.handle_customer_messages, []

    async def breaks(*a, **kw):
        n.append(1)
        if len(n) == 25:
            raise KeyboardInterrupt
        return await real(*a, **kw)
    monkeypatch.setattr(convs, "handle_customer_messages", breaks)
    with pytest.raises(KeyboardInterrupt):
        go(fake)
    monkeypatch.setattr(convs, "handle_customer_messages", real)
    rep = go(fake)
    assert rep.already_there > 0 and rep.finished_now == 1 and rep.already_there + rep.finished_now + rep.created == 120
    assert rep.unexpected == [] and max(fake.write_counts.values()) == 1 and cov(api)["percent"] == 100.0


def test_who_may_not_be_contacted_gets_no_conversation(api, fake):
    go(fake, apply=False)
    awbs = [e["awb"] for e in fake.ndrs.values()]
    closed, stopped, real, silent_phone = awbs[:4]
    fake._close(closed)
    with SessionLocal() as db:
        s = {a: db.scalar(select(Shipment).where(Shipment.awb == a)) for a in awbs[:4]}
        db.scalar(select(NdrEvent).where(NdrEvent.shipment_id == s[closed].id)).tms_status = "closed"
        s[stopped].opted_out = True
        db.commit()
    assert api.post(f"/api/shipments/{real}/conversation", headers=OPS).status_code == 200  # the desk contacts a customer
    before = api.get("/api/conversations").json()["items"][0]["updated_at"]
    rep = go(fake)
    assert rep.created == 117 and sorted(rep.skipped.values()) == [1, 1]
    c = cov(api)
    assert (c["shipments"], c["eligible"], c["ineligible"], c["percent"]) == (120, 117, 3, 100.0)
    assert c["ineligible_by_reason"] == {"closed": 1, "opted_out": 1, "has_conversation": 1}
    listed = {i["awb"]: i for i in api.get("/api/shipments", params={"page_size": 200}).json()["items"]}
    assert len(listed) == 120 and listed[closed]["conversation_id"] is listed[stopped]["conversation_id"] is None
    assert (listed[closed]["blocked_by"], listed[stopped]["workflow"], listed[real]["scope"]) == ("closed", "OPTED_OUT", "operational")
    assert listed[real]["updated_at"] and api.get("/api/conversations", params={"scope": "operational"}).json()["items"][0]["updated_at"] == before


def test_an_outage_is_not_a_success_and_is_made_good_later(api, fake):
    slot = next(e for e in fake.ndrs.values() if coverage.customer_for(e["ndr_id"], e["reason_code"], e["customer"].get("preferred_language"))[0] == "slot")
    real = fake.handler
    down = [True]

    def handler(request):
        if down[0] and request.method == "POST" and slot["awb"] in request.url.path:
            fake.forced = [500]
        return real(request)
    fake.handler = handler
    from app.services import tenants
    tenants.set_transport(fake.transport(), **tenants._client_kwargs)
    rep = go(fake)
    assert len(rep.unexpected) == 1 and slot["awb"] in rep.unexpected[0]
    assert api.get("/api/workflow/summary").json()["writebacks"]["simulation"]["pending"] == 1
    down[0] = False
    with SessionLocal() as db:
        assert asyncio.run(convs.retry_pending_actions(db, make_client)) == 1
    assert api.get("/api/workflow/summary").json()["writebacks"]["simulation"]["pending"] == 0 and fake.write_counts[slot["awb"], "reattempt"] == 1


@pytest.mark.parametrize("name,value", [("tms_base_url", "https://tms.example.com"), ("voice_provider", "simulated"), ("voice_provider", "twilio")])
def test_it_refuses_an_environment_that_could_reach_somebody(api, fake, monkeypatch, name, value):
    monkeypatch.setattr(get_settings(), name, value)
    with pytest.raises(coverage.CoverageError):
        go(fake)


def test_the_plan_depends_on_the_row_and_not_on_the_account():
    a = [coverage.customer_for(f"NDR6019{i:05d}", "COD_NOT_READY", "hi") for i in range(300)]
    assert a == [coverage.customer_for(f"NDR7082{i:05d}", "COD_NOT_READY", "hi") for i in range(300)]
    assert {x for x, _ in a} == set(coverage.SHARES["COD_NOT_READY"]) and {x for _, x in a} == {"hi", "hinglish"}
    assert all(sum(s.values()) == 100 for s in coverage.SHARES.values())
    assert {coverage.customer_for(f"NDR6019{i:05d}", "ADDRESS_ISSUE", None)[1] for i in range(100)} == set(coverage.LANGS)


@pytest.mark.parametrize("topic,intent", [("slot", "reattempt"), ("address", "address"), ("prepaid", "prepaid"), ("stop", "opt_out"), ("yes", "yes"), ("no", "no")])
def test_the_scripted_messages_mean_what_they_should(topic, intent):
    for lang, texts in coverage.SAYS[topic].items():
        for text in texts:
            assert classify(text).intent == intent, (lang, text)


def test_the_export_and_the_pages_hold_every_record_once(api, fake):
    go(fake)
    rows = list(csv.DictReader(io.StringIO(api.get("/api/reports/shipments.csv").text)))
    seen = [i for p in range(1, 6) for i in api.get("/api/shipments", params={"page": p, "page_size": 25}).json()["items"]]
    assert len(rows) == len(seen) == 120
    assert {(r["awb"], r["ndr_id"], r["conversation_id"]) for r in rows} == {(i["awb"], i["ndr_id"], i["conversation_id"]) for i in seen}
    assert {r["conversation_scope"] for r in rows} == {"simulation"}
    talks = list(csv.DictReader(io.StringIO(api.get("/api/reports/conversations.csv", params={"scope": "simulation"}).text)))
    assert {(t["awb"], t["ndr_id"], t["conversation_id"]) for t in talks} == {(r["awb"], r["ndr_id"], r["conversation_id"]) for r in rows}
    langs = Counter(r["language"] for r in rows)
    for lang, n in langs.items():
        assert api.get("/api/shipments", params={"language": lang, "scope": "simulation"}).json()["total"] == n


def test_the_date_filter_counts_days_in_india(api, fake):
    go(fake, apply=False)
    with SessionLocal() as db:
        days = Counter(as_utc(x).astimezone(IST).date() for x in db.scalars(select(NdrEvent.attempted_at)))
    day = random.Random(1).choice(sorted(days))
    got = api.get("/api/shipments", params={"from": day.isoformat(), "to": day.isoformat(), "page_size": 200}).json()
    assert got["total"] == days[day] and {datetime.fromisoformat(i["attempted_at"]).astimezone(IST).date() for i in got["items"]} == {day}
    assert api.get("/api/shipments", params={"from": (max(days) + timedelta(days=1)).isoformat()}).json()["total"] == 0
    assert api.get("/api/shipments", params={"to": max(days).isoformat()}).json()["total"] == 120
    assert api.get("/api/reports/shipments.csv", params={"from": day.isoformat(), "to": day.isoformat()}).text.count("\n") == days[day] + 1
    assert api.get("/api/shipments", params={"from": "yesterday"}).status_code == 422
