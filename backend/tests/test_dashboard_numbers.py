"""Every dashboard figure, chart and export against numbers worked out by hand.

Isolated synthetic conversations with the in-memory TMS: English, Hindi, Hinglish and Tamil; rescues, a return, an open
refusal, STOP, a person taking over, silence, an open discount request, and a customer who opted out earlier. A simulated
and an evaluation conversation run next to them and must change none of the customer figures."""
import asyncio
import csv
import io
from datetime import datetime, time, timedelta, timezone

import pytest

from app.api import access
from app.database.session import SessionLocal
from app.models.entities import Conversation, Message, NdrEvent, OptOut, Shipment, utcnow
from app.services import conversations as convs
from app.services.tenants import console_tenant, make_client
from tests.conftest import OPS

DAY = (utcnow() - timedelta(days=6)).date()


def at(day: int, hour: int) -> datetime:
    return datetime.combine(DAY + timedelta(days=day), time(hour), timezone.utc)


# name: reason, language, what the customer says, opened (UTC), minutes to resolve
CASES = {
    "rescue": ("CUSTOMER_NOT_REACHABLE", "en", ["tomorrow morning", "yes"], at(0, 5), 10),
    "return": ("CUSTOMER_REFUSED", "hi", ["शिपमेंट वापस कर दीजिए", "हाँ, सही है"], at(0, 6), 40),
    "prepaid": ("COD_NOT_READY", "hinglish", ["Main online pay karunga", "Haan, sahi hai"], at(0, 19), 3),  # 00:30 the next day in India
    "address": ("ADDRESS_ISSUE", "ta", ["வேறு முகவரிக்கு டெலிவரி செய்யுங்கள்", "Flat 12, Lake View Road, near City Park, 560038", "ஆமாம்"], at(3, 5), 90),
    "stop": ("COD_NOT_READY", "en", ["STOP"], at(3, 5), None),
    "silent": ("ADDRESS_ISSUE", "ta", None, at(3, 6), None),
    "takeover": ("CUSTOMER_NOT_REACHABLE", "en", [], at(3, 6), None),
    "discount": ("COD_NOT_READY", "hinglish", ["Mujhe discount chahiye bhai"], at(3, 7), None),
    "refusal": ("CUSTOMER_REFUSED", "hi", ["मुझे यह ऑर्डर नहीं चाहिए"], at(3, 7), None),  # asked to confirm the return, no answer yet
    "suppressed": ("CUSTOMER_NOT_REACHABLE", "en", [], at(3, 8), None),  # opted out earlier: never contacted
}
RESCUED, RETURNED = {"rescue", "prepaid", "address"}, {"return"}


def converse(fake, taken, reason, language, texts, source, opted_out=False) -> str:
    ev = next(e for e in fake.ndrs.values() if e["reason_code"] == reason and e["awb"] not in taken)
    ev["customer"]["preferred_language"] = language
    taken.add(ev["awb"])

    async def go():
        async with make_client("tms_fake_key") as c:
            db = SessionLocal()
            tenant = console_tenant(db)
            if opted_out:
                db.add(OptOut(tenant_id=tenant.id, phone_hash=f"awb:{ev['awb']}", awb=ev["awb"]))
                db.commit()
            conv, _, _ = await convs.start_conversation(db, tenant, c, ev["awb"], source=source)
            for t in [[], []] if texts is None else [[t] for t in texts]:
                await convs.handle_customer_messages(db, conv, t, c)
            cid = conv.id
            db.close()
            return cid
    return asyncio.run(go())


@pytest.fixture()
def world(api, fake):
    taken: set = set()
    ids = {name: converse(fake, taken, reason, lang, texts, "live", name == "suppressed")
           for name, (reason, lang, texts, _, _) in CASES.items()}
    assert api.post(f"/api/conversations/{ids['takeover']}/takeover", headers=OPS).status_code == 200
    ids["sim"] = converse(fake, taken, "CUSTOMER_NOT_REACHABLE", "en", ["tomorrow morning", "yes"], "simulator")
    ids["eval"] = converse(fake, taken, "CUSTOMER_REFUSED", "en", ["send it back", "yes"], "eval")
    db = SessionLocal()
    for name, (_, _, _, opened, took) in CASES.items():
        c = db.get(Conversation, ids[name])
        c.created_at = opened
        if took:
            c.resolved_at = opened + timedelta(minutes=took)
        ndr = db.get(NdrEvent, c.ndr_event_id)
        ndr.attempted_at = opened - timedelta(minutes=50 if name == "return" else 20)
        first = db.query(Message).filter_by(conversation_id=c.id, direction="outbound").order_by(Message.id).first()
        if first:
            first.created_at = opened
        if name == "rescue":  # the courier delivered after the booked re-attempt
            db.get(Shipment, c.shipment_id).status = "DELIVERED"
    db.commit(); db.close()
    return ids


def rows(api, report="conversations", **params):
    r = api.get(f"/api/reports/{report}.csv", headers=OPS, params=params)
    assert r.status_code == 200
    return list(csv.DictReader(io.StringIO(r.text)))


def test_the_conversations_ended_as_planned(api, world):
    db = SessionLocal()
    got = {n: db.get(Conversation, i) for n, i in world.items()}
    assert {n: c.language for n, c in got.items() if n in CASES} == {n: v[1] for n, v in CASES.items()}
    assert {n: c.state for n, c in got.items()} == {
        "rescue": "RESOLVED", "return": "RTO_CONFIRMED", "prepaid": "RESOLVED", "address": "RESOLVED", "stop": "OPTED_OUT", "silent": "HUMAN_HANDOFF",
        "takeover": "HUMAN_HANDOFF", "discount": "WAITING_FOR_CUSTOMER", "refusal": "AWAITING_CONFIRMATION", "suppressed": "OPTED_OUT",
        "sim": "RESOLVED", "eval": "RTO_CONFIRMED"}
    assert got["takeover"].mode == "human" and got["suppressed"].last_agent_at is None
    db.close()


def test_the_cards(api, world):
    m = api.get("/api/metrics/overview").json()
    expected = {"conversations": 10, "contacted": 9, "rescued": 3, "rto_confirmed": 1, "resolved": 6, "pending": 2, "human_handoffs": 2,
                "opted_out": 2, "rescue_rate": 33.3, "rescue_rate_of_decided": 75.0, "median_minutes_to_resolve": 25.0,
                "avg_minutes_to_resolve": 35.8, "rto_cost_avoided_inr": [450, 600], "conversation_sources": {"live": 10},
                "status_groups": {"resolved": 6, "pending": 2, "escalated": 2}}
    assert {k: m[k] for k in expected} == expected


def test_the_charts(api, world):
    b = api.get("/api/metrics/breakdowns").json()
    day = lambda n: (DAY + timedelta(days=n)).isoformat()  # noqa: E731
    assert b["daily"] == [
        {"day": day(0), "contacted": 2, "rescued": 1, "rto": 1, "escalated": 0},
        {"day": day(1), "contacted": 1, "rescued": 1, "rto": 0, "escalated": 0},  # opened at 00:30 in India
        {"day": day(2), "contacted": 0, "rescued": 0, "rto": 0, "escalated": 0},  # a quiet day is a zero, not a gap
        {"day": day(3), "contacted": 6, "rescued": 1, "rto": 0, "escalated": 2}]
    assert b["funnel"] == [{"step": "Contacted", "value": 9}, {"step": "Replied", "value": 7}, {"step": "Decided", "value": 4}, {"step": "Rescued", "value": 3}]
    assert {r["bucket"]: r["value"] for r in b["resolution_time"]} == {"< 5 min": 1, "5–30 min": 1, "30 min–2 h": 2, "2–24 h": 0, "> 24 h": 0}
    assert b["escalation_reasons"] == {"no_reply": 1, "desk_takeover": 1}
    assert b["outcomes"] == {"reattempt": 1, "rto": 1, "prepaid": 1, "address_update": 1, "opt_out": 2, "no_reply": 1, "no_promise": 1, "open": 2}
    keys = ("total", "contacted", "rescued", "rto", "pending", "escalated", "rescue_rate", "median_minutes")
    table = {lang: tuple(v.get(k, 0) for k in keys) for lang, v in b["by_language"].items()}
    assert table == {"en": (4, 3, 1, 0, 0, 1, 33.3, 10.0), "hi": (2, 2, 0, 1, 1, 0, 0.0, 40.0),
                     "hinglish": (2, 2, 1, 0, 1, 0, 50.0, 3.0), "ta": (2, 2, 1, 0, 0, 1, 50.0, 90.0)}
    reasons = {k: (v["total"], v.get("rescued", 0), v.get("rto", 0), v.get("pending", 0), v["rescue_rate"], v["median_minutes"]) for k, v in b["by_reason"].items()}
    assert reasons == {"CUSTOMER_NOT_REACHABLE": (3, 1, 0, 0, 50.0, 10.0), "CUSTOMER_REFUSED": (2, 0, 1, 1, 0.0, 40.0),
                       "COD_NOT_READY": (3, 1, 0, 1, 33.3, 3.0), "ADDRESS_ISSUE": (2, 1, 0, 0, 50.0, 90.0)}
    assert b["reasons_all_ndrs"] == {"CUSTOMER_NOT_REACHABLE": 3, "CUSTOMER_REFUSED": 2, "COD_NOT_READY": 3, "ADDRESS_ISSUE": 2}


def test_brand_performance_adds_up_to_the_cards(api, world):
    m, b = api.get("/api/metrics/overview").json(), api.get("/api/metrics/breakdowns").json()
    for column, card in (("total", "conversations"), ("contacted", "contacted"), ("rescued", "rescued"), ("rto", "rto_confirmed"),
                         ("pending", "pending"), ("escalated", "human_handoffs"), ("opted_out", "opted_out")):
        for table in ("by_brand", "by_language", "by_reason"):
            assert sum(r.get(column, 0) for r in b[table].values()) == m[card], (table, column)
    for brand, r in b["by_brand"].items():
        one = api.get("/api/metrics/overview", params={"brand": brand}).json()
        assert (one["conversations"], one["rescued"], one["pending"], one["rescue_rate"], one["median_minutes_to_resolve"]) \
            == (r["total"], r.get("rescued", 0), r.get("pending", 0), r["rescue_rate"], r["median_minutes"])


def test_the_pilot_targets(api, world):
    t = api.get("/api/metrics/business").json()
    got = {x["key"]: (x["value"], x["n"], x["status"]) for x in t["metrics"]}
    assert t["conversations"] == 10 and got == {
        "contact_within_30_min": (88.9, 9, "NOT_MET"), "reattempt_success_rate": (100.0, 1, "MET"), "rto_rate": (50.0, 2, "NOT_MET"),
        "delivery_success_rate": (50.0, 2, "INFO"), "median_minutes_to_resolve": (25.0, 4, "MET"), "response_rate": (77.8, 9, "INFO"),
        "reattempt_conversion": (11.1, 9, "INFO"), "rescue_conversion": (33.3, 9, "INFO")}


def test_the_export_has_one_correct_row_for_each_conversation(api, world):
    r = api.get("/api/reports/conversations.csv", headers=OPS)
    assert r.text.splitlines()[0] == ("conversation_id,awb,brand,reason,language,channel,source,state,status_group,outcome,escalation_reason,"
                                      "started_at,resolved_at,minutes_to_resolve,scope,ndr_id")
    assert 'filename="ndr_conversations_operational.csv"' in r.headers["content-disposition"]
    got = {x["conversation_id"]: x for x in rows(api)}
    assert set(got) == {world[n] for n in CASES} and len(rows(api)) == 10
    for name, (reason, lang, _, opened, took) in CASES.items():
        x = got[world[name]]
        assert (x["reason"], x["language"], x["channel"], x["source"], x["scope"]) == (reason, lang, "web", "live", "operational"), name
        assert datetime.fromisoformat(x["started_at"]) == opened and x["minutes_to_resolve"] == (f"{took:.1f}" if took else ""), name
        assert x["awb"] and x["ndr_id"] and x["brand"], name
    assert {n for n in CASES if got[world[n]]["outcome"] in ("reattempt", "address_update", "prepaid")} == RESCUED
    assert {n for n in CASES if got[world[n]]["outcome"] == "rto"} == RETURNED
    assert got[world["takeover"]]["escalation_reason"] == "desk_takeover" and got[world["silent"]]["escalation_reason"] == "no_reply"
    db = SessionLocal()
    for cid in got:
        s = db.get(Shipment, db.get(Conversation, cid).shipment_id)
        for private in (s.customer.name, s.customer.phone, s.address.get("line1")):
            assert not private or private not in r.text
    db.close()


def test_the_smaller_exports_write_zero_as_zero(api, world):
    assert rows(api, "languages")[1] == {"language": "hi", "total": "2", "rescued": "0", "rto": "1", "pending": "1", "rescue_rate": "0.0", "median_minutes": "40.0"}
    assert sum(int(x["total"]) for x in rows(api, "brands")) == sum(int(x["total"]) for x in rows(api, "reasons")) == 10


def test_filters_change_cards_charts_list_and_export_alike(api, world):
    for q, names in (({"language": "ta"}, {"address", "silent"}), ({"language": "hinglish"}, {"prepaid", "discount"}), ({"channel": "whatsapp"}, set()),
                     ({"days": 4}, {n for n, v in CASES.items() if v[3] >= at(3, 0)}), ({"days": 1}, set())):
        ids = {world[n] for n in names}
        assert {x["conversation_id"] for x in rows(api, **q)} == ids, q
        assert api.get("/api/metrics/overview", params=q).json()["conversations"] == len(ids)
        assert sum(v["total"] for v in api.get("/api/metrics/breakdowns", params=q).json()["by_language"].values()) == len(ids)
        listed = api.get("/api/conversations", headers=OPS, params={**q, "scope": "operational", "page_size": 200}).json()
        assert {i["id"] for i in listed["items"]} == ids


def test_each_kind_has_its_own_figures_and_its_own_file(api, world):
    for scope, name, rescued, rto in (("simulation", "sim", 1, 0), ("evaluation", "eval", 0, 1)):
        m = api.get("/api/metrics/overview", params={"scope": scope}).json()
        assert (m["conversations"], m["contacted"], m["rescued"], m["rto_confirmed"]) == (1, 1, rescued, rto)
        assert [(x["conversation_id"], x["scope"]) for x in rows(api, scope=scope)] == [(world[name], scope)]
        assert f"ndr_conversations_{scope}.csv" in api.get("/api/reports/conversations.csv", params={"scope": scope}).headers["content-disposition"]
        assert sum(d["contacted"] for d in api.get("/api/metrics/breakdowns", params={"scope": scope}).json()["daily"]) == 1
    demo = api.get("/api/metrics/breakdowns", params={"scope": "demo"}).json()
    assert demo["daily"] == [] and demo["by_language"] == demo["outcomes"] == {} and rows(api, scope="demo") == []


def test_a_visitor_of_the_public_demo_gets_no_customer_rows(api, world, monkeypatch):
    monkeypatch.setattr(access, "public_mode", lambda: "demo")
    assert api.get("/api/reports/conversations.csv").text.count("\n") == 1
    assert api.get("/api/conversations", params={"scope": "operational"}).json()["total"] == 0
    assert len(rows(api, scope="evaluation")) == 1
