"""The customer chat, end to end: an NDR of the dataset, the agent, the customer's decision, the TMS write and what the console shows."""
import asyncio
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.agents.nlu_rules import classify
from app.core.config import get_settings
from app.database.session import SessionLocal
from app.main import app
from app.models.entities import Action, Conversation, Message, NdrEvent, Shipment
from app.services import conversations as convs
from app.services import jobs
from app.services.actions import confirms
from app.services.tenants import make_client

OPS = {"X-Ops-Token": get_settings().ops_token}
SCRIPT = {"en": re.compile(r"[a-z]"), "hinglish": re.compile(r"\b(?:hai|hain|kar|hum|aap\w*|ka|ho)\b", re.I), "hi": re.compile("[\u0900-\u097f]"), "ta": re.compile("[\u0b80-\u0bff]")}


@pytest.fixture()
def api(fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "tms_api_key", fake.api_key)
    asyncio.run(jobs.sync_ndrs(contact_new=False))
    with TestClient(app) as c:
        yield c


def pick(api, **q):
    return api.get("/api/shipments", params={"workflow": "AWAITING_CONTACT", "scope": "operational", **q}).json()["items"][0]["awb"]


def chat(api, awb):
    r = api.post(f"/api/shipments/{awb}/simulation", headers=OPS)
    assert r.status_code == 200, r.text
    return r.json()["conversation_id"]


def say(api, cid, *texts):
    for text in texts:
        r = api.post(f"/api/conversations/{cid}/simulate/customer", json={"text": text}, headers=OPS)
        assert r.status_code == 200, r.text
    return r.json()


def row(api, awb):
    return next(i for i in api.get("/api/shipments", params={"search": awb}).json()["items"] if i["awb"] == awb)


def writes(fake, awb):
    return {op: n for (a, op), n in fake.write_counts.items() if a == awb}


FULL = {  # (what the customer types), the action it leads to
    "en": [(["I am available tomorrow", "evening", "yes"], "reattempt"), (["Please deliver to another address", "Flat 12, Lake View Road, near SBI ATM, 560038", "yes"], "address_update"),
           (["I will pay online", "yes"], "prepaid"), (["I did not place this order", "yes, return it"], "rto"), (["Please return the shipment", "yes"], "rto")],
    "hinglish": [(["main kal available hoon", "shaam", "haan"], "reattempt"), (["dusre address pe deliver karo", "Flat 12, Lake View Road, near SBI ATM, 560038", "haan sahi hai"], "address_update"),
                 (["main online pay karunga", "haan kar do"], "prepaid"), (["maine ye order nahi kiya", "haan"], "rto"), (["shipment wapas kar do", "haan"], "rto")],
    "hi": [(["मैं कल उपलब्ध हूँ", "शाम", "हाँ"], "reattempt"), (["कृपया दूसरे पते पर डिलीवर करें", "Flat 12, Lake View Road, near SBI ATM, 560038", "हाँ"], "address_update"),
           (["मैं ऑनलाइन पेमेंट करूँगा", "हाँ"], "prepaid"), (["मैंने यह ऑर्डर नहीं किया", "हाँ"], "rto"), (["शिपमेंट वापस कर दीजिए", "हाँ"], "rto")],
    "ta": [(["நான் நாளை இருப்பேன்", "மாலை", "ஆமாம்"], "reattempt"), (["வேறு முகவரிக்கு டெலிவரி செய்யுங்கள்", "Flat 12, Lake View Road, near SBI ATM, 560038", "ஆமாம்"], "address_update"),
           (["நான் ஆன்லைனில் பணம் செலுத்துகிறேன்", "ஆமாம்"], "prepaid"), (["நான் இந்த ஆர்டர் செய்யவில்லை", "ஆமாம்"], "rto"), (["ஷிப்மெண்ட்டை திருப்பி அனுப்புங்கள்", "ஆமாம்"], "rto")],
}


@pytest.mark.parametrize("lang,texts,action", [(k, t, a) for k, v in FULL.items() for t, a in v])
def test_from_the_ndr_to_the_confirmed_write_in_every_language(api, fake, lang, texts, action):
    awb = pick(api, reason="COD_NOT_READY", language="en" if lang == "hinglish" else lang)
    cid = chat(api, awb)
    for text in texts[:-1]:
        out = say(api, cid, text)
        assert not writes(fake, awb), f"written before the customer agreed: {text}"
        assert SCRIPT[lang].search(out["replies"][0]), out["replies"]  # an address in Latin letters does not change the language
    out = say(api, cid, texts[-1])
    assert out["state"] == ("RTO_CONFIRMED" if action == "rto" else "RESOLVED") and out["outcome"] == action
    assert writes(fake, awb) == {{"address_update": "address", "prepaid": "payment-mode"}.get(action, action): 1}
    r = row(api, awb)
    assert r["writeback"]["type"] == action and (r["writeback"]["status"], r["writeback"]["http_status"]) == ("succeeded", 200)
    assert r["customer_message"]["text"] and r["agent_message"]["text"] and r["scope"] == "simulation" and r["eligible"] is False
    assert api.get("/api/workflow/summary").json()["writebacks"]["simulation"] == {"succeeded": 1, "failed": 0, "pending": 0}


@pytest.mark.parametrize("lang,word", [("en", "STOP"), ("hinglish", "band karo"), ("hinglish", "message mat bhejo"), ("hi", "बंद करो"), ("ta", "நிறுத்துங்கள்")])
def test_stop_ends_it_in_every_language(api, fake, lang, word):
    awb = pick(api, language="en" if lang == "hinglish" else lang)
    cid = chat(api, awb)
    assert say(api, cid, word)["state"] == "OPTED_OUT" and writes(fake, awb) == {"opt-out": 1}
    assert say(api, cid, "hello?")["replies"] == []  # never again
    assert (row(api, awb)["workflow"], row(api, awb)["next_action"]) == ("OPTED_OUT", "never_contact")


def test_an_unclear_answer_is_asked_again_and_then_goes_to_the_desk(api, fake):
    awb = pick(api, language="en")
    cid = chat(api, awb)
    first = say(api, cid, "hmm maybe")
    assert first["state"] == "WAITING_FOR_CUSTOMER" and "?" in first["replies"][0]
    last = say(api, cid, "hmm", "whatever")
    assert last["state"] == "HUMAN_HANDOFF" and not writes(fake, awb)
    assert row(api, awb)["workflow"] == "ESCALATED"


def test_a_refused_proposal_is_not_written(api, fake):
    awb = pick(api, language="en")
    say(api, chat(api, awb), "deliver tomorrow evening", "no")
    assert not writes(fake, awb)


@pytest.mark.parametrize("text", ["I am not available tomorrow", "main kal available nahi hoon", "मैं कल उपलब्ध नहीं हूँ", "நான் நாளை இருக்க மாட்டேன்"])
def test_away_on_the_proposed_day_is_no_yes(api, fake, text):
    awb = pick(api, language="en")
    out = say(api, chat(api, awb), "deliver tomorrow evening", text)
    assert out["state"] != "RESOLVED" and not writes(fake, awb)


@pytest.mark.parametrize("text,day,slot", [
    ("I am not available tomorrow", None, None), ("I won't be home on Friday", None, None), ("I'm not in tomorrow morning", 1, None),
    ("not in tomorrow morning, come in the evening", 1, "evening"), ("I am not available tomorrow, come on Friday", 3, None),
    ("main kal available nahi hoon, parso shaam", 2, "evening"), ("मैं कल घर पर नहीं रहूँगा", None, None), ("I am available tomorrow", 1, None)])
def test_a_day_that_does_not_work_is_never_the_day_to_book(text, day, slot):
    from datetime import date
    u = classify(text, today=date(2026, 12, 22))
    assert (u.intent, u.day_offset, u.slot) == ("reattempt", day, slot)


@pytest.mark.parametrize("text", ["where is my shipment", "please don't return the shipment", "फोन बंद है", "दूसरे पते पर मत भेजो", "நாளை ஊர்ல இருப்பேன்", "कल मैं ऑफिस में रहूँगा", "रुको"])
def test_look_alikes_start_nothing(text):
    assert classify(text).intent in ("unclear", "keep_order", "no")


def test_an_outage_is_admitted_and_the_same_write_goes_through_later(api, fake):
    awb = pick(api, language="en")
    cid = chat(api, awb)
    say(api, cid, "deliver tomorrow evening")
    fake.forced = [500] * 20
    out = say(api, cid, "yes")
    fake.forced = []
    assert out["state"] == "HUMAN_HANDOFF" and out["outcome"] != "reattempt" and not writes(fake, awb)
    assert not re.search(r"\b(?:scheduled|booked|confirmed)\b", " ".join(out["replies"]), re.I), out["replies"]
    r = row(api, awb)
    assert (r["workflow"], r["writeback"]["status"]) == ("ESCALATED", "pending")
    with SessionLocal() as db:
        key = db.scalar(select(Action.idempotency_key))
        assert asyncio.run(convs.retry_pending_actions(db, make_client)) == 1
        assert asyncio.run(convs.retry_pending_actions(db, make_client)) == 0
        assert db.scalars(select(Action.idempotency_key)).all() == [key]
    assert writes(fake, awb) == {"reattempt": 1} and row(api, awb)["writeback"]["status"] == "succeeded"


def test_recovery_leaves_a_write_alone_that_is_still_on_its_way(api, fake):
    awb = pick(api, language="en")
    cid = chat(api, awb)
    say(api, cid, "deliver tomorrow evening")
    real, seen = fake.handler, []

    def slow(request):  # while the TMS is answering, the recovery job wakes up
        if request.url.path.endswith("/reattempt"):
            with SessionLocal() as db:
                seen.append([a.id for a in db.scalars(convs.recoverable())])
        return real(request)
    fake.handler = slow
    from app.services import tenants
    tenants.set_transport(fake.transport(), backoff_base=0.0)
    assert say(api, cid, "yes")["state"] == "RESOLVED" and seen == [[]]
    with SessionLocal() as db:  # a crash left one behind that was never sent
        a = db.scalar(select(Action))
        a.status, a.attempts, a.created_at = "pending", 0, a.created_at.replace(year=2020)
        db.commit()
        assert len(db.scalars(convs.recoverable()).all()) == 1


def test_one_server_error_is_retried_without_a_second_booking(api, fake):
    awb = pick(api, language="en")
    cid = chat(api, awb)
    say(api, cid, "deliver tomorrow evening")
    fake.forced = [500, 429]
    assert say(api, cid, "yes")["state"] == "RESOLVED"
    say(api, cid, "yes", "yes please, tomorrow evening")
    assert writes(fake, awb) == {"reattempt": 1}


def test_a_200_that_does_not_show_the_change_is_not_a_success(api, fake, monkeypatch):
    awb = pick(api, language="en")
    cid = chat(api, awb)
    say(api, cid, "deliver tomorrow evening")
    real = fake._write_view
    monkeypatch.setattr(fake, "_write_view", lambda s: {**real(s), "status": "NDR", "next_attempt": None})
    monkeypatch.setattr(fake, "_close", lambda a: fake.shipments[a].update(status="NDR", next_attempt=None))
    out = say(api, cid, "yes")
    assert out["state"] == "HUMAN_HANDOFF" and out["outcome"] != "reattempt"
    wb = row(api, awb)["writeback"]
    assert wb["status"] == "pending" and wb["error"].startswith("UNCONFIRMED")


def test_a_thin_answer_is_checked_against_the_shipment(api, fake, monkeypatch):
    awb = pick(api, language="en")
    cid = chat(api, awb)
    say(api, cid, "deliver tomorrow evening")
    monkeypatch.setattr(fake, "_write_view", lambda s: {"ok": True})
    assert say(api, cid, "yes")["state"] == "RESOLVED" and row(api, awb)["shipment_status"] == "REATTEMPT_SCHEDULED"


def test_confirmation_needs_the_very_change_that_was_asked_for():
    ask = {"date": "2026-12-26", "slot": "evening"}
    ok = {"status": "REATTEMPT_SCHEDULED", "next_attempt": ask}
    assert confirms("reattempt", ask, ok) and not confirms("reattempt", ask, {**ok, "next_attempt": {**ask, "slot": "morning"}})
    home = {"line1": "Flat 1", "pincode": "560038"}
    assert confirms("address_update", home, {"address": {"line1": " flat 1", "pincode": "560038"}})
    assert not confirms("address_update", home, {"address": {"line1": "Flat 2", "pincode": "560038"}})
    assert not any(confirms(a, ask, d) for a in ("reattempt", "prepaid", "rto", "opt_out") for d in (None, {}, [], {"status": "NDR"}))


def test_the_chat_is_one_simulation_per_ndr_and_nothing_operational(api, fake):
    awb = pick(api, language="en")
    cid = chat(api, awb)
    assert chat(api, awb) == cid  # opened again, not started again
    s = api.get("/api/workflow/summary").json()
    assert s["conversations"] == s["connected"] == {"operational": 0, "simulation": 1, "evaluation": 0}
    assert (s["shipments"], s["eligible"], sum(s["statuses"]["operational"].values()), s["statuses"]["simulation"]["AWAITING_RESPONSE"]) == (120, 119, 119, 1)
    assert api.get("/api/conversations", params={"scope": "operational"}).json()["total"] == api.get("/api/conversations", params={"scope": "evaluation"}).json()["total"] == 0
    assert api.get("/api/conversations", params={"scope": "simulation"}).json()["items"][0]["scope"] == "simulation"
    assert api.get("/api/metrics/overview", params={"scope": "operational"}).json()["conversations"] == 0
    assert api.get("/api/metrics/business").json()["real_world"] is False
    with SessionLocal() as db:
        assert db.scalar(select(func.count(NdrEvent.id))) == db.scalar(select(func.count(Shipment.id))) == 120
        assert db.scalars(select(Message.delivery_status)).all() == [None]  # nothing queued for WhatsApp


def test_who_and_what_cannot_be_simulated(api, fake, monkeypatch):
    awb = pick(api, language="en")
    url = f"/api/shipments/{awb}/simulation"
    assert api.post(url).status_code == 401
    assert api.post("/api/shipments/NOPE/simulation", headers=OPS).status_code == 404
    monkeypatch.setattr(get_settings(), "tms_base_url", "https://tms.dellivery.example")
    r = api.post(url, headers=OPS)
    assert r.status_code == 409 and "sandbox" in r.json()["detail"]
    monkeypatch.undo()
    monkeypatch.setattr(get_settings(), "tms_api_key", fake.api_key)
    assert api.post(f"/api/shipments/{awb}/conversation", headers=OPS).status_code == 200  # the desk talks to this customer
    assert api.post(url, headers=OPS).status_code == 409
    closed = pick(api, language="en")
    fake.shipments[closed]["status"] = "RTO_CONFIRMED"
    fake._close(closed)
    assert api.post(f"/api/shipments/{closed}/simulation", headers=OPS).status_code == 409
    with SessionLocal() as db:
        assert db.scalars(select(Conversation.source)).all() == ["live"]


def test_the_desk_can_take_a_simulated_chat_over(api, fake):
    awb = pick(api, language="en")
    cid = chat(api, awb)
    say(api, cid, "deliver tomorrow evening")
    api.post(f"/api/conversations/{cid}/takeover", json={}, headers=OPS)
    assert say(api, cid, "yes")["replies"] == [] and not writes(fake, awb)
    api.post(f"/api/conversations/{cid}/operator-message", json={"text": "Hello, this is the desk."}, headers=OPS)
    d = api.get(f"/api/conversations/{cid}").json()
    assert d["messages"][-1]["sender"] == "human" and d["scope"] == "simulation" and d["actions"] == []


def test_public_lists_mask_what_the_customer_wrote(api, fake):
    awb = pick(api, language="en")
    say(api, chat(api, awb), "Flat 12, Lake View Road, near SBI ATM, 560038, call me on 9876543210")
    text = api.get("/api/shipments", params={"search": awb}).text + api.get(f"/api/shipments/{awb}").text
    assert "9876543210" not in text and "Lake View" not in text


def test_the_export_has_eligibility_and_the_write_result(api, fake):
    awb = pick(api, language="en")
    say(api, chat(api, awb), "deliver tomorrow evening", "yes")
    head, line = api.get("/api/reports/shipments.csv", params={"search": awb}).text.strip().splitlines()
    r = dict(zip(head.split(","), line.split(",")))
    assert (r["eligible"], r["tms_writeback"], r["conversation_scope"], r["workflow"]) == ("no", "succeeded", "simulation", "RESOLVED")
