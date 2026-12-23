"""Per-client limits on anonymous traffic (app/core/ratelimit.py). Small limits keep the tests fast; the
production defaults (300 reads and 120 writes a minute) are checked at the end."""
import pytest

from app.core.config import Settings, get_settings
from app.core.ratelimit import LIMITER, WINDOW
from tests.conftest import OPS


@pytest.fixture()
def small(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "read_rate_limit_per_minute", 5)
    monkeypatch.setattr(s, "write_rate_limit_per_minute", 3)
    return s


def test_anonymous_reads_over_budget_get_429_with_retry_after(api, small):
    for _ in range(5):
        assert api.get("/api/brands").status_code == 200
    r = api.get("/api/shipments")  # any read path counts towards the same budget
    assert r.status_code == 429 and "Too many requests" in r.json()["detail"]
    assert 1 <= int(r.headers["Retry-After"]) <= 60


def test_the_desk_token_is_not_limited_and_a_wrong_token_is(api, small):
    for _ in range(20):
        assert api.get("/api/brands", headers=OPS).status_code == 200
    for _ in range(5):
        api.get("/api/brands", headers={"X-Ops-Token": "wrong"})
    assert api.get("/api/brands", headers={"X-Ops-Token": "wrong"}).status_code == 429


def test_health_probes_and_signed_webhooks_are_never_limited(api, small):
    for _ in range(20):
        assert api.get("/api/health/live").status_code == 200
        assert api.get("/api/health").status_code in (200, 503)
        assert api.post("/api/webhooks/tms", json={}).status_code != 429  # refused by its token, not by the limit
        assert api.post("/api/whatsapp/webhook", content=b"{}").status_code != 429
        assert api.post("/api/voice/status").status_code != 429


def test_writes_have_their_own_smaller_budget(api, small):
    for _ in range(3):
        assert api.post("/api/eval/conversations", json={"awb": "X", "tms_api_key": "tms_wrong"}).status_code != 429
    assert api.post("/api/eval/conversations", json={"awb": "X", "tms_api_key": "tms_wrong"}).status_code == 429
    assert api.post("/api/agent/understand", json={"text": "kal"}).status_code == 429  # same write budget
    assert api.get("/api/brands").status_code == 200  # reads are counted separately


def test_each_client_has_its_own_budget_and_forged_forwarding_headers_do_not_help(api, small, monkeypatch):
    monkeypatch.setattr(get_settings(), "trusted_proxy_hops", 1)  # behind a single proxy
    a = {"X-Forwarded-For": "203.0.113.7"}
    for _ in range(5):
        assert api.get("/api/brands", headers=a).status_code == 200
    assert api.get("/api/brands", headers=a).status_code == 429
    # the client writes whatever it likes on the left; the proxy's entry on the right still identifies it
    assert api.get("/api/brands", headers={"X-Forwarded-For": "198.51.100.1, 203.0.113.7"}).status_code == 429
    assert api.get("/api/brands", headers={"X-Forwarded-For": "198.51.100.9"}).status_code == 200  # another client


def _on_render(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    assert Settings().client_ip_header == "cf-connecting-ip"  # automatic: nothing to set in the dashboard
    monkeypatch.setattr(get_settings(), "client_ip_header", Settings().client_ip_header)
    monkeypatch.setattr(get_settings(), "trusted_proxy_hops", 1)  # as render.yaml sets it


def _via_render(ip):
    """What reaches the app on Render: Cloudflare names the visitor, then shared proxies append themselves."""
    return {"CF-Connecting-IP": ip, "X-Forwarded-For": f"{ip}, 172.70.1.1, 10.0.0.9"}


def test_on_render_visitors_behind_the_same_proxies_do_not_share_a_budget(api, small, monkeypatch):
    _on_render(monkeypatch)
    for _ in range(5):
        assert api.get("/api/brands", headers=_via_render("203.0.113.7")).status_code == 200
    assert api.get("/api/brands", headers=_via_render("203.0.113.7")).status_code == 429
    assert api.get("/api/brands", headers=_via_render("198.51.100.9")).status_code == 200


def test_on_render_a_brute_force_attack_does_not_lock_out_the_desk(api, monkeypatch):
    from app.core.security import AUTH_LIMITER
    _on_render(monkeypatch)
    AUTH_LIMITER.failures.clear()
    try:
        for _ in range(10):
            api.post("/api/auth/check", headers={"X-Ops-Token": "guess", **_via_render("203.0.113.7")})
        assert api.post("/api/auth/check", headers={"X-Ops-Token": "guess", **_via_render("203.0.113.7")}).status_code == 429
        assert api.post("/api/auth/check", headers={**OPS, **_via_render("198.51.100.9")}).status_code == 200
    finally:
        AUTH_LIMITER.failures.clear()


def test_the_cloudflare_header_is_ignored_where_nothing_vouches_for_it(api, small, monkeypatch):
    monkeypatch.delenv("RENDER", raising=False)
    assert Settings().client_ip_header == ""
    for i in range(5):
        api.get("/api/brands", headers={"CF-Connecting-IP": f"203.0.113.{i}"})
    assert api.get("/api/brands", headers={"CF-Connecting-IP": "203.0.113.99"}).status_code == 429


def test_an_ipv6_client_cannot_rotate_addresses_within_its_network(api, small, monkeypatch):
    _on_render(monkeypatch)
    for i in range(5):
        assert api.get("/api/brands", headers=_via_render(f"2001:db8:1:2::{i + 1}")).status_code == 200
    assert api.get("/api/brands", headers=_via_render("2001:db8:1:2:ffff::1")).status_code == 429
    assert api.get("/api/brands", headers=_via_render("2001:db8:1:3::1")).status_code == 200


def test_evaluation_messages_have_a_separate_larger_budget(api, small, monkeypatch):
    assert Settings().eval_message_rate_limit_per_minute == 600
    monkeypatch.setattr(small, "eval_message_rate_limit_per_minute", 8)
    url = "/api/eval/conversations/unknown/messages"
    for _ in range(8):
        assert api.post(url, json={"messages": []}).status_code == 404
    assert api.post(url, json={"messages": []}).status_code == 429
    assert api.post("/api/agent/understand", json={"text": "kal"}).status_code != 429  # other writes unaffected


def test_the_window_slides():
    LIMITER.hits.clear()
    for t in (0, 1, 2):
        assert LIMITER.hit("r:x", 3, now=t) == 0
    assert LIMITER.hit("r:x", 3, now=10) == pytest.approx(WINDOW - 10)  # full: wait until the first hit expires
    assert LIMITER.hit("r:x", 3, now=WINDOW + 0.5) == 0  # the first hit has left the window


def test_idle_clients_are_forgotten(monkeypatch):
    LIMITER.hits.clear()
    for i in range(999):
        LIMITER.hit(f"r:old{i}", 5, now=0)
    LIMITER._calls = 999
    LIMITER.hit("r:new", 5, now=WINDOW + 1)  # the 1000th call sweeps clients idle for a whole window
    assert set(LIMITER.hits) == {"r:new"}


def test_a_refused_request_still_carries_cors_headers_for_the_console(api, small):
    origin = get_settings().cors_origin_list[0]
    for _ in range(5):
        api.get("/api/brands", headers={"Origin": origin})
    r = api.get("/api/brands", headers={"Origin": origin})
    assert r.status_code == 429 and r.headers.get("access-control-allow-origin") == origin  # the console can read it


def test_zero_turns_a_limit_off(api, monkeypatch):
    monkeypatch.setattr(get_settings(), "read_rate_limit_per_minute", 0)
    for _ in range(30):
        assert api.get("/api/brands").status_code == 200


def test_production_defaults_leave_room_for_the_console():
    """The browser suite, the heaviest legitimate client, peaked at 135 reads in a minute; the console polls
    every 10-15 s. The defaults leave more than twice that."""
    s = Settings()
    assert s.read_rate_limit_per_minute == 300 and s.write_rate_limit_per_minute == 120


def test_the_secret_half_of_an_evaluation_id_never_reaches_the_logs(api, fake, caplog):
    import logging
    from app.core.pii import PIIFilter
    from app.core.observability import JsonFormatter
    ev = next(e for e in fake.ndrs.values() if fake.shipments[e["awb"]]["status"] == "NDR" and not fake.shipments[e["awb"]]["opted_out"])
    eid = api.post("/api/eval/conversations", json={"awb": ev["awb"], "tms_api_key": "tms_fake_key"}).json()["conversation_id"]
    plain, secret = eid.split(".")
    with caplog.at_level(logging.INFO, logger="access"):
        api.post(f"/api/eval/conversations/{eid}/messages", json={"messages": []})
    records = [r for r in caplog.records if r.name == "access" and plain in r.getMessage()]
    assert records, "the request was not logged"
    f = PIIFilter()
    for r in records:
        f.filter(r)
        line = JsonFormatter().format(r)
        assert secret not in line and f"{plain}.***" in line  # the plain id stays, for tracing


def test_a_secret_with_a_phone_like_digit_run_is_still_masked_whole():
    import logging
    from app.core.pii import PIIFilter
    secret = "ab9876543210" + "c" * 20  # 32 hex characters with a 10-digit run that looks like a mobile number
    r = logging.LogRecord("access", logging.INFO, __file__, 1, "POST %s 200", (f"/api/eval/conversations/{'e' * 32}.{secret}/messages",), None)
    PIIFilter().filter(r)
    assert r.msg == f"POST /api/eval/conversations/{'e' * 32}.***/messages 200"


def test_uvicorns_own_access_log_still_formats_and_is_masked():
    """Local runs keep uvicorn's access log. The filter used to drop the arguments its formatter unpacks, so
    every request printed a traceback instead of a log line."""
    import logging
    from uvicorn.logging import AccessFormatter
    from app.core.pii import PIIFilter
    path = f"/api/eval/conversations/{'e' * 32}.{'a1' * 16}/messages?q=9876543210"
    r = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
                          ("127.0.0.1:5000", "POST", path, "1.1", 200), None)
    PIIFilter().filter(r)
    line = AccessFormatter('%(client_addr)s "%(request_line)s" %(status_code)s', use_colors=False).format(r)
    assert f"{'e' * 32}.***/messages HTTP/1.1" in line and "200" in line
    assert "a1a1" not in line and "9876543210" not in line
