"""The four console workflows that write, over HTTP, on an isolated test database: takeover and hand
back, a simulated customer reply, a brand settings update, a simulated voice call. Each checks exactly
which rows change (every table counted before and after), that the change is reversible where it
should be, and that nothing is written to the TMS that was not confirmed."""
import pytest
from sqlalchemy import func, select

from app.core.config import get_settings
from app.database.session import Base, SessionLocal
from app.models.entities import Action, Brand, Conversation, Message, TimelineEvent, VoiceCall
from tests.conftest import OPS


def counts():
    db = SessionLocal()
    try:
        return {t.name: db.scalar(select(func.count()).select_from(t)) for t in Base.metadata.sorted_tables
                if t.name != "audit_log"}  # who did it: one entry per action, tested in test_staff_access.py
    finally:
        db.close()


def diff(a, b):
    return {k: b[k] - a[k] for k in a if b[k] != a[k]}


def tms_writes(fake):
    return {k: v for k, v in fake.write_counts.items() if k[1] != "_reserved"}


@pytest.fixture()
def conv(api, fake):
    ev = next(e for e in fake.ndrs.values() if e["reason_code"] == "CUSTOMER_NOT_REACHABLE"
              and fake.shipments[e["awb"]]["status"] == "NDR" and not fake.shipments[e["awb"]]["opted_out"])
    r = api.post("/api/shipments/" + ev["awb"] + "/conversation", headers=OPS)
    assert r.status_code == 200, r.text
    cid = r.json().get("conversation_id") or r.json().get("id")
    return cid, ev["awb"]


def timeline_kinds(cid):
    db = SessionLocal()
    try:
        return [e.kind for e in db.scalars(select(TimelineEvent).where(TimelineEvent.conversation_id == cid)
                                           .order_by(TimelineEvent.id))]
    finally:
        db.close()


# ------------------------------------------------------------------ 1. takeover and hand back
def test_takeover_desk_reply_and_hand_back_is_recorded_and_reversible(api, fake, conv):
    cid, awb = conv
    before, writes = counts(), tms_writes(fake)
    state0 = api.get(f"/api/conversations/{cid}", headers=OPS).json()["state"]
    assert api.post(f"/api/conversations/{cid}/takeover", headers=OPS).json()["mode"] == "human"
    blocked = api.post(f"/api/conversations/{cid}/operator-message", headers=OPS, json={"text": "We will refund you 100%"})
    assert blocked.status_code == 422
    ok = api.post(f"/api/conversations/{cid}/operator-message", headers=OPS, json={"text": "Hi, the NDR desk here."})
    assert ok.status_code == 200
    back = api.post(f"/api/conversations/{cid}/resume", headers=OPS).json()
    assert back["mode"] == "ai" and back["state"] == state0  # hand back restores the AI where it was
    d = diff(before, counts())
    assert d == {"messages": 1, "timeline_events": 3}  # one desk message; takeover, desk message, resume
    assert timeline_kinds(cid)[-3:] == ["HUMAN_TAKEOVER", "HUMAN_MESSAGE", "AI_RESUMED"]
    db = SessionLocal()
    texts = db.scalars(select(Message.text).where(Message.conversation_id == cid)).all()
    assert "Hi, the NDR desk here." in texts and not any("refund" in t for t in texts)  # the blocked one is not stored
    db.close()
    assert tms_writes(fake) == writes  # nothing reached the TMS


def test_takeover_twice_and_resume_twice_do_not_duplicate_records(api, fake, conv):
    cid, _ = conv
    api.post(f"/api/conversations/{cid}/takeover", headers=OPS)
    before = counts()
    api.post(f"/api/conversations/{cid}/takeover", headers=OPS)  # already with the desk
    after_take = counts()
    api.post(f"/api/conversations/{cid}/resume", headers=OPS)
    api.post(f"/api/conversations/{cid}/resume", headers=OPS)
    assert diff(before, after_take) in ({}, {"timeline_events": 1})
    assert api.get(f"/api/conversations/{cid}", headers=OPS).json()["mode"] == "ai"


def test_opted_out_customer_cannot_be_handed_back_to_the_ai(api, fake, conv):
    cid, _ = conv
    api.post(f"/api/conversations/{cid}/simulate/customer", headers=OPS, json={"text": "STOP"})
    api.post(f"/api/conversations/{cid}/takeover", headers=OPS)
    assert api.post(f"/api/conversations/{cid}/resume", headers=OPS).status_code == 409


# ------------------------------------------------------------------ 2. simulated customer reply
def test_simulated_customer_reply_runs_the_real_path_and_writes_only_after_yes(api, fake, conv):
    cid, awb = conv
    before = counts()
    r = api.post(f"/api/conversations/{cid}/simulate/customer", headers=OPS, json={"text": "tomorrow evening please"})
    assert r.status_code == 200 and r.json()["state"] == "AWAITING_CONFIRMATION"
    assert tms_writes(fake) == {}  # nothing before the customer confirms
    d = diff(before, counts())
    assert d.get("messages") == 2 and "actions" not in d  # the customer's text and the confirmation question
    r = api.post(f"/api/conversations/{cid}/simulate/customer", headers=OPS, json={"text": "yes"})
    assert r.json()["state"] == "RESOLVED" and r.json()["outcome"] == "reattempt"
    assert tms_writes(fake) == {(awb, "reattempt"): 1}
    r = api.post(f"/api/conversations/{cid}/simulate/customer", headers=OPS, json={"text": "yes"})  # repeated
    assert tms_writes(fake) == {(awb, "reattempt"): 1}  # never double-booked
    db = SessionLocal()
    assert db.scalar(select(func.count(Action.id)).where(Action.conversation_id == cid)) == 1
    db.close()


def test_simulated_reply_needs_the_token_and_a_known_conversation(api, fake, conv):
    cid, _ = conv
    assert api.post(f"/api/conversations/{cid}/simulate/customer", json={"text": "hi"}).status_code == 401
    assert api.post("/api/conversations/nope/simulate/customer", headers=OPS, json={"text": "hi"}).status_code == 404
    assert api.post(f"/api/conversations/{cid}/simulate/customer", headers=OPS, json={"text": ""}).status_code == 422


# ------------------------------------------------------------------ 3. brand settings
def test_brand_update_changes_only_that_brand_and_can_be_reverted_exactly(api, fake):
    brands = api.get("/api/brands").json()
    b = brands[0]
    original = {k: b[k] for k in ("tone", "supported_languages", "allowed_actions", "greeting", "signoff", "voice_calls_enabled")}
    others = {x["id"]: x for x in brands[1:]}
    before = counts()
    new = {**original, "tone": "formal" if original["tone"] != "formal" else "friendly", "greeting": "Namaste!",
           "allowed_actions": ["reattempt", "address_update"]}
    r = api.put(f"/api/brands/{b['id']}", headers=OPS, json=new)
    assert r.status_code == 200 and r.json()["tone"] == new["tone"] and r.json()["greeting"] == "Namaste!"
    assert diff(before, counts()) == {}  # an update, not new rows
    assert {x["id"]: x for x in api.get("/api/brands").json()[1:]} == others  # other brands untouched
    r = api.put(f"/api/brands/{b['id']}", headers=OPS, json=original)  # revert
    assert {k: r.json()[k] for k in original} == original


@pytest.mark.parametrize("bad,status", [
    ({"greeting": "Get a full refund today!"}, 422), ({"signoff": "Free delivery next time"}, 422),
    ({"tone": "angry"}, 422), ({"allowed_actions": ["refund"]}, 422), ({"supported_languages": []}, 422),
    ({"supported_languages": ["fr"]}, 422), ({"greeting": "Hello\x00"}, 422), ({"greeting": "x" * 201}, 422),
])
def test_invalid_brand_updates_change_nothing(api, fake, bad, status):
    b = api.get("/api/brands").json()[0]
    body = {k: b[k] for k in ("tone", "supported_languages", "allowed_actions", "greeting", "signoff", "voice_calls_enabled")}
    r = api.put(f"/api/brands/{b['id']}", headers=OPS, json={**body, **bad})
    assert r.status_code == status, r.text
    assert api.get("/api/brands").json()[0] == b  # unchanged, including updated_at


def test_brand_update_needs_the_token_and_a_known_brand(api, fake):
    b = api.get("/api/brands").json()[0]
    body = {k: b[k] for k in ("tone", "supported_languages", "allowed_actions", "greeting", "signoff")}
    assert api.put(f"/api/brands/{b['id']}", json=body).status_code == 401
    assert api.put("/api/brands/999999", headers=OPS, json=body).status_code == 404


def test_brand_disallowing_an_action_takes_effect_in_the_next_conversation(api, fake):
    from app.models.entities import Shipment
    b = api.get("/api/brands").json()
    db = SessionLocal()
    ev = next(e for e in fake.ndrs.values() if e["reason_code"] == "COD_NOT_READY"
              and fake.shipments[e["awb"]]["status"] == "NDR" and not fake.shipments[e["awb"]]["opted_out"])
    brand = next(x for x in b if x["name"] == ev["brand"])
    api.put(f"/api/brands/{brand['id']}", headers=OPS, json={**{k: brand[k] for k in ("tone", "supported_languages", "greeting", "signoff", "voice_calls_enabled")},
                                                             "allowed_actions": ["reattempt", "address_update", "rto"]})
    cid = api.post("/api/shipments/" + ev["awb"] + "/conversation", headers=OPS).json()
    cid = cid.get("conversation_id") or cid.get("id")
    api.post(f"/api/conversations/{cid}/simulate/customer", headers=OPS, json={"text": "I want to pay online"})
    api.post(f"/api/conversations/{cid}/simulate/customer", headers=OPS, json={"text": "yes"})
    assert fake.write_counts.get((ev["awb"], "payment-mode"), 0) == 0  # prepaid not offered for this brand
    db.close()


# ------------------------------------------------------------------ 4. simulated voice call
def test_simulated_call_is_recorded_never_placed_and_capped_at_two(api, fake, conv, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "voice_provider", "simulated")
    monkeypatch.setattr(s, "voice_quiet_start_hour", 24)
    monkeypatch.setattr(s, "voice_quiet_end_hour", 0)
    cid, _ = conv
    before, writes = counts(), tms_writes(fake)
    r1 = api.post(f"/api/conversations/{cid}/voice-call", headers=OPS).json()
    r2 = api.post(f"/api/conversations/{cid}/voice-call", headers=OPS).json()
    r3 = api.post(f"/api/conversations/{cid}/voice-call", headers=OPS)
    assert r1["status"] == r2["status"] == "simulated" and r1["placed"] is False and r2["placed"] is False
    assert r1["provider"] == "simulated"
    assert r3.status_code == 409 and "Attempt limit" in r3.json()["detail"]
    d = diff(before, counts())
    assert d == {"voice_calls": 2, "timeline_events": 2}
    db = SessionLocal()
    calls = db.scalars(select(VoiceCall).where(VoiceCall.conversation_id == cid)).all()
    assert [c.attempt for c in calls] == [1, 2] and all(c.external_id is None for c in calls)  # nothing dialled
    labels = db.scalars(select(TimelineEvent.api_result).where(TimelineEvent.conversation_id == cid,
                                                               TimelineEvent.kind.like("VOICE_CALL%"))).all()
    assert labels == ["simulated: no call placed"] * 2
    db.close()
    assert tms_writes(fake) == writes


def test_voice_call_is_refused_when_voice_is_off(api, fake, conv, monkeypatch):
    monkeypatch.setattr(get_settings(), "voice_provider", "none")
    cid, _ = conv
    before = counts()
    r = api.post(f"/api/conversations/{cid}/voice-call", headers=OPS)
    assert r.status_code == 400 and diff(before, counts()) == {}


def test_desk_texts_with_control_characters_are_refused_cleanly(api, fake, conv):
    cid, _ = conv
    api.post(f"/api/conversations/{cid}/takeover", headers=OPS)
    for path in ("operator-message", "simulate/customer"):
        r = api.post(f"/api/conversations/{cid}/{path}", headers=OPS, json={"text": "hello\x00world"})
        assert r.status_code == 422, (path, r.status_code)


def test_no_write_workflow_touches_another_conversation(api, fake, conv):
    cid, _ = conv
    db = SessionLocal()
    others_before = {c.id: (c.state, c.mode, c.outcome) for c in db.scalars(select(Conversation).where(Conversation.id != cid))}
    db.close()
    api.post(f"/api/conversations/{cid}/takeover", headers=OPS)
    api.post(f"/api/conversations/{cid}/operator-message", headers=OPS, json={"text": "Checking your delivery."})
    api.post(f"/api/conversations/{cid}/resume", headers=OPS)
    api.post(f"/api/conversations/{cid}/simulate/customer", headers=OPS, json={"text": "tomorrow morning"})
    db = SessionLocal()
    after = {c.id: (c.state, c.mode, c.outcome) for c in db.scalars(select(Conversation).where(Conversation.id != cid))}
    db.close()
    assert after == others_before


def test_customer_text_with_control_characters_is_cleaned_not_refused(api, fake, conv):
    """A customer's message must never fail: control characters are dropped, the words are kept."""
    ev = next(e for e in fake.ndrs.values() if e["reason_code"] == "CUSTOMER_NOT_REACHABLE" and e["awb"] != conv[1]
              and fake.shipments[e["awb"]]["status"] == "NDR" and not fake.shipments[e["awb"]]["opted_out"])
    r = api.post("/api/eval/conversations", json={"awb": ev["awb"], "tms_api_key": "tms_fake_key"})
    eid = r.json()["conversation_id"]
    r = api.post(f"/api/eval/conversations/{eid}/messages", json={"messages": [{"text": "tomorrow\x00 evening\x07"}]})
    assert r.status_code == 200 and r.json()["state"] == "AWAITING_CONFIRMATION"
    db = SessionLocal()
    stored = db.scalars(select(Message.text).where(Message.conversation_id == eid.split(".")[0], Message.direction == "inbound")).all()
    db.close()
    assert stored == ["tomorrow evening"]


def test_desk_address_with_control_characters_is_refused_before_the_tms(api, fake, conv):
    cid, awb = conv
    r = api.post(f"/api/conversations/{cid}/actions", headers=OPS, json={"action": "address_update", "payload": {
        "line1": "12 MG Road\x00", "landmark": "", "city": "Pune", "pincode": "411001"}})
    assert r.status_code == 422 and fake.write_counts.get((awb, "address"), 0) == 0


@pytest.mark.parametrize("source", ["live", "simulator", "whatsapp"])
def test_eval_api_cannot_speak_for_a_desk_conversation(api, fake, conv, source):
    """Security: conversation ids are visible in the read-only console. The evaluation API must not accept
    them, or anyone could post as a real customer and trigger a TMS write such as an RTO."""
    cid, awb = conv
    db = SessionLocal()
    db.get(Conversation, cid).source = source
    db.commit()
    db.close()
    assert api.get("/api/conversations").json()["items"][0]["id"]  # ids are listed without a token
    before = counts()
    for text in ("I never ordered this", "yes"):
        r = api.post(f"/api/eval/conversations/{cid}/messages", json={"messages": [{"text": text}]})
        assert r.status_code == 404 and r.json()["detail"] == "Unknown conversation"
    assert diff(before, counts()) == {} and tms_writes(fake) == {}
    r = api.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": "tms_fake_key"})  # nor by starting again
    assert r.status_code == 409 and "NDR desk" in r.json()["detail"]


def test_the_production_execution_plan_step_by_step(api, fake, monkeypatch):
    """docs/PRODUCTION_PLAN.md, run on an isolated database: every step's exact row changes, the brand
    restored, and no TMS write apart from creating the one sandbox NDR."""
    s = get_settings()
    monkeypatch.setattr(s, "voice_provider", "simulated")
    monkeypatch.setattr(s, "voice_quiet_start_hour", 24)
    monkeypatch.setattr(s, "voice_quiet_end_hour", 0)
    steps = {}
    c0 = counts()
    r = api.post("/api/sandbox/ndr", headers=OPS, json={"reason_code": "CUSTOMER_NOT_REACHABLE", "language": "en", "customer_name": "Pilot Check", "channel": "web"})
    assert r.status_code == 200, r.text
    cid = r.json()["conversation_id"]
    c1 = counts(); steps["0 create sandbox NDR"] = diff(c0, c1)
    api.post(f"/api/conversations/{cid}/takeover", headers=OPS)
    refused = api.post(f"/api/conversations/{cid}/operator-message", headers=OPS, json={"text": "We will give you a 10% discount"})
    assert refused.status_code == 422  # the browser run tries this first: blocked, nothing sent
    api.post(f"/api/conversations/{cid}/operator-message", headers=OPS, json={"text": "Hello, this is the NDR desk checking the console."})
    assert api.post(f"/api/conversations/{cid}/resume", headers=OPS).json()["mode"] == "ai"
    c2 = counts(); steps["1 takeover, desk reply, hand back"] = diff(c1, c2)
    writes_before = tms_writes(fake)
    assert api.post(f"/api/conversations/{cid}/simulate/customer", headers=OPS, json={"text": "tomorrow evening"}).json()["state"] == "AWAITING_CONFIRMATION"
    c3 = counts(); steps["2 simulated customer reply"] = diff(c2, c3)
    assert tms_writes(fake) == writes_before  # no "yes": nothing booked
    b = next(x for x in api.get("/api/brands").json() if x["name"] == "Bewakoof")
    keep = {k: b[k] for k in ("tone", "supported_languages", "allowed_actions", "greeting", "signoff", "voice_calls_enabled")}
    assert api.put(f"/api/brands/{b['id']}", headers=OPS, json={**keep, "greeting": "Pilot check"}).json()["greeting"] == "Pilot check"
    restored = api.put(f"/api/brands/{b['id']}", headers=OPS, json=keep).json()
    assert {k: restored[k] for k in keep} == keep
    c4 = counts(); steps["3 brand update and revert"] = diff(c3, c4)
    for _ in range(2):  # the browser run clicks twice, then once more to see the limit
        call = api.post(f"/api/conversations/{cid}/voice-call", headers=OPS).json()
        assert call["status"] == "simulated" and call["placed"] is False
    assert api.post(f"/api/conversations/{cid}/voice-call", headers=OPS).status_code == 409
    c5 = counts(); steps["4 simulated call"] = diff(c4, c5)
    state_before_desk = api.get(f"/api/conversations/{cid}", headers=OPS).json()["state"]
    assert api.post(f"/api/conversations/{cid}/takeover", headers=OPS).json()["mode"] == "human"
    steps["5 leave with the desk"] = diff(c5, counts())
    from app.services import jobs
    import asyncio
    db = SessionLocal()
    conv = db.get(Conversation, cid)
    six_h = __import__("datetime").timedelta(hours=6)
    conv.last_agent_at, conv.last_customer_at = conv.last_agent_at - six_h, conv.last_customer_at - six_h  # 6 h ago
    db.commit()
    before_jobs = counts()
    assert asyncio.run(jobs.follow_up_silent_customers()) == 0
    assert diff(before_jobs, counts()) == {}  # desk-owned: the background job adds nothing
    conv = db.get(Conversation, cid)
    conv.mode, conv.state = "ai", state_before_desk  # control: without step 5 the same job would act on it
    db.commit(); db.close()
    assert asyncio.run(jobs.follow_up_silent_customers()) == 1
    assert steps == {
        # api_logs: one row per TMS call (create + read back); more if the sandbox needs retries
        "0 create sandbox NDR": {"api_logs": 2, "customers": 1, "shipments": 1, "ndr_events": 1, "conversations": 1, "messages": 1, "timeline_events": 1},
        "1 takeover, desk reply, hand back": {"messages": 1, "timeline_events": 3},
        "2 simulated customer reply": {"messages": 2, "timeline_events": 1},
        "3 brand update and revert": {},  # an update in place, restored to the original values
        "4 simulated call": {"voice_calls": 2, "timeline_events": 2},  # the third request adds nothing
        "5 leave with the desk": {"timeline_events": 1},
    }
    print("PLAN-DIFFS", steps)


def test_an_evaluator_conversation_cannot_be_driven_with_the_id_the_console_shows(api, fake):
    """The messages call has no key (challenge contract), so the id it takes is the credential. The console
    lists every conversation id without a token, so a listed id must not be enough: anyone could otherwise
    post into another evaluator's conversation and trigger writes on that evaluator's TMS tenant."""
    ev = next(e for e in fake.ndrs.values() if e["reason_code"] == "CUSTOMER_NOT_REACHABLE"
              and fake.shipments[e["awb"]]["status"] == "NDR" and not fake.shipments[e["awb"]]["opted_out"])
    eid = api.post("/api/eval/conversations", json={"awb": ev["awb"], "tms_api_key": "tms_fake_key"}).json()["conversation_id"]
    plain, secret = eid.split(".")
    listed = [c["id"] for c in api.get("/api/conversations").json()["items"]]
    assert plain in listed and eid not in listed  # the console shows only the plain id
    for who in ({}, OPS):  # what an anonymous visitor and the desk can read never contains the secret
        assert secret not in api.get("/api/conversations", headers=who).text
        assert secret not in api.get(f"/api/conversations/{plain}", headers=who).text
        assert secret not in api.get("/api/reports/conversations.csv", headers=who).text
    before = counts()
    for forged in (plain, f"{plain}.{'0' * 32}", f"{plain}.", f".{secret}", f"{plain}.{secret[:-1]}"):
        for text in ("I never ordered this", "yes"):
            r = api.post(f"/api/eval/conversations/{forged}/messages", json={"messages": [{"text": text}]})
            assert r.status_code == 404 and r.json()["detail"] == "Unknown conversation"
    assert diff(before, counts()) == {} and tms_writes(fake) == {}
    r = api.post(f"/api/eval/conversations/{eid}/messages", json={"messages": [{"text": "tomorrow evening"}]})
    assert r.status_code == 200 and r.json()["conversation_id"] == eid  # the real id keeps working
    again = api.post("/api/eval/conversations", json={"awb": ev["awb"], "tms_api_key": "tms_fake_key"}).json()
    assert again["conversation_id"] == eid  # starting again returns the same id


def test_a_rejected_tms_key_leaves_no_tenant_behind(api, fake):
    """Made-up keys must not grow the database: the TMS rejects them, and no tenant row (holding the key,
    encrypted) is kept. A real key still creates its tenant, and a known tenant is never removed."""
    before = counts()
    for i in range(5):
        r = api.post("/api/eval/conversations", json={"awb": "DLVSX", "tms_api_key": f"tms_wrong_key_{i:030d}"})
        assert r.status_code == 401
    d = diff(before, counts())
    assert "tenants" not in d and set(d) <= {"api_logs"}  # only the audit line of each rejected call
    ev = next(e for e in fake.ndrs.values() if fake.shipments[e["awb"]]["status"] == "NDR" and not fake.shipments[e["awb"]]["opted_out"])
    assert api.post("/api/eval/conversations", json={"awb": ev["awb"], "tms_api_key": "tms_fake_key"}).status_code == 200
    tenants = counts()["tenants"]
    assert api.post("/api/eval/conversations", json={"awb": "DLVS-NONE", "tms_api_key": "tms_fake_key"}).status_code == 404
    assert counts()["tenants"] == tenants  # a known key's tenant stays, whatever the request
