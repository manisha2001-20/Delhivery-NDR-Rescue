"""Request IDs, structured (JSON) logs, security headers and in-process request statistics."""
from __future__ import annotations

import contextvars
import json
import logging
import time
import uuid
from collections import deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

request_id: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")
access = logging.getLogger("access")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {"ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"), "level": record.levelname,
               "logger": record.name, "msg": record.getMessage(), "request_id": request_id.get()}
        for k in ("method", "path", "status", "duration_ms"):
            if hasattr(record, k):
                out[k] = getattr(record, k)
        if record.exc_info:
            out["exc"] = (record.exc_text or self.formatException(record.exc_info)).splitlines()[-1][:300]
        return json.dumps(out, ensure_ascii=False)


class Stats:
    """Rolling request statistics for the health endpoint (last 1,000 requests, this process)."""

    def __init__(self) -> None:
        self.started = time.time()
        self.total = 0
        self.errors_5xx = 0
        self.recent: deque[float] = deque(maxlen=1000)

    def add(self, status: int, ms: float) -> None:
        self.total += 1
        self.errors_5xx += status >= 500
        self.recent.append(ms)

    def snapshot(self) -> dict:
        lat = sorted(self.recent)

        def pct(p: float) -> float | None:
            return round(lat[min(len(lat) - 1, int(p * len(lat)))], 1) if lat else None
        return {"uptime_s": int(time.time() - self.started), "requests": self.total,
                "errors_5xx": self.errors_5xx, "p50_ms": pct(0.5), "p95_ms": pct(0.95)}


STATS = Stats()
SECURITY_HEADERS = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
                    "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
                    "Strict-Transport-Security": "max-age=31536000"}


class RequestContext(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        rid = (request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16])[:64]
        token = request_id.set(rid)
        t0 = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
        finally:
            ms = (time.perf_counter() - t0) * 1000
            STATS.add(status, ms)
            if request.url.path != "/api/health/live":
                # path only: query strings can carry tokens (e.g. WhatsApp's hub.verify_token)
                access.info("%s %s %s %.0fms", request.method, request.url.path, status, ms,
                            extra={"method": request.method, "path": request.url.path, "status": status,
                                   "duration_ms": round(ms, 1)})
            request_id.reset(token)
        response.headers["X-Request-ID"] = rid
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        return response
