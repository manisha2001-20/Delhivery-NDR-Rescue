"""Operations console API. Reads are open but PII-masked; every mutation needs X-Ops-Token."""
from __future__ import annotations

import hmac

import asyncio
import uuid
from datetime import date

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import and_, desc, func, or_, select, text
from sqlalchemy.orm import Session

from app.agents import agent as A
from app.agents.nlu_rules import classify
from app.agents.safety import check_outgoing
from app.agents.templates import LANGS
from app.api.deps import has_ops_token
from app.core.config import get_settings
from app.core.pii import mask_address_line, mask_name, mask_phone, redact_text
from app.core.security import require_ops_token
from app.core.text import PlainText, has_control_chars
from app.database.session import get_db
from app.integrations.tms.client import TmsError
from app.models.entities import (
    Action, ApiLog, Brand, Conversation, EvalResult, EvalRun, Message, NdrEvent, Shipment, Tenant, TimelineEvent,
    VoiceCall, as_utc, utcnow,
)
from app.services import conversations as convs
from app.services import jobs, metrics
from app.services.actions import apply_tms_view
from app.services.ingest import upsert_ndr
from app.services.tenants import console_tenant, make_client, tenant_api_key

router = APIRouter(prefix="/api", tags=["console"])
_background: set = set()


def iso(dt):
    dt = as_utc(dt)
    return dt.isoformat() if dt else None


def _console(db: Session) -> Tenant:
    t = console_tenant(db)
    if t is None:
        raise HTTPException(503, "TMS_API_KEY is not configured on the server")
    return t


def _shipment_or_404(db: Session, awb: str) -> Shipment:
    s = db.scalar(select(Shipment).where(Shipment.awb == awb).order_by(desc(Shipment.id)))
    if not s:
        raise HTTPException(404, "Unknown AWB")
    return s


def _conv_or_404(db: Session, cid: str) -> Conversation:
    c = db.get(Conversation, cid)
    if not c:
        raise HTTPException(404, "Unknown conversation")
    return c


def _ndr_for(db: Session, s: Shipment) -> NdrEvent | None:
    return db.scalar(select(NdrEvent).where(NdrEvent.shipment_id == s.id).order_by(desc(NdrEvent.id)))


def _customer_name(s: Shipment, ndr: NdrEvent | None) -> str:
    return (ndr.customer_name if ndr and ndr.customer_name else (s.customer.name if s.customer else ""))


def _message_text(m: Message, reveal: bool, names: list[str], parts: list[str]) -> str:
    if reveal or m.direction == "outbound":
        return m.text if reveal else redact_text(m.text, names, parts)
    return redact_text(m.text, names, parts)


# ------------------------------------------------------------------ health & config
@router.get("/health/live")
def live():
    """Liveness: the process answers. No dependencies, so a database blip never restarts the app."""
    return {"status": "ok"}


@router.get("/health")
def health(response: Response, db: Session = Depends(get_db)):
    """Readiness: database reachable and migrated, plus the state of every integration.
    503 when the database is down, so the platform stops routing traffic here."""
    import time as _t

    from app.agents.llm import BREAKER
    from app.agents.llm import STATUS as LLM_STATUS
    from app.services.voice import TwilioVoice, get_voice_provider
    from app.core.observability import STATS
    s = get_settings()
    t0 = _t.perf_counter()
    try:
        db.execute(select(1))
        try:
            revision = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
        except Exception:
            db.rollback()
            revision = None
        database = {"ok": True, "dialect": db.get_bind().dialect.name, "revision": revision,
                    "latency_ms": round((_t.perf_counter() - t0) * 1000, 1)}
    except Exception as exc:
        database = {"ok": False, "error": type(exc).__name__}
    status = "ok" if database["ok"] else "degraded"
    if status != "ok":
        response.status_code = 503
    return {
        "status": status, "time": utcnow().isoformat(), "version": "1.1.0",
        # the deployed commit, so a deployment can be checked against Git (Render sets RENDER_GIT_COMMIT)
        "commit": (__import__("os").environ.get("RENDER_GIT_COMMIT") or "")[:12] or None,
        "tms_configured": bool(s.tms_api_key), "llm_enabled": s.llm_enabled,
        "checks": {
            "database": database,
            "tms": {"configured": bool(s.tms_api_key), "base_url": s.tms_base_url,
                    "rate_limit_per_minute": s.tms_rate_limit_per_minute},
            "llm": {"enabled": s.llm_enabled and not LLM_STATUS["disabled"],
                    "model": s.llm_model if s.llm_enabled else None, "circuit": BREAKER.status(),
                    "disabled_reason": LLM_STATUS["disabled"], "last_error": LLM_STATUS["last_error"],
                    "config_problems": s.llm_config_problems},
            "whatsapp": {"configured": s.whatsapp_enabled,
                         "allowlist_size": len(s.whatsapp_allowlist), "config_problems": s.whatsapp_config_problems},
            "voice": {"provider": s.voice_provider,
                      # live only when real calls can actually be placed (full Twilio config + https callbacks)
                      "live": isinstance(get_voice_provider(), TwilioVoice) and not s.twilio_config_problems,
                      "config_problems": s.twilio_config_problems},
            "jobs": {"enabled": s.enable_background_jobs, **{k: v for k, v in jobs.sync_state.items()}},
        },
        "requests": STATS.snapshot(),
        "sync": {k: v for k, v in jobs.sync_state.items()},
    }


@router.get("/config")
def public_config():
    s = get_settings()
    return {"llm_enabled": s.llm_enabled, "llm_model": s.llm_model if s.llm_enabled else None,
            "tms_base_url": s.tms_base_url, "tms_configured": bool(s.tms_api_key),
            "rate_limit_per_minute": s.tms_rate_limit_per_minute, "max_retries": s.tms_max_retries,
            "reminder_after_minutes": s.reminder_after_minutes,
            "handoff_after_reminder_minutes": s.handoff_after_reminder_minutes,
            "auto_contact_new_ndrs": s.auto_contact_new_ndrs, "sync_interval_seconds": s.sync_interval_seconds,
            "opt_out_scope": s.opt_out_scope, "ops_contact": s.ops_contact, "languages": list(LANGS),
            "voice_provider": s.voice_provider, "whatsapp_configured": s.whatsapp_enabled,
            "pilot_phone_set": bool(s.pilot_phone),
            "states": A.ALL_STATES, "supported_actions": sorted(A.SUPPORTED_ACTIONS)}


@router.post("/auth/check")
def auth_check(_: str = Depends(require_ops_token)):
    return {"ok": True}


# ------------------------------------------------------------------ metrics
def metric_filters(source: str | None = None, brand: str | None = None, language: str | None = None,
                   channel: str | None = None, days: int | None = Query(None, ge=1, le=365)) -> "metrics.Filters":
    return metrics.Filters(source=source or None, brand=brand or None, language=language or None,
                           channel=channel or None, days=days)


@router.get("/metrics/overview")
def metrics_overview(f: "metrics.Filters" = Depends(metric_filters), db: Session = Depends(get_db)):
    return metrics.overview(db, f)


@router.get("/metrics/business")
def metrics_business(f: "metrics.Filters" = Depends(metric_filters), scope: str = Query("real", pattern="^(real|all)$"),
                     db: Session = Depends(get_db)):
    """The brief's pilot targets, each MET / NOT_MET / INFO / NOT_YET_MEASURABLE, with the data it needs."""
    from app.services.business import business_targets
    return business_targets(db, f, scope=scope)


@router.get("/metrics/breakdowns")
def metrics_breakdowns(f: "metrics.Filters" = Depends(metric_filters), db: Session = Depends(get_db)):
    return metrics.breakdowns(db, f)


# ------------------------------------------------------------------ exportable reports (CSV, no PII)
def _csv_cell(v):
    """Text that a spreadsheet would run as a formula (=, +, -, @, tab, CR) gets a leading quote. Brand names
    and reasons come from outside (the TMS, the desk); numbers are left as numbers."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def _csv(name: str, header: list[str], rows) -> Response:
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows([[_csv_cell(v) for v in r] for r in rows])
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/reports/conversations.csv")
def report_conversations(f: "metrics.Filters" = Depends(metric_filters), db: Session = Depends(get_db)):
    """One row per conversation. AWB, brand, reason and outcomes only: no names, phones or addresses."""
    convs = metrics._conversations(db, f)
    ships = {s.id: s for s in db.scalars(select(Shipment).where(Shipment.id.in_({c.shipment_id for c in convs})))} \
        if convs else {}
    ndrs = {n.id: n for n in db.scalars(select(NdrEvent).where(NdrEvent.id.in_({c.ndr_event_id for c in convs})))} \
        if convs else {}
    rows = []
    for c in sorted(convs, key=lambda c: c.created_at):
        sh, n = ships.get(c.shipment_id), ndrs.get(c.ndr_event_id)
        m = metrics._minutes(c)
        rows.append([c.id, sh.awb if sh else "", sh.brand.name if sh and sh.brand else "", n.reason_code if n else "",
                     c.language, c.channel, c.source, c.state, metrics.status_group(c), c.outcome or "",
                     c.handoff_reason or "", as_utc(c.created_at).isoformat(),
                     as_utc(c.resolved_at).isoformat() if c.resolved_at else "", round(m, 1) if m is not None else ""])
    return _csv("ndr_conversations.csv", ["conversation_id", "awb", "brand", "reason", "language", "channel", "source",
                                          "state", "status_group", "outcome", "escalation_reason", "started_at",
                                          "resolved_at", "minutes_to_resolve"], rows)


@router.get("/reports/{dimension}.csv")
def report_breakdown(dimension: str, f: "metrics.Filters" = Depends(metric_filters), db: Session = Depends(get_db)):
    key = {"brands": "by_brand", "languages": "by_language", "reasons": "by_reason"}.get(dimension)
    if key is None:
        raise HTTPException(404, "unknown report")
    data = metrics.breakdowns(db, f)[key]
    cols = ["total", "rescued", "rto", "pending", "rescue_rate", "median_minutes"]
    return _csv(f"ndr_by_{dimension}.csv", [dimension[:-1]] + cols,
                [[k] + [v.get(c, 0) if v.get(c) is not None else "" for c in cols] for k, v in sorted(data.items())])


@router.get("/eval/runs/{run_id}/results.csv")
def eval_results_csv(run_id: int, db: Session = Depends(get_db)):
    if not db.get(EvalRun, run_id):
        raise HTTPException(404, "unknown run")
    rows = [[r.sample_id, r.language, r.reason_code, r.gold_action, r.predicted_action, r.passed,
             ";".join(k for k, v in (r.checks or {}).items() if not v)]
            for r in db.scalars(select(EvalResult).where(EvalResult.run_id == run_id).order_by(EvalResult.id))]
    return _csv(f"eval_run_{run_id}.csv", ["sample_id", "language", "reason", "gold_action", "predicted_action",
                                            "passed", "failed_checks"], rows)


# ------------------------------------------------------------------ shipments
@router.get("/shipments")
def list_shipments(search: str | None = None, reason: str | None = None, status: str | None = None,
                   language: str | None = None, brand: str | None = None, state: str | None = None,
                   source: str | None = None, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200),
                   db: Session = Depends(get_db)):
    # Latest conversation per NDR, joined in SQL; filters, count and paging run in the database.
    newest = (select(Conversation.ndr_event_id, func.max(Conversation.created_at).label("mx"))
              .where(Conversation.ndr_event_id.is_not(None)).group_by(Conversation.ndr_event_id).subquery())
    lang = func.coalesce(Conversation.language, NdrEvent.preferred_language, "unknown")
    st = func.coalesce(Conversation.state, "NOT_CONTACTED")
    src = func.coalesce(Conversation.source, NdrEvent.source)
    base = (select(NdrEvent, Shipment, Conversation, Brand.name)
            .join(Shipment, Shipment.id == NdrEvent.shipment_id)
            .outerjoin(Brand, Brand.id == Shipment.brand_id)
            .outerjoin(newest, newest.c.ndr_event_id == NdrEvent.id)
            .outerjoin(Conversation, and_(Conversation.ndr_event_id == NdrEvent.id,
                                          Conversation.created_at == newest.c.mx)))
    q = (search or "").strip().lower()
    if q:
        base = base.where(or_(func.lower(Shipment.awb).contains(q, autoescape=True),
                              func.lower(NdrEvent.ndr_id).contains(q, autoescape=True)))
    if reason:
        base = base.where(NdrEvent.reason_code == reason)
    if status:
        base = base.where(Shipment.status == status)
    if language:
        base = base.where(lang == language)
    if brand:
        base = base.where(Brand.name == brand)
    if state:
        base = base.where(st == state)
    if source:
        base = base.where(src == source)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.execute(base.order_by(desc(NdrEvent.attempted_at), NdrEvent.id)
                      .offset((page - 1) * page_size).limit(page_size)).all()
    items = []
    for ndr, s, conv, brand_name in rows:
        items.append({
            "awb": s.awb, "ndr_id": ndr.ndr_id, "brand": brand_name or "", "reason_code": ndr.reason_code,
            "courier_remark": ndr.courier_remark, "attempt_no": ndr.attempt_no, "attempted_at": iso(ndr.attempted_at),
            "customer": mask_name(_customer_name(s, ndr)), "city": (s.address or {}).get("city"),
            "language": conv.language if conv else (ndr.preferred_language or "unknown"),
            "shipment_status": s.status, "payment_mode": s.payment_mode, "cod_amount": s.cod_amount,
            "conversation_id": conv.id if conv else None, "state": conv.state if conv else "NOT_CONTACTED",
            "mode": conv.mode if conv else None, "outcome": conv.outcome if conv else None,
            "source": conv.source if conv else ndr.source, "opted_out": s.opted_out,
            "updated_at": iso(max(filter(None, [as_utc(s.updated_at), as_utc(conv.updated_at) if conv else None]))),
        })
    return {"total": total, "page": page, "page_size": page_size, "items": items}


def _timeline(db: Session, shipment: Shipment, reveal: bool) -> list[dict]:
    evs = db.scalars(select(TimelineEvent).where(TimelineEvent.shipment_id == shipment.id).order_by(TimelineEvent.at,
                                                                                                    TimelineEvent.id)).all()
    return [{"id": e.id, "at": iso(e.at), "kind": e.kind, "conversation_id": e.conversation_id,
             "customer_text": e.customer_text, "ai_decision": e.ai_decision, "api_action": e.api_action,
             "api_result": e.api_result, "shipment_status": e.shipment_status, "human": e.human,
             "detail": e.detail if reveal else None} for e in evs]


@router.get("/shipments/{awb}")
def shipment_detail(awb: str, db: Session = Depends(get_db), reveal: bool = Depends(has_ops_token)):
    s = _shipment_or_404(db, awb)
    ndrs = db.scalars(select(NdrEvent).where(NdrEvent.shipment_id == s.id).order_by(NdrEvent.id)).all()
    conversations = db.scalars(select(Conversation).where(Conversation.shipment_id == s.id)
                               .order_by(Conversation.created_at)).all()
    actions = db.scalars(select(Action).where(Action.shipment_id == s.id).order_by(Action.id)).all()
    ndr = ndrs[-1] if ndrs else None
    addr = dict(s.address or {})
    name = _customer_name(s, ndr)
    return {
        "awb": s.awb, "brand": s.brand.name if s.brand else None, "status": s.status, "payment_mode": s.payment_mode,
        "cod_amount": s.cod_amount, "next_attempt": s.next_attempt, "opted_out": s.opted_out,
        "payment_link": s.payment_link, "items": s.items, "last_synced_at": iso(s.last_synced_at),
        "customer": {"name": name if reveal else mask_name(name),
                     "phone": (s.customer.phone if reveal else mask_phone(s.customer.phone)) if s.customer else None},
        "address": addr if reveal else {**addr, "line1": mask_address_line(addr.get("line1")),
                                         "landmark": mask_address_line(addr.get("landmark"))},
        "ndr_events": [{"ndr_id": n.ndr_id, "reason_code": n.reason_code, "courier_remark": n.courier_remark,
                        "attempt_no": n.attempt_no, "attempted_at": iso(n.attempted_at), "tms_status": n.tms_status,
                        "source": n.source} for n in ndrs],
        "conversations": [{"id": c.id, "state": c.state, "mode": c.mode, "outcome": c.outcome, "language": c.language,
                           "source": c.source, "created_at": iso(c.created_at)} for c in conversations],
        "actions": [{"id": a.id, "type": a.type, "status": a.status, "attempts": a.attempts, "http_status": a.http_status,
                     "actor": a.actor, "error": a.error, "idempotency_key": a.idempotency_key,
                     "payload": a.payload if reveal else {k: ("***" if k in ("line1", "landmark") else v)
                                                          for k, v in (a.payload or {}).items()},
                     "created_at": iso(a.created_at), "completed_at": iso(a.completed_at)} for a in actions],
        "timeline": _timeline(db, s, reveal),
        "tms_timeline": s.tms_timeline or [],
        "pii_revealed": reveal,
    }


@router.post("/shipments/{awb}/refresh")
async def refresh_shipment(awb: str, db: Session = Depends(get_db), _: str = Depends(require_ops_token)):
    s = _shipment_or_404(db, awb)
    tenant = db.get(Tenant, s.tenant_id)
    try:
        async with make_client(tenant_api_key(tenant)) as client:
            apply_tms_view(s, await client.get_shipment(awb))
    except TmsError as exc:
        raise HTTPException(502, f"TMS error: {exc.code}")
    db.commit()
    return {"status": s.status, "next_attempt": s.next_attempt, "opted_out": s.opted_out,
            "tms_timeline": s.tms_timeline}


@router.post("/shipments/{awb}/conversation")
async def start_for_shipment(awb: str, db: Session = Depends(get_db), _: str = Depends(require_ops_token)):
    tenant = _console(db)
    try:
        async with make_client(tenant_api_key(tenant)) as client:
            conv, opener, created = await convs.start_conversation(db, tenant, client, awb, source="live")
    except convs.NotFound as exc:
        raise HTTPException(404, str(exc))
    except TmsError as exc:
        raise HTTPException(502, f"TMS error: {exc.code}")
    return {"conversation_id": conv.id, "created": created, "messages": opener}


# ------------------------------------------------------------------ conversations
def _conv_summary(c: Conversation, s: Shipment, ndr: NdrEvent | None, brands: dict) -> dict:
    last = c.messages[-1] if c.messages else None
    return {"id": c.id, "awb": s.awb, "brand": brands.get(s.brand_id, ""), "reason_code": ndr.reason_code if ndr else None,
            "customer": mask_name(_customer_name(s, ndr)), "state": c.state, "mode": c.mode, "outcome": c.outcome,
            "language": c.language, "source": c.source, "channel": c.channel, "handoff_reason": c.handoff_reason,
            "status_group": metrics.status_group(c), "reminders_sent": c.reminders_sent, "created_at": iso(c.created_at), "updated_at": iso(c.updated_at),
            "last_message": (redact_text(last.text, [_customer_name(s, ndr)]) if last else None),
            "last_message_from": last.sender if last else None, "message_count": len(c.messages)}


@router.get("/conversations")
def list_conversations(state: str | None = None, mode: str | None = None, language: str | None = None,
                       source: str | None = None, search: str | None = None, attention: bool = False,
                       brand: str | None = None, reason: str | None = None, channel: str | None = None,
                       group: str | None = Query(None, pattern="^(pending|resolved|escalated)$"),
                       page: int = Query(1, ge=1), page_size: int = Query(30, ge=1, le=200),
                       db: Session = Depends(get_db)):
    """Filtering, search and paging run in SQL; only the requested page is loaded."""
    from sqlalchemy import func, or_
    escalated = (Conversation.state == A.HUMAN_HANDOFF) | (Conversation.mode == "human")
    q = select(Conversation, Shipment).join(Shipment, Shipment.id == Conversation.shipment_id)
    for col, val in ((Conversation.state, state), (Conversation.mode, mode), (Conversation.language, language),
                     (Conversation.source, source), (Conversation.channel, channel)):
        if val:
            q = q.where(col == val)
    if attention or group == "escalated":
        q = q.where(escalated)
    elif group == "pending":
        q = q.where(~escalated, Conversation.state.in_(list(convs.ACTIVE_STATES) + [A.NEW]))
    elif group == "resolved":
        q = q.where(~escalated, Conversation.state.not_in(list(convs.ACTIVE_STATES) + [A.NEW]))
    if brand:
        q = q.join(Brand, Brand.id == Shipment.brand_id).where(Brand.name == brand)
    if reason:
        q = q.join(NdrEvent, NdrEvent.id == Conversation.ndr_event_id).where(NdrEvent.reason_code == reason)
    needle = (search or "").strip()
    if needle:
        q = q.where(or_(func.lower(Shipment.awb).contains(needle.lower()), Conversation.id == needle))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.execute(q.order_by(desc(Conversation.updated_at), desc(Conversation.id))
                      .offset((page - 1) * page_size).limit(page_size)).all()
    brands = {b.id: b.name for b in db.scalars(select(Brand)).all()}
    ndr_ids = {c.ndr_event_id for c, _ in rows if c.ndr_event_id}
    ndrs = {n.id: n for n in db.scalars(select(NdrEvent).where(NdrEvent.id.in_(ndr_ids)))} if ndr_ids else {}
    return {"total": total, "page": page, "page_size": page_size,
            "items": [_conv_summary(c, s, ndrs.get(c.ndr_event_id), brands) for c, s in rows]}


def _masked_decision(d: dict | None, reveal: bool) -> dict | None:
    if not d or reveal:
        return d
    ex = {k: ("***" if k in ("address_line", "landmark") else v) for k, v in (d.get("extracted_information") or {}).items()}
    return {**d, "extracted_information": ex, "customer_reply": None}


@router.get("/conversations/{cid}")
def conversation_detail(cid: str, db: Session = Depends(get_db), reveal: bool = Depends(has_ops_token)):
    c = _conv_or_404(db, cid)
    s = db.get(Shipment, c.shipment_id)
    ndr = db.get(NdrEvent, c.ndr_event_id) if c.ndr_event_id else None
    name = _customer_name(s, ndr)
    parts = [p.strip() for p in str((s.address or {}).get("line1", "")).split(",") if p.strip()]
    ctx = dict(c.context or {})
    pending = ctx.get("pending")
    return {
        "id": c.id, "state": c.state, "mode": c.mode, "outcome": c.outcome, "language": c.language, "source": c.source,
        "channel": c.channel, "status_group": metrics.status_group(c), "handoff_reason": c.handoff_reason, "reminders_sent": c.reminders_sent, "created_at": iso(c.created_at),
        "resolved_at": iso(c.resolved_at),
        "pending_action": ({k: ("***" if k in ("line1", "landmark") and not reveal else v) for k, v in pending.items()}
                           if pending else None),
        "shipment": {"awb": s.awb, "brand": s.brand.name if s.brand else None, "status": s.status,
                     "payment_mode": s.payment_mode, "cod_amount": s.cod_amount, "next_attempt": s.next_attempt,
                     "items": s.items, "city": (s.address or {}).get("city"), "opted_out": s.opted_out,
                     "customer": name if reveal else mask_name(name),
                     "reason_code": ndr.reason_code if ndr else None,
                     "courier_remark": ndr.courier_remark if ndr else None,
                     "attempted_at": iso(ndr.attempted_at) if ndr else None},
        "messages": [{"id": m.id, "direction": m.direction, "sender": m.sender,
                      "text": _message_text(m, reveal, [name], parts), "language": m.language, "intent": m.intent,
                      "nlu": ({k: v for k, v in (m.nlu or {}).items() if k not in ("address", "decision")} if m.nlu else None),
                      "decision": _masked_decision((m.nlu or {}).get("decision"), reveal),
                      "delivery_status": m.delivery_status, "delivery_error": m.delivery_error,
                      "created_at": iso(m.created_at)} for m in c.messages],
        "voice_calls": [{"id": v.id, "provider": v.provider, "attempt": v.attempt, "status": v.status,
                         "language": v.language, "script": v.script, "error": v.error, "digits": v.digits,
                         "created_at": iso(v.created_at)}
                        for v in db.scalars(select(VoiceCall).where(VoiceCall.conversation_id == c.id)
                                            .order_by(VoiceCall.id))],
        "timeline": [e for e in _timeline(db, s, reveal) if e["conversation_id"] in (None, c.id)],
        "pii_revealed": reveal,
    }


class TextIn(BaseModel):
    text: PlainText = Field(min_length=1, max_length=2000)


class OperatorIn(BaseModel):
    operator: PlainText = Field(default="desk", max_length=60)


class ActionIn(BaseModel):
    action: str
    payload: dict = Field(default_factory=dict)
    operator: PlainText = Field(default="desk", max_length=60)


@router.post("/conversations/{cid}/takeover")
def takeover(cid: str, body: OperatorIn | None = None, db: Session = Depends(get_db),
             _: str = Depends(require_ops_token)):
    c = convs.takeover(db, _conv_or_404(db, cid), (body or OperatorIn()).operator)
    return {"id": c.id, "mode": c.mode, "state": c.state}


@router.post("/conversations/{cid}/resume")
def resume(cid: str, body: OperatorIn | None = None, db: Session = Depends(get_db),
           _: str = Depends(require_ops_token)):
    c = _conv_or_404(db, cid)
    if c.state == A.OPTED_OUT:
        raise HTTPException(409, "Customer opted out; the AI cannot resume")
    c = convs.resume_ai(db, c, (body or OperatorIn()).operator)
    return {"id": c.id, "mode": c.mode, "state": c.state}


@router.post("/conversations/{cid}/operator-message")
async def operator_message(cid: str, body: TextIn, db: Session = Depends(get_db), _: str = Depends(require_ops_token)):
    try:
        m = convs.operator_message(db, _conv_or_404(db, cid), body.text)
    except convs.PolicyViolation as exc:
        raise HTTPException(422, str(exc))
    if m.delivery_status == "queued":
        from app.services.channels import flush_outbox
        await flush_outbox(db)
        db.refresh(m)
    return {"id": m.id, "text": m.text, "delivery_status": m.delivery_status, "delivery_error": m.delivery_error}


@router.post("/conversations/{cid}/actions")
async def operator_action(cid: str, body: ActionIn, db: Session = Depends(get_db), _: str = Depends(require_ops_token)):
    c = _conv_or_404(db, cid)
    tenant = db.get(Tenant, c.tenant_id)
    payload = dict(body.payload)
    if body.action == "reattempt":
        try:
            d = date.fromisoformat(str(payload.get("date")))
        except ValueError:
            raise HTTPException(422, "date must be YYYY-MM-DD")
        from app.agents.dates import validate_reattempt
        err = validate_reattempt(d, str(payload.get("slot")))
        if err:
            raise HTTPException(422, f"Re-attempt not allowed: {err}")
        payload = {"date": d.isoformat(), "slot": payload["slot"], "note": payload.get("note") or "Scheduled by NDR desk"}
    elif body.action == "address_update":
        payload = {k: str(payload.get(k, "")).strip() for k in ("line1", "landmark", "city", "pincode")}
        if any(has_control_chars(v) for v in payload.values()):
            raise HTTPException(422, "Address contains control characters")
    elif body.action == "rto":
        payload = {"reason": str(payload.get("reason") or "Customer confirmed refusal")[:200]}
    elif body.action == "prepaid":
        payload = {}
    try:
        async with make_client(tenant_api_key(tenant)) as client:
            out = await convs.operator_action(db, c, client, body.action, payload, body.operator)
    except convs.PolicyViolation as exc:
        raise HTTPException(422, str(exc))
    if not out.ok:
        raise HTTPException(409 if not out.transient else 503, f"TMS did not accept the action: {out.error_code}")
    return {"ok": True, "result": out.data}


@router.post("/conversations/{cid}/simulate/customer")
async def simulate_customer(cid: str, body: TextIn, db: Session = Depends(get_db), _: str = Depends(require_ops_token)):
    """Demo/QA: type as the customer. Runs the exact production path (agent + real TMS)."""
    c = _conv_or_404(db, cid)
    tenant = db.get(Tenant, c.tenant_id)
    async with make_client(tenant_api_key(tenant)) as client:
        replies = await convs.handle_customer_messages(db, c, [body.text], client)
    db.refresh(c)
    return {"replies": replies, "state": c.state, "outcome": c.outcome}


@router.post("/conversations/{cid}/simulate/silence")
async def simulate_silence(cid: str, db: Session = Depends(get_db), _: str = Depends(require_ops_token)):
    c = _conv_or_404(db, cid)
    tenant = db.get(Tenant, c.tenant_id)
    async with make_client(tenant_api_key(tenant)) as client:
        replies = await convs.handle_customer_messages(db, c, [], client)
    db.refresh(c)
    return {"replies": replies, "state": c.state, "outcome": c.outcome}


# ------------------------------------------------------------------ sandbox / sync / webhook
class SandboxNdrIn(BaseModel):
    reason_code: str
    language: str | None = None
    customer_name: PlainText = Field(default="Demo Customer", max_length=80)
    channel: str = Field(default="web", pattern="^(web|whatsapp)$")


@router.post("/sandbox/ndr")
async def sandbox_ndr(body: SandboxNdrIn, db: Session = Depends(get_db), _: str = Depends(require_ops_token)):
    s = get_settings()
    pilot = None
    if body.channel == "whatsapp":
        # Pilot test mode only: the conversation goes to the tester's own number, never to the TMS phone.
        if not s.whatsapp_enabled or not s.pilot_phone:
            raise HTTPException(400, "WhatsApp pilot needs the WHATSAPP_* settings and PILOT_TEST_PHONE")
        pilot = s.pilot_phone
    tenant = _console(db)
    try:
        async with make_client(tenant_api_key(tenant)) as client:
            raw = await client.create_sandbox_ndr(body.reason_code, body.language or "en", body.customer_name,
                                                  idempotency_key=f"sandbox-{uuid.uuid4().hex}")
            conv, opener, _ = await convs.start_conversation(db, tenant, client, raw["awb"], source="simulator",
                                                             ndr_raw=raw, channel=body.channel, pilot_recipient=pilot)
    except TmsError as exc:
        raise HTTPException(502, f"TMS error: {exc.code}: {exc.message}")
    sent = None
    if body.channel == "whatsapp":
        from app.services.channels import flush_outbox
        sent = await flush_outbox(db)
    return {"awb": raw["awb"], "conversation_id": conv.id, "messages": opener, "channel": body.channel,
            "whatsapp": sent}


@router.post("/conversations/{cid}/voice-call")
async def desk_voice_call(cid: str, db: Session = Depends(get_db), _: str = Depends(require_ops_token)):
    """The desk asks for a call now. Consent, quiet hours, the attempt cap and the pilot allowlist
    still apply; the response says what actually happened (simulated calls are never 'placed')."""
    from app.services import voice
    conv = db.get(Conversation, cid)
    if conv is None:
        raise HTTPException(404, "Conversation not found")
    if voice.get_voice_provider() is None:
        raise HTTPException(400, "Voice calls are off (VOICE_PROVIDER=none or Twilio not fully configured)")
    shipment = db.get(Shipment, conv.shipment_id)
    ndr = db.get(NdrEvent, conv.ndr_event_id) if conv.ndr_event_id else None
    item = (shipment.items[0].get("name") if shipment.items else "") or ""
    call = await voice.request_call(db, conv, shipment, ndr, language=conv.language,
                                    brand=shipment.brand.name if shipment.brand else "your brand", item=item,
                                    desk_initiated=True)
    db.commit()
    if call is None:
        raise HTTPException(409, f"Attempt limit reached ({get_settings().voice_max_attempts} per NDR)")
    return {"id": call.id, "provider": call.provider, "status": call.status, "error": call.error,
            "placed": call.status not in ("simulated", "blocked", "failed")}


@router.post("/sync")
async def trigger_sync(background: BackgroundTasks, contact_new: bool = True, _: str = Depends(require_ops_token)):
    if jobs.sync_state["running"]:
        return {"started": False, "reason": "already running"}
    background.add_task(jobs.sync_ndrs, contact_new=contact_new)
    return {"started": True}


@router.get("/sync/status")
def sync_status():
    return jobs.sync_state


@router.post("/webhooks/tms")
async def tms_webhook(payload: dict, db: Session = Depends(get_db), token: str | None = None):
    """Receives ndr.created events. Polling remains the source of truth (events can be dropped)."""
    s = get_settings()
    # Its own secret (never derived from SECRET_KEY, which encrypts stored TMS keys). Required in
    # production; without TMS_WEBHOOK_TOKEN there the webhook is refused and polling carries on.
    if s.tms_webhook_token or s.app_env == "production":
        if not s.tms_webhook_token or not token or not hmac.compare_digest(token, s.tms_webhook_token):
            raise HTTPException(401, "bad webhook token")
    raw = payload.get("data") or payload.get("ndr") or payload
    if not isinstance(raw, dict) or "awb" not in raw:
        raise HTTPException(422, "expected an NDR record")
    tenant = _console(db)
    shipment, ndr, created = upsert_ndr(db, tenant, raw, source="webhook")
    if created and s.auto_contact_new_ndrs:
        async with make_client(tenant_api_key(tenant)) as client:
            await convs.start_conversation(db, tenant, client, raw["awb"], source="live", ndr_raw=raw)
    return {"accepted": True, "new": created}


# ------------------------------------------------------------------ brands
class BrandIn(BaseModel):
    tone: str = Field(pattern="^(friendly|formal)$")
    supported_languages: list[str]
    allowed_actions: list[str]
    greeting: PlainText = Field(default="", max_length=200)
    signoff: PlainText = Field(default="", max_length=200)
    voice_calls_enabled: bool = True


def _brand_out(b: Brand) -> dict:
    return {"id": b.id, "name": b.name, "tone": b.tone, "supported_languages": b.supported_languages,
            "allowed_actions": b.allowed_actions, "greeting": b.greeting, "signoff": b.signoff,
            "voice_calls_enabled": b.voice_calls_enabled, "updated_at": iso(b.updated_at)}


@router.get("/brands")
def list_brands(db: Session = Depends(get_db)):
    return [_brand_out(b) for b in db.scalars(select(Brand).order_by(Brand.name)).all()]


@router.put("/brands/{brand_id}")
def update_brand(brand_id: int, body: BrandIn, db: Session = Depends(get_db), _: str = Depends(require_ops_token)):
    b = db.get(Brand, brand_id)
    if not b:
        raise HTTPException(404, "Unknown brand")
    bad_langs = set(body.supported_languages) - set(LANGS)
    bad_actions = set(body.allowed_actions) - A.SUPPORTED_ACTIONS
    if bad_langs or bad_actions or not body.supported_languages:
        raise HTTPException(422, f"Unsupported languages {sorted(bad_langs)} or actions {sorted(bad_actions)}")
    for text in (body.greeting, body.signoff):
        if check_outgoing(text):
            raise HTTPException(422, "Brand text may not promise refunds, discounts or free delivery")
    b.tone, b.supported_languages, b.allowed_actions = body.tone, body.supported_languages, body.allowed_actions
    b.greeting, b.signoff = body.greeting.strip(), body.signoff.strip()
    b.voice_calls_enabled = body.voice_calls_enabled
    db.commit()
    return _brand_out(b)


# ------------------------------------------------------------------ logs
@router.get("/logs")
def api_logs(limit: int = Query(200, ge=1, le=1000), errors_only: bool = False, db: Session = Depends(get_db)):
    q = select(ApiLog).order_by(desc(ApiLog.id)).limit(limit)
    if errors_only:
        q = q.where((ApiLog.status_code.is_(None)) | (ApiLog.status_code >= 400))
    rows = db.scalars(q).all()
    return [{"id": r.id, "at": iso(r.created_at), "tenant": r.tenant_fingerprint[:8], "method": r.method,
             "path": r.path, "status": r.status_code, "attempt": r.attempt, "ms": r.duration_ms,
             "idempotency_key": r.idempotency_key, "replayed": r.replayed, "error": r.error} for r in rows]


# ------------------------------------------------------------------ agent playground
@router.post("/agent/understand")
def understand(body: TextIn):
    """Shows what the local understanding layer extracts from a message (no actions, no LLM)."""
    u = classify(body.text)
    d = u.to_dict()
    d["address"] = {k: v for k, v in d["address"].items()}
    return d


# ------------------------------------------------------------------ evaluation runs
@router.get("/eval/runs")
def eval_runs(db: Session = Depends(get_db)):
    runs = db.scalars(select(EvalRun).order_by(desc(EvalRun.id)).limit(20)).all()
    return [{"id": r.id, "mode": r.mode, "nlu": r.nlu, "status": r.status, "total": r.total, "passed": r.passed,
             "started_at": iso(r.started_at), "finished_at": iso(r.finished_at),
             "overall_accuracy": (r.summary or {}).get("overall_accuracy")} for r in runs]


@router.get("/eval/runs/{run_id}")
def eval_run(run_id: int, db: Session = Depends(get_db)):
    r = db.get(EvalRun, run_id)
    if not r:
        raise HTTPException(404, "Unknown run")
    results = db.scalars(select(EvalResult).where(EvalResult.run_id == run_id)).all()
    return {"id": r.id, "mode": r.mode, "nlu": r.nlu, "status": r.status, "summary": r.summary,
            "started_at": iso(r.started_at), "finished_at": iso(r.finished_at),
            "results": [{"id": x.sample_id, "language": x.language, "reason_code": x.reason_code, "gold": x.gold_action,
                         "predicted": x.predicted_action, "passed": x.passed, "checks": x.checks} for x in results]}


async def _run_eval(run_id: int, use_llm: bool) -> None:
    from app.agents.llm import get_provider
    from app.database.session import SessionLocal
    from app.services.evaluation import run_offline

    db = SessionLocal()
    run = db.get(EvalRun, run_id)
    try:
        provider = get_provider() if use_llm else None
        summary, results = await run_offline(provider=provider)
        for x in results:
            db.add(EvalResult(run_id=run_id, sample_id=x.sample_id, language=x.language, reason_code=x.reason_code,
                              gold_action=x.gold_action, predicted_action=x.predicted_action, passed=x.passed,
                              checks=x.checks, transcript=x.transcript))
        run.summary, run.total, run.passed, run.status = summary, summary["total"], summary["passed"], "finished"
    except Exception as exc:  # report, never fake
        run.status, run.summary = "failed", {"error": str(exc)}
    try:
        run.finished_at = utcnow()
        db.commit()
    finally:
        db.close()


@router.post("/eval/runs")
async def start_eval_run(use_llm: bool = False, db: Session = Depends(get_db), _: str = Depends(require_ops_token)):
    from app.agents.llm import get_provider
    if use_llm and get_provider() is None:
        raise HTTPException(422, "LLM is not configured (ANTHROPIC_API_KEY)")
    run = EvalRun(mode="offline", nlu="rules+llm" if use_llm else "rules", status="running")
    db.add(run)
    db.commit()
    task = asyncio.create_task(_run_eval(run.id, use_llm))
    _background.add(task)
    task.add_done_callback(_background.discard)
    return {"id": run.id, "status": run.status}
