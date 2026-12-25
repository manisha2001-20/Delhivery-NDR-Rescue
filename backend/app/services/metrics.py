"""Console metrics, computed from the database on request (no cached or invented figures)."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import timedelta
from statistics import median

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.agents import agent as A
from app.agents.dates import IST
from app.core.config import get_settings
from app.agents.templates import LANGS
from app.models.entities import (Action, Brand, Conversation, LlmUsage, Message, NdrEvent, Shipment, VoiceCall,
                                 as_utc, utcnow)
from app.services.conversations import ACTIVE_STATES, RESCUE_OUTCOMES
from app.services.origins import SCOPES, conversation_scope

RTO_COST_INR = (150, 200)


@dataclass
class Filters:
    source: str | None = None
    brand: str | None = None
    language: str | None = None
    channel: str | None = None
    days: int | None = None  # conversations started in the last N days
    scope: str | None = None  # operational | simulation | evaluation | demo; none: everything except demo records

    def key(self) -> tuple:
        return (self.source, self.brand, self.language, self.channel, self.days, self.scope)


def _conversations(db: Session, f: Filters | str | None) -> list[Conversation]:
    if not isinstance(f, Filters):
        f = Filters(source=f)
    q = select(Conversation)
    if f.scope or not f.source:
        q = q.where(conversation_scope(f.scope))
    if f.source:
        q = q.where(Conversation.source == f.source)
    if f.language:
        q = q.where(Conversation.language == f.language)
    if f.channel:
        q = q.where(Conversation.channel == f.channel)
    if f.days:
        q = q.where(Conversation.created_at >= utcnow() - timedelta(days=f.days))
    if f.brand:
        q = q.join(Shipment, Shipment.id == Conversation.shipment_id).join(Brand, Brand.id == Shipment.brand_id) \
             .where(Brand.name == f.brand)
    return list(db.scalars(q).all())


def ndrs_in_view(db: Session, f: Filters) -> list[tuple[str, bool]]:
    """(reason, contacted?) of every NDR the filters leave, read like the shipment list: the newest conversation
    decides language and source, an NDR without one has the language of its feed record. "Live" includes the synced
    NDRs nobody has contacted yet; a channel only fits contacted ones; the date range means failed or contacted then."""
    newest = (select(Conversation.ndr_event_id, func.max(Conversation.created_at).label("mx"))
              .where(Conversation.ndr_event_id.is_not(None)).group_by(Conversation.ndr_event_id).subquery())
    q = (select(NdrEvent.id, NdrEvent.reason_code, Conversation.id)
         .join(Shipment, Shipment.id == NdrEvent.shipment_id)
         .outerjoin(newest, newest.c.ndr_event_id == NdrEvent.id)
         .outerjoin(Conversation, and_(Conversation.ndr_event_id == NdrEvent.id, Conversation.created_at == newest.c.mx)))
    if f.brand:
        q = q.join(Brand, Brand.id == Shipment.brand_id).where(Brand.name == f.brand)
    if f.language:
        q = q.where(func.coalesce(Conversation.language, NdrEvent.preferred_language, "unknown") == f.language)
    if f.channel:
        q = q.where(Conversation.channel == f.channel)
    src = func.coalesce(Conversation.source, NdrEvent.source)
    if f.scope == "operational":  # what the desk works on: the synced NDRs, contacted or not
        q = q.where(or_(Conversation.source.in_(SCOPES["operational"]),
                        and_(Conversation.id.is_(None), NdrEvent.source.not_in(["eval", "demo"]))))
    elif f.scope:
        q = q.where(src.in_(SCOPES[f.scope]))
    elif not f.source:
        q = q.where(NdrEvent.source != "demo")
    if f.source == "live":
        q = q.where(or_(Conversation.source == "live", and_(Conversation.id.is_(None), NdrEvent.source.in_(["poll", "webhook"]))))
    elif f.source:
        q = q.where(src == f.source)
    if f.days:
        since = utcnow() - timedelta(days=f.days)
        q = q.where(or_(NdrEvent.attempted_at >= since, Conversation.created_at >= since))
    return list({i: (reason, cid is not None) for i, reason, cid in db.execute(q).all()}.values())


def status_group(c: Conversation) -> str:
    """pending (AI is waiting or working) | escalated (with the desk) | resolved (finished)."""
    if c.state == A.HUMAN_HANDOFF or c.mode == "human":
        return "escalated"
    if c.state in ACTIVE_STATES or c.state == A.NEW:
        return "pending"
    return "resolved"


def _minutes(c: Conversation) -> float | None:
    if c.source == "demo":
        return None
    if c.resolved_at and c.outcome in RESCUE_OUTCOMES | {"rto"}:
        return (as_utc(c.resolved_at) - as_utc(c.created_at)).total_seconds() / 60
    return None


def overview(db: Session, source: Filters | str | None = None) -> dict:
    f = source if isinstance(source, Filters) else Filters(source=source)
    convs = _conversations(db, f)
    ndrs = ndrs_in_view(db, f)
    contacted = [c for c in convs if c.last_agent_at is not None]
    rescued = [c for c in convs if c.outcome in RESCUE_OUTCOMES]
    rto = [c for c in convs if c.outcome == "rto"]
    resolved = [c for c in convs if c.state in (A.RESOLVED, A.RTO_CONFIRMED, A.OPTED_OUT, A.CLOSED)]
    groups = Counter(status_group(c) for c in convs)  # each conversation is in one group: the tiles, cards and tables agree
    durations = [m for m in (_minutes(c) for c in convs) if m is not None]
    decided = len(rescued) + len(rto)
    s = get_settings()
    ids = [c.id for c in convs]
    llm_cost_usd = db.scalar(select(func.coalesce(func.sum(LlmUsage.cost_usd), 0.0))
                             .where(LlmUsage.conversation_id.in_(ids))) or 0.0 if ids else 0.0
    outbound = db.scalar(select(func.count(Message.id)).where(Message.direction == "outbound",
                                                              Message.conversation_id.in_(ids))) or 0 if ids else 0
    cost_inr = llm_cost_usd * s.usd_to_inr + outbound * s.channel_cost_inr_per_message
    return {
        "total_ndr": len(ndrs),
        "not_contacted": sum(1 for _, contacted in ndrs if not contacted),
        "auto_contact": s.auto_contact_new_ndrs,
        "conversation_sources": dict(Counter(c.source for c in convs)),
        "conversations": len(convs),
        "contacted": len(contacted),
        "resolved": len(resolved),
        "rescued": len(rescued),
        "rto_confirmed": len(rto),
        "rescue_rate": round(100 * len(rescued) / len(contacted), 1) if contacted else None,
        "rescue_rate_of_decided": round(100 * len(rescued) / decided, 1) if decided else None,
        "avg_minutes_to_resolve": round(sum(durations) / len(durations), 1) if durations else None,
        "median_minutes_to_resolve": round(median(durations), 1) if durations else None,
        "pending": groups["pending"],
        "human_handoffs": groups["escalated"],
        "opted_out": sum(1 for c in convs if c.state == A.OPTED_OUT),
        "rto_cost_avoided_inr": [len(rescued) * RTO_COST_INR[0], len(rescued) * RTO_COST_INR[1]],
        "ai_cost_inr": round(cost_inr, 2),
        "ai_cost_inr_per_rescue": round(cost_inr / len(rescued), 2) if rescued else None,
        "llm_handled_messages": db.scalar(select(func.count(LlmUsage.id)).where(LlmUsage.conversation_id.in_(ids)))
        if ids else 0,
        "status_groups": dict(groups),
    }


def _table_counts(c: Conversation) -> list[str]:
    """What one conversation adds to a row of the language, reason and brand tables; the same rules as the overview."""
    group = status_group(c)
    return ["total"] + [name for name, counts in (
        ("contacted", c.last_agent_at is not None), ("rescued", c.outcome in RESCUE_OUTCOMES), ("rto", c.outcome == "rto"),
        ("opted_out", c.state == A.OPTED_OUT), ("pending", group == "pending"), ("escalated", group == "escalated")) if counts]


def _daily(convs: list[Conversation]) -> list[dict]:
    """Conversations by the day in India they were opened, with how they ended. A day without any is a zero, not a gap."""
    days: dict = defaultdict(Counter)
    for c in convs:
        days[as_utc(c.created_at).astimezone(IST).date()].update(_table_counts(c))
    if not days:
        return []
    first, last = min(days), max(days)
    return [{"day": d.isoformat(), **{k: days[d][k] if d in days else 0 for k in ("contacted", "rescued", "rto", "escalated")}}
            for d in (first + timedelta(days=i) for i in range((last - first).days + 1))]


def breakdowns(db: Session, source: Filters | str | None = None) -> dict:
    f = source if isinstance(source, Filters) else Filters(source=source)
    convs = _conversations(db, f)
    ndr_ids = {c.ndr_event_id for c in convs}
    ndrs = {n.id: n for n in db.scalars(select(NdrEvent).where(NdrEvent.id.in_(ndr_ids))).all()} if ndr_ids else {}
    all_reasons = Counter(reason for reason, _ in ndrs_in_view(db, f))
    by_lang: dict[str, Counter] = defaultdict(Counter)
    by_reason: dict[str, Counter] = defaultdict(Counter)
    by_brand: dict[str, Counter] = defaultdict(Counter)
    brands = {b.id: b.name for b in db.scalars(select(Brand)).all()}
    shipments = {s.id: s for s in db.scalars(select(Shipment).where(Shipment.id.in_({c.shipment_id for c in convs}))).all()} if convs else {}
    for c in convs:
        n = ndrs.get(c.ndr_event_id)
        counts = _table_counts(c)
        by_lang[c.language].update(counts)
        if n:
            by_reason[n.reason_code].update(counts)
        sh = shipments.get(c.shipment_id)
        by_brand[brands.get(sh.brand_id, "?") if sh else "?"].update(counts)
    outcomes = Counter(c.outcome or ("opt_out" if c.state == A.OPTED_OUT else "open") for c in convs)
    states = Counter(c.state for c in convs)
    actions = Counter(f"{a.type}:{a.status}" for a in db.scalars(
        select(Action).where(Action.conversation_id.in_([c.id for c in convs]))).all()) if convs else Counter()
    mins_by_lang: dict[str, list[float]] = defaultdict(list)
    mins_by_reason: dict[str, list[float]] = defaultdict(list)
    mins_by_brand: dict[str, list[float]] = defaultdict(list)
    for c in convs:
        m = _minutes(c)
        if m is None:
            continue
        mins_by_lang[c.language].append(m)
        if c.ndr_event_id in ndrs:
            mins_by_reason[ndrs[c.ndr_event_id].reason_code].append(m)
        sh = shipments.get(c.shipment_id)
        mins_by_brand[brands.get(sh.brand_id, "?") if sh else "?"].append(m)
    for table, mins in ((by_lang, mins_by_lang), (by_reason, mins_by_reason), (by_brand, mins_by_brand)):
        for k, v in table.items():
            contacted = v.get("contacted", 0)
            v["rescue_rate"] = round(100 * v.get("rescued", 0) / contacted, 1) if contacted else None
            v["median_minutes"] = round(median(mins[k]), 1) if mins.get(k) else None
    edges = [(5, "< 5 min"), (30, "5–30 min"), (120, "30 min–2 h"), (1440, "2–24 h"), (float("inf"), "> 24 h")]
    resolution = Counter()
    for c in convs:
        m = _minutes(c)
        if m is not None:
            resolution[next(lbl for lim, lbl in edges if m < lim)] += 1
    ids = [c.id for c in convs]
    delivery = Counter(st or "web" for (st,) in db.execute(
        select(Message.delivery_status).where(Message.direction == "outbound", Message.conversation_id.in_(ids))).all()) \
        if ids else Counter()
    voice_calls = Counter(st for (st,) in db.execute(
        select(VoiceCall.status).where(VoiceCall.conversation_id.in_(ids))).all()) if ids else Counter()
    replied = sum(1 for c in convs if c.last_customer_at is not None)
    decided = sum(1 for c in convs if c.outcome in RESCUE_OUTCOMES | {"rto"})
    return {
        "funnel": [
            {"step": "Contacted", "value": sum(1 for c in convs if c.last_agent_at is not None)},
            {"step": "Replied", "value": replied},
            {"step": "Decided", "value": decided},
            {"step": "Rescued", "value": sum(1 for c in convs if c.outcome in RESCUE_OUTCOMES)},
        ],
        "status_groups": dict(Counter(status_group(c) for c in convs)),
        "resolution_time": [{"bucket": lbl, "value": resolution.get(lbl, 0)} for _, lbl in edges],
        "escalation_reasons": dict(Counter(c.handoff_reason or "desk_takeover" for c in convs
                                           if status_group(c) == "escalated")),
        "delivery_status": dict(delivery),
        "voice_calls": dict(voice_calls),
        "filters": {"brands": sorted(brands.values()), "languages": sorted({c.language for c in convs} | set(LANGS))},
        "reasons_all_ndrs": dict(all_reasons),
        "by_language": {k: dict(v) for k, v in by_lang.items()},
        "by_reason": {k: dict(v) for k, v in by_reason.items()},
        "by_brand": {k: dict(v) for k, v in by_brand.items()},
        "daily": _daily(convs),
        "outcomes": dict(outcomes),
        "states": dict(states),
        "actions": dict(actions),
    }
