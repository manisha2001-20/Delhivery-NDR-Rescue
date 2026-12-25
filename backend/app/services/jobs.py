"""Background work: NDR polling (the webhook drops events, so we always poll), reminders
and hand-offs for silent customers, and recovery of writes whose outcome is unknown."""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from sqlalchemy import select

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.integrations.tms.client import TmsError
from app.models.entities import Conversation, NdrEvent, Tenant, as_utc, utcnow
from app.services import conversations as convs
from app.services.actions import apply_tms_view
from app.services.ingest import InvalidNdr, upsert_ndr
from app.services.tenants import console_tenant, make_client, tenant_api_key

log = logging.getLogger("jobs")

sync_state: dict = {"running": False, "last_started": None, "last_finished": None, "last_result": None,
                    "last_error": None}


CLOSED_PER_RUN = 20  # each new closed NDR costs one lookup of the 30 requests a minute; the rest follows in the next run


async def _import_closed(db, tenant, client, max_pages: int) -> int:
    """NDRs that were closed before we ever saw them (by another system, or between two runs) are missing from the open
    feed. They are imported with their final status, so that the console holds every NDR; nobody is contacted for them."""
    new = 0
    async for raw in client.iter_ndr(status="closed", per_page=50, max_pages=max_pages):
        raw = {**raw, "status": "closed"}
        known = db.scalar(select(NdrEvent.id).where(NdrEvent.tenant_id == tenant.id, NdrEvent.ndr_id == raw.get("ndr_id")))
        if known is None and new >= CLOSED_PER_RUN:
            continue
        try:
            view = await client.get_shipment(raw["awb"]) if known is None else None
            shipment, _, is_new = upsert_ndr(db, tenant, raw, source="poll")
        except (InvalidNdr, KeyError):
            continue
        if view is not None:
            apply_tms_view(shipment, view)
            db.commit()
        new += int(is_new)
    return new


async def sync_ndrs(*, contact_new: bool | None = None, max_pages: int = 1000) -> dict:
    """Poll every open NDR page, upsert, and open a conversation for each new one."""
    s = get_settings()
    contact_new = s.auto_contact_new_ndrs if contact_new is None else contact_new
    if sync_state["running"]:
        return {"skipped": "sync already running"}
    sync_state.update(running=True, last_started=utcnow().isoformat(), last_error=None)
    seen = created = contacted = invalid = 0
    db = SessionLocal()
    tenant = None
    try:
        tenant = console_tenant(db)
        if tenant is None:
            raise RuntimeError("TMS_API_KEY is not set")
        async with make_client(tenant_api_key(tenant)) as client:
            async for raw in client.iter_ndr(status="open", per_page=50, max_pages=max_pages):
                seen += 1
                try:
                    shipment, ndr, is_new = upsert_ndr(db, tenant, raw, source="poll")
                except InvalidNdr:
                    invalid += 1
                    continue
                created += int(is_new)
                if contact_new and convs.latest_conversation(db, shipment, ndr) is None:
                    await convs.start_conversation(db, tenant, client, raw["awb"], source="live", ndr_raw=raw,
                                                   check_shipment=False,
                                                   channel="whatsapp" if s.whatsapp_enabled else "web")
                    contacted += 1
            closed = await _import_closed(db, tenant, client, max_pages)
        result = {"seen": seen, "new_ndrs": created, "contacted": contacted, "invalid": invalid, "closed_imported": closed}
        sync_state["last_result"] = result
        return result
    except (TmsError, RuntimeError) as exc:
        # the console shows the kind of error; the text may name a host or quote a record and stays in the server's log
        sync_state["last_error"] = str(exc) if tenant is None else getattr(exc, "code", "") or type(exc).__name__
        log.warning("NDR sync failed: %s", exc)
        return {"error": str(exc), "seen": seen, "new_ndrs": created, "contacted": contacted}
    finally:
        sync_state.update(running=False, last_finished=utcnow().isoformat())
        db.close()


async def follow_up_silent_customers() -> int:
    """One reminder after REMINDER_AFTER_MINUTES of silence; hand-off after a further wait."""
    s = get_settings()
    now = utcnow()
    db = SessionLocal()
    n = 0
    try:
        waiting = db.scalars(select(Conversation).where(
            Conversation.mode == "ai", Conversation.state.in_(list(convs.ACTIVE_STATES)),
            Conversation.source.not_in(["eval", "demo"]))).all()
        for conv in waiting:
            last_agent = as_utc(conv.last_agent_at)
            last_customer = as_utc(conv.last_customer_at)
            if last_agent is None or (last_customer and last_customer > last_agent):
                continue
            wait = s.reminder_after_minutes if conv.reminders_sent == 0 else s.handoff_after_reminder_minutes
            if now - last_agent < timedelta(minutes=wait):
                continue
            tenant = db.get(Tenant, conv.tenant_id)
            async with make_client(tenant_api_key(tenant)) as client:
                await convs.handle_customer_messages(db, conv, [], client)
            n += 1
        return n
    finally:
        db.close()


async def refresh_reattempt_outcomes(limit: int = 10) -> int:
    """Re-read the TMS status of shipments with a booked re-attempt, so a delivery (or RTO) reported by the
    TMS reaches the re-attempt success metric. At most `limit` reads per run (30 requests/min per key)."""
    from app.integrations.tms.client import TmsError
    from app.models.entities import Action, Shipment
    from app.services.actions import apply_tms_view

    db = SessionLocal()
    n = 0
    try:
        booked = select(Action.shipment_id).where(Action.type == "reattempt", Action.status == "succeeded")
        rows = db.execute(select(Shipment, Tenant).join(Tenant, Tenant.id == Shipment.tenant_id)
                          .where(Shipment.id.in_(booked), Shipment.status.not_in(["DELIVERED", "RTO_CONFIRMED"]),
                                 Tenant.label != "demo")
                          .order_by(Shipment.last_synced_at.is_(None).desc(), Shipment.last_synced_at)
                          .limit(limit)).all()
        for ship, tenant in rows:
            try:
                async with make_client(tenant_api_key(tenant)) as client:
                    apply_tms_view(ship, await client.get_shipment(ship.awb))
            except (TmsError, RuntimeError) as exc:  # unreadable key or TMS down: try again next run
                log.warning("re-attempt outcome refresh failed: %s", type(exc).__name__)
                continue
            ship.last_synced_at = utcnow()
            n += 1
        db.commit()
        return n
    finally:
        db.close()


async def recover_pending_writes() -> int:
    db = SessionLocal()
    try:
        return await convs.retry_pending_actions(db, make_client)
    finally:
        db.close()


async def flush_whatsapp() -> dict:
    from app.services.channels import flush_outbox

    db = SessionLocal()
    try:
        return await flush_outbox(db)
    finally:
        db.close()


async def retry_voice_calls() -> int:
    from app.services.voice import retry_due_calls

    db = SessionLocal()
    try:
        return await retry_due_calls(db)
    finally:
        db.close()


def run_retention() -> dict | None:
    """Erases customer data past RETENTION_DAYS (off by default); see services/retention.py."""
    from app.services import retention, staff

    db = SessionLocal()
    try:
        return retention.run(db, apply=True, actor=staff.SYSTEM)
    finally:
        db.close()


async def scheduler(stop: asyncio.Event) -> None:
    s = get_settings()
    last_sync = last_retention = 0.0
    loop = asyncio.get_running_loop()
    while not stop.is_set():
        try:
            if s.tms_api_key and loop.time() - last_sync >= s.sync_interval_seconds:
                last_sync = loop.time()
                await sync_ndrs()
            await follow_up_silent_customers()
            await recover_pending_writes()
            if s.tms_api_key:
                await refresh_reattempt_outcomes()
            if s.whatsapp_enabled:
                await flush_whatsapp()
            if s.voice_provider != "none":
                await retry_voice_calls()
            if s.retention_days and (not last_retention or loop.time() - last_retention >= 86_400):
                last_retention = loop.time()
                log.info("retention: %s", await asyncio.to_thread(run_retention))
        except Exception:
            log.exception("background job failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=60)
        except asyncio.TimeoutError:
            pass
