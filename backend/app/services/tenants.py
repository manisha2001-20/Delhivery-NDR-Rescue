"""Tenants (one per TMS API key) and TMS client construction with persistent API logs."""
from __future__ import annotations

import logging

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import decrypt_secret, encrypt_secret, key_fingerprint
from app.database.session import SessionLocal
from app.integrations.tms.client import ApiCallLog, TmsClient
from app.models.entities import ApiLog, Tenant
from app.services.origins import is_sandbox

log = logging.getLogger("tenants")

# Tests and the offline eval swap in a FakeTms transport here.
_transport_override: httpx.AsyncBaseTransport | None = None
_client_kwargs: dict = {}


def set_transport(transport: httpx.AsyncBaseTransport | None, **client_kwargs) -> None:
    global _transport_override, _client_kwargs
    _transport_override, _client_kwargs = transport, client_kwargs


def get_or_create_tenant(db: Session, api_key: str, *, label: str = "", is_console: bool = False) -> Tenant:
    fp = key_fingerprint(api_key)
    tenant = db.scalar(select(Tenant).where(Tenant.key_fingerprint == fp))
    if tenant is None:
        tenant = Tenant(key_fingerprint=fp, api_key_enc=encrypt_secret(api_key), label=label or "eval",
                        is_console=is_console)
        db.add(tenant)
        db.commit()
    else:
        try:
            decrypt_secret(tenant.api_key_enc)
        except RuntimeError:
            # SECRET_KEY changed since the key was stored. The fingerprint proves this is the same
            # key, so store it again under the current secret: the tenant's conversations work again.
            tenant.api_key_enc = encrypt_secret(api_key)
            log.warning("re-encrypted a stored TMS key after a SECRET_KEY change")
            db.commit()
        if is_console and not tenant.is_console:
            tenant.is_console = True
            tenant.label = label or tenant.label
            db.commit()
    return tenant


def _consoles(db: Session) -> list[Tenant]:
    return list(db.scalars(select(Tenant).where(Tenant.is_console.is_(True)).order_by(Tenant.id.desc())))


def _console_with(db: Session, key: str) -> Tenant | None:
    return db.scalar(select(Tenant).where(Tenant.key_fingerprint == key_fingerprint(key), Tenant.is_console.is_(True)))


def rotate_console_key(db: Session, new_key: str) -> Tenant:
    """The same TMS account gets a new key. Its records stay where they are, and with them who said STOP and who was erased."""
    if _console_with(db, new_key) is not None:
        raise ValueError("This key is already the console's key")
    if db.scalar(select(Tenant.id).where(Tenant.key_fingerprint == key_fingerprint(new_key))) is not None:
        raise ValueError("This key was already used through the evaluation API: ask for a fresh one")
    consoles = _consoles(db)
    if not consoles:
        raise ValueError("No earlier key: just set TMS_API_KEY")
    tenant = consoles[0]
    tenant.key_fingerprint, tenant.api_key_enc = key_fingerprint(new_key), encrypt_secret(new_key)
    db.commit()
    return tenant


def console_tenant(db: Session) -> Tenant | None:
    key = get_settings().tms_api_key
    if not key:
        return None
    if not is_sandbox() and _console_with(db, key) is None and _consoles(db):
        raise RuntimeError("TMS_API_KEY is new to this database, which has customers of another key. STOP requests and erasures belong to "
                           "the key: run scripts/rotate_tms_key.py first, or customers who said STOP would be contacted again")
    return get_or_create_tenant(db, key, label="console", is_console=True)


def tenant_api_key(tenant: Tenant) -> str:
    return decrypt_secret(tenant.api_key_enc)


def _persist_log(entry: ApiCallLog, fingerprint: str) -> None:
    db = SessionLocal()
    try:
        db.add(ApiLog(tenant_fingerprint=fingerprint, method=entry.method, path=entry.path[:300],
                      status_code=entry.status_code, attempt=entry.attempt, duration_ms=entry.duration_ms,
                      idempotency_key=entry.idempotency_key, replayed=entry.replayed,
                      error=(entry.error or None) and entry.error[:300]))
        db.commit()
    except Exception:
        log.exception("could not persist API log")
        db.rollback()
    finally:
        db.close()


def make_client(api_key: str) -> TmsClient:
    fp = key_fingerprint(api_key)
    return TmsClient(api_key, transport=_transport_override, on_log=lambda e: _persist_log(e, fp), **_client_kwargs)
