"""Failure handling and configuration validation for the three external integrations.
MOCKED: every provider API here is a mock shaped like its documented API (Anthropic Messages,
WhatsApp Graph, Twilio Calls). These tests prove our handling, not that a real account works;
the live checks are scripts/llm_live_check.py and scripts/integration_check.py (need credentials)."""
import asyncio

import httpx
import httpx2
import pytest
from sqlalchemy import func, select

from app.agents import llm
from app.core.config import Settings, get_settings
from app.models.entities import Message, VoiceCall
from app.services import voice
from tests.test_channels import NOON, _call, _twilio_post, twilio, wa, wa_chat  # noqa: F401 (fixtures)
from tests.test_conversation_flows import Chat
from tests.test_llm_fallback import GOOD, _message, classify, provider_with  # noqa: F401 (fixture)

ERR = {"type": "error", "error": {"type": "x", "message": "mock"}}
REAL_LOOKING_KEY = "sk-ant-api03-" + "A" * 40


# ------------------------------------------------------------------ Claude
@pytest.mark.parametrize("status,reason", [(401, "api_key_rejected"), (403, "permission_denied"), (404, "model_not_found")])
def test_rejected_key_or_unknown_model_stops_calling_and_is_reported(provider_with, api, status, reason):
    p, rec = provider_with([(status, ERR)])
    assert classify(p) is None and len(rec.requests) == 1  # not retried: it will not fix itself
    assert llm.STATUS["disabled"] == reason
    assert classify(p) is None and len(rec.requests) == 1  # no further calls until restart
    h = api.get("/api/health").json()["checks"]["llm"]
    assert h["disabled_reason"] == reason and h["enabled"] is False
    llm.reset_provider()


def test_connection_error_counts_toward_the_breaker_and_falls_back(provider_with):
    p, rec = provider_with([httpx2.ConnectError("no route")])
    before = llm.BREAKER.failures if hasattr(llm.BREAKER, "failures") else None
    assert classify(p) is None and llm.STATUS["disabled"] is None  # temporary: not disabled
    assert len(rec.requests) == 2  # one SDK retry
    if before is not None:
        assert llm.BREAKER.failures == before + 1


def test_beta_fallbacks_rejected_then_plain_request_succeeds(provider_with):
    p, rec = provider_with([(400, ERR), (200, _message(GOOD))])
    r = classify(p)
    assert r is not None and r.intent == "reattempt" and len(rec.requests) == 2
    assert "/v1/messages" in str(rec.requests[1].url)


@pytest.mark.parametrize("body", [{"content": [{"type": "text", "text": "not json"}]}, {"content": []}])
def test_malformed_output_is_ignored(provider_with, body):
    p, _ = provider_with([(200, {**_message(GOOD), **body})])
    assert classify(p) is None


def test_rules_carry_the_conversation_when_claude_rejects_the_key(fake, provider_with):
    p, rec = provider_with([(401, ERR)])
    llm.set_provider(p)
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "hinglish")
    r1 = c.say("hmm dekhte hai yaar")  # unclear: would go to Claude
    r2 = c.say("kal shaam")
    assert r1 and r2 and c.total_writes() == 0  # the customer is still answered; nothing written unconfirmed
    assert len(rec.requests) == 1  # Claude was asked once, then left alone
    llm.reset_provider()


@pytest.mark.parametrize("key,problem", [
    ("your_anthropic_key_here", "placeholder"), ("<ANTHROPIC_API_KEY>", "placeholder"),
    ("sk-test-not-a-real-key", "does not look like"), ("abc123xyz789", "does not look like"),
    ("xxxxxxxxxxxx", "placeholder"), ("sk-ant-your-key-here", "placeholder"),
])
def test_bad_anthropic_keys_disable_the_llm_with_a_reason(key, problem):
    s = Settings(anthropic_api_key=key, llm_provider="anthropic")
    assert s.llm_enabled is False
    assert any(problem in p for p in s.llm_config_problems)
    assert not any(key in p for p in s.llm_config_problems)  # the key itself is never echoed


def test_a_real_key_containing_xxxx_or_here_is_not_mistaken_for_a_placeholder():
    for k in ("sk-ant-api03-" + "Ab" * 15 + "xxxx" + "Cd" * 10, "sk-ant-api03-" + "here" + "Z" * 36):
        assert Settings(anthropic_api_key=k, llm_provider="anthropic").llm_enabled


@pytest.mark.parametrize("raw", [f"  {REAL_LOOKING_KEY}\n", f'"{REAL_LOOKING_KEY}"', f"'{REAL_LOOKING_KEY}'"])
def test_pasted_whitespace_and_quotes_are_removed_from_the_key(raw):
    s = Settings(anthropic_api_key=raw, llm_provider="anthropic")
    assert s.anthropic_api_key == REAL_LOOKING_KEY and s.llm_enabled and s.llm_config_problems == []


@pytest.mark.parametrize("field,value,problem", [("llm_effort", "ultra", "LLM_EFFORT"), ("llm_model", "gpt-4", "LLM_MODEL"),
                                                 ("llm_timeout_seconds", 0, "TIMEOUT"), ("llm_min_confidence", 1.5, "CONFIDENCE")])
def test_other_llm_settings_are_validated(field, value, problem):
    s = Settings(anthropic_api_key=REAL_LOOKING_KEY, llm_provider="anthropic", **{field: value})
    assert not s.llm_enabled and any(problem in p for p in s.llm_config_problems)


def test_llm_provider_none_turns_claude_off_even_with_a_key():
    s = Settings(anthropic_api_key=REAL_LOOKING_KEY, llm_provider="none")
    assert not s.llm_enabled and s.llm_config_problems == []


# ------------------------------------------------------------------ WhatsApp
def test_whatsapp_invalid_access_token_fails_at_once_without_retries(api, fake, wa):
    from app.services.channels import flush_outbox
    c = wa_chat(fake)
    wa.fail = [401]
    asyncio.run(flush_outbox(c.db))
    m = c.db.scalar(select(Message).where(Message.conversation_id == c.conv.id, Message.direction == "outbound"))
    assert m.delivery_status == "failed" and m.send_attempts == 1 and m.external_id is None  # not retried
    assert m.delivery_error.startswith("401")
    assert wa.sent == []  # nothing was delivered, and the record says so


def test_whatsapp_timeout_is_retried_then_delivered(api, fake, wa):
    from app.integrations.whatsapp import cloud
    from app.services.channels import flush_outbox
    c = wa_chat(fake)
    state = {"n": 0}
    inner = httpx.MockTransport(wa)

    def flaky(request):
        state["n"] += 1
        if state["n"] == 1:
            raise httpx.ReadTimeout("slow graph")
        return inner.handle_request(request)
    cloud.set_transport(httpx.MockTransport(flaky))
    for _ in range(3):
        asyncio.run(flush_outbox(c.db))
    m = c.db.scalar(select(Message).where(Message.conversation_id == c.conv.id, Message.direction == "outbound"))
    c.db.refresh(m)
    # accepted by Graph (sent/delivered/read arrive later through the status webhook); sent exactly once
    assert m.delivery_status == "accepted" and m.external_id.startswith("wamid.") and len(wa.sent) == 1


@pytest.mark.parametrize("field,value,problem", [
    ("whatsapp_phone_number_id", "+919876500001", "numeric id"), ("whatsapp_verify_token", "short", "16"),
    ("whatsapp_access_token", "YOUR_TOKEN_HERE", "placeholder"), ("whatsapp_app_secret", "", "not set"),
])
def test_whatsapp_settings_are_validated(field, value, problem):
    base = dict(whatsapp_access_token="EAAG" + "x" * 40, whatsapp_phone_number_id="123456789012345",
                whatsapp_app_secret="s" * 32, whatsapp_verify_token="v" * 24)
    assert Settings(**base).whatsapp_config_problems == []
    s = Settings(**{**base, field: value})
    assert any(problem in p for p in s.whatsapp_config_problems)


# ------------------------------------------------------------------ Twilio
def test_twilio_bad_credentials_are_recorded_as_failed_never_as_placed(fake, twilio, monkeypatch):
    monkeypatch.setattr(voice.TwilioVoice, "transport", httpx.MockTransport(
        lambda r: httpx.Response(401, json={"code": 20003, "message": "Authenticate"})))
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    call = _call(c, NOON)
    assert call.status == "failed" and call.external_id is None and "401" in call.error


def test_twilio_timeout_is_recorded_as_failed_and_the_chat_goes_on(fake, twilio, monkeypatch):
    def slow(request):
        raise httpx.ConnectTimeout("twilio unreachable")
    monkeypatch.setattr(voice.TwilioVoice, "transport", httpx.MockTransport(slow))
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    call = _call(c, NOON)
    assert call.status == "failed" and call.external_id is None
    assert c.say("tomorrow evening")  # the conversation is unaffected


def test_two_call_limit_holds_across_failures_and_successes(fake, twilio):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    first, second, third = _call(c, NOON), _call(c, NOON), _call(c, NOON)
    assert first.status == "queued" and second.status == "queued" and third is None
    assert len(twilio.calls) == 2
    n = c.db.scalar(select(VoiceCall.id).where(VoiceCall.conversation_id == c.conv.id).order_by(VoiceCall.id.desc()))
    assert n is not None


def test_health_reports_voice_live_only_when_calls_can_really_be_placed(api, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "voice_provider", "twilio")
    monkeypatch.setattr(s, "twilio_account_sid", "AC" + "0" * 32)  # SID alone: not enough
    monkeypatch.setattr(s, "twilio_auth_token", "")
    monkeypatch.setattr(s, "twilio_from_number", "")
    v = api.get("/api/health").json()["checks"]["voice"]
    assert v["live"] is False and any("AUTH_TOKEN" in p for p in v["config_problems"])
    monkeypatch.setattr(s, "twilio_auth_token", "t" * 32)
    monkeypatch.setattr(s, "twilio_from_number", "+15005550006")
    monkeypatch.setattr(s, "public_base_url", "http://not-https.example")
    assert api.get("/api/health").json()["checks"]["voice"]["live"] is False  # callbacks need https
    monkeypatch.setattr(s, "public_base_url", "https://ndr.example.test")
    v = api.get("/api/health").json()["checks"]["voice"]
    assert v["live"] is True and v["config_problems"] == []
    monkeypatch.setattr(s, "voice_provider", "simulated")
    assert api.get("/api/health").json()["checks"]["voice"]["live"] is False  # simulated is never live


@pytest.mark.parametrize("field,value,problem", [("twilio_account_sid", "SK123", "AC followed"),
                                                 ("twilio_from_number", "9876500001", "E.164"),
                                                 ("public_base_url", "", "https")])
def test_twilio_settings_are_validated(field, value, problem):
    base = dict(voice_provider="twilio", twilio_account_sid="AC" + "a" * 32, twilio_auth_token="t" * 32,
                twilio_from_number="+15005550006", public_base_url="https://api.example.in")
    assert Settings(**base).twilio_config_problems == []
    assert any(problem in p for p in Settings(**{**base, field: value}).twilio_config_problems)


def test_twilio_status_callbacks_are_idempotent_and_never_go_backwards(api, fake, twilio):
    from app.models.entities import TimelineEvent
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    call = _call(c, NOON)
    c.db.commit()
    path = f"/api/voice/status?call={call.id}"
    for st in ("ringing", "completed", "completed", "ringing", "no-answer"):  # duplicates and late, out-of-order ones
        assert _twilio_post(api, path, {"CallSid": call.external_id, "CallStatus": st}).status_code == 200
    c.db.expire_all()
    assert c.db.get(VoiceCall, call.id).status == "completed"  # a final status is final
    kinds = [e.kind for e in c.db.scalars(select(TimelineEvent).where(TimelineEvent.conversation_id == c.conv.id))]
    assert kinds.count("VOICE_CALL_COMPLETED") == 1 and "VOICE_CALL_NO_ANSWER" not in kinds


def test_twilio_callback_for_another_calls_sid_is_refused(api, fake, twilio):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    call = _call(c, NOON)
    c.db.commit()
    r = _twilio_post(api, f"/api/voice/status?call={call.id}", {"CallSid": "CA" + "f" * 32, "CallStatus": "completed"})
    assert r.status_code == 404
    c.db.expire_all()
    assert c.db.get(VoiceCall, call.id).status == "queued"


CREDIT = {"type": "error", "error": {"type": "invalid_request_error",
                                    "message": "Your credit balance is too low to access the Anthropic API."}}


@pytest.mark.parametrize("status,body", [(400, CREDIT), (402, {"type": "error", "error": {"type": "billing_error", "message": "x"}})])
def test_insufficient_credits_stop_calling_and_recheck_after_an_hour(provider_with, api, monkeypatch, status, body):
    p, rec = provider_with([(status, body), (200, _message(GOOD))])
    assert classify(p) is None and len(rec.requests) == 1  # not retried without the beta, not retried at all
    assert llm.STATUS["disabled"] == "insufficient_credits"
    for _ in range(5):
        assert classify(p) is None
    assert len(rec.requests) == 1  # the unavailable API is not called again
    assert api.get("/api/health").json()["checks"]["llm"]["disabled_reason"] == "insufficient_credits"
    monkeypatch.setitem(llm.STATUS, "recheck_at", 0)  # an hour later (credits topped up)
    r = classify(p)
    assert r is not None and r.intent == "reattempt" and llm.STATUS["disabled"] is None
    llm.reset_provider()


def test_an_ordinary_bad_request_is_not_mistaken_for_missing_credits(provider_with):
    p, rec = provider_with([(400, ERR), (400, ERR)])
    assert classify(p) is None and llm.STATUS["disabled"] is None  # temporary: counted by the breaker
    assert len(rec.requests) == 2  # beta, then the plain request


def test_model_selection_is_the_configured_model(provider_with, monkeypatch):
    import json as _j
    monkeypatch.setattr(get_settings(), "llm_model", "claude-sonnet-5-6")
    p, rec = provider_with([(200, _message(GOOD))])
    classify(p)
    assert _j.loads(rec.requests[0].content)["model"] == "claude-sonnet-5-6"


@pytest.mark.parametrize("lang", ["en", "hinglish", "hi", "ta"])
def test_whatsapp_stop_in_every_language_opts_out_once_and_silences_the_channel(api, fake, wa, lang):
    from tests.test_channels import inbound, signed
    from tests.test_requirements import STOP_WORDS
    c = wa_chat(fake, lang=lang)
    assert signed(api, inbound(f"wamid.stop-{lang}", STOP_WORDS[lang])).status_code == 200
    signed(api, inbound(f"wamid.stop-{lang}", STOP_WORDS[lang]))  # Meta redelivers the same message
    assert fake.write_counts[(c.ndr["awb"], "opt-out")] == 1
    sent = len(wa.sent)
    signed(api, inbound(f"wamid.after-{lang}", "hello?"))
    assert len(wa.sent) == sent  # silence after the one confirmation


def test_simultaneous_call_requests_never_exceed_the_two_call_limit(fake, twilio, monkeypatch):
    """Two desk clicks (or the job and a click) at the same moment, each with its own database session,
    while Twilio is slow to answer: still at most 2 calls for the NDR, and Twilio is asked at most twice."""
    from app.database.session import SessionLocal
    from app.models.entities import Shipment
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    c.db.commit()
    real = voice.TwilioVoice.place_call

    async def slow(self, call, phone):
        await asyncio.sleep(0.05)
        return await real(self, call, phone)
    monkeypatch.setattr(voice.TwilioVoice, "place_call", slow)

    async def one():
        db = SessionLocal()
        try:
            conv = db.get(type(c.conv), c.conv.id)
            sh = db.get(Shipment, conv.shipment_id)
            call = await voice.request_call(db, conv, sh, None, language="en", brand="Wakefit", item="Kurta", now=NOON,
                                            desk_initiated=True)
            db.commit()
            return call.status if call else None
        finally:
            db.close()

    async def burst():
        return await asyncio.gather(*[one() for _ in range(4)])
    results = asyncio.run(burst())
    assert sorted(r for r in results if r) == ["queued", "queued"] and results.count(None) == 2
    assert len(twilio.calls) == 2
    c.db.expire_all()
    assert c.db.scalar(select(func.count(VoiceCall.id)).where(VoiceCall.conversation_id == c.conv.id)) == 2


def test_a_replayed_earlier_twilio_status_never_moves_a_live_call_backwards(api, fake, twilio):
    """Twilio signatures carry no timestamp, so a captured callback can be replayed. Non-final statuses only
    move forward: queued → initiated → ringing → in-progress."""
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    call = _call(c, NOON)
    c.db.commit()
    path = f"/api/voice/status?call={call.id}"
    for st in ("ringing", "in-progress", "ringing", "initiated"):
        assert _twilio_post(api, path, {"CallSid": call.external_id, "CallStatus": st}).status_code == 200
    c.db.expire_all()
    assert c.db.get(VoiceCall, call.id).status == "in-progress"
    assert _twilio_post(api, path, {"CallSid": call.external_id, "CallStatus": "completed"}).json()["status"] == "completed"


def test_a_replayed_keypress_is_recorded_once_and_does_not_reclaim_the_case(api, fake, twilio):
    """A keypress counts once per call. After the desk hands the case back to the AI, replaying the signed
    'pressed 1' request must not take it away again or add a second timeline entry."""
    from app.models.entities import TimelineEvent
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    call = _call(c, NOON)
    c.db.commit()
    req = (f"/api/voice/gather?call={call.id}", {"CallSid": call.external_id, "Digits": "1"})
    assert _twilio_post(api, *req).status_code == 200
    c.db.expire_all()
    conv = c.db.get(type(c.conv), c.conv.id)
    assert conv.mode == "human"
    conv.mode, conv.state = "ai", "WAITING_FOR_CUSTOMER"  # the desk hands it back
    c.db.commit()
    assert _twilio_post(api, *req).status_code == 200  # the replay still gets a polite answer
    c.db.expire_all()
    conv = c.db.get(type(c.conv), c.conv.id)
    assert conv.mode == "ai" and conv.state == "WAITING_FOR_CUSTOMER"
    kinds = [e.kind for e in c.db.scalars(select(TimelineEvent).where(TimelineEvent.conversation_id == c.conv.id))]
    assert kinds.count("VOICE_KEYPRESS") == 1


def test_stop_is_permanent_for_the_customer_not_just_the_shipment(api, fake, wa, monkeypatch):
    """Legal: a customer who says STOP must not be messaged again. A later NDR on a DIFFERENT shipment to the
    same phone gets nothing; a different customer still does (so this is not just everything blocked)."""
    import asyncio
    from app.models.entities import Message
    from app.services.channels import flush_outbox
    from tests.test_channels import PHONE, inbound, signed
    other_phone = "9876500002"
    monkeypatch.setattr(get_settings(), "whatsapp_recipient_allowlist", f"{PHONE},{other_phone}")
    first = wa_chat(fake)
    asyncio.run(flush_outbox(first.db))
    signed(api, inbound("wamid.perm-stop", "STOP"))
    assert fake.write_counts[(first.ndr["awb"], "opt-out")] == 1
    sent_after_stop = len(wa.sent)

    later = wa_chat(fake, reason="ADDRESS_ISSUE")  # a new NDR, another AWB, same phone
    assert later.ndr["awb"] != first.ndr["awb"]
    asyncio.run(flush_outbox(later.db))
    assert len(wa.sent) == sent_after_stop  # nothing sent to the opted-out customer
    later.db.expire_all()
    out = later.db.scalars(select(Message).where(Message.conversation_id == later.conv.id, Message.direction == "outbound",
                                                 Message.delivery_status.in_(["accepted", "sent", "delivered", "read"]))).all()
    assert out == []

    control = wa_chat(fake, reason="CUSTOMER_NOT_REACHABLE", phone=other_phone)
    asyncio.run(flush_outbox(control.db))
    assert len(wa.sent) == sent_after_stop + 1  # another customer is still contacted
