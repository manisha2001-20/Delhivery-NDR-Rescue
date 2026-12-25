"""Bonus: outbound voice call for customers who stay silent after the one reminder.

Providers
- none (default): feature off.
- simulated: records the call request, script and consent checks. Nothing is dialled; the status is
  "simulated" and the console labels it so. It never claims a call was placed.
- twilio: places a real call through Twilio's REST API with a TwiML <Say> script in the customer's
  language, and tracks it through signed status callbacks. Needs TWILIO_* and PUBLIC_BASE_URL.
  No Twilio account is connected in this repository; this path is tested against a mocked API.

Rules (checked before every attempt)
- consent: the brand allows calls, the customer has not opted out, has not asked for no calls,
  and the desk has not taken over;
- quiet hours (IST): no calls between VOICE_QUIET_START_HOUR and VOICE_QUIET_END_HOUR;
- at most VOICE_MAX_ATTEMPTS per NDR, retried after VOICE_RETRY_AFTER_MINUTES on no-answer/busy/failed.
The call itself never writes to the TMS: a keypress only hands the case to the desk.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Protocol
from xml.sax.saxutils import escape

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.phones import to_e164_india
from app.core.security import same_secret
from app.agents.templates import reply_language
from app.models.entities import Brand, Conversation, NdrEvent, Shipment, VoiceCall, utcnow

log = logging.getLogger("voice")
IST = timezone(timedelta(hours=5, minutes=30))

SCRIPTS = {
    "en": "Hello, this is {brand} delivery support. We could not deliver your {item}. Please reply to our "
          "WhatsApp message to choose a new delivery time, or press 1 to talk to our team.",
    "hinglish": "Namaste, {brand} delivery support se call hai. Aapka {item} deliver nahi ho paya. Nayi delivery "
                "time chunne ke liye hamare WhatsApp message ka jawab dein, ya team se baat karne ke liye 1 dabayein.",
    "hi": "नमस्ते, {brand} डिलीवरी सपोर्ट से कॉल है। आपका {item} डिलीवर नहीं हो पाया। नई डिलीवरी का समय चुनने के लिए "
          "हमारे WhatsApp संदेश का जवाब दें, या हमारी टीम से बात करने के लिए 1 दबाएँ।",
    "ta": "வணக்கம், இது {brand} டெலிவரி உதவி. உங்கள் {item} டெலிவரி செய்ய முடியவில்லை. புதிய டெலிவரி நேரத்தைத் "
          "தேர்ந்தெடுக்க எங்கள் WhatsApp செய்திக்கு பதில் அளிக்கவும், அல்லது எங்கள் குழுவுடன் பேச 1 அழுத்தவும்.",
}
# Twilio <Say> voices: Hindi script and Hinglish use hi-IN; Tamil uses a Google ta-IN voice.
SAY = {"en": ("en-IN", "Polly.Aditi"), "hinglish": ("hi-IN", "Polly.Aditi"), "hi": ("hi-IN", "Polly.Aditi"),
       "ta": ("ta-IN", "Google.ta-IN-Standard-A")}
RETRYABLE = {"no-answer", "busy", "failed"}
FINAL = {"completed", "no-answer", "busy", "failed", "canceled", "simulated", "blocked"}
LIVE_RANK = {"queued": 0, "initiated": 1, "ringing": 2, "in-progress": 3}


def call_script(language: str, brand: str, item: str) -> str:
    return SCRIPTS.get(language, SCRIPTS["en"]).format(brand=brand, item=item or "order")


def twiml(script: str, language: str, gather_url: str | None) -> str:
    lang, voice = SAY.get(language, SAY["en"])
    say = f'<Say language="{lang}" voice="{voice}">{escape(script)}</Say>'
    if gather_url:
        return (f'<Response><Gather numDigits="1" timeout="6" action="{escape(gather_url)}">{say}</Gather>'
                f'</Response>')
    return f"<Response>{say}</Response>"


class VoiceProvider(Protocol):
    name: str

    async def place_call(self, call: VoiceCall, phone: str) -> tuple[str, str | None]:
        """Returns (status, external_id)."""


class SimulatedVoice:
    name = "simulated"

    async def place_call(self, call: VoiceCall, phone: str) -> tuple[str, str | None]:
        return "simulated", None


class TwilioVoice:
    name = "twilio"
    transport: httpx.AsyncBaseTransport | None = None  # tests inject a mock

    async def place_call(self, call: VoiceCall, phone: str) -> tuple[str, str | None]:
        s = get_settings()
        base = s.public_base_url.rstrip("/")
        data = {
            "To": phone, "From": s.twilio_from_number,
            "Twiml": twiml(call.script, call.language, f"{base}/api/voice/gather?call={call.id}"),
            "StatusCallback": f"{base}/api/voice/status?call={call.id}",
            "StatusCallbackEvent": ["initiated", "ringing", "answered", "completed"],
            "Timeout": "25",
        }
        url = f"https://api.twilio.com/2010-04-01/Accounts/{s.twilio_account_sid}/Calls.json"
        async with httpx.AsyncClient(transport=self.transport, timeout=10.0,
                                     auth=(s.twilio_account_sid, s.twilio_auth_token)) as http:
            r = await http.post(url, data=data)
        if r.status_code >= 300:
            try:
                detail = str(r.json().get("message", ""))[:150]
            except ValueError:  # an HTML error page from a proxy
                detail = ""
            raise RuntimeError(f"twilio {r.status_code}: {detail}".rstrip(": "))
        body = r.json()
        return body.get("status", "queued"), body.get("sid")


def get_voice_provider() -> VoiceProvider | None:
    s = get_settings()
    if s.voice_provider == "simulated":
        return SimulatedVoice()
    if s.voice_provider == "twilio" and s.twilio_account_sid and s.twilio_auth_token and s.twilio_from_number \
            and s.public_base_url.startswith("https://"):
        return TwilioVoice()
    return None


def twilio_signature_ok(url: str, params: dict, signature: str | None) -> bool:
    """Twilio request validation: base64(HMAC-SHA1(auth token, url + sorted key+value pairs))."""
    token = get_settings().twilio_auth_token
    if not signature or not token:
        return False
    payload = url + "".join(k + str(params[k]) for k in sorted(params))
    digest = base64.b64encode(hmac.new(token.encode(), payload.encode(), hashlib.sha1).digest()).decode()
    return same_secret(signature, digest)


def consent_block(db: Session, conv: Conversation | None, shipment: Shipment, now: datetime,
                  desk_initiated: bool = False) -> str | None:
    s = get_settings()
    brand = db.get(Brand, shipment.brand_id) if shipment.brand_id else None
    if brand is not None and not brand.voice_calls_enabled:
        return "brand has voice calls turned off"
    from app.services.conversations import said_stop

    if said_stop(db, conv, shipment):
        return "customer opted out"
    if conv is not None and (conv.context or {}).get("no_calls"):
        return "customer asked not to be called"
    if conv is not None and conv.mode == "human" and not desk_initiated:
        return "desk has taken over"
    hour = now.astimezone(IST).hour
    if hour >= s.voice_quiet_start_hour or hour < s.voice_quiet_end_hour:
        return f"quiet hours ({s.voice_quiet_start_hour}:00-{s.voice_quiet_end_hour}:00 IST)"
    return None


_call_locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)


async def request_call(db: Session, conv: Conversation | None, shipment: Shipment, ndr: NdrEvent | None, *,
                       language: str, brand: str, item: str, now: datetime | None = None,
                       desk_initiated: bool = False) -> VoiceCall | None:
    """Create and place one call attempt, or record why it was not placed. Never raises."""
    from app.services.actions import add_timeline

    provider = get_voice_provider()
    if provider is None:
        return None
    now = now or utcnow()
    from app.services.brands import settings_of
    from app.services.conversations import recipient_phone
    language = reply_language(language, settings_of(shipment.brand).languages)
    s = get_settings()
    # Reserve the attempt under a lock, then dial outside it. Without this, two requests at the same moment
    # (two desk clicks, or the job and a click) both counted the same attempts and both dialled, so the
    # 2-call limit could be exceeded. The asyncio lock covers one server process; the row lock on the
    # shipment (PostgreSQL; SQLite ignores it and serialises writers anyway) covers several instances.
    async with _call_locks[shipment.id]:
        db.execute(select(Shipment.id).where(Shipment.id == shipment.id).with_for_update())
        attempts = db.scalar(select(func.count(VoiceCall.id)).where(
            VoiceCall.shipment_id == shipment.id, VoiceCall.ndr_event_id == (ndr.id if ndr else None),
            VoiceCall.status != "blocked")) or 0
        if attempts >= s.voice_max_attempts:
            db.commit()  # release the row lock
            return None
        call = VoiceCall(tenant_id=shipment.tenant_id, shipment_id=shipment.id, conversation_id=conv.id if conv else None,
                         ndr_event_id=ndr.id if ndr else None, provider=provider.name, attempt=attempts + 1,
                         status="queued", language=language, script=call_script(language, brand, item))
        blocked = consent_block(db, conv, shipment, now, desk_initiated)
        if not blocked and provider.name == "twilio" and recipient_phone(conv, shipment) not in (
                s.whatsapp_allowlist | ({s.pilot_phone} if s.pilot_phone else set())):
            # Real calls only to numbers someone deliberately listed: sandbox NDRs share one placeholder phone.
            blocked = "recipient is not on the pilot allowlist"
        if blocked:
            call.status, call.error = "blocked", blocked
        db.add(call)
        db.commit()  # the reserved attempt is visible to every other request before anyone dials
    if not blocked:
        phone = to_e164_india(recipient_phone(conv, shipment))
        try:
            call.status, call.external_id = await provider.place_call(call, phone)
        except Exception as exc:  # optional service: never break the conversation
            # the provider's own answer is worded above; any other error may name an address or an account
            call.status, call.error = "failed", str(exc)[:300] if type(exc) is RuntimeError else type(exc).__name__
            log.warning("voice call failed: %s", type(exc).__name__)
    label = {"simulated": "simulated: no call placed", "blocked": f"not called: {call.error}"}.get(call.status,
                                                                                                   call.status)
    add_timeline(db, shipment, f"VOICE_CALL_{call.status.upper().replace('-', '_')}", conversation=conv,
                 ai_decision=f"{'requested by the desk' if desk_initiated else 'silent after reminder'}: voice call attempt {call.attempt} via {provider.name}",
                 api_action="voice_call", api_result=label,
                 detail={"language": language, "script": call.script, "attempt": call.attempt})
    return call


async def retry_due_calls(db: Session) -> int:
    """Retry no-answer / busy / failed calls after the wait, within the attempt limit."""
    s = get_settings()
    due = utcnow() - timedelta(minutes=s.voice_retry_after_minutes)
    latest = db.scalars(select(VoiceCall).where(VoiceCall.status.in_(RETRYABLE), VoiceCall.updated_at <= due)).all()
    n = 0
    for c in latest:
        newer = db.scalar(select(VoiceCall.id).where(VoiceCall.shipment_id == c.shipment_id, VoiceCall.id > c.id))
        if newer or c.attempt >= s.voice_max_attempts:
            continue
        shipment = db.get(Shipment, c.shipment_id)
        conv = db.get(Conversation, c.conversation_id) if c.conversation_id else None
        ndr = db.get(NdrEvent, c.ndr_event_id) if c.ndr_event_id else None
        brand = shipment.brand.name if shipment.brand else "your brand"
        item = (shipment.items[0].get("name") if shipment.items else "") or ""
        if await request_call(db, conv, shipment, ndr, language=c.language, brand=brand, item=item):
            n += 1
        db.commit()
    return n


def apply_status(db: Session, call: VoiceCall, status: str) -> None:
    from app.services.actions import add_timeline

    status = status.lower()
    if call.status in FINAL or status == call.status:
        return
    # Signed callbacks can be replayed (Twilio signatures carry no timestamp) or arrive out of order:
    # a live status only moves forward. Any final status is accepted.
    if status not in FINAL and LIVE_RANK.get(status, -1) <= LIVE_RANK.get(call.status, -1):
        return
    call.status = status
    if status in FINAL:
        shipment = db.get(Shipment, call.shipment_id)
        conv = db.get(Conversation, call.conversation_id) if call.conversation_id else None
        add_timeline(db, shipment, f"VOICE_CALL_{status.upper().replace('-', '_')}", conversation=conv,
                     api_action="voice_call", api_result=f"{call.provider}: {status}")
    db.commit()


def record_keypress(db: Session, call: VoiceCall, digits: str) -> None:
    """'1' = talk to the team: the case goes to the desk. No TMS write is made from a call."""
    from app.services.actions import add_timeline

    if call.digits:  # one keypress per call: a replayed request changes nothing
        return
    call.digits = digits[:10]
    conv = db.get(Conversation, call.conversation_id) if call.conversation_id else None
    shipment = db.get(Shipment, call.shipment_id)
    if digits.startswith("1") and conv is not None and conv.state != "OPTED_OUT":
        conv.mode, conv.state, conv.handoff_reason = "human", "HUMAN_HANDOFF", "voice: customer asked for the team"
    add_timeline(db, shipment, "VOICE_KEYPRESS", conversation=conv, customer_text=f"pressed {digits[:1]}",
                 ai_decision="customer asked for the team: handed to the desk" if digits.startswith("1") else
                 "keypress recorded", human=False)
    db.commit()

