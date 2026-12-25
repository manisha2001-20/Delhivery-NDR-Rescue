"""How long customer data is kept, and how it is erased. The policy is written down in docs/SECURITY.md.

Erasing keeps the record of what was done (reason, states, dates, outcome, write-backs) and removes who it was about: name, phone,
address, pay link, every message and what was read from it. A STOP stays: only its phone hash is kept, or the customer would be
contacted again. Test data (simulations, evaluation, demo records) holds no real customer and is never touched.

Nothing is erased automatically unless RETENTION_DAYS is set.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.agents import agent as A
from app.core.config import get_settings
from app.core.pii import mask_note
from app.models.entities import (Action, ApiLog, Conversation, Customer, Message, NdrEvent, Shipment, StaffSession, Tenant, TimelineEvent,
                                 VoiceCall, as_utc, utcnow)
from app.services import staff
from app.services.actions import TERMINAL_SHIPMENT
from app.services.channels import erased_id
from app.services.origins import SCOPES
from app.services.privacy import address_parts

ERASED = "[erased]"
_DECISION = ("intent", "language", "confidence", "understood_by", "action", "action_status", "requires_confirmation", "next_state")
_BATCH = 500


def _talks(db: Session, s: Shipment) -> list[Conversation]:
    return list(db.scalars(select(Conversation).where(Conversation.shipment_id == s.id)))


def kept_because(db: Session, s: Shipment) -> str | None:
    """Why this shipment's data must stay for now, or None."""
    if s.erased_at is not None:
        return "it was erased already"
    ndrs = db.scalars(select(NdrEvent).where(NdrEvent.shipment_id == s.id)).all()
    talks = _talks(db, s)
    if db.get(Tenant, s.tenant_id).label == "demo" or any(c.source not in SCOPES["operational"] for c in talks) or any(n.source in ("eval", "demo") for n in ndrs):
        return "it is test data, not a customer"
    if db.scalar(select(Action.id).where(Action.shipment_id == s.id, Action.status == "pending").limit(1)):
        return "a TMS write is still unconfirmed"
    if s.status not in TERMINAL_SHIPMENT and any(n.tms_status == "open" for n in ndrs):
        return "the delivery problem is still open"
    if any(c.state == A.HUMAN_HANDOFF or c.mode == "human" for c in talks) and s.status not in TERMINAL_SHIPMENT:
        return "the desk is still working on it"
    return None


def last_activity(db: Session, s: Shipment):
    at = [as_utc(n.attempted_at or n.created_at) for n in db.scalars(select(NdrEvent).where(NdrEvent.shipment_id == s.id))]
    at += [as_utc(t) for t in db.scalars(select(func.max(Message.created_at)).join(Conversation).where(Conversation.shipment_id == s.id)) if t]
    return max(at) if at else as_utc(s.updated_at)


def erase(db: Session, s: Shipment) -> None:
    """The caller commits."""
    talks = _talks(db, s)
    messages = [m for c in talks for m in c.messages]
    ndrs = db.scalars(select(NdrEvent).where(NdrEvent.shipment_id == s.id)).all()
    names = [n for n in {x.customer_name for x in ndrs} | {s.customer.name if s.customer else ""} if n]
    parts = address_parts(s, talks, messages)

    def note(text: str | None) -> str | None:
        return mask_note(text, names, parts)

    for m in messages:
        decision = (m.nlu or {}).get("decision") or {}
        m.text, m.nlu = ERASED, ({"decision": {k: decision[k] for k in _DECISION if k in decision}} if m.nlu else None)
        # a WhatsApp message id contains the phone number; its hash still recognises a repeated webhook
        m.external_id, m.delivery_error = erased_id(m.external_id) if m.external_id else None, note(m.delivery_error)
    for c in talks:
        c.context = {k: v for k, v in (c.context or {}).items() if k in ("no_calls", "handoff_locked")}
    for a in db.scalars(select(Action).where(Action.shipment_id == s.id)):
        a.payload, a.response, a.error = {k: v for k, v in (a.payload or {}).items() if k in ("date", "slot")}, None, note(a.error)
    for e in db.scalars(select(TimelineEvent).where(TimelineEvent.shipment_id == s.id)):
        e.customer_text, e.detail = (ERASED if e.customer_text else None), None
        e.ai_decision, e.api_result = note(e.ai_decision), note(e.api_result)
    for v in db.scalars(select(VoiceCall).where(VoiceCall.shipment_id == s.id)):
        v.script, v.digits, v.error = ERASED, None, note(v.error)
    for n in ndrs:
        n.customer_name, n.courier_remark = "", note(n.courier_remark)
    s.address = {k: v for k, v in (s.address or {}).items() if k == "city"}
    s.payment_link = None
    s.tms_timeline = [{k: v for k, v in e.items() if k in ("at", "event")} for e in s.tms_timeline or [] if isinstance(e, dict)]
    s.erased_at = utcnow()
    customer, s.customer_id = s.customer, None
    db.flush()
    if customer is not None and not db.scalar(select(Shipment.id).where(Shipment.customer_id == customer.id).limit(1)):
        db.expire(s, ["customer"])
        db.execute(delete(Customer).where(Customer.id == customer.id))


def run(db: Session, *, apply: bool = False, actor: staff.Actor | None = None) -> dict | None:
    cfg = get_settings()
    if cfg.retention_days <= 0:
        return None
    now = utcnow()
    cutoff = now - timedelta(days=cfg.retention_days)
    rep: dict = {"retention_days": cfg.retention_days, "applied": apply, "due": 0, "kept": {}, "logs": 0, "sessions": 0}
    last = 0
    while True:
        batch = db.scalars(select(Shipment).where(Shipment.erased_at.is_(None), Shipment.id > last).order_by(Shipment.id).limit(_BATCH)).all()
        if not batch:
            break
        last = batch[-1].id
        for s in batch:
            if last_activity(db, s) >= cutoff:
                continue
            why = kept_because(db, s)
            if why:
                rep["kept"][why] = rep["kept"].get(why, 0) + 1
                continue
            rep["due"] += 1
            if apply:
                erase(db, s)
                staff.audit(db, "erase customer data", actor=actor, target=s.awb, result="done", detail="retention period")
        if apply:
            db.commit()
    old_logs = ApiLog.created_at < now - timedelta(days=cfg.log_retention_days)
    old_sessions = StaffSession.ends_at < now - timedelta(days=30)
    rep["logs"] = db.scalar(select(func.count(ApiLog.id)).where(old_logs)) or 0
    rep["sessions"] = db.scalar(select(func.count(StaffSession.id)).where(old_sessions)) or 0
    if apply:
        db.execute(delete(ApiLog).where(old_logs))
        db.execute(delete(StaffSession).where(old_sessions))
        db.commit()
    return rep
