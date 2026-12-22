"""Console metrics, computed from the database on request (no cached or invented figures)."""
from __future__ import annotations

from collections import Counter, defaultdict
from statistics import median

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents import agent as A
from app.core.config import get_settings
from app.models.entities import Action, Brand, Conversation, LlmUsage, Message, NdrEvent, Shipment, as_utc
from app.services.conversations import ACTIVE_STATES, RESCUE_OUTCOMES

RTO_COST_INR = (150, 200)


def _conv_query(source: str | None):
    q = select(Conversation)
    if source:
        q = q.where(Conversation.source == source)
    return q


def overview(db: Session, source: str | None = None) -> dict:
    convs = db.scalars(_conv_query(source)).all()
    total_ndr = db.scalar(select(func.count(NdrEvent.id)))
    contacted = [c for c in convs if c.last_agent_at is not None]
    rescued = [c for c in convs if c.outcome in RESCUE_OUTCOMES]
    rto = [c for c in convs if c.outcome == "rto"]
    resolved = [c for c in convs if c.state in (A.RESOLVED, A.RTO_CONFIRMED, A.OPTED_OUT, A.CLOSED)]
    pending = [c for c in convs if c.state in ACTIVE_STATES]
    handoffs = [c for c in convs if c.state == A.HUMAN_HANDOFF or c.mode == "human"]
    durations = [(as_utc(c.resolved_at) - as_utc(c.created_at)).total_seconds() / 60
                 for c in convs if c.resolved_at and c.outcome in RESCUE_OUTCOMES | {"rto"}]
    decided = len(rescued) + len(rto)
    s = get_settings()
    llm_cost_usd = db.scalar(select(func.coalesce(func.sum(LlmUsage.cost_usd), 0.0))) or 0.0
    outbound = db.scalar(select(func.count(Message.id)).where(Message.direction == "outbound")) or 0
    cost_inr = llm_cost_usd * s.usd_to_inr + outbound * s.channel_cost_inr_per_message
    return {
        "total_ndr": total_ndr,
        "conversations": len(convs),
        "contacted": len(contacted),
        "resolved": len(resolved),
        "rescued": len(rescued),
        "rto_confirmed": len(rto),
        "rescue_rate": round(100 * len(rescued) / len(contacted), 1) if contacted else None,
        "rescue_rate_of_decided": round(100 * len(rescued) / decided, 1) if decided else None,
        "avg_minutes_to_resolve": round(sum(durations) / len(durations), 1) if durations else None,
        "median_minutes_to_resolve": round(median(durations), 1) if durations else None,
        "pending": len(pending),
        "human_handoffs": len(handoffs),
        "opted_out": sum(1 for c in convs if c.state == A.OPTED_OUT),
        "rto_cost_avoided_inr": [len(rescued) * RTO_COST_INR[0], len(rescued) * RTO_COST_INR[1]],
        "ai_cost_inr": round(cost_inr, 2),
        "ai_cost_inr_per_rescue": round(cost_inr / len(rescued), 2) if rescued else None,
    }


def breakdowns(db: Session, source: str | None = None) -> dict:
    convs = db.scalars(_conv_query(source)).all()
    ndr_ids = {c.ndr_event_id for c in convs}
    ndrs = {n.id: n for n in db.scalars(select(NdrEvent).where(NdrEvent.id.in_(ndr_ids))).all()} if ndr_ids else {}
    all_reasons = Counter(r for (r,) in db.execute(select(NdrEvent.reason_code)).all())
    by_lang: dict[str, Counter] = defaultdict(Counter)
    by_reason: dict[str, Counter] = defaultdict(Counter)
    by_brand: dict[str, Counter] = defaultdict(Counter)
    daily: dict[str, Counter] = defaultdict(Counter)
    brands = {b.id: b.name for b in db.scalars(select(Brand)).all()}
    shipments = {s.id: s for s in db.scalars(select(Shipment).where(Shipment.id.in_({c.shipment_id for c in convs}))).all()} if convs else {}
    for c in convs:
        n = ndrs.get(c.ndr_event_id)
        bucket = "rescued" if c.outcome in RESCUE_OUTCOMES else (c.outcome or ("pending" if c.state in ACTIVE_STATES else c.state.lower()))
        by_lang[c.language][bucket] += 1
        by_lang[c.language]["total"] += 1
        if n:
            by_reason[n.reason_code][bucket] += 1
            by_reason[n.reason_code]["total"] += 1
        sh = shipments.get(c.shipment_id)
        bname = brands.get(sh.brand_id, "?") if sh else "?"
        by_brand[bname]["total"] += 1
        by_brand[bname][bucket] += 1
        day = as_utc(c.created_at).date().isoformat()
        daily[day]["contacted"] += 1
        if c.outcome in RESCUE_OUTCOMES:
            daily[day]["rescued"] += 1
        if c.outcome == "rto":
            daily[day]["rto"] += 1
    outcomes = Counter(c.outcome or "open" for c in convs)
    states = Counter(c.state for c in convs)
    actions = Counter(f"{a.type}:{a.status}" for a in db.scalars(select(Action)).all())
    return {
        "reasons_all_ndrs": dict(all_reasons),
        "by_language": {k: dict(v) for k, v in by_lang.items()},
        "by_reason": {k: dict(v) for k, v in by_reason.items()},
        "by_brand": {k: dict(v) for k, v in by_brand.items()},
        "daily": [{"day": d, **v} for d, v in sorted(daily.items())],
        "outcomes": dict(outcomes),
        "states": dict(states),
        "actions": dict(actions),
    }
