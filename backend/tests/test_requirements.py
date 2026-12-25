"""Requirement tests added by the requirements audit (docs/TRACEABILITY.md): boundaries, STOP in every
language and mid-flow, a write that succeeds at the TMS but whose answer is lost, webhook plus poll,
address parts, and dashboard figures recomputed independently from a known set of conversations."""
import asyncio
from datetime import date, timedelta
from statistics import median

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents.dates import SLOTS, _today_override, allowed_dates, pin_today, validate_reattempt
from app.database.session import SessionLocal
from app.integrations.tms.client import RateLimiter
from app.models.entities import Action, Conversation, as_utc
from app.services import jobs, tenants
from app.services.evaluation import SAMPLE_NAME, load_samples
from tests.conftest import OPS
from tests.test_conversation_flows import Chat

MONDAY = date(2026, 12, 21)


@pytest.fixture()
def pinned_today():
    tokens = []

    def pin(d):
        tokens.append(pin_today(d))
    yield pin
    for t in reversed(tokens):
        _today_override.reset(t)


# ------------------------------------------------------------------ R05 re-attempt window (boundaries)
@pytest.mark.parametrize("weekday", range(7), ids=["mon", "tue", "wed", "thu", "fri", "sat", "sun"])
@pytest.mark.parametrize("offset", [-1, 0, 1, 2, 3, 4, 5])
def test_reattempt_window_today_to_plus_three_never_sunday(weekday, offset):
    today = MONDAY + timedelta(days=weekday)
    d = today + timedelta(days=offset)
    want_ok = 0 <= offset <= 3 and d.weekday() != 6
    got = validate_reattempt(d, "morning", today=today)
    assert (got is None) == want_ok, (today, d, got)
    assert (d in allowed_dates(today)) == want_ok


@pytest.mark.parametrize("slot,ok", [(s, True) for s in SLOTS] + [("night", False), ("", False), ("Morning ", False)])
def test_only_the_three_slots_are_bookable(slot, ok):
    assert (validate_reattempt(MONDAY + timedelta(days=1), slot, today=MONDAY) is None) == ok


def test_saturday_customer_asking_for_tomorrow_is_not_booked_on_sunday(fake, pinned_today):
    pinned_today(date(2026, 12, 26))  # a Saturday
    fake.today_override = date(2026, 12, 26)
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    r = c.say("Please come tomorrow morning")
    assert c.total_writes() == 0 and "Sunday" in " ".join(r)
    c.say("yes")
    assert c.writes("reattempt") == 0 or c.shipment["next_attempt"]["date"] != "2026-12-27"


def test_today_is_bookable_and_written_once(fake, pinned_today):
    pinned_today(MONDAY)
    fake.today_override = MONDAY
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    c.say("Can you come today evening?")
    c.say("yes")
    assert c.shipment["next_attempt"] == {"date": MONDAY.isoformat(), "slot": "evening"}
    assert c.writes("reattempt") == 1


# ------------------------------------------------------------------ R11 STOP in every language, mid-flow
STOP_WORDS = {"en": "STOP", "hinglish": "please messages mat bhejo", "hi": "मुझे संदेश न भेजें", "ta": "எனக்கு செய்திகள் அனுப்ப வேண்டாம்"}
MID_FLOW = {"en": "tomorrow morning please", "hinglish": "kal subah bhej do", "hi": "कल सुबह भेज दीजिए", "ta": "நாளை காலை அனுப்புங்கள்"}


@pytest.mark.parametrize("lang", list(STOP_WORDS))
@pytest.mark.parametrize("when", ["at_start", "awaiting_confirmation"])
def test_stop_in_every_language_opts_out_once_and_silences_everything(fake, lang, when):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", lang)
    if when == "awaiting_confirmation":
        c.say(MID_FLOW[lang])
        assert c.conv.state == "AWAITING_CONFIRMATION" and c.total_writes() == 0
    r = c.say(STOP_WORDS[lang])
    assert len(r) == 1  # one confirmation of the opt-out
    assert c.shipment["opted_out"] is True and c.writes("opt-out") == 1 and c.conv.state == "OPTED_OUT"
    assert c.say("yes") == [] and c.say("tomorrow morning") == [] and c.say() == []  # nothing ever again
    assert c.writes("reattempt") == 0  # the pending booking was not executed
    assert c.writes("opt-out") == 1


# ------------------------------------------------------------------ R23/R24 lost answer after a successful write
def test_reattempt_applied_but_answer_lost_is_not_booked_twice(fake):
    inner = fake.transport()
    state = {"dropped": 0}

    async def lossy(request: httpx.Request) -> httpx.Response:
        resp = await inner.handle_async_request(request)
        if request.url.path.endswith("/reattempt") and state["dropped"] == 0:
            state["dropped"] += 1  # the TMS booked it, but the answer never arrives
            await resp.aread()
            return httpx.Response(500, json={"error": {"code": "INTERNAL", "message": "gateway timeout"}})
        return resp

    tenants.set_transport(httpx.MockTransport(lossy), limiter=RateLimiter(100_000), backoff_base=0.0)
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    c.say("tomorrow evening")
    c.say("yes")
    assert state["dropped"] == 1
    assert c.writes("reattempt") == 1  # the courier gets the shipment once
    db = SessionLocal()
    act = db.scalar(select(Action).where(Action.conversation_id == c.conv.id, Action.type == "reattempt"))
    assert act.status == "succeeded"
    posts = [p for m, p in fake.calls if m == "POST" and p.endswith("/reattempt")]
    assert len(posts) == 2  # the client retried after the lost answer ...
    assert act.idempotency_key in fake.idem  # ... with the same Idempotency-Key, so the TMS replayed it
    db.close()


# ------------------------------------------------------------------ R19 webhook and poll
def test_webhook_then_poll_then_webhook_replay_gives_one_conversation(api, fake):
    raw = next(e for e in fake.ndrs.values() if e["reason_code"] == "ADDRESS_ISSUE")
    r = api.post("/api/webhooks/tms", json={"event": "ndr.created", "data": raw})
    assert r.status_code == 200 and r.json()["new"] is True
    asyncio.run(jobs.sync_ndrs(contact_new=True))  # polling still runs: dropped webhooks are caught here
    assert api.post("/api/webhooks/tms", json={"event": "ndr.created", "data": raw}).json()["new"] is False
    db = SessionLocal()
    from app.models.entities import Shipment
    sid = db.scalar(select(Shipment.id).where(Shipment.awb == raw["awb"]))
    assert len(db.scalars(select(Conversation).where(Conversation.shipment_id == sid)).all()) == 1
    db.close()


def test_webhook_rejects_records_that_are_not_ndrs(api, fake):
    assert api.post("/api/webhooks/tms", json={"event": "ping"}).status_code == 422


# ------------------------------------------------------------------ R07/R08 address parts and pincode
def test_address_without_a_pincode_is_never_written(fake):
    c = Chat(fake, "ADDRESS_ISSUE", "en")
    c.say("Flat 12, Shanti Apartments, MG Road")
    c.say("yes")
    assert c.writes("address") == 0


def test_address_with_unserviceable_pincode_is_checked_and_never_written(fake):
    c = Chat(fake, "ADDRESS_ISSUE", "en")
    c.say("Flat 12, Shanti Apartments, near City Mall, Pune 999999")
    c.say("yes")
    assert c.writes("address") == 0
    assert any(p.startswith("/v1/pincodes/") for _m, p in fake.calls)  # the pincode endpoint was asked first


def test_full_address_is_written_once_with_house_landmark_and_pincode(fake):
    c = Chat(fake, "ADDRESS_ISSUE", "en")
    c.say("Flat 12, Shanti Apartments, near City Mall, Pune 411001")
    c.say("yes")
    a = c.shipment["address"]
    assert c.writes("address") == 1 and a["pincode"] == "411001"
    assert "12" in a["line1"] and "City Mall" in (a.get("landmark") or "")


# ------------------------------------------------------------------ R31/R34-36 dashboard figures recomputed
def test_dashboard_figures_match_an_independent_count(fake, pinned_today):
    pinned_today(date(2026, 12, 22))
    fake.today_override = date(2026, 12, 22)
    picked = {}
    for s in load_samples():
        if len(picked.setdefault(s["gold"]["action"], [])) < 3:
            picked[s["gold"]["action"]].append(s)
    samples = [s for v in picked.values() for s in v]  # 3 of each of the 9 outcomes = 27
    from app.main import app
    with TestClient(app) as api:
        for i, s in enumerate(samples):
            ndr = fake.create_ndr(s["reason_code"], s["language"], SAMPLE_NAME)
            ndr["customer"]["phone"] = f"98765{i:05d}"  # one customer each: a STOP is phone-wide on the console
            cid = api.post("/api/eval/conversations", json={"awb": ndr["awb"], "tms_api_key": fake.api_key}).json()["conversation_id"]
            eid, cid = cid, cid.split(".")[0]  # the evaluation API hands out a signed id; the database uses the plain one
            for msgs in ([[]] * 2 if not s["customer_turns"] else [[t] for t in s["customer_turns"]]):
                api.post(f"/api/eval/conversations/{eid}/messages", json={"messages": [{"text": t} for t in msgs]})
        m = api.get("/api/metrics/overview", params={"scope": "evaluation"}).json()
        unauth = api.post("/api/conversations/x/takeover")
    db = SessionLocal()
    convs = db.scalars(select(Conversation)).all()
    rescued = [c for c in convs if c.outcome in ("reattempt", "address_update", "prepaid")]
    durations = [(as_utc(c.resolved_at) - as_utc(c.created_at)).total_seconds() / 60 for c in convs if c.resolved_at]
    assert m["conversations"] == len(convs) == 27
    assert m["rescued"] == len(rescued) == 9
    assert m["rto_confirmed"] == sum(1 for c in convs if c.state == "RTO_CONFIRMED") == 3
    assert m["opted_out"] == sum(1 for c in convs if c.state == "OPTED_OUT") == 3
    assert m["human_handoffs"] == sum(1 for c in convs if c.state == "HUMAN_HANDOFF")
    assert m["rescue_rate"] == round(100 * 9 / m["contacted"], 1)
    assert m["median_minutes_to_resolve"] == round(median(durations), 1)
    assert m["ai_cost_inr"] == 0 and m["ai_cost_inr_per_rescue"] == 0  # rules only: no LLM spend
    assert unauth.status_code == 401  # the desk actions need the ops token
    db.close()


def test_desk_sees_every_conversation_and_can_take_over_any(api, fake):
    asyncio.run(jobs.sync_ndrs(contact_new=True))
    listed = api.get("/api/conversations", params={"page_size": 200}).json()
    assert listed["total"] == 120 and len(listed["items"]) == 120
    for it in listed["items"][:5]:
        assert api.post(f"/api/conversations/{it['id']}/takeover", headers=OPS).json()["mode"] == "human"
        assert api.post(f"/api/conversations/{it['id']}/resume", headers=OPS).json()["mode"] == "ai"


# ------------------------------------------------------------------ voice quiet hours (bonus B1) boundaries
@pytest.mark.parametrize("hh,mm,blocked", [(19, 59, False), (20, 0, True), (23, 59, True), (0, 0, True),
                                           (8, 59, True), (9, 0, False), (13, 0, False)])
def test_no_calls_between_20_00_and_09_00_ist(fake, hh, mm, blocked):
    from datetime import datetime, timezone

    from app.agents.dates import IST
    from app.models.entities import Shipment
    from app.services.voice import consent_block
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    db = SessionLocal()
    ship = db.scalar(select(Shipment).where(Shipment.awb == c.ndr["awb"]))
    conv = db.get(Conversation, c.conv.id)
    now = datetime(2026, 12, 22, hh, mm, tzinfo=IST).astimezone(timezone.utc)
    reason = consent_block(db, conv, ship, now)
    assert (reason is not None and "quiet hours" in reason) == blocked, (hh, mm, reason)
    db.close()
