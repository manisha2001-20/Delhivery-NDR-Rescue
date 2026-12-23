"""Pilot business targets from the client brief, measured from the database.

Each metric reports its value, how many records it rests on, what data it needs and a status:
MET / NOT_MET against the target, INFO when the brief sets no target, or NOT_YET_MEASURABLE when
the data does not exist yet (never a guessed number). When the connected TMS is the sandbox,
every figure describes sandbox traffic, so `real_world` is False and the report says so.

Data each metric needs:
- contact_within_30_min: the failed-attempt time of each NDR (`attempted_at` from the TMS feed) and
  the time of the first message sent to the customer.
- reattempt_success_rate: the TMS's final view of each re-attempted shipment: DELIVERED, or a new
  NDR for the same shipment / RTO (the re-attempt failed). The sandbox never reports deliveries.
- rto_rate: final shipment statuses (DELIVERED or RTO_CONFIRMED) for NDR shipments. The brief's
  31 % baseline is over all COD shipments of the pilot brands, which the TMS feed does not expose,
  so this is the RTO rate of NDR shipments.
- delivery_success_rate: the same final statuses; delivered ÷ (delivered + RTO).
- median_minutes_to_resolve, response_rate, reattempt_conversion, rescue_conversion: conversations.
"""
from __future__ import annotations

from statistics import median

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import Action, Conversation, Message, NdrEvent, Shipment, as_utc
from app.services.conversations import RESCUE_OUTCOMES
from app.services.metrics import Filters, _conversations

SANDBOX_HOSTS = ("d2fx6o52qv8n2b.cloudfront.net",)
REAL_SOURCES = ("live", "whatsapp")  # evaluator and simulator conversations are never business traffic
CONTACT_TARGET_MIN = 30
TERMINAL_DELIVERED = "DELIVERED"
TERMINAL_RTO = "RTO_CONFIRMED"


def _pct(n: int, d: int) -> float | None:
    return round(100 * n / d, 1) if d else None


def _metric(key: str, label: str, value, unit: str, n: int, target: str | None, met: bool | None,
            needs: str, measurable: bool, note: str = "") -> dict:
    if not measurable:
        status = "NOT_YET_MEASURABLE"
    elif target is None:
        status = "INFO"
    else:
        status = "MET" if met else "NOT_MET"
    return {"key": key, "label": label, "value": value if measurable else None, "unit": unit, "n": n,
            "target": target, "status": status, "data_required": needs, "note": note}


def _first_outbound(db: Session, conv_ids: list[str]) -> dict[str, object]:
    if not conv_ids:
        return {}
    rows = db.execute(select(Message.conversation_id, func.min(Message.created_at))
                      .where(Message.conversation_id.in_(conv_ids), Message.direction == "outbound")
                      .group_by(Message.conversation_id)).all()
    return {cid: at for cid, at in rows}


def _answered(db: Session, conv_ids: list[str]) -> set[str]:
    if not conv_ids:
        return set()
    return set(db.scalars(select(Message.conversation_id).where(
        Message.conversation_id.in_(conv_ids), Message.direction == "inbound",
        Message.sender == "customer").distinct()).all())


def reattempt_outcome(db: Session, conv: Conversation, booked_at) -> str:
    """delivered | failed | pending, from the TMS's view of the shipment after the booking."""
    ship = db.get(Shipment, conv.shipment_id)
    if ship is None:
        return "pending"
    if ship.status == TERMINAL_DELIVERED:
        return "delivered"
    if ship.status == TERMINAL_RTO:
        return "failed"
    booked_ndr = db.get(NdrEvent, conv.ndr_event_id) if conv.ndr_event_id else None
    later = db.scalar(select(func.count(NdrEvent.id)).where(
        NdrEvent.shipment_id == ship.id, NdrEvent.created_at > booked_at,
        NdrEvent.attempt_no > (booked_ndr.attempt_no if booked_ndr else 0)))
    return "failed" if later else "pending"


def business_targets(db: Session, f: Filters | None = None, *, scope: str = "real") -> dict:
    f = f or Filters()
    s = get_settings()
    sandbox = any(h in s.tms_base_url for h in SANDBOX_HOSTS)
    convs = [c for c in _conversations(db, f) if scope == "all" or c.source in REAL_SOURCES]
    ids = [c.id for c in convs]
    first_out = _first_outbound(db, ids)
    contacted = [c for c in convs if c.id in first_out]

    # 1. contact within 30 minutes of the failed attempt
    lat = []
    for c in contacted:
        ndr = db.get(NdrEvent, c.ndr_event_id) if c.ndr_event_id else None
        if ndr is not None and ndr.attempted_at is not None:
            lat.append((as_utc(first_out[c.id]) - as_utc(ndr.attempted_at)).total_seconds() / 60)
    within = sum(1 for m in lat if m <= CONTACT_TARGET_MIN)
    contact = _metric(
        "contact_within_30_min", "Customers contacted within 30 min of the failed attempt", _pct(within, len(lat)),
        "%", len(lat), "100 % (every NDR)", bool(lat) and within == len(lat),
        "NDR attempted_at from the TMS and the first message sent", bool(lat),
        note=f"median {round(median(lat), 1)} min" if lat else "")
    contact["median_minutes"] = round(median(lat), 1) if lat else None

    # 2. re-attempt success
    booked = []
    for c in convs:
        row = db.scalar(select(Action).where(Action.conversation_id == c.id, Action.type == "reattempt",
                                             Action.status == "succeeded").order_by(Action.id))
        if row is not None:
            booked.append((c, row))
    outcomes = [reattempt_outcome(db, c, as_utc(a.created_at)) for c, a in booked]
    delivered, failed = outcomes.count("delivered"), outcomes.count("failed")
    decided = delivered + failed
    reattempt = _metric(
        "reattempt_success_rate", "Re-attempts delivered", _pct(delivered, decided), "%", decided, "> 70 %",
        decided > 0 and 100 * delivered / decided > 70,
        "the TMS status after each booked re-attempt (DELIVERED, or a new NDR / RTO)", decided > 0,
        note=f"{len(booked)} booked, {outcomes.count('pending')} awaiting the delivery result")

    # 3. RTO rate of NDR shipments with a final status
    ship_ids = {c.shipment_id for c in convs}
    final = db.execute(select(Shipment.status).where(Shipment.id.in_(ship_ids),
                                                     Shipment.status.in_([TERMINAL_DELIVERED, TERMINAL_RTO]))).scalars().all() if ship_ids else []
    rto_n, done_n = sum(1 for st in final if st == TERMINAL_RTO), len(final)
    delivered_known = done_n - rto_n
    rto = _metric(
        "rto_rate", "RTO rate of NDR shipments (final status known)", _pct(rto_n, done_n), "%", done_n,
        "< 24 % (baseline 31 %)", done_n > 0 and 100 * rto_n / done_n < 24,
        "final shipment status (DELIVERED or RTO_CONFIRMED) from the TMS", delivered_known > 0,
        note=(f"{rto_n} RTO confirmed of {len(ship_ids)} NDR shipments; no delivery reported yet"
              if delivered_known == 0 else "brand-wide RTO rate needs all COD shipments, not only NDRs"))
    rto["rto_confirmed"] = rto_n
    delivery = _metric(
        "delivery_success_rate", "NDR shipments finally delivered (final status known)", _pct(delivered_known, done_n), "%",
        done_n, None, None, "final shipment status (DELIVERED or RTO_CONFIRMED) from the TMS", delivered_known > 0,
        note=f"{delivered_known} delivered, {rto_n} returned" if done_n else "")

    # 4. median time to resolve
    durations = [(as_utc(c.resolved_at) - as_utc(c.created_at)).total_seconds() / 60 for c in convs
                 if c.resolved_at and c.outcome in RESCUE_OUTCOMES | {"rto"}]
    med = round(median(durations), 1) if durations else None
    resolve = _metric("median_minutes_to_resolve", "Median time to resolve", med, "min", len(durations), "< 120 min",
                      bool(durations) and med < 120, "conversation start and resolution times", bool(durations))

    # 5-7. response and conversion
    answered = _answered(db, ids)
    resp = _metric("response_rate", "Customers who replied", _pct(sum(1 for c in contacted if c.id in answered),
                   len(contacted)), "%", len(contacted), None, None, "messages in and out", bool(contacted))
    reatt_conv = _metric("reattempt_conversion", "Contacted customers who booked a re-attempt",
                         _pct(len(booked), len(contacted)), "%", len(contacted), None, None,
                         "booked re-attempts confirmed by the TMS", bool(contacted))
    rescue_conv = _metric("rescue_conversion", "Contacted customers rescued (re-attempt, address or prepaid)",
                          _pct(sum(1 for c in contacted if c.outcome in RESCUE_OUTCOMES), len(contacted)), "%",
                          len(contacted), None, None, "conversation outcomes confirmed by the TMS", bool(contacted))

    metrics = [contact, reattempt, rto, delivery, resolve, resp, reatt_conv, rescue_conv]
    if sandbox:  # sandbox figures are evidence that the measurement works, never real-world results
        for m in metrics:
            m["sandbox_value"] = m["value"]
    return {
        "scope": scope,
        "data_source": "sandbox" if sandbox else "tms",
        "real_world": not sandbox and scope == "real",
        "conversations": len(convs),
        "metrics": metrics,
        "note": ("Connected to the TMS sandbox: these figures describe sandbox traffic, not real-world "
                 "performance." if sandbox else "Computed from the connected TMS."),
    }
