"""Counts behind the "What is in the console" card. Every number is counted on request; only the size of the original
dataset and of the scenario set comes from their files."""
from __future__ import annotations

from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.entities import Conversation, EvalRun, NdrEvent, Shipment, Tenant
from app.services.evaluation import load_ndr_events, load_samples
from app.services.origins import ORIGINS, SCOPES, origin_column, scope_of


def _size(load) -> int | None:
    try:
        return len(load())
    except OSError:
        return None  # the file is not on this server: say "unknown", never guess


def summary(db: Session) -> dict:
    org = origin_column().label("origin")
    joined = select(org, func.count(NdrEvent.id)).join(Shipment, Shipment.id == NdrEvent.shipment_id)
    by_origin = dict(db.execute(joined.group_by(org)).tuples().all())
    # rows of the pack in the desk's own feed; an evaluator's key has another copy of the same rows
    rows = {awb[-6:] for awb in db.scalars(
        select(Shipment.awb).join(NdrEvent, NdrEvent.shipment_id == Shipment.id).join(Tenant, Tenant.id == Shipment.tenant_id)
        .where(origin_column() == "dataset", Tenant.is_console.is_(True)))}
    scopes = Counter()
    for source, n in db.execute(select(Conversation.source, func.count(Conversation.id)).group_by(Conversation.source)):
        scopes[scope_of(source)] += n
    run = db.scalar(select(EvalRun).where(EvalRun.status == "finished").order_by(EvalRun.id.desc()).limit(1))
    demo = by_origin.get("demo", 0)
    demo_shipments = db.scalar(select(func.count(Shipment.id)).where(Shipment.awb.like("DEMO-%"))) or 0
    return {
        "dataset": {"events_in_file": _size(load_ndr_events), "imported": len(rows)},
        "ndr_events": sum(by_origin.values()) - demo,
        "shipments": (db.scalar(select(func.count(Shipment.id))) or 0) - demo_shipments,
        "unique_awbs": db.scalar(select(func.count(func.distinct(Shipment.awb))).where(Shipment.awb.not_like("DEMO-%"))) or 0,
        "ndrs_by_origin": {k: by_origin.get(k, 0) for k in ORIGINS},
        "conversations": {k: scopes.get(k, 0) for k in SCOPES},
        "scenarios": {"total": _size(load_samples),
                      "last_run": {"id": run.id, "passed": run.passed, "total": run.total} if run else None},
    }
