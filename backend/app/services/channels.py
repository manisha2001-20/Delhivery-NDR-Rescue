"""WhatsApp channel: an outbox for outgoing messages and the handler for incoming webhooks.

Outgoing messages of WhatsApp conversations are stored with delivery_status="queued" in the same
transaction as the agent's decision, then dispatched here. A crash between the two cannot lose a
reply (it stays queued) or send one twice (the wamid is stored once sent).

Every send passes three gates: WhatsApp configured, recipient on the pilot allowlist, customer not
opted out. A message that fails a gate is marked not_sent with the reason; it is never reported as sent.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.phones import normalize_phone
from app.core.pii import hash_value
from app.integrations.whatsapp.cloud import WebhookBatch, WhatsAppClient, WhatsAppError
from app.models.entities import Conversation, Customer, Message, Shipment, as_utc, utcnow
from app.services.actions import add_timeline, is_suppressed

log = logging.getLogger("channels")

STATUS_RANK = {"queued": 0, "accepted": 1, "sent": 2, "delivered": 3, "read": 4, "failed": 5}
WINDOW = timedelta(hours=24)


def _gate(db: Session, msg: Message, conv: Conversation, shipment: Shipment) -> str | None:
    """Returns a reason not to send, or None."""
    from app.services.conversations import scope_for

    s = get_settings()
    if not s.whatsapp_enabled:
        return "WhatsApp is not configured"
    from app.services.conversations import recipient_phone
    phone = recipient_phone(conv, shipment)
    if phone not in s.whatsapp_allowlist:
        return "recipient is not on the pilot allowlist"
    stop_id = db.scalar(select(Message.id).where(Message.conversation_id == conv.id, Message.direction == "inbound",
                                                 Message.intent == "opt_out").order_by(Message.id))
    if stop_id is not None:
        return "customer opted out" if msg.id < stop_id else None  # the one STOP confirmation may go
    from app.models.entities import Tenant
    if is_suppressed(db, db.get(Tenant, conv.tenant_id), shipment, scope_for(db.get(Tenant, conv.tenant_id), conv)):
        return "customer opted out"
    return None


async def flush_outbox(db: Session, client: WhatsAppClient | None = None, limit: int = 100) -> dict:
    s = get_settings()
    queued = db.scalars(select(Message).where(Message.delivery_status == "queued").order_by(Message.id).limit(limit)).all()
    counts = {"sent": 0, "not_sent": 0, "failed": 0, "retry": 0}
    for msg in queued:
        conv = db.get(Conversation, msg.conversation_id)
        shipment = db.get(Shipment, conv.shipment_id)
        reason = _gate(db, msg, conv, shipment)
        if reason:
            msg.delivery_status, msg.delivery_error = "not_sent", reason
            counts["not_sent"] += 1
            db.commit()
            continue
        client = client or WhatsAppClient()
        from app.services.conversations import recipient_phone
        to = recipient_phone(conv, shipment)
        in_window = conv.last_customer_at is not None and utcnow() - as_utc(conv.last_customer_at) < WINDOW
        msg.send_attempts += 1
        try:
            if in_window:
                wamid = await client.send_text("91" + to, msg.text)
            elif s.whatsapp_opener_template:
                wamid = await client.send_template("91" + to, s.whatsapp_opener_template, conv.language,
                                                   params=template_params(shipment),
                                                   language_code=s.whatsapp_template_language)
                msg.delivery_error = f"sent as template '{s.whatsapp_opener_template}' (24 h window closed)"
            else:
                msg.delivery_status = "not_sent"
                msg.delivery_error = "24 h window closed and no WHATSAPP_OPENER_TEMPLATE configured"
                counts["not_sent"] += 1
                db.commit()
                continue
            msg.external_id, msg.delivery_status = wamid, "accepted"
            counts["sent"] += 1
        except WhatsAppError as exc:
            if exc.retryable and msg.send_attempts < s.whatsapp_max_send_attempts:
                msg.delivery_error = f"retrying: {exc.status} {exc.message}"
                counts["retry"] += 1
            else:
                msg.delivery_status, msg.delivery_error = "failed", f"{exc.status} {exc.message}"
                counts["failed"] += 1
                add_timeline(db, shipment, "WHATSAPP_SEND_FAILED", conversation=conv, api_action="whatsapp send",
                             api_result=msg.delivery_error)
        db.commit()
    return counts


def template_params(shipment: Shipment) -> list[str]:
    """Values for the template's body variables, from WHATSAPP_TEMPLATE_PARAMS (brand, item, awb).
    No customer name, phone or address is ever put into a template."""
    values = {"brand": shipment.brand.name if shipment.brand else "your brand",
              "item": ((shipment.items or [{}])[0].get("name") or "order"), "awb": shipment.awb}
    keys = [k.strip() for k in get_settings().whatsapp_template_params.split(",") if k.strip()]
    return [values[k] for k in keys if k in values]


def erased_id(wamid: str) -> str:
    return "erased:" + hash_value(wamid)


def apply_statuses(db: Session, batch: WebhookBatch) -> int:
    n = 0
    for st in batch.statuses:
        msg = db.scalar(select(Message).where(Message.external_id == st.wamid))
        if msg is None:
            continue
        if STATUS_RANK.get(st.status, -1) > STATUS_RANK.get(msg.delivery_status or "queued", 0):
            msg.delivery_status = st.status
            if st.error:
                msg.delivery_error = st.error
            n += 1
    db.commit()
    return n


def find_conversation(db: Session, tenant, phone: str) -> Conversation | None:
    from app.services.ingest import phone_hash

    pilot = get_settings().pilot_phone
    if pilot and normalize_phone(phone) == pilot:  # the pilot tester answers their latest test conversation
        recent = db.scalars(select(Conversation).where(Conversation.tenant_id == tenant.id,
                                                       Conversation.channel == "whatsapp")
                            .order_by(Conversation.created_at.desc()).limit(50)).all()
        for c in recent:
            if normalize_phone((c.context or {}).get("pilot_recipient") or "") == pilot:
                return c

    customer = db.scalar(select(Customer).where(Customer.tenant_id == tenant.id,
                                                Customer.phone_hash == phone_hash(tenant, phone)))
    if customer is None:
        return None
    return db.scalar(select(Conversation).join(Shipment, Shipment.id == Conversation.shipment_id)
                     .where(Shipment.customer_id == customer.id, Conversation.channel == "whatsapp")
                     .order_by(Conversation.created_at.desc()))


async def handle_inbound(db: Session, batch: WebhookBatch, make_tms_client) -> dict:
    """Route each incoming WhatsApp message to its conversation. Meta retries webhooks, so every
    message is deduplicated on its wamid."""
    from app.services import conversations as convs
    from app.services.tenants import console_tenant

    result = {"handled": 0, "duplicate": 0, "unmatched": 0}
    tenant = console_tenant(db)
    for m in batch.messages:
        # a copy of a signed webhook changes nothing, also after the message was erased (retention.py keeps a hash of its id)
        if db.scalar(select(Message.id).where(Message.external_id.in_([m.wamid, erased_id(m.wamid)]))) is not None:
            result["duplicate"] += 1
            continue
        conv = find_conversation(db, tenant, m.phone) if tenant else None
        if conv is None:
            result["unmatched"] += 1
            log.info("whatsapp message from an unknown number ignored")
            continue
        text = m.text or f"[{m.kind or 'attachment'}]"
        async with make_tms_client() as client:
            await convs.handle_customer_messages(db, conv, [text], client, external_ids=[m.wamid])
        result["handled"] += 1
    return result
