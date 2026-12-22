"""Turn TMS NDR records into shipments, customers and NDR events (idempotent upserts)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.phones import normalize_phone
from app.core.pii import hash_value
from app.models.entities import Brand, Customer, NdrEvent, Shipment, Tenant, utcnow

REQUIRED_FIELDS = ("ndr_id", "awb", "brand", "reason_code", "customer", "address")
KNOWN_REASONS = {"CUSTOMER_NOT_REACHABLE", "ADDRESS_ISSUE", "FUTURE_DELIVERY_REQUESTED", "CUSTOMER_REFUSED",
                 "COD_NOT_READY"}


class InvalidNdr(ValueError):
    pass


def validate_ndr(raw: dict) -> None:
    missing = [f for f in REQUIRED_FIELDS if f not in raw]
    if missing:
        raise InvalidNdr(f"NDR record missing fields: {missing}")
    if not isinstance(raw["customer"], dict) or not isinstance(raw["address"], dict):
        raise InvalidNdr("customer and address must be objects")


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def get_brand(db: Session, name: str) -> Brand:
    brand = db.scalar(select(Brand).where(Brand.name == name))
    if brand is None:
        brand = Brand(name=name)
        db.add(brand)
        db.flush()
    return brand


def phone_hash(tenant: Tenant, phone: str) -> str:
    return hash_value(normalize_phone(phone or ""), salt=f"{tenant.id}:")


def upsert_ndr(db: Session, tenant: Tenant, raw: dict, source: str = "poll") -> tuple[Shipment, NdrEvent, bool]:
    """Returns (shipment, ndr_event, created). Safe to call repeatedly with the same record."""
    validate_ndr(raw)
    brand = get_brand(db, raw["brand"])
    cust_raw = raw["customer"]
    ph = phone_hash(tenant, cust_raw.get("phone", ""))
    customer = db.scalar(select(Customer).where(Customer.tenant_id == tenant.id, Customer.phone_hash == ph))
    if customer is None:
        customer = Customer(tenant_id=tenant.id, name=cust_raw.get("name", ""), phone=cust_raw.get("phone", ""),
                            phone_hash=ph, preferred_language=cust_raw.get("preferred_language"))
        db.add(customer)
        db.flush()

    shipment = db.scalar(select(Shipment).where(Shipment.tenant_id == tenant.id, Shipment.awb == raw["awb"]))
    if shipment is None:
        shipment = Shipment(tenant_id=tenant.id, awb=raw["awb"], brand_id=brand.id, customer_id=customer.id,
                            status="NDR", payment_mode=raw.get("payment_mode", "COD"),
                            cod_amount=float(raw.get("cod_amount") or 0), address=dict(raw["address"]),
                            items=list(raw.get("items") or []), last_synced_at=utcnow())
        db.add(shipment)
        db.flush()
    # sandbox-created NDRs reuse one phone, so the customer row may be shared: keep the
    # per-shipment name/language on the NDR event detail instead of overwriting the customer
    ev = db.scalar(select(NdrEvent).where(NdrEvent.tenant_id == tenant.id, NdrEvent.ndr_id == raw["ndr_id"]))
    created = ev is None
    if created:
        ev = NdrEvent(tenant_id=tenant.id, ndr_id=raw["ndr_id"], shipment_id=shipment.id,
                      reason_code=raw["reason_code"], courier_remark=raw.get("courier_remark", ""),
                      attempt_no=int(raw.get("attempt_no") or 1), attempted_at=_parse_ts(raw.get("attempted_at")),
                      tms_status=raw.get("status", "open"), source=source,
                      customer_name=cust_raw.get("name", ""), preferred_language=cust_raw.get("preferred_language"))
        db.add(ev)
        db.flush()
    elif raw.get("status") and ev.tms_status != raw["status"]:
        ev.tms_status = raw["status"]
    db.commit()
    return shipment, ev, created
