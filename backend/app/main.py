"""FastAPI entry point."""
from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app.api import routes_eval, routes_ops, routes_staff, routes_voice, routes_whatsapp
from app.api.access import public_mode
from app.core.config import get_settings
from app.core.observability import RequestContext
from app.core.guard import RequestGuard
from app.core.ratelimit import RateLimit
from app.core.pii import configure_logging, protect_logger
from app.database.session import SessionLocal, init_db
from app.models.entities import Brand
from app.services import jobs, staff
from app.services.tenants import console_tenant

configure_logging(fmt=get_settings().log_format)
log = logging.getLogger("app")


def seed_brands() -> None:
    """Brand rows come from the provided NDR dataset, so Brand Settings works before the first sync."""
    path = Path(get_settings().data_dir) / "ndr_events.jsonl"
    db = SessionLocal()
    try:
        if db.scalar(select(Brand.id).limit(1)) is not None or not path.exists():
            return
        names = sorted({json.loads(line)["brand"] for line in path.read_text(encoding="utf-8").splitlines() if line})
        db.add_all(Brand(name=n) for n in names)
        db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    weak_ops = ("", "demo-ops-token", "change-me-long-random-string")  # defaults and the .env.example placeholders
    weak_secret = ("", "dev-only-change-me", "change-me-another-long-random-string")
    if s.app_env == "production" and not s.tms_base_url.startswith("https://"):
        raise RuntimeError("Refusing to start in production without https in TMS_BASE_URL: it carries the API key and customer data")
    if s.app_env == "production" and ((s.legacy_desk_token and (s.ops_token in weak_ops or len(s.ops_token) < 16)) or s.secret_key in weak_secret):
        raise RuntimeError("Refusing to start in production with a default or short (<16 chars) OPS_TOKEN or a default SECRET_KEY")
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        protect_logger(name)
    init_db()
    seed_brands()
    db = SessionLocal()
    try:
        console_tenant(db)
        if not s.legacy_desk_token and not staff.admins(db, ready=True):
            log.error("LEGACY_DESK_TOKEN=false and no administrator can sign in: run scripts/staff.py create-admin, or set it back to true")
    finally:
        db.close()
    stop = asyncio.Event()
    task = None
    if get_settings().enable_background_jobs:
        task = asyncio.create_task(jobs.scheduler(stop))
    yield
    stop.set()
    if task:
        await asyncio.wait([task], timeout=5)


_docs = {} if public_mode() != "off" else {"docs_url": None, "redoc_url": None, "openapi_url": None}
app = FastAPI(title="Dellivery NDR Rescue", version="1.0.0", lifespan=lifespan, **_docs)
app.add_middleware(RequestGuard)  # innermost: size and NUL bytes, after the rate limit
app.add_middleware(RateLimit)  # refused requests are still logged and get CORS headers
app.add_middleware(RequestContext)
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origin_list, allow_credentials=False,
                   allow_methods=["GET", "POST", "PUT", "OPTIONS"], allow_headers=["Authorization", "Content-Type", "X-Ops-Token", "X-Request-ID"],
                   expose_headers=["X-Request-ID"])
app.include_router(routes_eval.router)
app.include_router(routes_ops.router)
app.include_router(routes_staff.router)
app.include_router(routes_whatsapp.router)
app.include_router(routes_voice.router)


@app.exception_handler(RequestValidationError)
async def invalid(request: Request, exc: RequestValidationError):
    """Where and why, never the input itself: it can be a key, or text that cannot be encoded (which would be a 500)."""
    return JSONResponse(status_code=422, content={"detail": [{k: e[k] for k in ("type", "loc", "msg")} for e in exc.errors()]})


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal error"})


@app.get("/")
def root():
    return {"service": "Dellivery NDR Rescue API", "docs": "/docs", "health": "/api/health"}
