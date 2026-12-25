"""One workflow status and one next action per NDR, from the first import to the end.

The links are the database's own: an NDR event belongs to one shipment (found by AWB within the same TMS account), a conversation to
one NDR event. Nothing is matched by name, phone or likeness.

Status           Meaning
NDR_DETECTED     imported, but the agent must not start (see `block`)
AWAITING_CONTACT eligible, nobody has been contacted
AWAITING_RESPONSE contacted, the customer has not answered yet
CONVERSATION_STARTED the customer answered and the conversation is open
RESOLVED         finished, by a conversation or in the TMS
RTO_CONFIRMED, ESCALATED, OPTED_OUT

Everything here only reads. "Prepare" means: say what would be done next and why; sending stays with the sync and the desk.
"""
from __future__ import annotations

from collections import Counter
from datetime import timedelta

from sqlalchemy import String, and_, case, cast, exists, func, null, or_, select
from sqlalchemy.orm import Session, aliased

from app.agents import agent as A
from app.agents.templates import lang_or_default
from app.core.config import get_settings
from app.core.pii import mask_name, mask_note
from app.models.entities import Action, Conversation, Customer, Message, NdrEvent, OptOut, Shipment, Tenant, TimelineEvent, as_utc
from app.services.brands import settings_of
from app.services.conversations import ACTIVE_STATES, shipment_view
from app.services.ingest import KNOWN_REASONS
from app.services.privacy import address_parts, masked
from app.services.origins import SCOPES, is_sandbox, scope_of

STATUSES = ("NDR_DETECTED", "AWAITING_CONTACT", "AWAITING_RESPONSE", "CONVERSATION_STARTED", "RESOLVED", "RTO_CONFIRMED", "ESCALATED",
            "OPTED_OUT")
BLOCKS = {
    "demo": "Demo record: it can be read, not contacted",
    "other_account": "Belongs to an evaluator's own TMS account, not to the desk",
    "opted_out": "The customer said STOP: never contact again",
    "has_conversation": "A conversation exists already: it is continued, not started again",
    "newer_ndr": "A newer NDR of the same shipment replaces this one",
    "closed": "The TMS has closed this NDR",
    "no_customer": "No customer contact in the TMS record",
    "unknown_reason": "The agent does not know this NDR reason",
}
# what the agent works towards for each reason; it always asks, and writes only after an explicit yes
OFFERS = {
    "CUSTOMER_NOT_REACHABLE": ["reattempt"], "FUTURE_DELIVERY_REQUESTED": ["reattempt"], "ADDRESS_ISSUE": ["address_update"],
    "COD_NOT_READY": ["prepaid", "reattempt"], "CUSTOMER_REFUSED": ["reattempt", "rto"],
}


def latest_conversations():
    """Newest conversation per NDR event, as a subquery to join on."""
    return (select(Conversation.ndr_event_id, func.max(Conversation.created_at).label("mx"))
            .where(Conversation.ndr_event_id.is_not(None)).group_by(Conversation.ndr_event_id).subquery())


def _suppressed():
    """Same rule as actions.is_suppressed: the shipment's flag, its AWB, or (console account) the phone number."""
    keys = [OptOut.phone_hash == "awb:" + Shipment.awb]
    if get_settings().opt_out_scope == "phone":
        keys.append(OptOut.phone_hash.in_(select(Customer.phone_hash).where(Customer.id == Shipment.customer_id)
                                             .correlate(Shipment)))
    return or_(Shipment.opted_out.is_(True), exists().where(OptOut.tenant_id == Shipment.tenant_id, or_(*keys)).correlate(Shipment))


def block_column():
    """Why the agent may not start a conversation, or NULL if it may. Needs NdrEvent, Shipment and the (outer joined) Conversation."""
    newer = aliased(NdrEvent)
    return case(
        (NdrEvent.source == "demo", "demo"),
        (Shipment.tenant_id.not_in(select(Tenant.id).where(Tenant.is_console.is_(True))), "other_account"),
        (_suppressed(), "opted_out"),
        (Conversation.id.is_not(None), "has_conversation"),
        (exists().where(newer.shipment_id == Shipment.id, newer.id > NdrEvent.id).correlate(Shipment, NdrEvent), "newer_ndr"),
        (or_(NdrEvent.tms_status != "open", Shipment.status != "NDR"), "closed"),
        (Shipment.customer_id.is_(None), "no_customer"),
        (NdrEvent.reason_code.not_in(sorted(KNOWN_REASONS)), "unknown_reason"),
        else_=cast(null(), String))


def status_column():
    active = Conversation.state.in_(sorted(ACTIVE_STATES))
    block = block_column()
    return case(
        (and_(Conversation.id.is_not(None), or_(Conversation.state == A.HUMAN_HANDOFF, Conversation.mode == "human")), "ESCALATED"),
        (or_(Conversation.state == A.RTO_CONFIRMED, Shipment.status == "RTO_CONFIRMED"), "RTO_CONFIRMED"),
        (Conversation.state == A.OPTED_OUT, "OPTED_OUT"),
        (and_(active, Conversation.last_customer_at.is_(None)), "AWAITING_RESPONSE"),
        (active, "CONVERSATION_STARTED"),
        (Conversation.id.is_not(None), "RESOLVED"),
        (block == "opted_out", "OPTED_OUT"),
        (or_(NdrEvent.tms_status != "open", Shipment.status != "NDR"), "RESOLVED"),
        (block.is_(None), "AWAITING_CONTACT"),
        else_="NDR_DETECTED")


def in_scope(scope: str):
    """operational: the desk's NDRs, contacted or not. evaluation and demo: only their own records."""
    if scope == "operational":
        return or_(Conversation.source.in_(SCOPES[scope]),
                   and_(Conversation.id.is_(None), NdrEvent.source.not_in(["eval", "demo"])))
    return func.coalesce(Conversation.source, NdrEvent.source).in_(SCOPES[scope])


def with_conversation(q):
    """Joins the shipment and the newest conversation to a query on NdrEvent."""
    newest = latest_conversations()
    return (q.join(Shipment, and_(Shipment.id == NdrEvent.shipment_id, Shipment.tenant_id == NdrEvent.tenant_id))
            .outerjoin(newest, newest.c.ndr_event_id == NdrEvent.id)
            .outerjoin(Conversation, and_(Conversation.ndr_event_id == NdrEvent.id, Conversation.created_at == newest.c.mx)))


def next_action(status: str, conv: Conversation | None, block: str | None) -> str:
    if status == "AWAITING_CONTACT":
        return "contact_customer"
    if status in ("RESOLVED", "RTO_CONFIRMED"):
        return "none"
    if status == "OPTED_OUT":
        return "never_contact"
    if status == "ESCALATED":
        return "desk_reply"
    if conv is None:
        return "blocked"
    if (conv.context or {}).get("pending"):
        return "wait_for_confirmation"
    if conv.last_customer_at and conv.last_agent_at and as_utc(conv.last_customer_at) > as_utc(conv.last_agent_at):
        return "answer_customer"
    if conv.source not in SCOPES["operational"]:
        return "wait_for_reply"  # the reminder job leaves tests alone
    return "send_reminder" if conv.reminders_sent == 0 else "hand_to_desk"


def latest_actions(db: Session, shipment_ids: list[int]) -> dict[int, TimelineEvent]:
    if not shipment_ids:
        return {}
    last = select(func.max(TimelineEvent.id)).where(TimelineEvent.shipment_id.in_(shipment_ids)).group_by(TimelineEvent.shipment_id)
    return {e.shipment_id: e for e in db.scalars(select(TimelineEvent).where(TimelineEvent.id.in_(last)))}


def messages_and_writes(db: Session, conversations: list[Conversation]) -> dict[str, dict]:
    """Per conversation: the latest customer message and agent answer (masked) and the latest TMS write with its real result."""
    ids = [c.id for c in conversations]
    if not ids:
        return {}
    out: dict[str, dict] = {i: {"customer_message": None, "agent_message": None, "writeback": None} for i in ids}
    ndrs = {c.id: (c.shipment_id, c.ndr_event_id) for c in conversations}
    ships = {s.id: s for s in db.scalars(select(Shipment).where(Shipment.id.in_({a for a, _ in ndrs.values()})))}
    events = {n.id: n for n in db.scalars(select(NdrEvent).where(NdrEvent.id.in_({b for _, b in ndrs.values() if b})))}
    said: dict[str, list[Message]] = {i: [] for i in ids}
    hidden: dict[str, list[str]] = {}
    for m in db.scalars(select(Message).where(Message.conversation_id.in_(ids)).order_by(Message.id)):
        said[m.conversation_id].append(m)
    for c in conversations:
        ship, ndr = (d.get(k) for d, k in zip((ships, events), ndrs[c.id]))
        names = shipment_view(ship, ndr).known_names if ship and ndr else []
        parts = hidden[c.id] = address_parts(ship, [c], said[c.id])
        for m in said[c.id]:  # in order, so the latest of each side stays
            out[c.id]["customer_message" if m.direction == "inbound" else "agent_message"] = {
                "text": masked(m.text, names, parts), "at": _iso(m.created_at), "sender": m.sender}
    last = select(func.max(Action.id)).where(Action.conversation_id.in_(ids)).group_by(Action.conversation_id)
    for a in db.scalars(select(Action).where(Action.id.in_(last))):
        out[a.conversation_id]["writeback"] = {"type": a.type, "status": a.status, "http_status": a.http_status, "attempts": a.attempts,
                                               "error": mask_note(a.error, [], hidden.get(a.conversation_id)), "at": _iso(a.completed_at or a.created_at)}
    return out


def _iso(dt) -> str | None:
    dt = as_utc(dt)
    return dt.isoformat() if dt else None


def simulation_block(block: str | None, source: str | None) -> str | None:
    """Why this NDR cannot be simulated, or None. A simulation writes to the TMS, so it needs the sandbox, and it never joins a
    conversation that belongs to a customer or to an evaluation run."""
    if not is_sandbox():
        return "Simulation writes to the TMS, so it only runs against the TMS sandbox"
    if block == "has_conversation":
        return None if source == "simulator" else "This shipment already has a conversation that is not a simulation"
    return BLOCKS[block] if block else None


def block_of(db: Session, ndr: NdrEvent) -> str | None:
    return db.scalar(with_conversation(select(block_column()).select_from(NdrEvent)).where(NdrEvent.id == ndr.id))


def plan(db: Session, shipment: Shipment, ndr: NdrEvent, *, reveal: bool = False) -> dict:
    """What the agent would do next for this NDR, and which rules hold. Sends and stores nothing."""
    s = get_settings()
    status, block, conv = db.execute(with_conversation(
        select(status_column(), block_column(), Conversation).select_from(NdrEvent)).where(NdrEvent.id == ndr.id)).first()
    step = next_action(status, conv, block)
    due = None
    if conv is not None and conv.last_agent_at and step in ("send_reminder", "hand_to_desk"):
        due = as_utc(conv.last_agent_at) + timedelta(
            minutes=s.reminder_after_minutes if step == "send_reminder" else s.handoff_after_reminder_minutes)
    message = None
    if step == "contact_customer":
        view = shipment_view(shipment, ndr)
        if not reveal:
            view.first_name = mask_name(view.first_name)
        message = A.NdrAgent(view, executor=None, ops_contact=s.ops_contact).opener(  # type: ignore[arg-type]
            lang_or_default(ndr.preferred_language))[0]
    allowed = settings_of(shipment.brand).actions
    return {
        "status": status, "eligible": block is None, "blocked_by": block, "blocked_reason": BLOCKS.get(block) if block else None,
        "next_action": step, "due_at": due.isoformat() if due else None, "message_preview": message,
        "language": conv.language if conv else lang_or_default(ndr.preferred_language),
        "offers": [a for a in OFFERS.get(ndr.reason_code, []) if a in allowed] if step == "contact_customer" else [],
        "starts": ("automatic" if s.auto_contact_new_ndrs else "desk") if step == "contact_customer" else None,
        "channels": {"web_chat": True, "whatsapp": bool(s.whatsapp_enabled and s.whatsapp_allowlist),
                     "voice": s.voice_provider == "twilio" and bool(s.whatsapp_allowlist or s.pilot_phone)},
        "simulation": {"allowed": (why := simulation_block(block, conv.source if conv else None)) is None, "reason": why},
        **((messages_and_writes(db, [conv])[conv.id]) if conv else {"customer_message": None, "agent_message": None, "writeback": None}),
        "conversation": {"id": conv.id, "scope": scope_of(conv.source)} if conv else None,
        "limits": {"reminders": 1, "unclear_answers": A.MAX_UNCLEAR, "voice_calls": s.voice_max_attempts},
    }


def summary(db: Session) -> dict:
    """Counts of the links and of each status, over all records. Demo records are left out."""
    st, bl = status_column().label("st"), block_column().label("bl")
    rows = db.execute(with_conversation(select(NdrEvent.id, NdrEvent.shipment_id, NdrEvent.reason_code, NdrEvent.attempt_no,
                                               st, bl, Conversation.source, NdrEvent.source).select_from(NdrEvent))
                      .where(NdrEvent.source != "demo")).all()
    parts = ("operational", "simulation", "evaluation")
    scoped: dict[str, Counter] = {k: Counter() for k in parts}
    ships: dict[str, set] = {k: set() for k in ("all", *parts, "eligible")}
    reasons, blocks = Counter(), Counter()
    demo_open, not_for_demo = set(), {}  # NDRs a simulated customer may answer, and why the others may not
    for _, ship, reason, _, status, block, conv_source, ndr_source in rows:
        scope = scope_of(conv_source or ndr_source)
        scoped[scope][status] += 1
        ships["all"].add(ship)
        if conv_source:
            ships[scope].add(ship)
        if block is None or conv_source in SCOPES["simulation"]:  # a simulation only ever starts on an eligible NDR
            demo_open.add(ship)
        else:
            not_for_demo[ship] = block
        if block is None:
            ships["eligible"].add(ship)
            reasons[reason] += 1
        else:
            blocks[block] += 1

    talks, writes = Counter(), Counter()
    for source, k in db.execute(select(Conversation.source, func.count(Conversation.id)).group_by(Conversation.source)):
        talks[scope_of(source)] += k
    for source, state, k in db.execute(select(Conversation.source, Action.status, func.count(Action.id))
                                       .join(Conversation, Conversation.id == Action.conversation_id).group_by(Conversation.source, Action.status)):
        writes[scope_of(source), state] += k

    def n(q) -> int:
        return db.scalar(q) or 0
    real = Shipment.awb.not_like("DEMO-%")
    total = n(select(func.count(Shipment.id)).where(real))
    same_awb = select(Shipment.awb).where(real).group_by(Shipment.awb).having(func.count() > 1).subquery()
    twice = (select(Conversation.ndr_event_id).where(Conversation.ndr_event_id.is_not(None))
             .group_by(Conversation.ndr_event_id).having(func.count() > 1).subquery())
    demo_blocks = Counter(b for ship, b in not_for_demo.items() if ship not in demo_open)
    demo_status = scoped["simulation"]
    # valid: on the shipment of its own NDR, in the same TMS account, with messages
    linked = [ship for ship, in db.execute(
        select(Conversation.shipment_id).join(NdrEvent, and_(NdrEvent.id == Conversation.ndr_event_id, NdrEvent.shipment_id == Conversation.shipment_id,
                                                             NdrEvent.tenant_id == Conversation.tenant_id))
        .where(Conversation.source.in_(SCOPES["simulation"]), exists().where(Message.conversation_id == Conversation.id)))]
    covered = len(set(linked) & demo_open)
    coverage = {
        "shipments": total, "eligible": len(demo_open), "ineligible": total - len(demo_open), "ineligible_by_reason": dict(demo_blocks),
        "conversations": talks["simulation"],
        "completed": demo_status["RESOLVED"] + demo_status["RTO_CONFIRMED"] + demo_status["OPTED_OUT"],
        "pending": demo_status["AWAITING_RESPONSE"] + demo_status["CONVERSATION_STARTED"], "escalated": demo_status["ESCALATED"],
        "covered": covered, "percent": round(100 * covered / len(demo_open), 2) if demo_open else None,
        "eligible_without_demo": len(demo_open) - covered, "invalid": talks["simulation"] - len(linked), "duplicates": n(select(func.count()).select_from(twice)),
    }
    return {
        "coverage": coverage,
        "shipments": total,
        "matched_to_ndr": len(ships["all"]),
        "connected": {k: len(ships[k]) for k in parts},
        "without_conversation": total - len(set().union(*(ships[k] for k in parts))),
        "conversations": {k: talks[k] for k in parts},
        "writebacks": {k: {x: writes[k, x] for x in ("succeeded", "failed", "pending")} for k in parts},
        "eligible": len(ships["eligible"]),
        "eligible_by_reason": dict(reasons),
        "blocked": dict(blocks),
        "statuses": {k: {x: c.get(x, 0) for x in STATUSES} for k, c in scoped.items()},
        "links": {  # each must be 0
            "shipments_without_ndr": total - len(ships["all"]),
            "duplicate_awbs": n(select(func.count()).select_from(same_awb)),
            "ndrs_in_another_account": n(select(func.count(NdrEvent.id)).join(Shipment, Shipment.id == NdrEvent.shipment_id)
                                         .where(NdrEvent.tenant_id != Shipment.tenant_id)),
            "ndrs_with_two_conversations": n(select(func.count()).select_from(twice)),
            "conversations_on_another_shipment": n(
                select(func.count(Conversation.id)).outerjoin(NdrEvent, NdrEvent.id == Conversation.ndr_event_id)
                .where(or_(NdrEvent.id.is_(None), NdrEvent.shipment_id != Conversation.shipment_id,
                           NdrEvent.tenant_id != Conversation.tenant_id))),
        },
    }
