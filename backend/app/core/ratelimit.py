"""Per-client request limits for anonymous traffic.

Reads are open (PII-masked) and the evaluation API needs no desk token, so without a limit one client
could flood the API: every read is several database queries, and every evaluation call reaches the TMS.
Each client (its address, as `client_id` resolves it behind Render's proxy) gets a sliding 60-second budget
for reads, a smaller one for writes and a larger one for evaluation messages (which need the
conversation's secret). Over budget: 429 with Retry-After.

Not limited: requests with the right desk token (the desk is trusted, and its writes are already guarded),
the health probes (Render's health check must never be refused), and the signed provider webhooks (Meta,
Twilio, the TMS) whose deliveries must not be dropped. Counters are per process, like the token lockout.
"""
from __future__ import annotations

import math
import re
import time
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.config import get_settings
from app.core.security import AUTH_LIMITER, client_id, same_secret

WINDOW = 60.0
EXEMPT_PREFIXES = ("/api/health", "/api/whatsapp/", "/api/voice/", "/api/webhooks/")
READ_METHODS = {"GET", "HEAD"}
EVAL_MESSAGE_RE = re.compile(r"/api/eval/conversations/[^/]+/messages")


class SlidingWindow:
    def __init__(self) -> None:
        self.hits: dict[str, deque[float]] = defaultdict(deque)
        self._calls = 0

    def hit(self, key: str, limit: int, now: float | None = None) -> float:
        """Counts one request. Returns 0 when allowed, else the seconds until the next one would be."""
        now = time.monotonic() if now is None else now
        q = self.hits[key]
        while q and now - q[0] >= WINDOW:
            q.popleft()
        self._calls += 1
        if self._calls % 1000 == 0:  # forget idle clients, so many addresses cannot grow memory for ever
            for k in [k for k, v in self.hits.items() if not v or now - v[-1] >= WINDOW]:
                del self.hits[k]
            q = self.hits[key]
        if len(q) >= limit:
            return max(0.0, WINDOW - (now - q[0]))
        q.append(now)
        return 0.0


LIMITER = SlidingWindow()


def _has_desk_token(request: Request) -> bool:
    token = (request.headers.get("x-ops-token") or "").strip()
    # a locked-out client gets no answer here either: "limited or not" would tell it when a guess is right
    if AUTH_LIMITER.blocked(client_id(request)):
        return False
    kind, _, session = (request.headers.get("authorization") or "").partition(" ")
    if kind.lower() == "bearer" and session:
        from app.services.staff import recently_valid
        return recently_valid(session.strip())
    return get_settings().legacy_desk_token and same_secret(token, get_settings().ops_token)


class RateLimit(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path, method = request.url.path, request.method
        s = get_settings()
        if (method == "OPTIONS" or not path.startswith("/api/") or path.startswith(EXEMPT_PREFIXES)
                or _has_desk_token(request)):
            return await call_next(request)
        read = method in READ_METHODS
        if read:
            bucket, limit = "r", s.read_rate_limit_per_minute
        elif EVAL_MESSAGE_RE.fullmatch(path):
            bucket, limit = "e", s.eval_message_rate_limit_per_minute
        else:
            bucket, limit = "w", s.write_rate_limit_per_minute
        if limit <= 0:  # 0 turns the limit off
            return await call_next(request)
        wait = LIMITER.hit(f"{bucket}:{client_id(request)}", limit)
        if wait:
            if (request.headers.get("x-ops-token") or "").strip():  # a wrong token: counts towards the lockout as elsewhere
                AUTH_LIMITER.fail(client_id(request))
            secs = max(1, math.ceil(wait))
            return JSONResponse({"detail": f"Too many requests; try again in {secs} s"}, status_code=429,
                                headers={"Retry-After": str(secs)})
        return await call_next(request)
