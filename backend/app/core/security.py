"""Server-side authorization and secret handling."""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import time
from collections import defaultdict, deque

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, Request, status

from app.core.config import get_settings


def _fernet() -> Fernet:
    key = hashlib.sha256(get_settings().secret_key.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def same_secret(given: str | None, right: str | None) -> bool:
    """Constant-time, on bytes: compare_digest raises on a non-ASCII str, which a caller could use to cause a 500."""
    return bool(given) and bool(right) and hmac.compare_digest(given.encode("utf-8", "replace"), right.encode("utf-8", "replace"))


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
        if len(self.failures) > 1000:  # forget clients whose window has passed, so many addresses cannot grow memory
            for c in [c for c in self.failures if not self._recent(c)]:
                del self.failures[c]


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


def _address(value: str) -> str | None:
    """A normalised address, or None. An IPv6 client controls a whole /64, so it counts as one client."""
    try:
        ip = ipaddress.ip_address(value.strip())
    except ValueError:
        return None
    if ip.version == 6:
        if ip.ipv4_mapped:
            return str(ip.ipv4_mapped)
        return str(ipaddress.ip_network((ip, 64), strict=False))
    return str(ip)


def client_id(request: Request) -> str:
    """The client's address, for the brute-force guard and the rate limits.

    On Render every request passes through Cloudflare and then Render's own proxies, so the right-hand
    entries of X-Forwarded-For are proxies shared by all visitors: keying on them would put everyone in one
    bucket. Cloudflare sends the visitor's address in CF-Connecting-IP and refuses requests that bring their
    own, so that header (CLIENT_IP_HEADER) is used there.
    Behind another proxy, TRUSTED_PROXY_HOPS=n takes the n-th address from the right of X-Forwarded-For.
    Entries further left are written by the client and could be forged, so they are never used."""
    s = get_settings()
    if s.client_ip_header:
        ip = _address(request.headers.get(s.client_ip_header, ""))
        if ip:
            return ip
    hops = s.trusted_proxy_hops
    if hops > 0:
        chain = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
        if len(chain) >= hops:
            return _address(chain[-hops]) or chain[-hops]
    return request.client.host if request.client else "unknown"
