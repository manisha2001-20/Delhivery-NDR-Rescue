"""Staff accounts, roles, sessions, the audit log, and what a visitor without an account may see."""
import json
import logging
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.api import access
from app.core.config import Settings, get_settings
from app.core.security import AUTH_LIMITER
from app.database import session as dbs
from app.models.entities import AuditLog, Conversation, Staff, StaffSession, utcnow
from app.services import staff
from tests.conftest import OPS

GOOD = "blue-Kettle-93-river"
REAL_TMS = "https://tms.example-courier.in"


@pytest.fixture(autouse=True)
def _clean():
    AUTH_LIMITER.failures.clear(); staff._live.clear(); staff._seen.clear()
    yield
    AUTH_LIMITER.failures.clear(); staff._live.clear(); staff._seen.clear()


def account(role: str, username: str | None = None, password: str = GOOD) -> str:
    db = dbs.SessionLocal()
    s, _ = staff.create(db, username or f"{role}-1", role.title(), role)
    s.password_hash, s.must_change_password = staff.hash_password(password), False
    db.commit(); db.close()
    return s.username


def sign_in(api, username: str, password: str = GOOD) -> dict:
    r = api.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


def who(api, role: str) -> dict:
    return sign_in(api, account(role))


def entries(**where) -> list[AuditLog]:
    db = dbs.SessionLocal()
    rows = db.scalars(select(AuditLog).filter_by(**where).order_by(AuditLog.id)).all()
    db.close()
    return rows


def set_session(**values):
    db = dbs.SessionLocal()
    db.execute(update(StaffSession).values(**values)); db.commit(); db.close()


def talk(api, fake, reason="CUSTOMER_REFUSED", kind="conversation"):
    taken = {i["awb"] for i in api.get("/api/conversations", headers=OPS, params={"page_size": 200}).json()["items"]}
    ev = next(e for e in fake.ndrs.values() if e["reason_code"] == reason and e["awb"] not in taken)
    raw = fake.shipments[ev["awb"]]
    from app.services.ingest import upsert_ndr
    from app.services.tenants import console_tenant
    db = dbs.SessionLocal(); upsert_ndr(db, console_tenant(db), {**ev}); db.close()
    r = api.post(f"/api/shipments/{ev['awb']}/{kind}", headers=OPS)
    assert r.status_code == 200, r.text
    return ev["awb"], r.json()["conversation_id"], raw


# ------------------------------------------------------------------ passwords and sign-in
def test_passwords_and_tokens_are_stored_only_as_hashes(api):
    who_ = who(api, "agent")
    token = who_["Authorization"].split()[1]
    db = dbs.SessionLocal()
    s, row = db.scalar(select(Staff)), db.scalar(select(StaffSession))
    assert s.password_hash.startswith("scrypt$") and GOOD not in s.password_hash
    assert token not in (row.token_hash, row.previous_hash) and len(token) >= 43
    other, _ = staff.create(db, "same-password", "", "agent")
    other.password_hash = staff.hash_password(GOOD)
    assert other.password_hash != s.password_hash  # salted
    db.rollback(); db.close()


@pytest.mark.parametrize("password", ["short-1A", "password1234", "Delhivery@2026", "aaaaaaaaaaaaaa", "agent-1-is-my-name", "123456789012"])
def test_weak_passwords_are_refused(password):
    with pytest.raises(staff.StaffError):
        staff.check_password_rules(password, "agent-1")


def test_a_refused_sign_in_does_not_say_why(api):
    name = account("agent")
    db = dbs.SessionLocal(); staff.change(db, db.scalar(select(Staff)), active=True); db.commit(); db.close()
    wrong = api.post("/api/auth/login", json={"username": name, "password": "wrong"})
    unknown = api.post("/api/auth/login", json={"username": "nobody", "password": "wrong"})
    assert wrong.status_code == unknown.status_code == 401 and wrong.json() == unknown.json()


def test_an_account_locks_after_repeated_wrong_passwords_from_many_addresses(api, monkeypatch):
    name = account("agent")
    for _ in range(staff.MAX_FAILURES):
        AUTH_LIMITER.failures.clear()  # each guess from another address
        assert api.post("/api/auth/login", json={"username": name, "password": "wrong"}).status_code == 401
    AUTH_LIMITER.failures.clear()
    assert api.post("/api/auth/login", json={"username": name, "password": GOOD}).status_code == 401  # even the right one
    db = dbs.SessionLocal()
    db.execute(update(Staff).values(locked_until=utcnow() - timedelta(seconds=1))); db.commit(); db.close()
    sign_in(api, name)


def test_an_administrator_unlocks_an_account_at_once(api):
    admin, name = who(api, "admin"), account("agent")
    db = dbs.SessionLocal(); db.execute(update(Staff).where(Staff.username == name).values(locked_until=utcnow() + timedelta(minutes=9))); db.commit(); db.close()
    a = next(s for s in api.get("/api/staff", headers=admin).json()["items"] if s["username"] == name)
    assert a["locked"] and api.put(f"/api/staff/{a['id']}", headers=admin, json={"active": True}).json()["locked"] is False
    sign_in(api, name)


def test_one_address_is_locked_out_whatever_accounts_it_tries(api):
    name = account("agent")
    for i in range(AUTH_LIMITER.MAX):
        api.post("/api/auth/login", json={"username": f"guess{i}", "password": "wrong"})
    assert api.post("/api/auth/login", json={"username": name, "password": GOOD}).status_code == 429


def test_a_temporary_password_only_opens_the_change_of_password(api):
    admin = who(api, "admin")
    made = api.post("/api/staff", headers=admin, json={"username": "ravi", "name": "Ravi K", "role": "agent"}).json()
    me = sign_in(api, "ravi", made["temporary_password"])
    assert api.get("/api/auth/me", headers=me).json()["must_change_password"] is True
    assert api.get("/api/shipments", headers=me).status_code == 403 and api.post("/api/sync", headers=me).status_code == 403
    assert api.post("/api/auth/password", headers=me, json={"current": "wrong", "new": GOOD}).status_code == 422
    assert api.post("/api/auth/password", headers=me, json={"current": made["temporary_password"], "new": "short"}).status_code == 422
    assert api.post("/api/auth/password", headers=me, json={"current": made["temporary_password"], "new": GOOD}).status_code == 200
    assert api.get("/api/shipments", headers=me).status_code == 200


# ------------------------------------------------------------------ sessions
def test_a_session_ends_when_idle_and_after_its_longest_time(api):
    me = who(api, "agent")
    assert api.get("/api/auth/me", headers=me).status_code == 200
    set_session(expires_at=utcnow() - timedelta(seconds=1))
    assert api.get("/api/auth/me", headers=me).status_code == 401
    assert api.get("/api/shipments", headers=me).status_code == 401  # said clearly, not shown as a visitor's page
    set_session(expires_at=utcnow() + timedelta(minutes=5), ends_at=utcnow() + timedelta(minutes=5))
    r = api.post("/api/auth/refresh", headers=me).json()
    assert r["expires_at"] <= r["ends_at"]  # renewing never goes past the end


def test_signing_out_ends_the_session_on_the_server(api):
    name = account("agent")
    a, b = sign_in(api, name), sign_in(api, name)
    assert api.post("/api/auth/logout", headers=a).json() == {"closed": 1}
    assert api.get("/api/auth/me", headers=a).status_code == 401 and api.get("/api/auth/me", headers=b).status_code == 200
    c = sign_in(api, name)
    api.post("/api/auth/logout", headers=c, params={"everywhere": True})
    assert api.get("/api/auth/me", headers=b).status_code == 401


def test_a_renewed_token_replaces_the_old_one_and_a_stolen_old_one_ends_the_session(api):
    old = who(api, "agent")
    new = {"Authorization": "Bearer " + api.post("/api/auth/refresh", headers=old).json()["token"]}
    assert api.get("/api/auth/me", headers=old).status_code == 200  # requests already under way
    assert api.post("/api/auth/refresh", headers=old).status_code == 409  # but it cannot be renewed twice
    set_session(rotated_at=utcnow() - staff.GRACE - timedelta(seconds=1))
    assert api.get("/api/auth/me", headers=old).status_code == 401
    assert api.get("/api/auth/me", headers=new).status_code == 401  # nobody knows which holder is the owner
    assert entries(result="replayed token")


def test_a_changed_role_a_closed_account_and_a_new_password_count_at_once(api):
    admin, agent = who(api, "admin"), who(api, "supervisor")
    sid = next(s["id"] for s in api.get("/api/staff", headers=admin).json()["items"] if s["role"] == "supervisor")
    assert api.get("/api/audit", headers=agent).status_code == 200
    api.put(f"/api/staff/{sid}", headers=admin, json={"role": "agent"})
    assert api.get("/api/audit", headers=agent).status_code == 403
    temporary = api.post(f"/api/staff/{sid}/reset-password", headers=admin).json()["temporary_password"]
    assert api.get("/api/auth/me", headers=agent).status_code == 401
    assert api.put(f"/api/staff/{sid}", headers=admin, json={"active": False}).json()["active"] is False
    assert api.post("/api/auth/login", json={"username": "supervisor-1", "password": temporary}).status_code == 401


def test_the_last_administrator_cannot_be_removed(api):
    admin = who(api, "admin")
    sid = api.get("/api/staff", headers=admin).json()["items"][0]["id"]
    for change in ({"active": False}, {"role": "agent"}):
        assert api.put(f"/api/staff/{sid}", headers=admin, json=change).status_code == 422
    assert api.get("/api/staff", headers=admin).status_code == 200


# ------------------------------------------------------------------ roles
SUPERVISOR_ONLY = {("post", "/api/sandbox/ndr"), ("post", "/api/sync"), ("put", "/api/brands/{brand_id}"), ("post", "/api/eval/runs")}
ADMIN_ONLY = {("post", "/api/staff"), ("put", "/api/staff/{staff_id}"), ("post", "/api/staff/{staff_id}/reset-password"),
              ("post", "/api/staff/{staff_id}/sign-out"), ("post", "/api/privacy/erase"), ("post", "/api/privacy/retention")}
OWN = {"/api/auth/check", "/api/auth/refresh", "/api/auth/logout", "/api/auth/password"}


def test_every_write_is_refused_to_a_role_without_the_right(api, fake):
    """Walks the real list of endpoints: a new write that forgets its role fails here."""
    from tests.test_security import WRITES_WITHOUT_THE_DESK_TOKEN
    viewer, agent, supervisor = (who(api, r) for r in ("viewer", "agent", "supervisor"))
    before, seen = dict(fake.write_counts), set()
    for path, methods in api.get("/openapi.json").json()["paths"].items():
        for method in set(methods) - {"get"}:
            if path in WRITES_WITHOUT_THE_DESK_TOKEN | OWN:
                continue
            seen.add((method, path))
            url = path.replace("{awb}", "x").replace("{cid}", "x").replace("{brand_id}", "1").replace("{staff_id}", "1")
            refused = [viewer] + ([agent] if (method, path) in SUPERVISOR_ONLY | ADMIN_ONLY else []) + ([supervisor] if (method, path) in ADMIN_ONLY else [])
            for headers in refused:
                assert api.request(method, url, json={}, headers=headers).status_code == 403, (method, path)
    assert SUPERVISOR_ONLY | ADMIN_ONLY <= seen and len(seen) >= 20 and fake.write_counts == before
    assert len(entries(result="denied")) >= len(seen)


def test_an_agent_books_but_only_a_supervisor_returns_an_order(api, fake):
    agent, supervisor = who(api, "agent"), who(api, "supervisor")
    awb, cid, _ = talk(api, fake)
    api.post(f"/api/conversations/{cid}/takeover", headers=agent)
    before = fake.write_counts.copy()
    r = api.post(f"/api/conversations/{cid}/actions", headers=agent, json={"action": "rto", "payload": {"reason": "refused"}})
    assert r.status_code == 403 and fake.write_counts == before
    assert api.get(f"/api/shipments/{awb}", headers=OPS).json()["status"] != "RTO_CONFIRMED"
    r = api.post(f"/api/conversations/{cid}/actions", headers=supervisor, json={"action": "rto", "payload": {"reason": "refused"}})
    assert r.status_code == 200, r.text


def test_a_viewer_sees_masked_customers_and_an_agent_the_real_ones(api, fake):
    viewer, agent = who(api, "viewer"), who(api, "agent")
    awb, cid, raw = talk(api, fake)
    for path in (f"/api/shipments/{awb}", f"/api/conversations/{cid}"):
        assert api.get(path, headers=viewer).json()["pii_revealed"] is False
        assert api.get(path, headers=agent).json()["pii_revealed"] is True
    seen = {(e.actor, e.target) for e in entries(action="view customer details")}
    assert {("agent-1", awb), ("agent-1", cid)} <= seen and not any(a == "viewer-1" for a, _ in seen)


# ------------------------------------------------------------------ audit
def test_the_audit_log_names_the_person_not_the_name_in_the_request(api, fake):
    agent, supervisor = who(api, "agent"), who(api, "supervisor")
    awb, cid, _ = talk(api, fake)
    api.post(f"/api/conversations/{cid}/takeover", headers=agent, json={"operator": "Somebody Else"})
    page = api.get(f"/api/shipments/{awb}", headers=agent).text
    assert "Agent took over" in page and "Somebody Else" not in page
    e = next(e for e in entries(actor="agent-1") if e.action == "POST /conversations/{cid}/takeover")
    assert (e.role, e.target, e.result) == ("agent", cid, "allowed") and e.request_id not in ("", "-")
    assert api.get("/api/audit", headers=agent).status_code == 403
    assert "agent-1" in api.get("/api/audit", headers=supervisor, params={"who": "agent-1"}).text


def test_a_failed_action_is_recorded_as_failed(api):
    agent = who(api, "agent")
    assert api.post("/api/conversations/nope/takeover", headers=agent).status_code == 404
    assert [e.result for e in entries(target="nope")] == ["allowed", "failed"]


def test_no_action_without_its_audit_entry(api, fake, monkeypatch):
    awb, cid, _ = talk(api, fake)
    def broken(*a, **k):
        raise RuntimeError("audit storage is gone")
    monkeypatch.setattr(staff, "audit", broken)
    with pytest.raises(RuntimeError):
        api.post(f"/api/conversations/{cid}/takeover", headers=OPS)
    monkeypatch.undo()
    assert api.get(f"/api/conversations/{cid}", headers=OPS).json()["mode"] == "ai"


def test_the_audit_log_holds_no_password_token_or_customer_detail(api, fake):
    name = account("agent"); me = sign_in(api, name)
    awb, cid, raw = talk(api, fake)
    api.post("/api/auth/login", json={"username": "typed-9876543210", "password": "my-secret-guess"})
    api.post(f"/api/conversations/{cid}/takeover", headers=me)
    api.post(f"/api/conversations/{cid}/operator-message", headers=me, json={"text": "Hello, call 9876501234"})
    text = json.dumps([[e.actor, e.action, e.target, e.detail] for e in entries()])
    for secret in (GOOD, me["Authorization"].split()[1], "my-secret-guess", "9876543210", "9876501234", "test-ops-token", fake.ndrs[next(k for k, e in fake.ndrs.items() if e["awb"] == awb)]["customer"]["name"]):
        assert secret not in text, secret


# ------------------------------------------------------------------ the shared token during the migration
def test_the_shared_token_still_works_and_opens_the_first_administrator_only(api):
    assert api.post("/api/auth/check", headers=OPS).json() == {"ok": True}
    first = api.post("/api/staff", headers=OPS, json={"username": "asha", "role": "admin"})
    assert first.status_code == 200
    assert api.post("/api/staff", headers=OPS, json={"username": "mallory", "role": "admin"}).status_code == 403
    assert api.get("/api/staff", headers=OPS).status_code == 403
    assert api.post("/api/privacy/erase", headers=OPS, json={"awb": "x"}).status_code == 403
    assert api.get("/api/audit", headers=OPS).status_code == 200
    assert {e.actor for e in entries()} == {staff.SHARED}


def test_the_shared_token_can_be_switched_off(api, monkeypatch):
    me = who(api, "supervisor")
    monkeypatch.setattr(get_settings(), "legacy_desk_token", False)
    assert api.post("/api/auth/check", headers=OPS).status_code == 401 and api.post("/api/sync", headers=OPS).status_code == 401
    assert api.post("/api/auth/check", headers=me).status_code == 200


def test_production_accepts_no_weak_token_and_no_plain_http(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    s = get_settings()
    for name, value in (("app_env", "production"), ("secret_key", "x" * 40), ("ops_token", "short")):
        monkeypatch.setattr(s, name, value)
    with pytest.raises(RuntimeError), TestClient(app):
        pass
    monkeypatch.setattr(s, "ops_token", "y" * 40); monkeypatch.setattr(s, "tms_base_url", "http://tms.example.in")
    with pytest.raises(RuntimeError, match="https"), TestClient(app):
        pass


# ------------------------------------------------------------------ what a visitor sees
def every_read(api):
    return [p for p, m in api.get("/openapi.json").json()["paths"].items() if "get" in m and p.startswith("/api/") and p != "/api/whatsapp/webhook"]


def fill(path, awb, cid):
    return (path.replace("{awb}", awb).replace("{cid}", cid).replace("{dimension}", "brands").replace("{run_id}", "1"))


def test_production_shows_visitors_the_demo_view_unless_told_otherwise():
    assert Settings(_env_file=None, app_env="production").public_mode == "demo"
    assert Settings(_env_file=None, app_env="production", public_dashboard="off").public_mode == "off"
    with pytest.raises(ValueError):
        Settings(_env_file=None, public_dashboard="open")


def test_the_demo_view_is_an_explicit_list(api, fake, monkeypatch):
    awb, cid, _ = talk(api, fake, kind="simulation")
    monkeypatch.setattr(get_settings(), "public_dashboard", "demo")
    closed = set()
    for path in every_read(api):
        status = api.get(fill(path, awb, cid)).status_code
        if path in access.ALWAYS_PUBLIC | access.DEMO_VIEW:
            assert status in (200, 404), (path, status)
        else:
            assert status == 401, (path, status)
            closed.add(path)
    assert {"/api/logs", "/api/sync/status", "/api/audit", "/api/staff"} <= closed


def test_the_demo_view_leaves_conversations_with_customers_out(api, fake, monkeypatch):
    awb, real, raw = talk(api, fake)
    _, simulated, _ = talk(api, fake, reason="COD_NOT_READY", kind="simulation")
    api.post(f"/api/conversations/{real}/simulate/customer", headers=OPS, json={"text": "please call my brother Zubinkumar"})
    monkeypatch.setattr(get_settings(), "public_dashboard", "demo")
    assert api.get(f"/api/conversations/{real}").status_code == 401 and api.get(f"/api/conversations/{simulated}").status_code == 200
    ids = {i["id"] for i in api.get("/api/conversations").json()["items"]}
    assert ids == {simulated}
    assert api.get("/api/conversations", params={"scope": "operational"}).json()["total"] == 0
    assert api.get("/api/conversations", params={"source": "live"}).json()["total"] == 0
    for path in (f"/api/shipments/{awb}", "/api/shipments", "/api/reports/conversations.csv"):
        assert "Zubinkumar" not in api.get(path).text, path
    assert real not in api.get("/api/reports/conversations.csv").text
    assert "Zubinkumar" in api.get(f"/api/shipments/{awb}", headers=OPS).text  # the desk sees it


def test_nothing_is_public_when_switched_off_or_with_a_real_tms(api, fake, monkeypatch):
    awb, cid, _ = talk(api, fake, kind="simulation")
    paths = [p for p in every_read(api) if p not in access.ALWAYS_PUBLIC]
    s = get_settings()
    for change in ({"public_dashboard": "off"}, {"public_dashboard": "demo", "tms_base_url": REAL_TMS},
                   {"public_dashboard": "masked", "app_env": "production", "tms_base_url": REAL_TMS}):
        with monkeypatch.context() as m:
            for k, v in change.items():
                m.setattr(s, k, v)
            for path in paths:
                assert api.get(fill(path, awb, cid)).status_code == 401, (change, path)
            assert api.post("/api/agent/understand", json={"text": "hi"}).status_code == 401
            assert api.get("/api/shipments", headers=OPS).status_code == 200


def test_the_evaluation_api_stays_open_with_its_own_key(api, fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "public_dashboard", "off")
    r = api.post("/api/eval/conversations", json={"tms_api_key": "tms_fake_key", "awb": next(iter(fake.shipments))})
    assert r.status_code in (200, 201), r.text
    assert api.post("/api/eval/conversations/x.y/messages", json={"message": "hi"}).status_code in (404, 422)


def test_health_tells_a_visitor_only_what_the_host_needs(api, monkeypatch):
    monkeypatch.setattr(get_settings(), "public_dashboard", "demo")
    out = api.get("/api/health").json()
    assert set(out["checks"]) == {"database"} and "requests" not in out and "sync" not in out
    assert {"tms", "jobs"} <= set(api.get("/api/health", headers=OPS).json()["checks"])


def test_a_session_is_not_counted_as_an_anonymous_visitor(api, monkeypatch):
    me = who(api, "agent")
    monkeypatch.setattr(get_settings(), "read_rate_limit_per_minute", 3)
    api.get("/api/auth/me", headers=me)
    assert {api.get("/api/shipments", headers=me).status_code for _ in range(6)} == {200}
    forged = {"Authorization": "Bearer forged"}
    assert api.get("/api/shipments", headers=forged).status_code == 401
    assert [api.get("/api/config", headers=forged).status_code for _ in range(5)][-1] == 429


def test_the_console_may_send_its_session_header_and_no_cookie_is_used(api):
    origin = get_settings().cors_origin_list[0]
    r = api.options("/api/shipments", headers={"Origin": origin, "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "authorization"})
    assert r.status_code == 200 and "authorization" in r.headers["access-control-allow-headers"].lower()
    assert "access-control-allow-credentials" not in r.headers
    name = account("agent")
    assert "set-cookie" not in api.post("/api/auth/login", json={"username": name, "password": GOOD}).headers


def test_conversation_scopes_are_unchanged(api, fake):
    """The masked view, the default outside production, still lists every kind."""
    _, real, _ = talk(api, fake)
    assert real in {i["id"] for i in api.get("/api/conversations").json()["items"]}
    db = dbs.SessionLocal(); assert db.get(Conversation, real).source == "live"; db.close()


def test_an_unused_temporary_password_expires(api, fake):
    db = dbs.SessionLocal()
    s, password = staff.create(db, "late", "Late", "agent"); db.commit()
    s.password_changed_at = utcnow() - timedelta(hours=73); db.commit()
    assert api.post("/api/auth/login", json={"username": "late", "password": password}).status_code == 401
    assert entries(action="sign in", target="late")[-1].detail == "temporary password expired"
    again = staff.reset_password(db, s); db.commit(); db.close()
    assert sign_in(api, "late", again)


def test_the_first_password_is_in_the_answer_and_nowhere_else(api, fake, caplog):
    caplog.set_level("DEBUG")
    r = api.post("/api/staff", headers=OPS, json={"username": "first", "role": "admin"})
    password = r.json()["temporary_password"]
    assert r.headers["cache-control"] == "no-store"
    h = sign_in(api, "first", password)
    assert api.get("/api/shipments", headers=h).status_code == 403  # good for one thing: choosing another password
    with dbs.engine.connect() as c:
        stored = json.dumps([[str(v) for v in row] for t in dbs.Base.metadata.sorted_tables for row in c.execute(t.select())])
    assert password not in stored and password not in caplog.text and h["Authorization"][7:] not in stored + caplog.text
    assert password not in api.get("/api/staff", headers=who(api, "admin")).text


@pytest.mark.parametrize("legacy,admin,warned", [(False, None, True), (False, "temporary", True), (False, "own", False), (True, None, False)])
def test_the_server_says_so_when_nobody_could_sign_in_any_more(api, monkeypatch, caplog, legacy, admin, warned):
    from fastapi.testclient import TestClient

    from app.main import app
    if admin:
        name = account("admin")
        if admin == "temporary":
            db = dbs.SessionLocal(); db.execute(update(Staff).where(Staff.username == name).values(must_change_password=True)); db.commit(); db.close()
    monkeypatch.setattr(get_settings(), "legacy_desk_token", legacy)
    logging.getLogger("app").addHandler(caplog.handler)
    try:
        with TestClient(app):
            pass
    finally:
        logging.getLogger("app").removeHandler(caplog.handler)
    assert ("no administrator can sign in" in caplog.text) is warned
