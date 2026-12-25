"""Dellivery TMS sandbox client.

Behaviour verified against the live sandbox (see docs/tms_api_notes.md):
- 30 requests/minute per key, 429 carries Retry-After.
- random 5xx: retried with jittered exponential backoff.
- writes take an Idempotency-Key; a replay returns the first response with header
  `idempotent-replay: true` (even if the body differs, so keys must encode the payload).
- without a key, the TMS applies a write twice: every write here requires a key.
"""
from __future__ import annotations

import asyncio
import logging
import random
import time
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

import httpx

from app.core.config import get_settings
from app.core.security import key_fingerprint

log = logging.getLogger("tms")

RETRYABLE_STATUS = {500, 502, 503, 504}


class TmsError(Exception):
    def __init__(self, status: int | None, code: str, message: str, retryable: bool = False):
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code
        self.message = message
        self.retryable = retryable


class TmsNotFound(TmsError):
    pass


class TmsAuthError(TmsError):
    pass


class TmsValidationError(TmsError):
    """4xx business rejection (BAD_DATE, BAD_PINCODE, NOT_SERVICEABLE, OPTED_OUT ...)."""


class TmsUnavailable(TmsError):
    """Retries exhausted on 5xx / 429 / network errors. The outcome of a write is unknown,
    which is safe to retry later with the same Idempotency-Key."""


@dataclass
class ApiCallLog:
    method: str
    path: str
    status_code: int | None
    attempt: int
    duration_ms: int
    idempotency_key: str | None = None
    replayed: bool = False
    error: str | None = None


@dataclass
class TmsResponse:
    status_code: int
    data: Any
    replayed: bool = False
    headers: dict = field(default_factory=dict)


class RateLimiter:
    """Sliding-window limiter, one per API key, shared by every caller in the process."""

    def __init__(self, limit: int, window: float = 60.0, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep):
        self.limit = limit
        self.window = window
        self.clock = clock
        self.sleep = sleep
        self.calls: deque[float] = deque()
        self.blocked_until = 0.0
        self.lock = asyncio.Lock()

    async def acquire(self) -> float:
        """Wait for a slot. Returns seconds waited."""
        waited = 0.0
        async with self.lock:
            while True:
                now = self.clock()
                while self.calls and now - self.calls[0] >= self.window:
                    self.calls.popleft()
                delay = 0.0
                if self.blocked_until > now:
                    delay = self.blocked_until - now
                elif len(self.calls) >= self.limit:
                    delay = self.window - (now - self.calls[0]) + 0.05
                if delay <= 0:
                    self.calls.append(now)
                    return waited
                waited += delay
                await self.sleep(delay)

    def block_for(self, seconds: float) -> None:
        self.blocked_until = max(self.blocked_until, self.clock() + seconds)


_limiters: dict[str, RateLimiter] = {}


def limiter_for(api_key: str, limit: int) -> RateLimiter:
    fp = key_fingerprint(api_key)
    if fp not in _limiters:
        _limiters[fp] = RateLimiter(limit)
    return _limiters[fp]


class TmsClient:
    def __init__(
        self,
        api_key: str,
        *,
        base_url: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        max_retries: int | None = None,
        timeout: float | None = None,
        limiter: RateLimiter | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        on_log: Callable[[ApiCallLog], None] | None = None,
        backoff_base: float = 0.5,
        backoff_cap: float = 8.0,
    ):
        s = get_settings()
        if not api_key:
            raise TmsAuthError(None, "NO_API_KEY", "TMS API key is not configured (set TMS_API_KEY)")
        self.api_key = api_key
        self.fingerprint = key_fingerprint(api_key)
        self.base_url = (base_url or s.tms_base_url).rstrip("/")
        self.max_retries = s.tms_max_retries if max_retries is None else max_retries
        self.limiter = limiter or limiter_for(api_key, s.tms_rate_limit_per_minute)
        self.sleep = sleep
        self.on_log = on_log
        self.backoff_base = backoff_base
        self.backoff_cap = backoff_cap
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            transport=transport,
            timeout=timeout or s.tms_timeout_seconds,
            headers={"Authorization": f"Bearer {api_key}", "User-Agent": "ndr-rescue/1.0"},
        )

    async def __aenter__(self) -> "TmsClient":
        return self

    async def __aexit__(self, *exc) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    # ------------------------------------------------------------------ core
    def _backoff(self, attempt: int) -> float:
        return min(self.backoff_cap, self.backoff_base * (2 ** attempt)) * (0.5 + random.random() / 2)

    def _emit(self, entry: ApiCallLog) -> None:
        log.info("TMS %s %s -> %s (attempt %s, %sms%s)", entry.method, entry.path, entry.status_code,
                 entry.attempt, entry.duration_ms, ", replay" if entry.replayed else "")
        if self.on_log:
            try:
                self.on_log(entry)
            except Exception:  # logging must never break a call
                log.exception("api log hook failed")

    async def request(self, method: str, path: str, *, params: dict | None = None,
                      json: dict | None = None, idempotency_key: str | None = None) -> TmsResponse:
        if method != "GET" and not idempotency_key:
            raise ValueError("Every TMS write must carry an Idempotency-Key")
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else {}
        last_error: TmsError | None = None
        for attempt in range(self.max_retries + 1):
            await self.limiter.acquire()
            started = time.monotonic()
            try:
                resp = await self._client.request(method, path, params=params, json=json, headers=headers)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                ms = int((time.monotonic() - started) * 1000)
                self._emit(ApiCallLog(method, path, None, attempt + 1, ms, idempotency_key, error=type(exc).__name__))
                last_error = TmsUnavailable(None, "NETWORK", str(exc) or type(exc).__name__, retryable=True)
                await self.sleep(self._backoff(attempt))
                continue

            ms = int((time.monotonic() - started) * 1000)
            replayed = resp.headers.get("idempotent-replay", "").lower() == "true"
            body = _safe_json(resp)
            code, message = _error_fields(body)
            self._emit(ApiCallLog(method, path, resp.status_code, attempt + 1, ms, idempotency_key, replayed,
                                  None if resp.is_success else f"{code}: {message}"[:300]))

            if resp.status_code == 429:
                retry_after = _retry_after(resp)
                self.limiter.block_for(retry_after)
                last_error = TmsUnavailable(429, code or "RATE_LIMITED", message or "rate limited", retryable=True)
                continue  # limiter.acquire() waits out Retry-After
            if resp.status_code in RETRYABLE_STATUS:
                last_error = TmsUnavailable(resp.status_code, code or "SERVER_ERROR", message or "server error",
                                            retryable=True)
                await self.sleep(self._backoff(attempt))
                continue
            if resp.status_code == 401:
                raise TmsAuthError(401, code or "UNAUTHORIZED", message or "bad API key")
            if resp.status_code == 404:
                raise TmsNotFound(404, code or "NOT_FOUND", message or "not found")
            if 400 <= resp.status_code < 500:
                raise TmsValidationError(resp.status_code, code or "REJECTED", message or resp.text[:200])
            if not resp.is_success:
                raise TmsError(resp.status_code, code or "UNEXPECTED", message or resp.text[:200])
            return TmsResponse(resp.status_code, body, replayed, dict(resp.headers))
        assert last_error is not None
        raise last_error

    # ------------------------------------------------------------- endpoints
    async def list_ndr(self, status: str | None = "open", page: int = 1, per_page: int = 50,
                       awb: str | None = None) -> dict:
        params: dict[str, Any] = {"page": page, "per_page": min(per_page, 50)}  # sandbox caps at 50
        if status:
            params["status"] = status
        if awb:
            params["awb"] = awb
        data = (await self.request("GET", "/v1/ndr", params=params)).data
        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            raise TmsError(200, "BAD_RESPONSE", "NDR list response missing 'data'")
        return data

    async def iter_ndr(self, status: str = "open", per_page: int = 50, max_pages: int = 1000) -> AsyncIterator[dict]:
        page: int | None = 1
        seen = 0
        while page and seen < max_pages:
            data = await self.list_ndr(status=status, page=page, per_page=per_page)
            for item in data["data"]:
                yield item
            page = data.get("next_page")
            seen += 1

    async def find_ndr(self, awb: str) -> dict | None:
        for status in (None, "open", "closed"):
            data = await self.list_ndr(status=status, awb=awb, per_page=50)
            if data["data"]:
                return data["data"][-1]
        return None

    async def get_shipment(self, awb: str) -> dict:
        return (await self.request("GET", f"/v1/shipments/{_seg(awb)}")).data

    async def check_pincode(self, pincode: str) -> dict:
        return (await self.request("GET", f"/v1/pincodes/{_seg(pincode)}")).data

    async def reattempt(self, awb: str, date: str, slot: str, note: str, *, idempotency_key: str) -> TmsResponse:
        return await self.request("POST", f"/v1/shipments/{_seg(awb)}/reattempt",
                                  json={"date": date, "slot": slot, "note": note}, idempotency_key=idempotency_key)

    async def update_address(self, awb: str, address: dict, *, idempotency_key: str) -> TmsResponse:
        return await self.request("POST", f"/v1/shipments/{_seg(awb)}/address", json=address, idempotency_key=idempotency_key)

    async def set_prepaid(self, awb: str, *, idempotency_key: str) -> TmsResponse:
        return await self.request("POST", f"/v1/shipments/{_seg(awb)}/payment-mode", json={"mode": "prepaid"},
                                  idempotency_key=idempotency_key)

    async def confirm_rto(self, awb: str, reason: str, *, idempotency_key: str) -> TmsResponse:
        return await self.request("POST", f"/v1/shipments/{_seg(awb)}/rto", json={"reason": reason},
                                  idempotency_key=idempotency_key)

    async def opt_out(self, awb: str, *, idempotency_key: str) -> TmsResponse:
        return await self.request("POST", f"/v1/shipments/{_seg(awb)}/opt-out", json={}, idempotency_key=idempotency_key)

    async def register_webhook(self, url: str, *, idempotency_key: str) -> TmsResponse:
        return await self.request("POST", "/v1/webhooks", json={"url": url}, idempotency_key=idempotency_key)

    async def create_sandbox_ndr(self, reason_code: str, language: str, customer_name: str, *,
                                 idempotency_key: str) -> dict:
        return (await self.request("POST", "/v1/sandbox/ndr",
                                   json={"reason_code": reason_code, "language": language,
                                         "customer_name": customer_name},
                                   idempotency_key=idempotency_key)).data


async def create_tenant(name: str, base_url: str | None = None,
                        transport: httpx.AsyncBaseTransport | None = None) -> dict:
    base = (base_url or get_settings().tms_base_url).rstrip("/")
    async with httpx.AsyncClient(base_url=base, transport=transport, timeout=20) as c:
        for attempt in range(4):
            r = await c.post("/v1/sandbox/tenants", json={"name": name})
            if r.status_code < 500:
                break
            await asyncio.sleep(0.5 * 2 ** attempt)
        r.raise_for_status()
        return r.json()


def _seg(value: str) -> str:
    """One segment of a path: a value with "/" or ".." in it must not reach another endpoint."""
    return quote(str(value), safe="").replace("..", "%2E%2E")


def _safe_json(resp: httpx.Response) -> Any:
    try:
        return resp.json()
    except ValueError:
        return None


def _error_fields(body: Any) -> tuple[str, str]:
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        return str(body["error"].get("code", "")), str(body["error"].get("message", ""))
    return "", ""


def _retry_after(resp: httpx.Response) -> float:
    raw = resp.headers.get("Retry-After", "")
    try:
        return max(0.5, min(float(raw), 120.0))
    except ValueError:
        return 5.0
