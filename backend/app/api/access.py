"""Who may call what. The rule lives here, on the server: the console only hides what would be refused anyway.

- Every write names the permission it needs: `Depends(require("desk"))`.
- Every read passes `gate` (a dependency of the whole router). What a visitor without an account may read depends on
  PUBLIC_DASHBOARD, and the list for visitors is explicit: a new endpoint is closed until somebody adds it.
"""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import check_ops_token, client_id
from app.database.session import get_db
from app.services import staff
from app.services.origins import is_sandbox
from app.services.staff import Actor

ALWAYS_PUBLIC = {"/api/health", "/api/health/live", "/api/config"}
DEMO_VIEW = {"/api/workflow/summary", "/api/data/summary", "/api/metrics/overview", "/api/metrics/business", "/api/metrics/breakdowns",
             "/api/reports/conversations.csv", "/api/reports/shipments.csv", "/api/reports/{dimension}.csv", "/api/shipments", "/api/shipments/{awb}",
             "/api/conversations", "/api/conversations/{cid}", "/api/brands", "/api/eval/scenarios", "/api/eval/runs", "/api/eval/runs/{run_id}",
             "/api/eval/runs/{run_id}/results.csv", "/api/agent/understand"}
WHILE_CHANGING_PASSWORD = {"/api/auth/password", "/api/auth/logout", "/api/auth/me", "/api/auth/refresh", *ALWAYS_PUBLIC}
SIGN_IN = {"WWW-Authenticate": "Bearer"}


def public_mode() -> str:
    """masked, demo or off. With a real TMS every record is a real customer: then nothing is public in production."""
    s = get_settings()
    return "off" if not is_sandbox() and (s.public_mode == "demo" or s.app_env == "production") else s.public_mode


def bearer(request: Request) -> str:
    kind, _, token = request.headers.get("authorization", "").partition(" ")
    return token.strip() if kind.lower() == "bearer" else ""


def _path(request: Request) -> str:
    return getattr(request.scope.get("route"), "path", request.url.path)


def current(request: Request, db: Session = Depends(get_db)) -> Actor | None:
    """The person behind this request, or None. A session that is over is a 401, never a silent change to the visitor's view."""
    if hasattr(request.state, "actor"):
        return request.state.actor
    actor = None
    token = bearer(request)
    if token:
        actor = staff.actor_for_token(db, token)
        if actor is None:
            raise HTTPException(401, "Session ended: sign in again", headers=SIGN_IN)
        if actor.must_change_password and _path(request) not in WHILE_CHANGING_PASSWORD:
            raise HTTPException(403, "Choose your own password first")
    elif get_settings().legacy_desk_token and check_ops_token(request.headers.get("x-ops-token"), client_id(request)):
        actor = staff.SHARED_ACTOR
    request.state.actor = actor
    return actor


def gate(request: Request, db: Session = Depends(get_db)) -> None:
    path = _path(request)
    if request.method not in ("GET", "HEAD") and path != "/api/agent/understand":
        return  # each write has its own rule
    if path in ALWAYS_PUBLIC or path.startswith("/api/auth/"):  # these check for themselves
        return
    mode = public_mode()
    if mode == "masked" and not bearer(request):
        return
    actor = current(request, db)
    if actor is not None and actor.can("read"):
        return
    if mode == "masked" or (mode == "demo" and path in DEMO_VIEW):
        return
    raise HTTPException(401, "Sign in to see this", headers=SIGN_IN)


def demand(db: Session, actor: Actor, permission: str, action: str, target: str = "") -> None:
    if not actor.can(permission):
        page = f"{action} {target}" if action.startswith("GET ") else ""  # a page that reloads itself asks again and again
        if not (page and staff.recorded_lately(actor, page)):
            staff.audit(db, action, actor=actor, target=target, result="denied")
            db.commit()
            if page:
                staff.remember(actor, page)
        raise HTTPException(403, f"Your role ({actor.role}) does not allow this")


def require(permission: str, *, record: bool = True):
    """For writes: refuses without the permission, and writes down who did what *before* it is done. If that entry cannot be
    written, the action does not happen. A failure afterwards gets its own entry."""
    def dependency(request: Request, db: Session = Depends(get_db)):
        actor = current(request, db)
        if actor is None:
            raise HTTPException(401, "Sign in to see this" if request.method == "GET" else "Ops token required" if get_settings().legacy_desk_token else "Sign in first", headers=SIGN_IN)
        action = f"{request.method} {_path(request).removeprefix('/api')}"
        target = " ".join(str(v) for v in request.path_params.values())
        # the shared token may open the first administrator's account; from then on only an administrator manages accounts
        first = permission == "admin" and actor is staff.SHARED_ACTOR and _path(request) == "/api/staff" and staff.admins(db) == 0
        if not first:
            demand(db, actor, permission, action, target)
        if not record:
            yield actor
            return
        staff.audit(db, action, actor=actor, target=target)
        db.commit()
        try:
            yield actor
        except Exception as exc:
            db.rollback()  # what the handler left unfinished
            staff.audit(db, action, actor=actor, target=target, result="failed", detail=f"HTTP {getattr(exc, 'status_code', 500)}")
            db.commit()
            raise
    return dependency


def signed_in(request: Request, db: Session = Depends(get_db)) -> Actor:
    """An account of one's own; the shared token has no password or session to manage."""
    actor = current(request, db)
    if actor is None or actor.staff_id is None:
        raise HTTPException(401, "Sign in first", headers=SIGN_IN)
    return actor


def reveals(request: Request, db: Session = Depends(get_db)) -> bool:
    """May this reader see customer details? If so, that is written down."""
    actor = current(request, db)
    if actor is None or not actor.can("pii"):
        return False
    staff.audit_view(db, actor, " ".join(str(v) for v in request.path_params.values()))
    return True


def hides_customers(request: Request, db: Session = Depends(get_db)) -> bool:
    """The public demo view leaves conversations with customers out: only simulated, evaluation and demo ones."""
    return public_mode() == "demo" and current(request, db) is None


def by(actor: Actor, declared: str) -> str:
    """The name on the timeline: who signed in. Only the shared token, which names nobody, needs the name in the request."""
    return actor.name if actor.staff_id else declared
