"""TMS write-back with exactly-once semantics, plus the shipment timeline.

Exactly-once is enforced at two layers:
1. Our database: actions.idempotency_key is UNIQUE, and the key is derived from
   (tenant, awb, ndr, action, canonical payload). A write that already succeeded is
   answered from our record without calling the TMS again.
2. The TMS: the same key is sent as Idempotency-Key, so a retry after a timeout or a 5xx
   (where we cannot know whether the first call landed) is de-duplicated by the TMS.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.agent import ActionOutcome
from app.agents.dates import validate_reattempt
from app.integrations.tms.client import TmsClient, TmsError, TmsNotFound, TmsUnavailable, TmsValidationError
from app.models.entities import Action, Conversation, NdrEvent, OptOut, Shipment, Tenant, TimelineEvent, utcnow
from app.services.ingest import phone_hash
from app.services.staff import AI, CUSTOMER, SYSTEM, audit

log = logging.getLogger("actions")

TERMINAL_SHIPMENT = {"RTO_CONFIRMED", "DELIVERED"}
_pin_cache: dict[str, tuple[float, dict]] = {}
PIN_TTL = 6 * 3600


def idempotency_key(tenant: Tenant, awb: str, ndr_id: str, action: str, payload: dict) -> str:
    canon = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    digest = hashlib.sha256(f"{tenant.key_fingerprint}|{awb}|{ndr_id}|{action}|{canon}".encode()).hexdigest()
    return f"ndr-{action}-{digest[:40]}"


def add_timeline(db: Session, shipment: Shipment, kind: str, *, conversation: Conversation | None = None,
                 customer_text: str | None = None, ai_decision: str | None = None, api_action: str | None = None,
                 api_result: str | None = None, human: bool = False, detail: dict | None = None) -> TimelineEvent:
    ev = TimelineEvent(shipment_id=shipment.id, conversation_id=conversation.id if conversation else None, kind=kind,
                       customer_text=customer_text, ai_decision=ai_decision and ai_decision[:200],
                       api_action=api_action, api_result=api_result and api_result[:300],
                       shipment_status=shipment.status, human=human, detail=detail)
    db.add(ev)
    return ev


def apply_tms_view(shipment: Shipment, data: dict | None) -> None:
    """Copy the TMS's view of the shipment after a write (validated, never invented)."""
    if not isinstance(data, dict):
        return
    if isinstance(data.get("status"), str):
        shipment.status = data["status"]
    if "next_attempt" in data:
        shipment.next_attempt = data["next_attempt"]
    erased = shipment.erased_at is not None  # the TMS still has the customer's data; here it was erased
    if isinstance(data.get("address"), dict) and not erased:
        shipment.address = data["address"]
    if isinstance(data.get("payment_mode"), str):
        shipment.payment_mode = data["payment_mode"]
    if "payment_link" in data and not erased:
        shipment.payment_link = data["payment_link"]
    if isinstance(data.get("opted_out"), bool):
        shipment.opted_out = data["opted_out"]
    if isinstance(data.get("timeline"), list) and not erased:
        shipment.tms_timeline = data["timeline"]
    shipment.last_synced_at = utcnow()


def confirms(action: str, payload: dict, data: Any) -> bool:
    """Does the TMS's view of the shipment show what was asked for? A 200 alone is not proof."""
    if not isinstance(data, dict):
        return False
    if action == "reattempt":
        nxt = data.get("next_attempt") or {}
        return data.get("status") == "REATTEMPT_SCHEDULED" and (nxt.get("date"), nxt.get("slot")) == (payload["date"], payload["slot"])
    if action == "address_update":
        addr = data.get("address") or {}

        def norm(v) -> str:
            return " ".join(str(v or "").split()).casefold()
        return (norm(addr.get("pincode")), norm(addr.get("line1"))) == (norm(payload.get("pincode")), norm(payload.get("line1")))
    if action == "prepaid":
        return str(data.get("payment_mode") or "").upper().startswith("PREPAID")
    if action == "rto":
        return data.get("status") == "RTO_CONFIRMED"
    return action == "opt_out" and data.get("opted_out") is True


class TmsExecutor:
    """Implements agent.ToolExecutor for one conversation."""

    def __init__(self, db: Session, tenant: Tenant, client: TmsClient, shipment: Shipment, ndr: NdrEvent,
                 conversation: Conversation | None, *, actor: str = "ai", opt_out_scope: str = "phone", recovery: bool = False):
        self.db, self.tenant, self.client = db, tenant, client
        self.shipment, self.ndr, self.conv = shipment, ndr, conversation
        self.actor = actor
        self.opt_out_scope = opt_out_scope
        self.recovery = recovery

    def _recorded_demo(self) -> bool:
        """The prepared demo set plays against a simulated TMS: nobody asked for a STOP and nothing was written."""
        return self.conv is not None and self.conv.source == "demo"

    def _audit(self, action: str, result: str, why: str = "") -> None:
        """What the AI and the recovery job wrote, and how it ended. A person's write is recorded with their name by the route."""
        if (self.actor == "human" and not self.recovery) or self._recorded_demo():
            return
        about = [f"conversation {self.conv.id} ({self.conv.source})"] if self.conv else []
        audit(self.db, f"TMS {action}", actor=SYSTEM if self.recovery else AI, target=self.shipment.awb, result=result,
              detail=", ".join(about + ["recovery"] * self.recovery + [why] * bool(why)))

    async def check_pincode(self, pincode: str) -> dict | None:
        cache_key = f"{self.client.fingerprint}:{pincode}"
        hit = _pin_cache.get(cache_key)
        if hit and time.time() - hit[0] < PIN_TTL:
            return hit[1]
        try:
            data = await self.client.check_pincode(pincode)
        except TmsError as exc:
            log.warning("pincode check failed: %s", exc.code)
            return None
        if not isinstance(data, dict) or "serviceable" not in data:
            return None
        result = {"valid": bool(data.get("valid")), "serviceable": bool(data.get("serviceable"))}
        _pin_cache[cache_key] = (time.time(), result)
        return result

    def _local_guard(self, action: str, payload: dict) -> str | None:
        s = self.shipment
        if action == "opt_out":
            return None
        if s.opted_out:
            return "OPTED_OUT"
        if s.status in TERMINAL_SHIPMENT:
            return "SHIPMENT_CLOSED"
        if action == "reattempt":
            from datetime import date
            try:
                err = validate_reattempt(date.fromisoformat(payload["date"]), payload["slot"])
            except (KeyError, ValueError):
                return "BAD_DATE"
            if err:
                return "BAD_DATE" if err != "BAD_SLOT" else "BAD_SLOT"
        if action == "address_update":
            pin = str(payload.get("pincode", ""))
            if not (len(pin) == 6 and pin.isdigit() and pin[0] != "0") or not payload.get("line1"):
                return "BAD_ADDRESS"
        return None

    async def execute(self, action: str, payload: dict) -> ActionOutcome:
        s, db = self.shipment, self.db
        if action == "opt_out":
            self._record_opt_out()
        guard = self._local_guard(action, payload)
        if guard:
            add_timeline(db, s, "ACTION_BLOCKED", conversation=self.conv, api_action=action,
                         api_result=f"blocked locally: {guard}", human=self.actor == "human")
            self._audit(action, "blocked", guard)
            db.commit()
            return ActionOutcome(False, error_code=guard, message="blocked by business rules")

        key = idempotency_key(self.tenant, s.awb, self.ndr.ndr_id, action, payload)
        row = db.scalar(select(Action).where(Action.idempotency_key == key))
        if row and row.status == "succeeded":
            add_timeline(db, s, "DUPLICATE_SUPPRESSED", conversation=self.conv, api_action=action,
                         api_result="already written earlier; not sent again", human=self.actor == "human")
            self._audit(action, "done", "already written, not sent again")
            db.commit()
            return ActionOutcome(True, data=row.response)
        if row is None:
            row = Action(tenant_id=self.tenant.id, conversation_id=self.conv.id if self.conv else None,
                         shipment_id=s.id, type=action, payload=payload, idempotency_key=key, actor=self.actor)
            db.add(row)
            db.commit()  # persisted *before* the call: a crash leaves a retryable pending row
        return await self.send(row)

    async def send(self, row: Action) -> ActionOutcome:
        s, db, p = self.shipment, self.db, row.payload
        row.attempts += 1
        try:
            if row.type == "reattempt":
                resp = await self.client.reattempt(s.awb, p["date"], p["slot"], p.get("note", ""),
                                                   idempotency_key=row.idempotency_key)
            elif row.type == "address_update":
                resp = await self.client.update_address(s.awb, p, idempotency_key=row.idempotency_key)
            elif row.type == "prepaid":
                resp = await self.client.set_prepaid(s.awb, idempotency_key=row.idempotency_key)
            elif row.type == "rto":
                resp = await self.client.confirm_rto(s.awb, p.get("reason", "Customer confirmed refusal"),
                                                     idempotency_key=row.idempotency_key)
            elif row.type == "opt_out":
                resp = await self.client.opt_out(s.awb, idempotency_key=row.idempotency_key)
            else:
                raise ValueError(f"unsupported action {row.type}")
        except TmsUnavailable as exc:
            row.status, row.error, row.http_status = "pending", f"{exc.code}: {exc.message}"[:300], exc.status
            add_timeline(db, s, "ACTION_PENDING", conversation=self.conv, api_action=f"POST {row.type}",
                         api_result=f"TMS unavailable after retries ({exc.code}); will retry with the same key",
                         human=self.actor == "human")
            self._audit(row.type, "pending", exc.code)
            db.commit()
            return ActionOutcome(False, error_code=exc.code, message=exc.message, transient=True)
        except (TmsValidationError, TmsNotFound, TmsError) as exc:
            row.status, row.error, row.http_status = "failed", f"{exc.code}: {exc.message}"[:300], exc.status
            row.completed_at = utcnow()
            if exc.code == "OPTED_OUT":
                s.opted_out = True
            add_timeline(db, s, "ACTION_REJECTED", conversation=self.conv, api_action=f"POST {row.type}",
                         api_result=f"{exc.status} {exc.code}: {exc.message}", human=self.actor == "human")
            self._audit(row.type, "refused", exc.code)
            db.commit()
            return ActionOutcome(False, error_code=exc.code, message=exc.message)

        data: dict[str, Any] = resp.data if isinstance(resp.data, dict) else {}
        if not confirms(row.type, p, data):  # accepted, but the answer does not show the change: look at the shipment itself
            try:
                seen = await self.client.get_shipment(s.awb)
            except TmsError:
                seen = None
            if not confirms(row.type, p, seen):
                row.status, row.http_status = "pending", resp.status_code
                row.error = "UNCONFIRMED: the TMS answered, but the shipment does not show the change"
                add_timeline(db, s, "ACTION_PENDING", conversation=self.conv, api_action=f"POST {row.type}",
                             api_result=f"{resp.status_code} without the change: not confirmed; will check again with the same key",
                             human=self.actor == "human")
                self._audit(row.type, "pending", "UNCONFIRMED")
                db.commit()
                return ActionOutcome(False, error_code="UNCONFIRMED", message=row.error, transient=True)
            data = {**data, **seen}
        row.status, row.http_status, row.response, row.error = "succeeded", resp.status_code, data, None
        row.completed_at = utcnow()
        apply_tms_view(s, data)
        if row.type == "opt_out":
            db.query(OptOut).filter(OptOut.tenant_id == self.tenant.id, OptOut.awb == s.awb).update(
                {"tms_confirmed": True})
        add_timeline(db, s, f"TMS_{row.type.upper()}", conversation=self.conv, api_action=f"POST {row.type}",
                     api_result=f"{resp.status_code} {data.get('status', 'ok')}" + (" (idempotent replay)" if resp.replayed else ""),
                     human=self.actor == "human", detail={"payload": row.payload, "idempotency_key": row.idempotency_key})
        self._audit(row.type, "done")
        db.commit()
        return ActionOutcome(True, data=data)

    def _record_opt_out(self) -> None:
        s, db = self.shipment, self.db
        if self.actor == "ai" and not s.opted_out and not self._recorded_demo():  # from now on nobody writes to this customer, whatever the TMS answers
            audit(db, "STOP request", actor=CUSTOMER, target=s.awb, result="done", detail=f"conversation {self.conv.id} ({self.conv.source})" if self.conv else "")
        s.opted_out = True  # local suppression is immediate, whatever the TMS says
        customer_hash = phone_hash(self.tenant, s.customer.phone) if (s.customer and self.opt_out_scope == "phone") \
            else f"awb:{s.awb}"
        exists = db.scalar(select(OptOut).where(OptOut.tenant_id == self.tenant.id, OptOut.phone_hash == customer_hash))
        if not exists:
            db.add(OptOut(tenant_id=self.tenant.id, phone_hash=customer_hash, awb=s.awb))
        db.commit()


def is_suppressed(db: Session, tenant: Tenant, shipment: Shipment, scope: str) -> bool:
    if shipment.opted_out:
        return True
    keys = [f"awb:{shipment.awb}"]
    if scope == "phone" and shipment.customer:
        keys.append(phone_hash(tenant, shipment.customer.phone))
    return db.scalar(select(OptOut.id).where(OptOut.tenant_id == tenant.id, OptOut.phone_hash.in_(keys))) is not None
