"""Staff accounts, sessions, roles and the audit log.

Passwords are stored as scrypt hashes. A session is a random 256-bit token that only the browser holds; the database has its
SHA-256, so a copy of the database opens nothing. The role is read from the account on every request, so a changed role or a
closed account counts at once. The audit log is only ever added to; the database refuses anything else (migration 0004).

The shared desk token (OPS_TOKEN) still works during the migration, with the rights it always had. It appears in the audit log as
"shared desk token": who used it cannot be known, which is why LEGACY_DESK_TOKEN=false should follow once everybody has an account.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.observability import request_id
from app.models.entities import AuditLog, Staff, StaffSession, as_utc, utcnow

log = logging.getLogger("staff")

_AGENT = {"read", "pii", "desk"}
ROLES: dict[str, set[str]] = {
    "viewer": {"read"},                               # everything, masked; no action
    "agent": _AGENT,                                  # customer details; talks to customers, books, corrects an address
    "supervisor": _AGENT | {"supervise"},             # returns an order, sync, sandbox NDRs, brands, evaluation runs, audit log
    "admin": _AGENT | {"supervise", "admin"},         # accounts and erasure of customer data
    "shared": _AGENT | {"supervise"},                 # the shared token: what it could always do. Not given to a person
}
ASSIGNABLE = ("viewer", "agent", "supervisor", "admin")
MAX_FAILURES, LOCK_MINUTES = 10, 15
TEMPORARY = timedelta(hours=72)  # an unused temporary password in a chat or mailbox must not open the account for ever
GRACE = timedelta(seconds=60)  # requests under way while the browser changes to the new token
SHARED = "shared desk token"


class StaffError(ValueError):
    pass


@dataclass(frozen=True)
class Actor:
    name: str
    role: str
    staff_id: int | None = None
    session_id: int | None = None
    username: str = SHARED
    must_change_password: bool = False

    def can(self, permission: str) -> bool:
        return permission in ROLES.get(self.role, set())


SHARED_ACTOR = Actor(name="desk", role="shared")
SYSTEM = Actor(name="system", role="system", username="system")
AI = Actor(name="AI agent", role="ai", username="ai-agent")              # what it wrote to the TMS
CUSTOMER = Actor(name="customer", role="customer", username="customer")  # a STOP; who the customer is, is never written here
RESERVED = {SYSTEM.username, AI.username, CUSTOMER.username, "anonymous"}  # no person may appear under these names


# ------------------------------------------------------------------ passwords
_SCRYPT = {"n": 2 ** 14, "r": 8, "p": 5, "dklen": 32, "maxmem": 64 * 1024 * 1024}
_hashing = threading.Semaphore(2)  # 16 MB each: many logins at once must not exhaust a small server
COMMON = ("password", "delhivery", "dellivery", "qwerty", "123456", "welcome", "letmein", "admin")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    with _hashing:
        digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


_DUMMY = "scrypt$" + base64.b64encode(b"0" * 16).decode() + "$" + base64.b64encode(b"0" * 32).decode()


def password_ok(password: str, stored: str | None) -> bool:
    """An unknown account costs the same time as a wrong password, so the answer time does not tell which names exist."""
    _, salt, digest = (stored or _DUMMY).split("$")
    with _hashing:
        got = hashlib.scrypt(password.encode("utf-8", "replace"), salt=base64.b64decode(salt), **_SCRYPT)
    return hmac.compare_digest(got, base64.b64decode(digest)) and stored is not None


def check_password_rules(password: str, username: str) -> None:
    low = password.lower()
    if len(password) < 12:
        raise StaffError("The password needs at least 12 characters")
    if username.lower() in low or len(set(low)) < 5 or any(low.replace(c, "").strip("0123456789!@#$%&*. ") == "" for c in COMMON):
        raise StaffError("The password is too easy to guess")


def clean_username(username: str) -> str:
    u = (username or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,39}", u):
        raise StaffError("A username has 3 to 40 letters, digits, dots, dashes or underscores")
    if u in RESERVED:
        raise StaffError("This username is taken")
    return u


# ------------------------------------------------------------------ audit
def audit(db: Session, action: str, *, actor: Actor | None = None, target: str = "", result: str = "allowed", detail: str = "") -> None:
    """Never a password, token, message or customer detail: only who, what, on which record, and how it ended. The caller commits."""
    db.add(AuditLog(staff_id=actor.staff_id if actor else None, actor=(actor.username if actor else "anonymous")[:60], role=actor.role if actor else "",
                    action=action[:80], target=target[:80], result=result[:20], detail=detail[:200], request_id=request_id.get()[:64]))


_seen: dict[tuple, float] = {}


def recorded_lately(actor: Actor, target: str) -> bool:
    return time.monotonic() - _seen.get((actor.username, target), -1e9) < 600


def remember(actor: Actor, target: str) -> None:
    """The console reloads a page every few seconds: one entry per person and record in 10 minutes is enough for reading."""
    now = time.monotonic()
    if len(_seen) > 5000:
        for k in [k for k, t in _seen.items() if now - t >= 600]:
            del _seen[k]
    _seen[(actor.username, target)] = now


def audit_view(db: Session, actor: Actor, target: str) -> None:
    """Who opened a customer's details."""
    if recorded_lately(actor, target):
        return
    try:
        audit(db, "view customer details", actor=actor, target=target)
        db.commit()
        remember(actor, target)
    except DBAPIError:  # a read-only copy of the database can still be read
        db.rollback()
        log.warning("could not record who viewed %s", target)


# ------------------------------------------------------------------ sessions
def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8", "replace")).hexdigest()


_live: dict[str, float] = {}  # hashes of tokens accepted a moment ago: the rate limit must not ask the database


def recently_valid(token: str) -> bool:
    return _live.get(_hash(token), 0) > time.monotonic()


def _new_token(db: Session, row: StaffSession) -> str:
    token = secrets.token_urlsafe(32)
    row.token_hash = _hash(token)
    row.expires_at = min(utcnow() + timedelta(minutes=get_settings().session_idle_minutes), as_utc(row.ends_at))
    row.rotated_at = utcnow()
    return token


def login(db: Session, username: str, password: str) -> tuple[Staff, StaffSession, str] | None:
    """None for every kind of refusal: the caller must not learn whether the name exists or is locked."""
    s = db.scalar(select(Staff).where(Staff.username == (username or "").strip().lower()))
    good = password_ok(password, s.password_hash if s else None)
    locked = s is not None and s.locked_until is not None and as_utc(s.locked_until) > utcnow()
    late = s is not None and s.must_change_password and utcnow() - as_utc(s.password_changed_at or s.created_at) > TEMPORARY
    if s is None or not s.active or locked or late or not good:
        if s is not None and not locked and not good:
            # counted in the database in one step: parallel guesses cannot share a number
            db.execute(update(Staff).where(Staff.id == s.id).values(failed_logins=Staff.failed_logins + 1))
            db.refresh(s)
            if s.failed_logins >= MAX_FAILURES:
                s.locked_until, s.failed_logins = utcnow() + timedelta(minutes=LOCK_MINUTES), 0
        audit(db, "sign in", target=s.username if s else "unknown account", result="refused", detail="locked" if locked else "temporary password expired" if late and good else "")
        db.commit()
        return None
    s.failed_logins, s.locked_until = 0, None
    row = StaffSession(staff_id=s.id, ends_at=utcnow() + timedelta(hours=get_settings().session_max_hours))
    token = _new_token(db, row)
    db.add(row)
    db.flush()
    audit(db, "sign in", actor=actor_of(s, row), target=s.username)
    db.commit()
    return s, row, token


def actor_of(s: Staff, row: StaffSession | None = None) -> Actor:
    return Actor(name=s.name, role=s.role, staff_id=s.id, session_id=row.id if row else None, username=s.username,
                 must_change_password=s.must_change_password)


def actor_for_token(db: Session, token: str) -> Actor | None:
    h, now = _hash(token), utcnow()
    row = db.scalar(select(StaffSession).where(or_(StaffSession.token_hash == h, StaffSession.previous_hash == h)))
    if row is None or row.revoked_at is not None:
        return None
    if row.token_hash != h and now - as_utc(row.rotated_at) > GRACE:
        # a token that was exchanged is used again: one of two holders is not the owner, so neither keeps the session
        row.revoked_at = now
        audit(db, "session closed", target=str(row.staff_id), result="replayed token")
        db.commit()
        return None
    if as_utc(row.expires_at) <= now:
        return None
    s = db.get(Staff, row.staff_id)
    if s is None or not s.active:
        return None
    if len(_live) > 1000:
        _live.clear()
    _live[h] = time.monotonic() + 60
    return actor_of(s, row)


def rotate(db: Session, actor: Actor, token: str) -> tuple[StaffSession, str] | None:
    """A new token for the same session. None if another tab was faster: that tab has the new one."""
    row = db.get(StaffSession, actor.session_id)
    old, fresh = _hash(token), secrets.token_urlsafe(32)
    now = utcnow()
    done = db.execute(update(StaffSession).where(StaffSession.id == row.id, StaffSession.token_hash == old, StaffSession.revoked_at.is_(None)).values(
        token_hash=_hash(fresh), previous_hash=old, rotated_at=now,
        expires_at=min(now + timedelta(minutes=get_settings().session_idle_minutes), as_utc(row.ends_at))))
    db.commit()
    db.refresh(row)
    return (row, fresh) if done.rowcount else None


def revoke(db: Session, staff_id: int, *, only: int | None = None, keep: int | None = None) -> int:
    q = update(StaffSession).where(StaffSession.staff_id == staff_id, StaffSession.revoked_at.is_(None))
    if only is not None:
        q = q.where(StaffSession.id == only)
    if keep is not None:
        q = q.where(StaffSession.id != keep)
    n = db.execute(q.values(revoked_at=utcnow())).rowcount
    _live.clear()
    return n


# ------------------------------------------------------------------ accounts
def temporary_password() -> str:
    return "-".join(secrets.token_hex(3) for _ in range(3))


def create(db: Session, username: str, name: str, role: str) -> tuple[Staff, str]:
    username = clean_username(username)
    if role not in ASSIGNABLE:
        raise StaffError("Unknown role")
    if db.scalar(select(Staff.id).where(Staff.username == username)):
        raise StaffError("This username is taken")
    password = temporary_password()
    s = Staff(username=username, name=(name or username).strip()[:60], role=role, password_hash=hash_password(password), must_change_password=True, password_changed_at=utcnow())
    db.add(s)
    db.flush()
    return s, password


def change(db: Session, s: Staff, *, role: str | None = None, active: bool | None = None, name: str | None = None) -> None:
    if role is not None and role not in ASSIGNABLE:
        raise StaffError("Unknown role")
    loses_admin = s.role == "admin" and s.active and (active is False or (role is not None and role != "admin"))
    if loses_admin:
        others = db.scalars(select(Staff.id).where(Staff.role == "admin", Staff.active.is_(True), Staff.id != s.id).with_for_update()).all()
        if not others:
            raise StaffError("This is the last administrator")
    if role is not None:
        s.role = role
    if name:
        s.name = name.strip()[:60]
    if active is not None:
        s.active = active
        if not active:
            revoke(db, s.id)
        else:
            s.failed_logins, s.locked_until = 0, None


def reset_password(db: Session, s: Staff) -> str:
    password = temporary_password()
    s.password_hash, s.must_change_password, s.failed_logins, s.locked_until = hash_password(password), True, 0, None
    s.password_changed_at = utcnow()
    revoke(db, s.id)
    return password


def set_password(db: Session, actor: Actor, current: str, new: str) -> None:
    s = db.get(Staff, actor.staff_id)
    if not password_ok(current, s.password_hash):
        raise PermissionError
    check_password_rules(new, s.username)
    if password_ok(new, s.password_hash):
        raise StaffError("Choose a password you have not used here")
    s.password_hash, s.must_change_password, s.password_changed_at = hash_password(new), False, utcnow()
    revoke(db, s.id, keep=actor.session_id)


def admins(db: Session, *, ready: bool = False) -> int:
    """ready: only those who have chosen their own password. A temporary one ends after three days."""
    q = select(func.count(Staff.id)).where(Staff.role == "admin", Staff.active.is_(True))
    return db.scalar(q.where(Staff.must_change_password.is_(False)) if ready else q) or 0
