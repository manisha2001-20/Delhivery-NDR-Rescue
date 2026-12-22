"""TMS integration: auth, pagination, rate limiting, retries (500/429), idempotency."""
import asyncio

import pytest

from app.integrations.tms.client import (
    RateLimiter, TmsAuthError, TmsClient, TmsNotFound, TmsUnavailable, TmsValidationError,
)
from app.integrations.tms.fake import FakeTms
from app.services.evaluation import load_ndr_events


class FakeClock:
    def __init__(self):
        self.t = 1000.0
        self.slept: list[float] = []

    def __call__(self):
        return self.t

    async def sleep(self, s):
        self.slept.append(s)
        self.t += s


def client_for(fake: FakeTms, key: str | None = None, **kw) -> TmsClient:
    kw.setdefault("limiter", RateLimiter(10_000))
    kw.setdefault("backoff_base", 0.0)
    return TmsClient(key or fake.api_key, transport=fake.transport(), **kw)


def run(coro):
    return asyncio.run(coro)


def test_authentication_header_and_bad_key():
    fake = FakeTms(load_ndr_events()[:3])

    async def go():
        async with client_for(fake) as c:
            data = await c.list_ndr()
            assert data["total"] == 3
        async with client_for(fake, key="tms_wrong") as c:
            with pytest.raises(TmsAuthError):
                await c.list_ndr()
    run(go())


def test_missing_key_is_reported_not_guessed():
    with pytest.raises(TmsAuthError):
        TmsClient("")


def test_ndr_retrieval_and_pagination_reads_every_page():
    events = load_ndr_events()[:123]
    fake = FakeTms(events)

    async def go():
        async with client_for(fake) as c:
            got = [e async for e in c.iter_ndr(status="open", per_page=50)]
        return got
    got = run(go())
    assert [e["ndr_id"] for e in got] == [e["ndr_id"] for e in events]
    assert sum(1 for m, p in fake.calls if p == "/v1/ndr") == 3  # 50 + 50 + 23, stops at next_page null


def test_find_ndr_by_awb():
    events = load_ndr_events()[:5]
    fake = FakeTms(events)

    async def go():
        async with client_for(fake) as c:
            return await c.find_ndr(events[3]["awb"]), await c.find_ndr("NOPE")
    found, missing = run(go())
    assert found["ndr_id"] == events[3]["ndr_id"] and missing is None


def test_retry_after_http_500_then_success():
    fake = FakeTms(load_ndr_events()[:2])
    fake.forced = [500, 500]
    clock = FakeClock()

    async def go():
        async with client_for(fake, sleep=clock.sleep, backoff_base=0.5) as c:
            return await c.get_shipment(load_ndr_events()[0]["awb"])
    data = run(go())
    assert data["status"] == "NDR"
    assert len(fake.calls) == 3
    assert len(clock.slept) == 2 and clock.slept[1] > clock.slept[0] * 0.9  # exponential backoff (with jitter)


def test_retries_exhausted_raises_unavailable():
    fake = FakeTms(load_ndr_events()[:1])
    fake.forced = [500] * 10

    async def go():
        async with client_for(fake, max_retries=3) as c:
            await c.get_shipment(load_ndr_events()[0]["awb"])
    with pytest.raises(TmsUnavailable):
        run(go())
    assert len(fake.calls) == 4


def test_429_waits_for_retry_after():
    fake = FakeTms(load_ndr_events()[:1])
    fake.forced = [429]
    fake.retry_after = "7"
    clock = FakeClock()
    limiter = RateLimiter(30, clock=clock, sleep=clock.sleep)

    async def go():
        async with client_for(fake, limiter=limiter) as c:
            return await c.get_shipment(load_ndr_events()[0]["awb"])
    assert run(go())["awb"]
    assert any(abs(s - 7) < 0.01 for s in clock.slept)  # honoured Retry-After before retrying


def test_rate_limiter_keeps_under_30_per_minute():
    clock = FakeClock()
    limiter = RateLimiter(30, clock=clock, sleep=clock.sleep)

    async def go():
        stamps = []
        for _ in range(65):
            await limiter.acquire()
            stamps.append(clock.t)
        return stamps
    stamps = run(go())
    for i in range(len(stamps)):
        window = [s for s in stamps if stamps[i] <= s < stamps[i] + 60]
        assert len(window) <= 30
    assert stamps[-1] - stamps[0] >= 120  # 65 calls need at least two full windows


def test_writes_require_idempotency_key():
    fake = FakeTms(load_ndr_events()[:1])

    async def go():
        async with client_for(fake) as c:
            await c.request("POST", "/v1/shipments/X/rto", json={})
    with pytest.raises(ValueError):
        run(go())


def test_idempotent_replay_does_not_double_book():
    ev = load_ndr_events()[0]
    fake = FakeTms([ev])
    from app.agents.dates import allowed_dates
    d = allowed_dates()[1].isoformat()

    async def go():
        async with client_for(fake) as c:
            r1 = await c.reattempt(ev["awb"], d, "evening", "n", idempotency_key="k-1")
            r2 = await c.reattempt(ev["awb"], d, "evening", "n", idempotency_key="k-1")
            return r1, r2
    r1, r2 = run(go())
    assert not r1.replayed and r2.replayed
    assert fake.write_counts[(ev["awb"], "reattempt")] == 1
    events = [e["event"] for e in fake.shipments[ev["awb"]]["timeline"]]
    assert events.count("REATTEMPT_SCHEDULED") == 1


def test_business_errors_are_not_retried():
    ev = load_ndr_events()[0]
    fake = FakeTms([ev])

    async def go():
        async with client_for(fake) as c:
            with pytest.raises(TmsValidationError) as e:
                await c.update_address(ev["awb"], {"line1": "x", "city": "y", "pincode": "41102"}, idempotency_key="a1")
            assert e.value.code == "BAD_PINCODE"
            with pytest.raises(TmsNotFound):
                await c.get_shipment("DLVNOPE")
    run(go())
    assert sum(1 for m, p in fake.calls if p.endswith("/address")) == 1
