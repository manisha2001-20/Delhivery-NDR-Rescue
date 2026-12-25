"""WhatsApp Business Cloud API webhook. Disabled (404) unless WHATSAPP_* settings are present."""
from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import same_secret
from app.database.session import get_db
from app.integrations.whatsapp.cloud import parse_webhook, verify_signature
from app.services import channels
from app.services.tenants import console_tenant, make_client, tenant_api_key

log = logging.getLogger("whatsapp")
router = APIRouter(prefix="/api/whatsapp", tags=["whatsapp"])


def _enabled() -> None:
    if not get_settings().whatsapp_enabled:
        raise HTTPException(404, "WhatsApp is not configured on this server")


@router.get("/webhook", response_class=PlainTextResponse)
def verify(mode: str = Query("", alias="hub.mode"), token: str = Query("", alias="hub.verify_token"),
           challenge: str = Query("", alias="hub.challenge")):
    _enabled()
    if mode == "subscribe" and same_secret(token, get_settings().whatsapp_verify_token):
        return challenge
    raise HTTPException(403, "verification failed")


@router.post("/webhook")
async def receive(request: Request, db: Session = Depends(get_db)):
    _enabled()
    raw = await request.body()
    if not verify_signature(raw, request.headers.get("X-Hub-Signature-256"), get_settings().whatsapp_app_secret):
        raise HTTPException(401, "bad signature")
    try:
        payload = json.loads(raw)
    except ValueError:
        raise HTTPException(400, "invalid JSON")
    batch = parse_webhook(payload)
    statuses = channels.apply_statuses(db, batch)

    def tms():
        return make_client(tenant_api_key(console_tenant(db)))

    inbound = await channels.handle_inbound(db, batch, tms)
    outbox = await channels.flush_outbox(db)
    return {"statuses": statuses, **inbound, "outbox": outbox}
