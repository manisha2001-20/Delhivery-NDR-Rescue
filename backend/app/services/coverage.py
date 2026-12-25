"""One simulated conversation for every NDR the agent may contact.

What is simulated is the customer, and nothing else: each conversation starts from an imported NDR (AWB and NDR id of the TMS),
runs through the same service, agent, consent rules and TMS client as an operational one, and is stored as a simulation
(source "simulator"). Nobody is messaged or called.

Which kind of customer answers is picked from the NDR's position in the dataset, so a second run finds the same plan. The shares
below are our choice. They say what the workflow can handle, and nothing about how real customers behave: no rescue rate may be
read from these conversations.

Rules are never relaxed to raise a count: an NDR that is closed, opted out, without a customer, or already in a conversation
is left alone and reported with its reason.
"""
from __future__ import annotations

import asyncio
import hashlib
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import agent as A
from app.core.config import get_settings
from app.integrations.tms.client import TmsClient
from app.models.entities import Conversation, NdrEvent, Shipment, Tenant
from app.services import conversations as convs
from app.services.ingest import upsert_ndr
from app.services.origins import is_sandbox
from app.services.workflow import BLOCKS, block_of

LANGS = ("en", "hinglish", "hi", "ta")
MAX_TURNS = 8

# what the customer wants -> share in 100 of each NDR reason
SHARES = {
    "CUSTOMER_NOT_REACHABLE": dict(slot=44, change=8, address=6, prepaid=4, returns=6, stop=3, unclear=5, person=4, silent=7, late=5, no_reply=5, undecided=3),
    "ADDRESS_ISSUE": dict(slot=8, change=3, address=56, prepaid=3, returns=5, stop=3, unclear=5, person=4, silent=4, late=3, no_reply=3, undecided=3),
    "COD_NOT_READY": dict(slot=26, change=5, address=4, prepaid=36, returns=6, stop=3, unclear=5, person=3, silent=4, late=3, no_reply=3, undecided=2),
    "CUSTOMER_REFUSED": dict(slot=20, change=4, address=4, prepaid=5, returns=42, stop=6, unclear=5, person=4, silent=3, late=2, no_reply=3, undecided=2),
    "FUTURE_DELIVERY_REQUESTED": dict(slot=52, change=10, address=5, prepaid=4, returns=4, stop=3, unclear=4, person=3, silent=5, late=4, no_reply=3, undecided=3),
}
SAYS: dict[str, dict[str, list[str]]] = {
    "slot": {
        "en": ["I am available tomorrow", "Please deliver tomorrow evening", "You can come the day after tomorrow in the morning", "Try again tomorrow afternoon please"],
        "hinglish": ["main kal available hoon", "kal shaam ko bhej do", "parso subah deliver kar dijiye", "kal dopahar mein aa jana"],
        "hi": ["मैं कल उपलब्ध हूँ", "कल शाम को भेज दीजिए", "परसों सुबह डिलीवर कर दीजिए", "कल दोपहर में आ जाइए"],
        "ta": ["நான் நாளை இருப்பேன்", "நாளை மாலை அனுப்புங்கள்", "நாளை மறுநாள் காலை டெலிவரி செய்யுங்கள்", "நாளை மதியம் வாங்க"],
    },
    "address": {
        "en": ["Please deliver to another address", "The address is wrong, I want to change it"],
        "hinglish": ["dusre address pe deliver karo", "address galat hai, change karna hai"],
        "hi": ["कृपया दूसरे पते पर डिलीवर करें", "पता गलत है, बदलना है"],
        "ta": ["வேறு முகவரிக்கு டெலிவரி செய்யுங்கள்", "முகவரி தவறு, மாற்ற வேண்டும்"],
    },
    "prepaid": {
        "en": ["I will pay online", "Can I pay by UPI instead of cash?"], "hinglish": ["main online pay karunga", "cash nahi hai, UPI se pay kar sakta hoon?"],
        "hi": ["मैं ऑनलाइन पेमेंट करूँगा", "मैं UPI से पेमेंट कर दूँगा"], "ta": ["நான் ஆன்லைனில் பணம் செலுத்துகிறேன்", "UPI மூலம் பணம் செலுத்துகிறேன்"],
    },
    "returns": {
        "en": ["Please return the shipment", "I did not place this order", "I don't want this order anymore"],
        "hinglish": ["shipment wapas kar do", "maine ye order nahi kiya", "mujhe ye order nahi chahiye"],
        "hi": ["शिपमेंट वापस कर दीजिए", "मैंने यह ऑर्डर नहीं किया", "मुझे यह ऑर्डर नहीं चाहिए"],
        "ta": ["ஷிப்மெண்ட்டை திருப்பி அனுப்புங்கள்", "நான் இந்த ஆர்டர் செய்யவில்லை", "எனக்கு இந்த ஆர்டர் வேண்டாம்"],
    },
    "stop": {"en": ["STOP"], "hinglish": ["message mat bhejo", "STOP"], "hi": ["बंद करो"], "ta": ["நிறுத்துங்கள்"]},
    "unclear": {"en": ["Hmm, maybe", "hmm", "whatever"], "hinglish": ["pata nahi", "hmm", "dekhte hain"], "hi": ["पता नहीं", "हम्म", "देखते हैं"], "ta": ["தெரியவில்லை", "ம்ம்", "பார்க்கலாம்"]},
    "person": {"en": ["I want to talk to a person"], "hinglish": ["agent se baat karao"], "hi": ["एजेंट से बात कराइए"], "ta": ["நான் ஒரு நபரிடம் பேச வேண்டும்"]},
    "yes": {"en": ["Yes, correct", "yes"], "hinglish": ["haan sahi hai", "haan"], "hi": ["हाँ, सही है", "हाँ"], "ta": ["ஆமாம், சரி", "ஆமாம்"]},
    "no": {"en": ["No"], "hinglish": ["nahi"], "hi": ["नहीं"], "ta": ["இல்லை"]},
    "part_of_day": {"en": ["evening", "morning"], "hinglish": ["shaam", "subah"], "hi": ["शाम", "सुबह"], "ta": ["மாலை", "காலை"]},
}
STREETS = ("Lake View Road", "Station Road", "Temple Street", "Park Avenue", "Garden Lane")
LANDMARKS = ("City Park", "SBI ATM", "Bus Stand", "Post Office")


class CoverageError(RuntimeError):
    pass


@dataclass
class Report:
    seen: int = 0                       # open NDRs in the TMS listing
    created: int = 0
    already_there: int = 0
    finished_now: int = 0               # left half-way by an interrupted run, now finished
    skipped: Counter = field(default_factory=Counter)
    customers: Counter = field(default_factory=Counter)
    results: Counter = field(default_factory=Counter)
    unexpected: list[str] = field(default_factory=list)


def _number(ndr_id: str, salt: str) -> int:
    """Stable per dataset row: the prefix in front of the last five characters differs between TMS accounts."""
    return int(hashlib.sha256(f"{salt}|{ndr_id[-5:]}".encode()).hexdigest()[:8], 16)


def customer_for(ndr_id: str, reason: str, preferred: str | None) -> tuple[str, str]:
    """(what the customer wants, the language they write). Hindi speakers often type Hindi in Latin letters; an unknown
    language can be any of the four."""
    n = _number(ndr_id, "wants") % 100
    wants = "slot"
    for wants, share in SHARES[reason].items():
        n -= share
        if n < 0:
            break
    pick = _number(ndr_id, "language")
    lang = {"en": "en", "ta": "ta", "hinglish": "hinglish", "hi": ("hi", "hinglish")[pick % 2]}.get(preferred or "", LANGS[pick % 4])
    return wants, lang


def next_message(conv: Conversation, ship: Shipment, ndr_id: str, wants: str, lang: str, said: int, refused: bool) -> str | None:
    """The simulated customer's next message, from what the agent asked. None: nothing more to say."""
    def line(topic: str, n: int | None = None) -> str:
        options = SAYS[topic][lang]
        return options[(_number(ndr_id, topic) if n is None else n) % len(options)]
    if conv.state not in convs.ACTIVE_STATES or conv.mode == "human":
        return None
    if wants == "unclear":
        return line("unclear", said)
    if wants in ("stop", "person"):
        return line(wants) if said == 0 else None
    topic = {"change": "slot", "undecided": "slot", "late": "slot"}.get(wants, wants)
    if conv.state == A.AWAITING_CONFIRMATION:
        if wants == "undecided":
            return None
        if wants == "change" and not refused:
            return line("no")
        return line("yes")
    if conv.state == A.COLLECTING_SLOT:
        return line("slot", 1 + _number(ndr_id, "slot") % 3) if refused else line("part_of_day")
    if conv.state in (A.COLLECTING_ADDRESS, A.VALIDATING_PINCODE):
        n = _number(ndr_id, "house")
        return f"Flat {n % 90 + 1}, {STREETS[n % 5]}, near {LANDMARKS[n % 4]}, {(ship.address or {}).get('pincode', '')}"
    if refused:
        return line("slot", 1 + _number(ndr_id, "slot") % 3)  # another day with its part of the day
    return line(topic, _number(ndr_id, topic) + said)


def check_environment(tenant: Tenant) -> None:
    s = get_settings()
    if not is_sandbox():
        raise CoverageError("the TMS is not the sandbox")
    if not tenant.is_console or tenant.label == "demo":
        raise CoverageError("only the console's own TMS account")
    if s.whatsapp_enabled or s.voice_provider != "none":
        raise CoverageError("switch WhatsApp and voice off (VOICE_PROVIDER=none): a simulated customer must never lead to a message or a call")


def _is_coverage(conv: Conversation | None) -> bool:
    return conv is not None and conv.source == "simulator" and "coverage" in (conv.context or {})


def _mark(db: Session, conv: Conversation, **kw) -> None:
    ctx = dict(conv.context or {})
    ctx["coverage"] = {**ctx.get("coverage", {}), **kw}
    conv.context = ctx
    db.commit()


async def _play(db: Session, conv: Conversation, ship: Shipment, ndr: NdrEvent, client: TmsClient) -> None:
    wants, lang = conv.context["coverage"]["customer"], conv.context["coverage"]["language"]
    inbound = [m for m in conv.messages if m.direction == "inbound"]
    said, refused = len(inbound), any(m.text in SAYS["no"][lang] for m in inbound)
    ticks = {"late": 1, "no_reply": 2}.get(wants, 0)
    while conv.reminders_sent < ticks and conv.state == A.WAITING and not said:  # silence: a reminder, then the desk
        before = conv.reminders_sent
        await convs.handle_customer_messages(db, conv, [], client, use_llm=False)
        if conv.reminders_sent == before:
            break
    if wants not in ("silent", "no_reply"):
        while said < MAX_TURNS:
            text = next_message(conv, ship, ndr.ndr_id, wants, lang, said, refused)
            if text is None:
                break
            refused = refused or text in SAYS["no"][lang]
            await convs.handle_customer_messages(db, conv, [text], client, use_llm=False)
            said += 1
    _mark(db, conv, done=True)


async def run(db: Session, tenant: Tenant, client: TmsClient, *, apply: bool, limit: int | None = None,
              progress: Callable[[Report], None] | None = None) -> Report:
    """Dry run unless `apply`. A second run continues where the first stopped and adds nothing that is there already."""
    check_environment(tenant)
    rep = Report()
    for conv in coverage_conversations(db, tenant):
        if conv.state in convs.DONE_STATES and not conv.context["coverage"].get("done") and apply:
            _mark(db, conv, done=True)  # stopped right after its last write
        rep.already_there += bool(conv.context["coverage"].get("done"))
    raws = [r async for r in client.iter_ndr("open")]
    rep.seen = len(raws)
    for raw in raws:
        if limit is not None and rep.created + rep.finished_now >= limit:
            break
        ship, ndr, _ = upsert_ndr(db, tenant, raw, source="poll")
        db.commit()
        conv = convs.latest_conversation(db, ship, ndr)
        block = block_of(db, ndr)
        if _is_coverage(conv):
            if conv.context["coverage"].get("done"):
                continue
        elif block:
            rep.skipped[BLOCKS[block]] += 1
            continue
        wants, lang = customer_for(ndr.ndr_id, ndr.reason_code, ndr.preferred_language)
        rep.customers[wants] += 1
        if not apply:
            continue
        resumed = conv is not None
        if conv is None:
            # the listing just said that the NDR is open; the TMS checks every write itself
            conv, _, _ = await convs.start_conversation(
                db, tenant, client, ship.awb, source="simulator", ndr_raw=raw, check_shipment=False,
                conversation_id=uuid.uuid5(uuid.NAMESPACE_URL, f"coverage|{tenant.key_fingerprint}|{ndr.ndr_id}").hex)
            _mark(db, conv, customer=wants, language=lang)
        await _play(db, conv, ship, ndr, client)
        rep.finished_now += resumed
        rep.created += not resumed
        rep.results[conv.outcome or conv.state] += 1
        if not _plausible(conv, wants):
            rep.unexpected.append(f"{ship.awb} {wants}/{lang}: {conv.state}/{conv.outcome}")
        if progress:
            progress(rep)
        await asyncio.sleep(0)
    return rep


def _plausible(conv: Conversation, wants: str) -> bool:
    """Did the conversation end where this customer wanted to go? Reported, never corrected."""
    want = {"slot": "reattempt", "change": "reattempt", "late": "reattempt", "address": "address_update", "prepaid": "prepaid", "returns": "rto", "stop": "opt_out"}.get(wants)
    if want == "opt_out":
        return conv.state == A.OPTED_OUT
    if want:
        return conv.outcome == want and conv.state in (A.RESOLVED, A.RTO_CONFIRMED)
    return conv.state == {"unclear": A.HUMAN_HANDOFF, "person": A.HUMAN_HANDOFF, "no_reply": A.HUMAN_HANDOFF, "silent": A.WAITING, "undecided": A.AWAITING_CONFIRMATION}[wants]


def coverage_conversations(db: Session, tenant: Tenant) -> list[Conversation]:
    return [c for c in db.scalars(select(Conversation).where(Conversation.source == "simulator", Conversation.tenant_id == tenant.id)) if _is_coverage(c)]
