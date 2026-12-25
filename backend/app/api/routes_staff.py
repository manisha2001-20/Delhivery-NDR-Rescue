"""Sign-in, staff accounts, the audit log, and erasure of customer data."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.api.access import bearer, gate, require, signed_in
from app.core.config import get_settings
from app.core.security import AUTH_LIMITER, client_id
from app.core.text import PlainText
from app.database.session import get_db
from app.models.entities import AuditLog, Shipment, Staff, StaffSession, as_utc
from app.services import retention, staff
from app.services.staff import ROLES, Actor

router = APIRouter(prefix="/api", tags=["staff"], dependencies=[Depends(gate)])
StaffId = Annotated[int, Path(ge=1, le=2**31 - 1)]


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=1, max_length=200)


class PasswordIn(BaseModel):
    current: str = Field(min_length=1, max_length=200)
    new: PlainText = Field(min_length=1, max_length=200)


class NewStaffIn(BaseModel):
    username: PlainText = Field(min_length=3, max_length=40)
    name: PlainText = Field(default="", max_length=60)
    role: str = Field(max_length=20)


class StaffChangeIn(BaseModel):
    name: PlainText | None = Field(default=None, max_length=60)
    role: str | None = Field(default=None, max_length=20)
    active: bool | None = None


class EraseIn(BaseModel):
    awb: PlainText = Field(min_length=1, max_length=40)
    apply: bool = False


class RetentionIn(BaseModel):
    apply: bool = False


def _me(a: Actor) -> dict:
    return {"username": a.username, "name": a.name, "role": a.role, "permissions": sorted(ROLES[a.role]), "must_change_password": a.must_change_password}


def _session(row: StaffSession, token: str, a: Actor) -> dict:
    return {"token": token, "expires_at": as_utc(row.expires_at).isoformat(), "ends_at": as_utc(row.ends_at).isoformat(), "staff": _me(a)}


@router.post("/auth/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    client = client_id(request)
    if AUTH_LIMITER.blocked(client):
        raise HTTPException(429, "Too many failed sign-ins; try again in a few minutes")
    got = staff.login(db, body.username, body.password)
    if got is None:
        AUTH_LIMITER.fail(client)
        raise HTTPException(401, "Wrong username or password, or the account is locked for a while")
    s, row, token = got
    return _session(row, token, staff.actor_of(s, row))


@router.get("/auth/me")
def me(actor: Actor = Depends(signed_in)):
    return _me(actor)


@router.post("/auth/refresh")
def refresh(request: Request, actor: Actor = Depends(signed_in), db: Session = Depends(get_db)):
    got = staff.rotate(db, actor, bearer(request))
    if got is None:
        raise HTTPException(409, "This session was already renewed")
    return _session(*got, actor)


@router.post("/auth/logout")
def logout(everywhere: bool = False, actor: Actor = Depends(signed_in), db: Session = Depends(get_db)):
    n = staff.revoke(db, actor.staff_id, only=None if everywhere else actor.session_id)
    staff.audit(db, "sign out", actor=actor, target=actor.username, detail=f"{n} sessions")
    db.commit()
    return {"closed": n}


@router.post("/auth/password")
def change_password(body: PasswordIn, request: Request, actor: Actor = Depends(signed_in), db: Session = Depends(get_db)):
    client = client_id(request)
    if AUTH_LIMITER.blocked(client):
        raise HTTPException(429, "Too many failed attempts; try again in a few minutes")
    try:
        staff.set_password(db, actor, body.current, body.new)
    except PermissionError:
        AUTH_LIMITER.fail(client)
        raise HTTPException(422, "The current password is wrong")
    except staff.StaffError as exc:
        raise HTTPException(422, str(exc))
    staff.audit(db, "change own password", actor=actor, target=actor.username)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ accounts (administrators)
def _out(s: Staff) -> dict:
    return {"id": s.id, "username": s.username, "name": s.name, "role": s.role, "active": s.active, "must_change_password": s.must_change_password,
            "locked": bool(s.locked_until and as_utc(s.locked_until) > staff.utcnow()), "created_at": as_utc(s.created_at).isoformat()}


def _staff_or_404(db: Session, staff_id: int) -> Staff:
    s = db.get(Staff, staff_id)
    if s is None:
        raise HTTPException(404, "Unknown account")
    return s


@router.get("/staff")
def list_staff(db: Session = Depends(get_db), _: Actor = Depends(require("admin", record=False))):
    return {"items": [_out(s) for s in db.scalars(select(Staff).order_by(Staff.username))], "roles": {k: sorted(ROLES[k]) for k in staff.ASSIGNABLE},
            "shared_token_active": get_settings().legacy_desk_token}


@router.post("/staff")
def create_staff(body: NewStaffIn, db: Session = Depends(get_db), _: Actor = Depends(require("admin"))):
    try:
        s, password = staff.create(db, body.username, body.name, body.role)
    except staff.StaffError as exc:
        raise HTTPException(422, str(exc))
    db.commit()
    return {**_out(s), "temporary_password": password}  # shown once, stored only as a hash, must be changed at the first sign-in


@router.put("/staff/{staff_id}")
def change_staff(staff_id: StaffId, body: StaffChangeIn, db: Session = Depends(get_db), actor: Actor = Depends(require("admin"))):
    s = _staff_or_404(db, staff_id)
    was = (s.role, s.active)
    try:
        staff.change(db, s, role=body.role, active=body.active, name=body.name)
    except staff.StaffError as exc:
        raise HTTPException(422, str(exc))
    if was != (s.role, s.active):
        staff.audit(db, "account changed", actor=actor, target=s.username, detail=f"{was[0]} active={was[1]} -> {s.role} active={s.active}")
    db.commit()
    return _out(s)


@router.post("/staff/{staff_id}/reset-password")
def reset_password(staff_id: StaffId, db: Session = Depends(get_db), _: Actor = Depends(require("admin"))):
    s = _staff_or_404(db, staff_id)
    password = staff.reset_password(db, s)
    db.commit()
    return {**_out(s), "temporary_password": password}


@router.post("/staff/{staff_id}/sign-out")
def sign_out_staff(staff_id: StaffId, db: Session = Depends(get_db), _: Actor = Depends(require("admin"))):
    n = staff.revoke(db, _staff_or_404(db, staff_id).id)
    db.commit()
    return {"closed": n}


@router.get("/audit")
def audit_log(page: int = Query(1, ge=1, le=100_000), page_size: int = Query(50, ge=1, le=200), who: str | None = Query(None, max_length=60),
              db: Session = Depends(get_db), _: Actor = Depends(require("supervise", record=False))):
    q = select(AuditLog)
    if who:
        q = q.where(AuditLog.actor == who)
    rows = db.scalars(q.order_by(desc(AuditLog.id)).offset((page - 1) * page_size).limit(page_size + 1)).all()
    return {"page": page, "more": len(rows) > page_size,
            "items": [{"id": r.id, "at": as_utc(r.at).isoformat(), "actor": r.actor, "role": r.role, "action": r.action, "target": r.target,
                       "result": r.result, "detail": r.detail, "request_id": r.request_id} for r in rows[:page_size]]}


# ------------------------------------------------------------------ customer data (administrators)
@router.post("/privacy/erase")
def erase_customer(body: EraseIn, db: Session = Depends(get_db), actor: Actor = Depends(require("admin"))):
    """A customer asked for it. Without `apply` it only says what would happen."""
    ships = db.scalars(select(Shipment).where(Shipment.awb == body.awb)).all()
    if not ships:
        raise HTTPException(404, "Unknown AWB")
    why = next(filter(None, (retention.kept_because(db, s) for s in ships)), None)
    if why:
        raise HTTPException(409, f"Not erased: {why}")
    # the request is often about the person, not about one parcel
    others = db.scalars(select(Shipment.awb).where(Shipment.customer_id.in_([s.customer_id for s in ships if s.customer_id]), Shipment.awb != body.awb)
                        .order_by(Shipment.awb).limit(50)).all()
    if body.apply:
        for s in ships:
            retention.erase(db, s)
        staff.audit(db, "erase customer data", actor=actor, target=body.awb, result="done")
        db.commit()
    return {"awb": body.awb, "applied": body.apply, "other_awbs_of_this_customer": list(others)}


@router.post("/privacy/retention")
def run_retention(body: RetentionIn, db: Session = Depends(get_db), actor: Actor = Depends(require("admin"))):
    rep = retention.run(db, apply=body.apply, actor=actor)
    if rep is None:
        raise HTTPException(409, "No retention period is set (RETENTION_DAYS)")
    return rep

