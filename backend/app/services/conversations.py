"""Conversation orchestration: agent + database + TMS write-back + timeline."""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import timedelta
from weakref import WeakValueDictionary

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.agents import agent as A
from app.agents.llm import cost_usd, get_provider
from app.agents.nlu_rules import classify
from app.agents.safety import check_outgoing
from app.agents.templates import lang_or_default
from app.core.config import get_settings
from app.core.pii import redact_text
from app.core.text import clean_text
from app.integrations.tms.client import TmsClient, TmsError
from app.models.entities import Action, Conversation, LlmUsage, Message, NdrEvent, Shipment, Tenant, as_utc, utcnow
from app.services.actions import TmsExecutor, add_timeline, apply_tms_view, confirms, is_suppressed
from app.services.staff import CUSTOMER, SYSTEM, audit
from app.services.brands import settings_of
from app.services.ingest import upsert_ndr
from app.services.privacy import typed_address

NO_CALL_RE = re.compile(
    r"(?:don'?t|do not|never|no)\s+(?:phone\s+)?call|call\s+(?:mat|na|nahi|mat\s+karo)|"
    r"फ़?ोन\s+(?:मत|न)|कॉल\s+(?:मत|न)|அழைக்க\s+வேண்டாம்|கால்\s+பண்ண\s+வேண்டாம்", re.I)

log = logging.getLogger("conversations")

WRITE_OUTCOMES = {"reattempt", "address_update", "prepaid", "rto", "opt_out"}
RESCUE_OUTCOMES = {"reattempt", "address_update", "prepaid"}
DONE_STATES = {A.RESOLVED, A.RTO_CONFIRMED, A.OPTED_OUT, A.CLOSED}
ACTIVE_STATES = {A.NEW, A.CONTACTED, A.WAITING, A.COLLECTING_SLOT, A.COLLECTING_ADDRESS, A.VALIDATING_PINCODE,
                 A.AWAITING_CONFIRMATION, A.PROCESSING}

_locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()  # a lock lives as long as somebody holds or awaits it


def lock(key: str) -> asyncio.Lock:
    held = _locks.get(key)
    if held is None:
        held = _locks[key] = asyncio.Lock()
    return held


class NotFound(Exception):
    pass


class NdrClosed(Exception):
    pass


class PolicyViolation(Exception):
    pass


def scope_for(tenant: Tenant, conv: Conversation | None = None) -> str:
    """Phone-wide opt-out for real console traffic. Evaluator tenants and simulator conversations use
    shipment scope: every sandbox-created NDR carries the same placeholder phone number, so a phone-wide
    STOP there would silence unrelated test shipments."""
    if not tenant.is_console or (conv is not None and conv.source == "simulator"):
        return "shipment"
    return get_settings().opt_out_scope


def said_stop(db: Session, conv: Conversation | None, shipment: Shipment) -> bool:
    """Has the customer said STOP, here or in another conversation of the same phone number? Asked before anything reaches them:
    a conversation that was already open when they said STOP elsewhere knows nothing of it by itself."""
    tenant = db.get(Tenant, shipment.tenant_id)
    return (conv is not None and conv.state == A.OPTED_OUT) or is_suppressed(db, tenant, shipment, scope_for(tenant, conv))


def shipment_view(shipment: Shipment, ndr: NdrEvent) -> A.ShipmentView:
    brand = settings_of(shipment.brand)
    name = ndr.customer_name or (shipment.customer.name if shipment.customer else "")
    item = (shipment.items[0].get("name") if shipment.items else "") or ""
    addr = shipment.address or {}
    parts = [p.strip() for p in str(addr.get("line1", "")).split(",") if p.strip()]
    return A.ShipmentView(
        awb=shipment.awb, brand=brand.name, reason_code=ndr.reason_code,
        first_name=(name.split() or ["there"])[0], item=item, cod_amount=shipment.cod_amount,
        city=addr.get("city", ""), payment_mode=shipment.payment_mode,
        allowed_actions=brand.actions, tone=brand.tone, languages=brand.languages,
        greeting=brand.greeting, signoff=brand.signoff, known_names=[name] if name else [],
        known_address_parts=parts + [str(addr.get("pincode", ""))], pincode=str(addr.get("pincode", "") or ""),
    )


ACTION_NAMES = {"reattempt": "schedule_reattempt", "address_update": "update_address", "prepaid": "convert_to_prepaid",
                "rto": "confirm_rto", "opt_out": "opt_out"}


def structured_decision(res: A.TurnResult, ctx: dict, lang: str, replies: list[str]) -> dict:
    """The per-turn structured decision (M3). Built from what the agent actually did, never generated text:
    intent and extraction come from the parser (or the LLM fallback), action and status from the executor."""
    nlu = res.nlu or {}
    pending = (ctx or {}).get("pending") or {}
    if res.actions:
        act = res.actions[-1]
        action, status = ACTION_NAMES.get(act["type"], act["type"]), ("executed" if act["ok"] else f"failed:{act['error']}")
    elif pending:
        action, status = ACTION_NAMES.get(pending["type"], pending["type"]), "awaiting_confirmation"
    elif res.state == A.HUMAN_HANDOFF:
        action, status = "handoff_to_desk", "done"
    else:
        action, status = "reply_only", "none"
    addr = nlu.get("address") or {}
    extracted = {k: v for k, v in {
        "date": nlu.get("date"), "slot": nlu.get("slot"), "night_requested": nlu.get("night_requested") or None,
        "pincode": addr.get("pincode") or nlu.get("bare_pincode"),
        "address_line": addr.get("line1"), "landmark": addr.get("landmark"), "city": addr.get("city"),
    }.items() if v}
    return {"intent": res.intent, "language": lang, "confidence": nlu.get("confidence"),
            "understood_by": nlu.get("source", "rules"), "action": action, "action_status": status,
            "requires_confirmation": res.state == A.AWAITING_CONFIRMATION, "extracted_information": extracted,
            "next_state": res.state, "reason": res.decision, "customer_reply": " ".join(replies)}


def _initial_language(ndr: NdrEvent) -> str:
    return lang_or_default(ndr.preferred_language)


def _store_outbound(db: Session, conv: Conversation, texts: list[str], sender: str = "ai", language: str | None = None) -> list[str]:
    sent = []
    for text in texts:
        if check_outgoing(text):  # defence in depth: templates never trigger this
            log.error("blocked an unsafe outbound message in conversation %s", conv.id)
            continue
        db.add(Message(conversation_id=conv.id, direction="outbound", sender=sender, text=text, language=language or conv.language,
                       delivery_status="queued" if conv.channel == "whatsapp" else None))
        sent.append(text)
    if sent:
        conv.last_agent_at = utcnow()
        ctx = dict(conv.context or {})
        ctx["last_agent"] = sent[-1]
        conv.context = ctx
    return sent


def latest_conversation(db: Session, shipment: Shipment, ndr: NdrEvent) -> Conversation | None:
    return db.scalar(select(Conversation).where(Conversation.shipment_id == shipment.id,
                                                Conversation.ndr_event_id == ndr.id)
                     .order_by(Conversation.created_at.desc()))


async def start_conversation(db: Session, tenant: Tenant, client: TmsClient, awb: str, **kw,
                             ) -> tuple[Conversation, list[str], bool]:
    """Start (or return the existing) conversation for the shipment's current NDR.
    Returns (conversation, opener messages, created). One start at a time per shipment: the sync, a webhook and a
    desk click may come together, and each would otherwise find no conversation and open its own."""
    async with lock(f"start:{tenant.id}:{awb}"):
        return await _start_conversation(db, tenant, client, awb, **kw)


async def _start_conversation(db: Session, tenant: Tenant, client: TmsClient, awb: str, *, source: str = "live",
                              ndr_raw: dict | None = None, check_shipment: bool = True,
                              channel: str = "web", pilot_recipient: str | None = None,
                              conversation_id: str | None = None, only_open: bool = False,
                              ) -> tuple[Conversation, list[str], bool]:
    if ndr_raw is None:
        ndr_raw = await client.find_ndr(awb)
        if ndr_raw is None:
            raise NotFound(f"No NDR found in the TMS for AWB {awb}")
    shipment, ndr, _ = upsert_ndr(db, tenant, ndr_raw, source=source if source in ("eval", "demo") else "poll")

    existing = latest_conversation(db, shipment, ndr)
    if existing is not None:
        outbound = [m.text for m in existing.messages if m.direction == "outbound"]
        return existing, outbound[:1], False

    if check_shipment:
        try:
            apply_tms_view(shipment, await client.get_shipment(shipment.awb))
        except TmsError as exc:  # non-fatal: we still have the NDR record
            log.warning("shipment lookup failed for new conversation: %s", exc.code)
    if only_open and (ndr.tms_status != "open" or shipment.status != "NDR"):
        db.commit()  # keep what the TMS just said, contact nobody
        raise NdrClosed(awb)

    lang = _initial_language(ndr)
    conv = Conversation(tenant_id=tenant.id, shipment_id=shipment.id, ndr_event_id=ndr.id, source=source,
                        state=A.NEW, language=lang, channel=channel,
                        context={"pilot_recipient": pilot_recipient} if pilot_recipient else {})
    if conversation_id:
        conv.id = conversation_id
    db.add(conv)
    db.flush()
    if is_suppressed(db, tenant, shipment, scope_for(tenant, conv)):
        conv.state, conv.outcome = A.OPTED_OUT, None
        add_timeline(db, shipment, "SUPPRESSED", conversation=conv,
                     ai_decision="customer previously opted out: not contacted")
        db.commit()
        return conv, [], True
    agent = A.NdrAgent(shipment_view(shipment, ndr), executor=None, ops_contact=get_settings().ops_contact)  # type: ignore[arg-type]
    opener = _store_outbound(db, conv, agent.opener(lang), language=agent.speaks(lang))
    conv.state = A.WAITING
    add_timeline(db, shipment, "CONTACTED", conversation=conv,
                 ai_decision=f"opened conversation for {ndr.reason_code} in {agent.speaks(lang)}")
    db.commit()
    return conv, opener, True


def _merge_outcome(current: str | None, new: str | None) -> str | None:
    if not new:
        return current
    if current in WRITE_OUTCOMES and new not in WRITE_OUTCOMES:
        return current
    return new


def _load(db: Session, conv: Conversation) -> tuple[Shipment, NdrEvent, Tenant]:
    shipment = db.get(Shipment, conv.shipment_id)
    ndr = db.get(NdrEvent, conv.ndr_event_id) if conv.ndr_event_id else None
    tenant = db.get(Tenant, conv.tenant_id)
    if not shipment or not ndr or not tenant:
        raise NotFound("conversation data incomplete")
    return shipment, ndr, tenant


async def handle_customer_messages(db: Session, conv: Conversation, texts: list[str], client: TmsClient, *,
                                   llm=None, use_llm: bool = True, external_ids: list[str] | None = None) -> list[str]:
    async with lock(conv.id):
        db.refresh(conv)
        shipment, ndr, tenant = _load(db, conv)
        if not texts:
            return await _handle_silence(db, conv, shipment, ndr)
        replies: list[str] = []
        for i, raw_text in enumerate(texts):
            text = clean_text(raw_text or "").strip()[:2000]
            if not text:
                continue
            provider = llm if llm is not None else (get_provider() if use_llm else None)
            ext = external_ids[i] if external_ids and i < len(external_ids) else None
            replies += await _handle_one(db, conv, shipment, ndr, tenant, client, text, provider, ext)
        return replies


async def _handle_one(db: Session, conv: Conversation, shipment: Shipment, ndr: NdrEvent, tenant: Tenant,
                      client: TmsClient, text: str, provider, external_id: str | None = None) -> list[str]:
    msg = Message(conversation_id=conv.id, direction="inbound", sender="customer", text=text, external_id=external_id)
    db.add(msg)
    conv.last_customer_at = utcnow()
    view = shipment_view(shipment, ndr)
    masked = redact_text(text, view.known_names, view.known_address_parts + sorted(typed_address(text)))

    if said_stop(db, conv, shipment):
        conv.state = A.OPTED_OUT
        add_timeline(db, shipment, "CUSTOMER_MESSAGE", conversation=conv, customer_text=masked,
                     ai_decision="customer opted out: nothing sent")
        db.commit()
        return []
    if conv.mode == "human" and classify(text).intent != "opt_out":  # a STOP counts whoever is answering the customer
        add_timeline(db, shipment, "CUSTOMER_MESSAGE", conversation=conv, customer_text=masked,
                     ai_decision="desk has taken over: AI silent", human=True)
        db.commit()
        return []
    return await _answer(db, conv, shipment, ndr, tenant, client, msg, view, masked, provider)


async def _answer(db: Session, conv: Conversation, shipment: Shipment, ndr: NdrEvent, tenant: Tenant, client: TmsClient,
                  msg: Message, view: A.ShipmentView, masked: str, provider, note: str = "") -> list[str]:
    """The agent's turn on one stored message."""
    text = msg.text
    executor = TmsExecutor(db, tenant, client, shipment, ndr, conv, actor="ai", opt_out_scope=scope_for(tenant, conv))
    agent = A.NdrAgent(view, executor, llm=provider, ops_contact=get_settings().ops_contact)
    res, ctx, lang = await agent.on_message(text, conv.state, dict(conv.context or {}), conv.language)

    msg.intent, msg.language = res.intent, lang
    conv.language = lang
    if NO_CALL_RE.search(text):
        if not ctx.get("no_calls") and conv.source != "demo":
            audit(db, "no calls request", actor=CUSTOMER, target=shipment.awb, result="done", detail=f"conversation {conv.id} ({conv.source})")
        ctx = {**ctx, "no_calls": True}  # voice-call consent withdrawn; the chat goes on unless "don't call me" was all they said (a STOP, see opt_out.py)
    conv.context = ctx
    conv.state = res.state
    conv.outcome = _merge_outcome(conv.outcome, res.outcome)
    if res.handoff_reason:
        conv.handoff_reason = res.handoff_reason
    if res.state in DONE_STATES and conv.resolved_at is None:
        conv.resolved_at = utcnow()
    if res.llm_usage:
        u = res.llm_usage
        db.add(LlmUsage(conversation_id=conv.id, model=u["model"], input_tokens=u["input_tokens"],
                        output_tokens=u["output_tokens"], cost_usd=cost_usd(u["input_tokens"], u["output_tokens"])))
    sent = _store_outbound(db, conv, res.replies, language=agent.speaks(lang))
    msg.nlu = {**(res.nlu or {}), "decision": structured_decision(res, ctx, lang, sent)}
    api_action = ", ".join(a["type"] for a in res.actions) or None
    api_result = ", ".join(("ok" if a["ok"] else f"failed: {a['error']}") for a in res.actions) or None
    add_timeline(db, shipment, "CUSTOMER_MESSAGE", conversation=conv, customer_text=masked,
                 ai_decision=f"{note}[{res.intent}] {res.decision}", api_action=api_action, api_result=api_result,
                 detail={"state": res.state, "language": lang, "nlu_source": (res.nlu or {}).get("source")})
    if res.handoff_reason:
        add_timeline(db, shipment, "HANDOFF", conversation=conv, ai_decision=f"handed to NDR desk: {res.handoff_reason}")
    db.commit()
    return sent


async def _handle_silence(db: Session, conv: Conversation, shipment: Shipment, ndr: NdrEvent) -> list[str]:
    if conv.mode == "human" or conv.state == A.OPTED_OUT:
        return []
    if said_stop(db, conv, shipment):
        conv.state = A.OPTED_OUT
        add_timeline(db, shipment, "SUPPRESSED", conversation=conv, ai_decision="customer opted out elsewhere: no reminder")
        db.commit()
        return []
    agent = A.NdrAgent(shipment_view(shipment, ndr), executor=None, ops_contact=get_settings().ops_contact)  # type: ignore[arg-type]
    res = agent.on_silence(conv.state, conv.reminders_sent, conv.language)
    sent = _store_outbound(db, conv, res.replies, language=agent.speaks(conv.language))
    if sent:
        conv.reminders_sent += 1
        add_timeline(db, shipment, "REMINDER", conversation=conv, ai_decision=res.decision)
    conv.state = res.state
    if res.handoff_reason:
        conv.handoff_reason = res.handoff_reason
        conv.outcome = _merge_outcome(conv.outcome, res.outcome)
        add_timeline(db, shipment, "HANDOFF", conversation=conv, ai_decision=res.decision)
        if res.handoff_reason == "no_reply" and conv.source != "eval":
            await _maybe_voice_call(db, conv, shipment, ndr)
    db.commit()
    return sent


async def _maybe_voice_call(db: Session, conv: Conversation, shipment: Shipment, ndr: NdrEvent) -> None:
    from app.services.voice import request_call

    view = shipment_view(shipment, ndr)
    await request_call(db, conv, shipment, ndr, language=conv.language, brand=view.brand, item=view.item)


# ------------------------------------------------------------------ desk operations
def owner_of(conv: Conversation) -> dict | None:
    """The person who took the conversation over: {id, name}. None if nobody did, or if it was the shared token, which names nobody."""
    return (conv.context or {}).get("owner") if conv.mode == "human" else None


def takeover(db: Session, conv: Conversation, operator: str = "desk", staff_id: int | None = None) -> Conversation:
    shipment = db.get(Shipment, conv.shipment_id)
    before = owner_of(conv)
    conv.mode = "human"
    ctx = dict(conv.context or {})
    ctx["handoff_locked"] = True
    ctx.pop("owner", None)
    if staff_id is not None:
        ctx["owner"] = {"id": staff_id, "name": operator}
    conv.context = ctx
    if conv.state not in DONE_STATES:
        conv.state = A.HUMAN_HANDOFF
        conv.handoff_reason = conv.handoff_reason or "desk_takeover"
    add_timeline(db, shipment, "HUMAN_TAKEOVER", conversation=conv, ai_decision=f"{operator} took over{' from a colleague' if before and before['id'] != staff_id else ''}; AI paused",
                 human=True)
    db.commit()
    return conv


def resume_ai(db: Session, conv: Conversation, operator: str = "desk") -> Conversation:
    shipment = db.get(Shipment, conv.shipment_id)
    conv.mode = "ai"
    ctx = dict(conv.context or {})
    ctx["handoff_locked"] = False
    ctx.pop("pending", None)
    ctx.pop("owner", None)
    conv.context = ctx
    if conv.state == A.HUMAN_HANDOFF:
        conv.state = A.WAITING
    add_timeline(db, shipment, "AI_RESUMED", conversation=conv, ai_decision=f"{operator} returned control to the AI",
                 human=True)
    db.commit()
    return conv


async def answer_waiting(db: Session, conv: Conversation, client: TmsClient, *, llm=None) -> list[str]:
    """After the hand-back: one answer to what the customer wrote while the desk had the conversation and nobody answered.

    Only one message is put to the agent, the latest that says something definite. The proposal from before the takeover is gone
    (resume_ai), so a "yes" among them has nothing to confirm: it can never become a TMS write."""
    if conv.mode != "ai" or conv.state == A.OPTED_OUT:
        return []
    shipment, ndr, tenant = _load(db, conv)
    if said_stop(db, conv, shipment):
        return []
    last_out = db.scalar(select(Message.id).where(Message.conversation_id == conv.id, Message.direction == "outbound").order_by(Message.id.desc()).limit(1)) or 0
    waiting = [m for m in db.scalars(select(Message).where(Message.conversation_id == conv.id, Message.direction == "inbound", Message.id > last_out)
                                     .order_by(Message.id)).all() if m.nlu is None]
    if not waiting:
        return []
    said = {m.id: classify(m.text).intent for m in waiting}
    stops = [m for m in waiting if said[m.id] == "opt_out"]  # one written before STOP was read during a takeover
    definite = [m for m in waiting if said[m.id] not in ("unclear", "off_topic", "yes", "no")]
    msg = (stops or definite or waiting)[-1]
    view = shipment_view(shipment, ndr)
    masked = redact_text(msg.text, view.known_names, view.known_address_parts + sorted(typed_address(msg.text)))
    return await _answer(db, conv, shipment, ndr, tenant, client, msg, view, masked, llm if llm is not None else get_provider(), "after the hand-back: ")


def operator_message(db: Session, conv: Conversation, text: str, operator: str = "desk") -> Message:
    shipment = db.get(Shipment, conv.shipment_id)
    if said_stop(db, conv, shipment):
        raise PolicyViolation("Customer opted out: messaging is blocked")
    if conv.mode != "human":
        raise PolicyViolation("Take over the conversation before messaging the customer")
    violations = check_outgoing(text)
    if violations:
        raise PolicyViolation("Message blocked: it promises a refund, discount or free delivery")
    msg = Message(conversation_id=conv.id, direction="outbound", sender="human", text=text.strip()[:2000],
                  language=conv.language, delivery_status="queued" if conv.channel == "whatsapp" else None)
    db.add(msg)
    conv.last_agent_at = utcnow()
    add_timeline(db, shipment, "HUMAN_MESSAGE", conversation=conv, ai_decision=f"{operator} replied", human=True)
    db.commit()
    return msg


async def operator_action(db: Session, conv: Conversation, client: TmsClient, action: str, payload: dict,
                          operator: str = "desk"):
    shipment, ndr, tenant = _load(db, conv)
    if action not in A.SUPPORTED_ACTIONS:
        raise PolicyViolation(f"Unsupported action {action}")
    if action not in settings_of(shipment.brand).actions:  # the brand's rule binds the desk too, not only the AI
        raise PolicyViolation(f"{shipment.brand.name} does not allow this action. A supervisor can change that in Brand settings.")
    if action == "address_update":
        check = await TmsExecutor(db, tenant, client, shipment, ndr, conv).check_pincode(str(payload.get("pincode", "")))
        if check is not None and not check.get("serviceable"):
            raise PolicyViolation("Pincode is invalid or not serviceable")
    executor = TmsExecutor(db, tenant, client, shipment, ndr, conv, actor="human", opt_out_scope=scope_for(tenant, conv))
    out = await executor.execute(action, payload)
    if out.ok:
        conv.outcome = _merge_outcome(conv.outcome, action)
        conv.state = A.RTO_CONFIRMED if action == "rto" else A.RESOLVED
        conv.resolved_at = conv.resolved_at or utcnow()
        db.commit()
    return out


def recoverable():
    """Writes whose outcome is unknown. One that was never tried may be on its way in another request right now, so it only counts
    after a few minutes (a crash left it behind)."""
    return select(Action).where(Action.status == "pending", Action.attempts < 8,
                                or_(Action.attempts > 0, Action.created_at < utcnow() - timedelta(minutes=5)),
                                Action.tenant_id.not_in(select(Tenant.id).where(Tenant.label == "demo")))


def withdrawn(db: Session, row: Action, conv: Conversation | None, shipment: Shipment) -> str | None:
    """Why a write that is still unconfirmed must not be sent again, or None.

    The customer's yes was given for that moment. If the customer has written anything but another yes since, that yes may no
    longer hold ("no wait, deliver it"), so the write is not repeated behind their back. The same if the desk took over."""
    if row.type == "opt_out":
        return None  # STOP is always carried through
    if said_stop(db, conv, shipment):
        return "the customer opted out"
    if conv is None or row.actor != "ai":
        return None  # the desk's own action: its decision
    if conv.mode == "human":
        return "the desk took over"
    if row.type not in settings_of(shipment.brand).actions:
        return "the brand switched this action off"
    said = db.scalars(select(Message).where(Message.conversation_id == conv.id, Message.direction == "inbound")
                      .order_by(Message.id.desc())).all()
    for m in said:
        d = (m.nlu or {}).get("decision") or {}
        if d.get("action") == ACTION_NAMES[row.type] and str(d.get("action_status", "")).startswith("failed:"):
            return None  # this is the yes the write belongs to, and nothing else came after it
        if m.nlu is None and as_utc(m.created_at) <= as_utc(row.created_at):
            return None  # the server stopped in the middle of that turn
        if m.intent != "yes":
            return "the customer wrote again"
    return None


async def _stop_retry(db: Session, row: Action, conv: Conversation | None, shipment: Shipment, client: TmsClient, why: str) -> None:
    """Ask the TMS once whether the earlier attempt arrived after all; nothing is written. Then the desk has the case."""
    try:
        seen = await client.get_shipment(shipment.awb)
    except TmsError:
        return  # still unknown: look again in the next run
    landed = confirms(row.type, row.payload, seen)
    apply_tms_view(shipment, {**seen, "opted_out": True} if shipment.opted_out and isinstance(seen, dict) else seen)
    row.status, row.completed_at = ("succeeded" if landed else "failed"), utcnow()
    row.error = None if landed else f"WITHDRAWN: {why} before the TMS confirmed; not sent again"
    if landed:
        row.response = seen
    add_timeline(db, shipment, "WRITE_WITHDRAWN", conversation=conv, api_action=f"GET shipment ({row.type})",
                 api_result=f"{why}: " + ("the first attempt had arrived; the desk must check it" if landed else "not sent again"))
    audit(db, f"TMS {row.type}", actor=SYSTEM, target=shipment.awb, result="done" if landed else "withdrawn", detail=f"recovery, {why}")
    if landed and conv is not None and conv.state != A.OPTED_OUT:
        conv.state, conv.handoff_reason = A.HUMAN_HANDOFF, "withdrawn_write_arrived"
        conv.outcome = _merge_outcome(conv.outcome, row.type)
    db.commit()


async def retry_pending_actions(db: Session, make_client) -> int:
    """Background recovery: re-send writes whose outcome is unknown, with the same key."""
    rows = db.scalars(recoverable()).all()
    done = 0
    for row in rows:
        shipment = db.get(Shipment, row.shipment_id)
        conv = db.get(Conversation, row.conversation_id) if row.conversation_id else None
        tenant = db.get(Tenant, row.tenant_id)
        ndr = db.get(NdrEvent, conv.ndr_event_id) if conv and conv.ndr_event_id else None
        if not (shipment and tenant and ndr):
            continue
        from app.services.tenants import tenant_api_key

        async with lock(conv.id), make_client(tenant_api_key(tenant)) as client:  # not while the customer's next message is handled
            for x in (row, conv, shipment):
                db.refresh(x)
            if row.status != "pending":
                continue
            why = withdrawn(db, row, conv, shipment)
            if why:
                await _stop_retry(db, row, conv, shipment, client, why)
                continue
            ex = TmsExecutor(db, tenant, client, shipment, ndr, conv, actor=row.actor, recovery=True)
            out = await ex.send(row)
        if out.ok and conv is not None and row.type != "opt_out":
            done += 1
            conv.outcome = _merge_outcome(conv.outcome, row.type)
            if conv.mode == "ai" and conv.handoff_reason == "tms_unavailable":
                agent = A.NdrAgent(shipment_view(shipment, ndr), executor=None,  # type: ignore[arg-type]
                                   ops_contact=get_settings().ops_contact)
                lang = agent.speaks(conv.language)
                text = agent._r({"reattempt": "reattempt_done", "address_update": "address_done",
                                 "prepaid": "prepaid_done", "rto": "rto_done"}[row.type], lang, **_done_kwargs(agent, row, lang))
                _store_outbound(db, conv, [text], language=lang)
                conv.state = A.RTO_CONFIRMED if row.type == "rto" else A.RESOLVED
                conv.resolved_at = conv.resolved_at or utcnow()
            db.commit()
    return done


def _done_kwargs(agent: A.NdrAgent, row, lang: str) -> dict:
    from datetime import date

    from app.agents import templates as tpl
    if row.type == "reattempt":
        d = date.fromisoformat(row.payload["date"])
        return {"date": tpl.date_label(d, agent.today, lang), "slot": tpl.slot_label(row.payload["slot"], lang),
                "cod": ""}
    if row.type == "prepaid":
        url = (row.response or {}).get("payment_link")
        return {"link": agent._r("payment_link", lang, url=url) if url else ""}
    return {}


def recipient_phone(conv: Conversation | None, shipment: Shipment) -> str:
    """Where WhatsApp messages and calls for this conversation go: the pilot tester's own number
    for a pilot-mode test conversation, otherwise the customer's number from the TMS."""
    from app.core.phones import normalize_phone
    pilot = ((conv.context or {}).get("pilot_recipient") if conv else None) or ""
    return normalize_phone(pilot or (shipment.customer.phone if shipment.customer else ""))
