"""WhatsApp Business Cloud API and voice-call integrations, against mocked provider APIs.

No live WhatsApp number or Twilio account is connected; these tests check the protocol handling
(signatures, webhook shapes, 24 h window, outbox, status updates) and the safety gates.
"""
import base64
import hashlib
import hmac
import json
from datetime import datetime, timezone
from urllib.parse import urlencode

import httpx
import pytest
from sqlalchemy import select, text

from app.core.config import get_settings
from app.integrations.whatsapp import cloud
from app.models.entities import Message, TimelineEvent, VoiceCall
from app.services import voice
from tests.test_conversation_flows import Chat

SECRET, VERIFY = "app-secret-for-tests", "verify-me"
PHONE = "9876500001"


class Graph:
    """Mock of POST /{phone_number_id}/messages."""

    def __init__(self, fail: list[int] | None = None):
        self.sent: list[dict] = []
        self.fail = list(fail or [])

    def __call__(self, request: httpx.Request):
        if self.fail:
            return httpx.Response(self.fail.pop(0), json={"error": {"message": "mock failure"}})
        body = json.loads(request.content)
        self.sent.append(body)
        return httpx.Response(200, json={"messaging_product": "whatsapp", "messages": [{"id": f"wamid.out{len(self.sent)}"}]})


@pytest.fixture()
def wa(monkeypatch):
    s = get_settings()
    for k, v in {"whatsapp_access_token": "EAAG-test", "whatsapp_phone_number_id": "1234567890",
                 "whatsapp_app_secret": SECRET, "whatsapp_verify_token": VERIFY,
                 "whatsapp_recipient_allowlist": PHONE, "whatsapp_opener_template": "ndr_opener"}.items():
        monkeypatch.setattr(s, k, v)
    graph = Graph()
    cloud.set_transport(httpx.MockTransport(graph))
    yield graph
    cloud.set_transport(None)


def signed(api, payload, secret=SECRET):
    raw = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return api.post("/api/whatsapp/webhook", content=raw, headers={"X-Hub-Signature-256": sig,
                                                                     "Content-Type": "application/json"})


def inbound(wamid, text, phone="91" + PHONE):
    return {"object": "whatsapp_business_account", "entry": [{"id": "x", "changes": [{"field": "messages", "value": {
        "messaging_product": "whatsapp", "metadata": {"phone_number_id": "1234567890"},
        "messages": [{"from": phone, "id": wamid, "timestamp": "1766400000", "type": "text", "text": {"body": text}}]}}]}]}


def status(wamid, st):
    return {"object": "whatsapp_business_account", "entry": [{"id": "x", "changes": [{"field": "messages", "value": {
        "statuses": [{"id": wamid, "status": st, "recipient_id": "91" + PHONE}]}}]}]}


def wa_chat(fake, reason="CUSTOMER_NOT_REACHABLE", lang="en", phone=PHONE):
    """A WhatsApp-channel conversation for a customer whose number is on the allowlist."""
    from tests.test_conversation_flows import ndr_with
    e = ndr_with(fake, reason, lang)
    e["customer"]["phone"] = phone
    c = Chat.__new__(Chat)
    c.fake, c.ndr = fake, e
    from app.database.session import SessionLocal
    from app.services import conversations as convs
    from app.services.tenants import console_tenant, make_client
    c.db = SessionLocal()
    c.tenant = console_tenant(c.db)

    async def start():
        async with make_client("tms_fake_key") as cl:
            conv, opener, _ = await convs.start_conversation(c.db, c.tenant, cl, e["awb"], source="live",
                                                             channel="whatsapp")
        return conv, opener
    import asyncio
    c.conv, c.opener = asyncio.run(start())
    return c


# ------------------------------------------------------------------ webhook protocol

def test_webhook_is_disabled_without_configuration(api):
    assert api.get("/api/whatsapp/webhook", params={"hub.mode": "subscribe"}).status_code == 404
    assert api.post("/api/whatsapp/webhook", json={}).status_code == 404


def test_webhook_verification_handshake(api, wa):
    ok = api.get("/api/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": VERIFY,
                                                  "hub.challenge": "1158201444"})
    assert ok.status_code == 200 and ok.text == "1158201444"
    bad = api.get("/api/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "wrong",
                                                   "hub.challenge": "x"})
    assert bad.status_code == 403


def test_unsigned_or_forged_webhooks_are_rejected(api, wa):
    assert api.post("/api/whatsapp/webhook", json=inbound("wamid.1", "hi")).status_code == 401
    assert signed(api, inbound("wamid.1", "hi"), secret="forged").status_code == 401


def test_parser_handles_buttons_media_and_unknown_shapes():
    p = {"object": "whatsapp_business_account", "entry": [{"changes": [{"value": {"messages": [
        {"from": "919", "id": "a", "type": "button", "button": {"text": "Yes"}},
        {"from": "919", "id": "b", "type": "image", "image": {}},
        {"from": "919", "id": "c", "type": "interactive", "interactive": {"button_reply": {"title": "Tomorrow"}}},
        {"bad": "shape"}]}}]}]}
    b = cloud.parse_webhook(p)
    assert [(m.wamid, m.text, m.kind) for m in b.messages] == [("a", "Yes", "button"), ("b", "", "image"),
                                                               ("c", "Tomorrow", "interactive")]
    assert cloud.parse_webhook({"object": "page"}).messages == []


# ------------------------------------------------------------------ end-to-end over the webhook

def test_opener_goes_as_template_then_replies_as_text_with_delivery_ticks(api, fake, wa):
    c = wa_chat(fake)
    from app.services.channels import flush_outbox
    import asyncio
    asyncio.run(flush_outbox(c.db))
    assert wa.sent[0]["type"] == "template" and wa.sent[0]["template"]["name"] == "ndr_opener"
    assert wa.sent[0]["to"] == "91" + PHONE

    r = signed(api, inbound("wamid.in1", "tomorrow evening please"))
    assert r.status_code == 200 and r.json()["handled"] == 1
    assert wa.sent[-1]["type"] == "text" and "evening" in wa.sent[-1]["text"]["body"].lower()

    out = c.db.scalars(select(Message).where(Message.conversation_id == c.conv.id, Message.direction == "outbound")
                       .order_by(Message.id)).all()
    last = out[-1]
    c.db.expire_all()
    assert signed(api, status(last.external_id, "delivered")).json()["statuses"] == 1
    assert signed(api, status(last.external_id, "read")).json()["statuses"] == 1
    assert signed(api, status(last.external_id, "delivered")).json()["statuses"] == 0  # never downgrades
    c.db.expire_all()
    assert c.db.get(Message, last.id).delivery_status == "read"

    r = signed(api, inbound("wamid.in2", "yes"))
    assert fake.write_counts[(c.ndr["awb"], "reattempt")] == 1


@pytest.mark.parametrize("lang,text,marker", [
    ("hi", "कल शाम को भेज दीजिए", "शाम"),
    ("hinglish", "kal shaam ko bhej do", "shaam"),
    ("ta", "நாளை மாலை அனுப்புங்கள்", "மாலை"),
])
def test_whatsapp_conversations_reply_in_the_customers_language(api, fake, wa, lang, text, marker):
    c = wa_chat(fake, lang=lang)
    r = signed(api, inbound(f"wamid.{lang}", text))
    assert r.status_code == 200 and r.json()["handled"] == 1
    reply = wa.sent[-1]
    assert reply["type"] == "text" and marker in reply["text"]["body"]
    signed(api, inbound(f"wamid.{lang}.yes", {"hi": "हाँ", "hinglish": "haan", "ta": "ஆம்"}[lang]))
    assert fake.write_counts[(c.ndr["awb"], "reattempt")] == 1


def test_meta_test_template_and_parameterised_templates(api, fake, wa, monkeypatch):
    import asyncio
    from app.services.channels import flush_outbox
    s = get_settings()
    monkeypatch.setattr(s, "whatsapp_opener_template", "hello_world")
    monkeypatch.setattr(s, "whatsapp_template_language", "en_US")
    c = wa_chat(fake, lang="hi")
    asyncio.run(flush_outbox(c.db))
    t = wa.sent[-1]["template"]
    assert t == {"name": "hello_world", "language": {"code": "en_US"}}  # no components for hello_world
    monkeypatch.setattr(s, "whatsapp_opener_template", "ndr_failed_delivery")
    monkeypatch.setattr(s, "whatsapp_template_language", "")
    monkeypatch.setattr(s, "whatsapp_template_params", "brand,item")
    c2 = wa_chat(fake, lang="ta")
    asyncio.run(flush_outbox(c2.db))
    t = wa.sent[-1]["template"]
    assert t["language"]["code"] == "ta"
    params = [p["text"] for p in t["components"][0]["parameters"]]
    assert len(params) == 2 and PHONE not in " ".join(params)


def test_meta_retries_are_deduplicated(api, fake, wa):
    c = wa_chat(fake)
    assert signed(api, inbound("wamid.dup", "tomorrow evening")).json()["handled"] == 1
    again = signed(api, inbound("wamid.dup", "tomorrow evening")).json()
    assert again["handled"] == 0 and again["duplicate"] == 1
    n = c.db.scalar(text("SELECT COUNT(*) FROM messages WHERE external_id = 'wamid.dup'"))
    assert n == 1


def test_stop_over_whatsapp_opts_out_and_silences_the_channel(api, fake, wa):
    c = wa_chat(fake)
    signed(api, inbound("wamid.s1", "STOP"))
    assert fake.write_counts[(c.ndr["awb"], "opt-out")] == 1
    sent_before = len(wa.sent)
    signed(api, inbound("wamid.s2", "hello? when is my delivery"))
    assert len(wa.sent) == sent_before  # nothing more is sent after the one confirmation


def test_recipient_outside_the_pilot_allowlist_is_never_messaged(api, fake, wa):
    c = wa_chat(fake, phone="9876500999")
    from app.services.channels import flush_outbox
    import asyncio
    res = asyncio.run(flush_outbox(c.db))
    assert wa.sent == [] and res["not_sent"] >= 1
    m = c.db.scalar(select(Message).where(Message.conversation_id == c.conv.id, Message.direction == "outbound"))
    assert m.delivery_status == "not_sent" and "allowlist" in m.delivery_error


def test_graph_errors_retry_then_fail_honestly(api, fake, wa, monkeypatch):
    c = wa_chat(fake)
    from app.services.channels import flush_outbox
    import asyncio
    wa.fail = [500, 500, 500, 500, 500, 500]
    asyncio.run(flush_outbox(c.db))
    m = c.db.scalar(select(Message).where(Message.conversation_id == c.conv.id, Message.direction == "outbound"))
    assert m.delivery_status == "queued" and m.send_attempts == 1  # will retry
    asyncio.run(flush_outbox(c.db)), asyncio.run(flush_outbox(c.db))
    c.db.refresh(m)
    assert m.delivery_status == "failed" and m.external_id is None


def test_web_chat_is_unaffected_by_whatsapp_settings(api, fake, wa):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    c.say("tomorrow evening")
    msgs = c.db.scalars(select(Message).where(Message.conversation_id == c.conv.id)).all()
    assert all(m.delivery_status is None for m in msgs) and wa.sent == []


def test_phone_formats_match_the_same_customer():
    from app.core.phones import normalize_phone
    assert {normalize_phone(p) for p in ["9876543210", "+91 98765 43210", "919876543210", "09876543210"]} == {"9876543210"}


# ------------------------------------------------------------------ voice

NOON = datetime(2026, 12, 22, 6, 30, tzinfo=timezone.utc)   # 12:00 IST
LATE = datetime(2026, 12, 22, 16, 30, tzinfo=timezone.utc)  # 22:00 IST


class TwilioMock:
    def __init__(self):
        self.calls: list[dict] = []

    def __call__(self, request: httpx.Request):
        from urllib.parse import parse_qs
        self.calls.append({k: v for k, v in parse_qs(request.content.decode()).items()})
        return httpx.Response(201, json={"sid": f"CA{len(self.calls):032d}", "status": "queued"})


@pytest.fixture()
def twilio(monkeypatch, fake):
    """A configured Twilio pilot: the test customers' numbers are on the pilot allowlist."""
    s = get_settings()
    listed = ",".join({e["customer"]["phone"] for e in fake.ndrs.values() if e.get("customer", {}).get("phone")})
    for k, v in {"voice_provider": "twilio", "twilio_account_sid": "AC" + "0" * 32, "twilio_auth_token": "tw-token",
                 "twilio_from_number": "+15005550006", "public_base_url": "https://ndr.example.test",
                 "whatsapp_recipient_allowlist": listed}.items():
        monkeypatch.setattr(s, k, v)
    mock = TwilioMock()
    monkeypatch.setattr(voice.TwilioVoice, "transport", httpx.MockTransport(mock))
    return mock


def _call(c, now):
    import asyncio
    sh = c.db.get(__import__("app.models.entities", fromlist=["Shipment"]).Shipment, c.conv.shipment_id)
    return asyncio.run(voice.request_call(c.db, c.conv, sh, None, language=c.conv.language, brand="Wakefit",
                                          item="Kurta", now=now))


@pytest.mark.parametrize("lang,marker,say_lang", [("en", "press 1", "en-IN"), ("hi", "दबाएँ", "hi-IN"),
                                                   ("ta", "அழுத்தவும்", "ta-IN")])
def test_twilio_call_in_the_customers_language(fake, twilio, lang, marker, say_lang):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", lang)
    call = _call(c, NOON)
    assert call.status == "queued" and call.external_id.startswith("CA")
    sent = twilio.calls[0]
    assert sent["To"] == ["+91" + c.ndr["customer"]["phone"][-10:]]
    assert marker in sent["Twiml"][0] and f'language="{say_lang}"' in sent["Twiml"][0]
    assert sent["StatusCallback"][0].startswith("https://ndr.example.test/api/voice/status")


def test_quiet_hours_consent_and_attempt_limits(fake, twilio, monkeypatch):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    assert _call(c, LATE).status == "blocked" and twilio.calls == []
    c.conv.context = {**c.conv.context, "no_calls": True}
    assert "not to be called" in _call(c, NOON).error
    c.conv.context = {k: v for k, v in c.conv.context.items() if k != "no_calls"}
    monkeypatch.setattr(get_settings(), "voice_max_attempts", 2)
    assert _call(c, NOON).status == "queued"
    assert _call(c, NOON).status == "queued"
    assert _call(c, NOON) is None  # limit reached
    assert len(twilio.calls) == 2


def test_customer_saying_dont_call_withdraws_voice_consent(fake):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "hinglish")
    c.say("call mat karo, kal shaam ko bhej do")
    assert c.conv.context.get("no_calls") is True


def _twilio_post(api, path, params):
    url = "https://ndr.example.test" + path
    payload = url + "".join(k + params[k] for k in sorted(params))
    sig = base64.b64encode(hmac.new(b"tw-token", payload.encode(), hashlib.sha1).digest()).decode()
    return api.post(path, content=urlencode(params), headers={"X-Twilio-Signature": sig,
                                                              "Content-Type": "application/x-www-form-urlencoded"})


def test_status_callbacks_are_signed_and_tracked(api, fake, twilio):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    call = _call(c, NOON)
    c.db.commit()
    path = f"/api/voice/status?call={call.id}"
    forged = api.post(path, content=urlencode({"CallSid": call.external_id, "CallStatus": "completed"}),
                      headers={"X-Twilio-Signature": "bad", "Content-Type": "application/x-www-form-urlencoded"})
    assert forged.status_code == 401
    assert _twilio_post(api, path, {"CallSid": call.external_id, "CallStatus": "ringing"}).json()["status"] == "ringing"
    assert _twilio_post(api, path, {"CallSid": call.external_id, "CallStatus": "no-answer"}).json()["status"] == "no-answer"
    c.db.expire_all()
    kinds = [e.kind for e in c.db.scalars(select(TimelineEvent).where(TimelineEvent.conversation_id == c.conv.id))]
    assert "VOICE_CALL_NO_ANSWER" in kinds


def test_keypress_hands_to_desk_without_any_tms_write(api, fake, twilio):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "ta")
    call = _call(c, NOON)
    c.db.commit()
    r = _twilio_post(api, f"/api/voice/gather?call={call.id}", {"CallSid": call.external_id, "Digits": "1"})
    assert r.status_code == 200 and 'language="ta-IN"' in r.text
    c.db.expire_all()
    conv = c.db.get(type(c.conv), c.conv.id)
    assert conv.mode == "human" and conv.state == "HUMAN_HANDOFF"
    assert c.total_writes() == 0


def test_twilio_rejecting_a_call_is_recorded_as_failed_and_the_chat_goes_on(fake, twilio, monkeypatch):
    monkeypatch.setattr(voice.TwilioVoice, "transport", httpx.MockTransport(
        lambda r: httpx.Response(400, json={"code": 21211, "message": "The 'To' number is not a valid phone number."})))
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    call = _call(c, NOON)
    assert call.status == "failed" and "not a valid phone number" in call.error and call.external_id is None
    c.db.commit()
    kinds = [e.kind for e in c.db.scalars(select(TimelineEvent).where(TimelineEvent.conversation_id == c.conv.id))]
    assert "VOICE_CALL_FAILED" in kinds
    c.say("tomorrow evening")  # the WhatsApp/web conversation is unaffected
    c.say("yes")
    assert fake.write_counts[(c.ndr["awb"], "reattempt")] == 1


def test_unanswered_call_is_retried_once_after_the_wait_then_stops(api, fake, twilio, monkeypatch):
    import asyncio
    from datetime import timedelta
    monkeypatch.setattr(get_settings(), "voice_quiet_start_hour", 24)  # no quiet hours for this test
    monkeypatch.setattr(get_settings(), "voice_quiet_end_hour", 0)  # and no morning quiet hours: 00:00-09:00 IST too
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "hi")
    call = _call(c, NOON)
    c.db.commit()
    _twilio_post(api, f"/api/voice/status?call={call.id}", {"CallSid": call.external_id, "CallStatus": "no-answer"})
    assert asyncio.run(voice.retry_due_calls(c.db)) == 0  # not before VOICE_RETRY_AFTER_MINUTES
    c.db.expire_all()
    c.db.execute(text("UPDATE voice_calls SET updated_at = :t"), {"t": datetime.now(timezone.utc).replace(tzinfo=None)
                                                                  - timedelta(minutes=61)})
    c.db.commit()
    assert asyncio.run(voice.retry_due_calls(c.db)) == 1
    assert len(twilio.calls) == 2
    second = c.db.scalars(select(VoiceCall).order_by(VoiceCall.id.desc())).first()
    assert second.attempt == 2 and second.language == "hi"
    _twilio_post(api, f"/api/voice/status?call={second.id}", {"CallSid": second.external_id, "CallStatus": "busy"})
    c.db.execute(text("UPDATE voice_calls SET updated_at = :t"), {"t": datetime.now(timezone.utc).replace(tzinfo=None)
                                                                  - timedelta(minutes=61)})
    c.db.commit()
    assert asyncio.run(voice.retry_due_calls(c.db)) == 0  # VOICE_MAX_ATTEMPTS = 2
    assert len(twilio.calls) == 2


def test_real_calls_only_go_to_allowlisted_numbers(fake, twilio, monkeypatch):
    monkeypatch.setattr(get_settings(), "whatsapp_recipient_allowlist", "")
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    call = _call(c, NOON)
    assert call.status == "blocked" and "allowlist" in call.error and twilio.calls == []


def test_pilot_mode_routes_whatsapp_and_calls_to_the_testers_own_number(api, fake, wa, twilio, monkeypatch):
    import asyncio
    from app.services.channels import flush_outbox
    pilot = "9123456780"
    monkeypatch.setattr(get_settings(), "pilot_test_phone", "+91 " + pilot)
    monkeypatch.setattr(get_settings(), "whatsapp_recipient_allowlist", pilot)
    monkeypatch.setattr(get_settings(), "voice_quiet_start_hour", 24)  # independent of the time the test runs
    monkeypatch.setattr(get_settings(), "voice_quiet_end_hour", 0)  # and no morning quiet hours: 00:00-09:00 IST too
    from tests.test_conversation_flows import ndr_with
    e = ndr_with(fake, "CUSTOMER_NOT_REACHABLE", "hi")
    from app.database.session import SessionLocal
    from app.services import conversations as convs
    from app.services.tenants import console_tenant, make_client
    db = SessionLocal()

    async def start():
        async with make_client("tms_fake_key") as cl:
            return await convs.start_conversation(db, console_tenant(db), cl, e["awb"], source="simulator",
                                                  channel="whatsapp", pilot_recipient=pilot)
    conv, _, _ = asyncio.run(start())
    asyncio.run(flush_outbox(db))
    assert wa.sent and all(m["to"] == "91" + pilot for m in wa.sent)  # never the TMS customer phone
    r = signed(api, inbound("wamid.pilot1", "कल शाम को भेज दीजिए", phone="91" + pilot))
    assert r.json()["handled"] == 1 and wa.sent[-1]["to"] == "91" + pilot
    signed(api, inbound("wamid.pilot2", "हाँ", phone="91" + pilot))
    assert fake.write_counts[(e["awb"], "reattempt")] == 1
    # "Call now" from the desk calls the same pilot number
    db.expire_all()
    out = api.post(f"/api/conversations/{conv.id}/voice-call", headers={"X-Ops-Token": "test-ops-token"})
    assert out.status_code == 200, out.text
    assert twilio.calls and twilio.calls[-1]["To"] == ["+91" + pilot]


def test_desk_call_now_reports_honestly(api, fake, monkeypatch):
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    url = f"/api/conversations/{c.conv.id}/voice-call"
    hdr = {"X-Ops-Token": "test-ops-token"}
    assert api.post(url).status_code == 401
    monkeypatch.setattr(get_settings(), "voice_provider", "none")
    assert api.post(url, headers=hdr).status_code == 400
    monkeypatch.setattr(get_settings(), "voice_provider", "simulated")
    monkeypatch.setattr(get_settings(), "voice_quiet_start_hour", 24)
    monkeypatch.setattr(get_settings(), "voice_quiet_end_hour", 0)  # and no morning quiet hours: 00:00-09:00 IST too
    r = api.post(url, headers=hdr).json()
    assert r["status"] == "simulated" and r["placed"] is False
    timeline = api.get(f"/api/conversations/{c.conv.id}", headers=hdr).json()["timeline"]
    decisions = [e["ai_decision"] for e in timeline if e["ai_decision"] and "voice call attempt" in e["ai_decision"]]
    assert decisions == ["requested by the desk: voice call attempt 1 via simulated"]  # not "silent after reminder"


def test_whatsapp_sandbox_ndr_needs_configuration_and_a_pilot_phone(api, fake):
    r = api.post("/api/sandbox/ndr", json={"reason_code": "CUSTOMER_NOT_REACHABLE", "channel": "whatsapp"},
                 headers={"X-Ops-Token": "test-ops-token"})
    assert r.status_code == 400 and "PILOT_TEST_PHONE" in r.json()["detail"]


def test_simulated_provider_never_claims_a_placed_call(fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "voice_provider", "simulated")
    c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
    call = _call(c, NOON)
    assert call.status == "simulated" and call.external_id is None


def test_database_in_the_first_release_shape_is_upgraded_in_place(fake):
    """A database created by release 0001 (before channels/voice) keeps its rows and gains the new schema."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy.orm import close_all_sessions

    from app.database import session as dbs
    from app.models.entities import Base
    close_all_sessions()
    Base.metadata.drop_all(dbs.engine)
    with dbs.engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
        cfg = Config(str(dbs.BACKEND_DIR / "alembic.ini"))
        cfg.set_main_option("script_location", str(dbs.BACKEND_DIR / "migrations"))
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0001")
        conn.execute(text("INSERT INTO tenants (key_fingerprint, api_key_enc, label, is_console, created_at) "
                          "VALUES ('old', 'x', '', false, CURRENT_TIMESTAMP)"))
        conn.execute(text("DROP TABLE alembic_version"))  # as if created before migrations existed
    dbs.init_db()
    with dbs.engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0002"
        assert conn.execute(text("SELECT key_fingerprint FROM tenants")).scalar() == "old"
        assert conn.execute(text("SELECT COUNT(*) FROM voice_calls")).scalar() == 0
