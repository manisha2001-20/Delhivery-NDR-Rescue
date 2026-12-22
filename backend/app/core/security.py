"""Server-side authorization and secret handling."""
from __future__ import annotations

import base64
import hashlib
import hmac
import time
from collections import defaultdict, deque

from cryptography.fernet import Fernet, InvalidToken
from fastapi import Header, HTTPException, Request, status

from app.core.config import get_settings


def _fernet() -> Fernet:
    key = hashlib.sha256(get_settings().secret_key.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_secret(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt_secret(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:  # secret_key rotated
        raise RuntimeError("Stored credential cannot be decrypted; SECRET_KEY changed?") from exc


def key_fingerprint(api_key: str) -> str:
    return hashlib.sha256(api_key.encode()).hexdigest()[:16]


class FailedAuthLimiter:
    """Brute-force guard: after MAX wrong tokens from one client within WINDOW seconds,
    every token check from that client answers 429 until the window passes."""

    MAX, WINDOW = 10, 300

    def __init__(self) -> None:
        self.failures: dict[str, deque[float]] = defaultdict(deque)

    def _recent(self, client: str) -> deque[float]:
        q, now = self.failures[client], time.monotonic()
        while q and now - q[0] > self.WINDOW:
            q.popleft()
        return q

    def blocked(self, client: str) -> bool:
        return len(self._recent(client)) >= self.MAX

    def fail(self, client: str) -> None:
        self._recent(client).append(time.monotonic())


AUTH_LIMITER = FailedAuthLimiter()


def check_ops_token(token: str | None, client: str) -> bool:
    """True for the right token; raises 429 while a client is locked out. Wrong tokens count."""
    token = (token or "").strip()  # surrounding whitespace from a copy-paste is not part of the token
    if not token:
        return False  # anonymous, PII-masked reads are never locked out
    if AUTH_LIMITER.blocked(client):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                            detail="Too many wrong ops tokens; try again in a few minutes")
    if hmac.compare_digest(token.encode(), get_settings().ops_token.encode()):  # bytes: non-ASCII input cannot raise
        return True
    AUTH_LIMITER.fail(client)
    return False


def client_id(request: Request) -> str:
    """The client's address for the brute-force guard. Behind a reverse proxy (Render) every
    request comes from the proxy, so with TRUSTED_PROXY_HOPS=n we take the n-th address from the
    right of X-Forwarded-For: the one our own proxy appended. Entries further left are written
    by the client and could be forged to dodge the lockout, so they are never used."""
    hops = get_settings().trusted_proxy_hops
    if hops > 0:
        chain = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
        if len(chain) >= hops:
            return chain[-hops]
    return request.client.host if request.client else "unknown"


def require_ops_token(request: Request, x_ops_token: str | None = Header(default=None)) -> str:
    """Every mutating console endpoint (takeover, operator messages, manual actions,
    brand edits, sync) needs the ops token. Read-only views are PII-masked instead."""
    if not check_ops_token(x_ops_token, client_id(request)):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Ops token required")
    return x_ops_token or ""
