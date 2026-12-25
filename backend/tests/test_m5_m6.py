"""The console and security requirements (M5, M6) that need several parts together: which conversations count as customers, who
owns a conversation, what the audit log holds and that nobody can rewrite it, and who may read the system logs."""
import asyncio
import csv
import io
import json
import threading
import time
from collections import Counter

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import close_all_sessions

from app.core.config import get_settings
from app.database import session as dbs
from app.models.entities import AuditLog, Conversation, Shipment, TimelineEvent
from app.services import actions, jobs, staff
from tests.conftest import OPS
from tests.test_database import _fresh_schema_via_migrations
from tests.test_staff_access import _clean, account, entries, sign_in, talk, who  # noqa: F401  (_clean resets the lockout)


@pytest.fixture()
def crew(api):
    return {r: who(api, r) for r in ("viewer", "agent", "supervisor", "admin")}


def say(api, cid, *texts):
    for t in texts:
        r = api.post(f"/api/conversations/{cid}/simulate/customer", headers=OPS, json={"text": t})
        assert r.status_code == 200, r.text


def evaluate(api, fake, reason, *turns) -> str:
    ev = next(e for e in fake.ndrs.values() if e["reason_code"] == reason and fake.shipments[e["awb"]]["status"] == "NDR" and not fake.shipments[e["awb"]]["opted_out"])
    eid = api.post("/api/eval/conversations", json={"awb": ev["awb"], "tms_api_key": fake.api_key}).json()["conversation_id"]
    for t in turns:
        api.post(f"/api/eval/conversations/{eid}/messages", json={"messages": [{"text": t}]})
    return eid.split(".")[0]


# ------------------------------------------------------------------ which conversations are customers
HEADLINE = ("conversations", "contacted", "rescued", "rto_confirmed", "resolved", "pending", "human_handoffs", "opted_out")


def test_evaluation_and_simulated_conversations_are_never_counted_as_customers(api, fake):
    """The live dashboard once showed nine evaluation runs as nine customers contacted: the figures without a scope mixed them."""
    evaluate(api, fake, "CUSTOMER_NOT_REACHABLE", "tomorrow morning", "yes")
    _, sim, _ = talk(api, fake, "CUSTOMER_REFUSED", "simulation")
    say(api, sim, "I do not want it, send it back", "yes")
    m = api.get("/api/metrics/overview").json()
    assert {k: m[k] for k in HEADLINE} == dict.fromkeys(HEADLINE, 0)
    assert m["rescue_rate"] is None and m["rto_cost_avoided_inr"] == [0, 0] and m["conversation_sources"] == {}
    b = api.get("/api/metrics/breakdowns").json()
    assert b["by_brand"] == b["by_language"] == b["outcomes"] == {} and all(s["value"] == 0 for s in b["funnel"])
    for report in ("conversations", "brands", "languages", "reasons"):
        assert api.get(f"/api/reports/{report}.csv").text.strip().count("\n") == 0, report  # the header only
    # asked for by name, each kind is there, and only that kind
    for scope, source in (("evaluation", "eval"), ("simulation", "simulator")):
        one = api.get("/api/metrics/overview", params={"scope": scope}).json()
        assert one["conversation_sources"] == {source: 1}
    assert api.get("/api/metrics/overview", params={"scope": "all"}).json()["conversations"] == 2
    assert api.get("/api/metrics/overview", params={"source": "eval"}).json()["conversations"] == 1


def test_dashboard_figures_equal_the_database_the_list_and_the_exports(api, fake):
    """Known conversations with known ends, counted by hand and in five places."""
    ends = [("CUSTOMER_NOT_REACHABLE", ["tomorrow morning", "yes"]), ("CUSTOMER_REFUSED", ["I do not want it, send it back", "yes"]),
            ("COD_NOT_READY", ["STOP"]), ("ADDRESS_ISSUE", ["I want to talk to a person"]), ("CUSTOMER_NOT_REACHABLE", [])]
    for reason, turns in ends:
        _, cid, _ = talk(api, fake, reason)
        say(api, cid, *turns)
    evaluate(api, fake, "COD_NOT_READY", "I will pay online", "yes")  # must change nothing below
    m = api.get("/api/metrics/overview").json()
    assert {k: m[k] for k in HEADLINE} == {"conversations": 5, "contacted": 5, "rescued": 1, "rto_confirmed": 1, "resolved": 3,
                                           "pending": 1, "human_handoffs": 1, "opted_out": 1}
    db = dbs.SessionLocal()
    own = select(Conversation).where(Conversation.source.in_(["live", "whatsapp"]))
    rows = db.scalars(own).all()
    assert m["conversations"] == len(rows) and m["contacted"] == sum(c.last_agent_at is not None for c in rows)
    assert m["rto_confirmed"] == db.scalar(select(func.count(Shipment.id)).where(Shipment.status == "RTO_CONFIRMED"))
    db.close()
    # the list, page by page
    items, page = [], 1
    while got := api.get("/api/conversations", headers=OPS, params={"scope": "operational", "page_size": 2, "page": page}).json()["items"]:
        items += got; page += 1
    assert len(items) == len({i["id"] for i in items}) == m["conversations"]
    assert Counter(i["status_group"] for i in items) == m["status_groups"]
    for group, n in m["status_groups"].items():
        assert api.get("/api/conversations", headers=OPS, params={"scope": "operational", "group": group}).json()["total"] == n
    # the exports, with and without a filter
    out = lambda name, **q: list(csv.DictReader(io.StringIO(api.get(f"/api/reports/{name}.csv", headers=OPS, params=q).text)))  # noqa: E731
    assert {r["conversation_id"] for r in out("conversations")} == {i["id"] for i in items}
    assert sum(int(r["total"]) for r in out("brands")) == sum(int(r["total"]) for r in out("reasons")) == 5
    for brand in {i["brand"] for i in items}:
        assert len(out("conversations", brand=brand)) == api.get("/api/metrics/overview", params={"brand": brand}).json()["conversations"] \
            == api.get("/api/conversations", headers=OPS, params={"scope": "operational", "brand": brand}).json()["total"]


# ------------------------------------------------------------------ who owns a conversation
def test_a_colleague_cannot_interfere_and_a_supervisor_can(api, fake, crew):
    second = sign_in(api, account("agent", "agent-2"))
    awb, cid, _ = talk(api, fake)
    url = f"/api/conversations/{cid}"
    assert api.post(url + "/takeover", headers=crew["agent"]).status_code == 200
    assert api.get(url, headers=second).json()["owner"] == "Agent"
    before = dict(fake.write_counts)
    for path, body in (("takeover", {}), ("resume", {}), ("operator-message", {"text": "Hello"}), ("actions", {"action": "prepaid", "payload": {}})):
        r = api.post(f"{url}/{path}", headers=second, json=body)
        assert r.status_code == 409 and "Agent" in r.json()["detail"], (path, r.text)
    assert api.get(url, headers=OPS).json()["mode"] == "human" and dict(fake.write_counts) == before
    assert api.post(url + "/operator-message", headers=crew["agent"], json={"text": "Hello, this is the desk"}).status_code == 200
    assert api.post(url + "/takeover", headers=crew["supervisor"]).status_code == 200  # taken from the agent
    assert api.post(url + "/operator-message", headers=crew["agent"], json={"text": "still me"}).status_code == 409
    assert api.post(url + "/resume", headers=crew["supervisor"]).status_code == 200
    d = api.get(url, headers=OPS).json()
    assert d["mode"] == "ai" and d["owner"] is None
    assert api.post(url + "/takeover", headers=second).status_code == 200  # free again


def test_a_colleague_cannot_call_the_customer_of_a_conversation_someone_owns(api, fake, crew, monkeypatch):
    monkeypatch.setattr(get_settings(), "voice_provider", "simulated")  # places no call
    second = sign_in(api, account("agent", "agent-2"))
    _, cid, _ = talk(api, fake)
    url = f"/api/conversations/{cid}"
    assert api.post(url + "/takeover", headers=crew["agent"]).status_code == 200
    r = api.post(url + "/voice-call", headers=second)
    assert r.status_code == 409 and "Agent" in r.json()["detail"], r.text
    assert api.get(url, headers=OPS).json()["voice_calls"] == []
    r = api.post(url + "/voice-call", headers=crew["agent"])  # the owner may
    assert r.status_code == 200 and r.json()["placed"] is False, r.text


def test_a_failed_call_shows_no_internal_detail(api, fake, crew, monkeypatch):
    from app.services import voice

    class Broken:
        name = "simulated"

        async def place_call(self, call, phone):
            raise OSError(f"cannot reach https://user:hunter2@voice.internal/ for {phone}")

    monkeypatch.setattr(get_settings(), "voice_provider", "simulated")
    monkeypatch.setattr(voice, "get_voice_provider", lambda: Broken())
    monkeypatch.setattr(voice, "consent_block", lambda *a, **k: None)  # whatever the time of day
    _, cid, _ = talk(api, fake)
    url = f"/api/conversations/{cid}"
    r = api.post(url + "/voice-call", headers=crew["agent"])
    assert r.status_code == 200 and r.json()["status"] == "failed", r.text
    page = r.text + api.get(url, headers=crew["admin"]).text
    assert "hunter2" not in page and "voice.internal" not in page and "OSError" in r.json()["error"]


def test_a_failed_evaluation_run_shows_the_kind_of_error_only(api, crew, monkeypatch):
    from app.services import evaluation

    async def broken(**_):
        raise OSError("cannot open postgresql://ndr_owner:hunter2@db.internal/ndr")

    monkeypatch.setattr(evaluation, "run_offline", broken)
    r = api.post("/api/eval/runs", headers=crew["supervisor"])
    assert r.status_code < 300, r.text
    for _ in range(50):
        page = api.get(f"/api/eval/runs/{r.json()['id']}", headers=crew["supervisor"]).text
        if '"running"' not in page:
            break
        time.sleep(0.05)
    assert "OSError" in page and "hunter2" not in page and "db.internal" not in page


def test_a_closed_account_does_not_keep_a_conversation(api, fake, crew):
    _, cid, _ = talk(api, fake)
    api.post(f"/api/conversations/{cid}/takeover", headers=crew["agent"])
    ids = {s["username"]: s["id"] for s in api.get("/api/staff", headers=crew["admin"]).json()["items"]}
    assert api.put(f"/api/staff/{ids['agent-1']}", headers=crew["admin"], json={"active": False}).status_code == 200
    second = sign_in(api, account("agent", "agent-2"))
    assert api.post(f"/api/conversations/{cid}/takeover", headers=second).status_code == 200


def test_visitors_and_viewers_do_not_learn_who_owns_a_conversation(api, fake, crew):
    _, cid, _ = talk(api, fake)
    api.post(f"/api/conversations/{cid}/takeover", headers=crew["agent"])
    for headers in ({}, crew["viewer"]):
        assert api.get(f"/api/conversations/{cid}", headers=headers).json()["owner"] is None


def test_the_ai_is_silent_while_a_person_owns_the_conversation_and_answers_after(api, fake, crew):
    awb, cid, _ = talk(api, fake)
    url = f"/api/conversations/{cid}"
    say(api, cid, "I do not want it, send it back")  # the AI asks for a yes
    api.post(url + "/takeover", headers=crew["agent"])
    before = dict(fake.write_counts)
    r = api.post(url + "/simulate/customer", headers=OPS, json={"text": "yes"}).json()
    assert r["replies"] == [] and dict(fake.write_counts) == before
    api.post(url + "/resume", headers=crew["agent"])
    r = api.post(url + "/simulate/customer", headers=OPS, json={"text": "yes"}).json()
    assert dict(fake.write_counts) == before and r["state"] != "RTO_CONFIRMED"  # the old question died with the takeover
    db = dbs.SessionLocal()
    kinds = [e.kind for e in db.scalars(select(TimelineEvent).where(TimelineEvent.conversation_id == cid).order_by(TimelineEvent.id))]
    db.close()
    assert kinds.index("HUMAN_TAKEOVER") < kinds.index("AI_RESUMED")
    assert [e.action.rsplit("/", 1)[1] for e in entries(actor="agent-1", target=cid) if e.action.startswith("POST")] == ["takeover", "resume"]


def test_a_takeover_waits_for_the_answer_under_way_and_is_not_undone_by_it(api, fake, crew, monkeypatch):
    """The AI is in the middle of a turn when the desk takes over. Its turn ends first; then the desk owns the conversation."""
    _, cid, _ = talk(api, fake, "CUSTOMER_NOT_REACHABLE")
    say(api, cid, "tomorrow morning")
    real, began = actions.TmsExecutor.send, threading.Event()

    async def slow(self, row):
        began.set()
        await asyncio.sleep(0.6)
        return await real(self, row)
    monkeypatch.setattr(actions.TmsExecutor, "send", slow)
    t = threading.Thread(target=say, args=(api, cid, "yes")); t.start()
    assert began.wait(10)
    assert api.post(f"/api/conversations/{cid}/takeover", headers=crew["agent"]).status_code == 200
    t.join(20)
    d = api.get(f"/api/conversations/{cid}", headers=OPS).json()
    assert d["mode"] == "human" and d["owner"] == "Agent"
    db = dbs.SessionLocal()
    assert db.get(Conversation, cid).context["handoff_locked"] is True
    kinds = [e.kind for e in db.scalars(select(TimelineEvent).where(TimelineEvent.conversation_id == cid).order_by(TimelineEvent.id))]
    db.close()
    assert kinds[-1] == "HUMAN_TAKEOVER"  # nothing by the AI after it


# ------------------------------------------------------------------ the audit log
def test_stop_and_write_backs_of_the_ai_are_in_the_audit_log(api, fake):
    awb, cid, _ = talk(api, fake, "CUSTOMER_NOT_REACHABLE")
    say(api, cid, "tomorrow morning")
    assert not entries(actor="ai-agent")  # nothing was written yet
    say(api, cid, "yes")
    e, = entries(actor="ai-agent")
    assert (e.role, e.action, e.target, e.result) == ("ai", "TMS reattempt", awb, "done") and cid in e.detail
    awb2, cid2, _ = talk(api, fake, "COD_NOT_READY")
    say(api, cid2, "STOP")
    stop, = entries(action="STOP request")
    assert (stop.actor, stop.role, stop.target, stop.result) == ("customer", "customer", awb2, "done")
    assert [x.result for x in entries(actor="ai-agent", target=awb2, action="TMS opt_out")] == ["done"]


def test_a_customer_who_wants_no_calls_is_recorded_once(api, fake):
    awb, cid, _ = talk(api, fake, "CUSTOMER_NOT_REACHABLE")
    say(api, cid, "please don't call me", "do not call me")
    assert [(e.actor, e.target) for e in entries(action="no calls request")] == [("customer", awb)]


def test_the_prepared_demo_set_leaves_nothing_in_the_audit_log(fake):
    from tests.test_demo_and_filters import imported
    imported(limit=40)
    assert not [e for e in entries() if e.actor in ("ai-agent", "customer")]


def test_a_write_the_tms_refused_or_did_not_answer_is_recorded_as_such(api, fake, monkeypatch):
    from app.integrations.tms.client import TmsClient, TmsUnavailable, TmsValidationError
    for error, result, reason in ((TmsValidationError(422, "BAD_SLOT", "call 9876501234"), "refused", "CUSTOMER_NOT_REACHABLE"),
                                  (TmsUnavailable(503, "DOWN", "x", retryable=True), "pending", "CUSTOMER_REFUSED")):
        awb, cid, _ = talk(api, fake, reason)

        async def fail(*a, **k):
            raise error
        with monkeypatch.context() as m:
            for name in ("reattempt", "confirm_rto"):
                m.setattr(TmsClient, name, fail)
            say(api, cid, "tomorrow morning" if result == "refused" else "I do not want it, send it back", "yes")
        e, = entries(actor="ai-agent", target=awb)
        assert e.result == result and "9876501234" not in e.detail
    assert asyncio.run(_recover()) == 1
    assert [(e.result, "recovery" in e.detail) for e in entries(actor="system", target=awb)] == [("done", True)]


async def _recover() -> int:
    from app.services.conversations import retry_pending_actions
    from app.services.tenants import make_client
    db = dbs.SessionLocal()
    try:
        return await retry_pending_actions(db, make_client)
    finally:
        db.close()


def test_the_end_of_a_desk_write_is_recorded_with_the_person(api, fake, crew):
    _, cid, _ = talk(api, fake)
    api.post(f"/api/conversations/{cid}/takeover", headers=crew["supervisor"])
    r = api.post(f"/api/conversations/{cid}/actions", headers=crew["supervisor"], json={"action": "rto", "payload": {"reason": "refused"}})
    assert r.status_code == 200, r.text
    assert [(e.actor, e.result, e.detail) for e in entries(action="desk write")] == [("supervisor-1", "allowed", "rto"), ("supervisor-1", "done", "rto")]


def test_the_new_audit_entries_hold_no_customer_detail(api, fake):
    awb, cid, raw = talk(api, fake, "ADDRESS_ISSUE")
    say(api, cid, "my new address is 14 Zubin Heights, near Lotus temple, Pune 411001, call 9876501234", "yes", "STOP")
    seen = json.dumps([[e.actor, e.action, e.target, e.result, e.detail] for e in entries()])
    name = next(e for e in fake.ndrs.values() if e["awb"] == awb)["customer"]["name"]
    for secret in ("Zubin", "Lotus", "411001", "9876501234", name, "test-ops-token", fake.api_key):
        assert secret not in seen, secret


@pytest.mark.parametrize("name", ["system", "customer", "ai-agent", "anonymous"])
def test_nobody_can_have_the_name_of_the_system_in_the_audit_log(name):
    with pytest.raises(staff.StaffError):
        staff.clean_username(name)


def test_the_database_itself_refuses_to_change_or_delete_audit_entries():
    """Also for the owner of the tables, so also while the server still runs as the owner."""
    _fresh_schema_via_migrations()
    db = dbs.SessionLocal()
    staff.audit(db, "first"); staff.audit(db, "second"); db.commit()
    statements = ["UPDATE audit_log SET actor = 'somebody else'", "DELETE FROM audit_log", "DELETE FROM audit_log WHERE action = 'first'"]
    if dbs.engine.dialect.name == "postgresql":
        statements.append("TRUNCATE audit_log")
    for sql in statements:
        with pytest.raises(DBAPIError, match="only ever added to"):
            db.execute(text(sql))
        db.rollback()
    assert [e.action for e in db.scalars(select(AuditLog).order_by(AuditLog.id))] == ["first", "second"]
    db.close(); close_all_sessions()


def test_a_database_made_without_migrations_gets_the_protection_too():
    from app.database.session import Base
    close_all_sessions()
    Base.metadata.drop_all(dbs.engine)
    with dbs.engine.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS alembic_version"))
    dbs.create_schema_for_tests()
    dbs.init_db()
    db = dbs.SessionLocal()
    staff.audit(db, "first"); db.commit()
    with pytest.raises(DBAPIError):
        db.execute(text("DELETE FROM audit_log"))
    db.rollback(); db.close(); close_all_sessions()


def test_no_endpoint_changes_the_audit_log(api, crew):
    paths = api.get("/openapi.json").json()["paths"]
    assert {p: set(m) for p, m in paths.items() if "audit" in p} == {"/api/audit": {"get"}}
    for method in ("post", "put", "patch", "delete"):
        assert api.request(method, "/api/audit", headers=crew["admin"], json={}).status_code == 405


# ------------------------------------------------------------------ system logs
@pytest.mark.parametrize("view", ["masked", "demo", "off"])
def test_system_logs_need_a_supervisor_in_every_public_view(api, fake, crew, monkeypatch, view):
    talk(api, fake)
    monkeypatch.setattr(get_settings(), "public_dashboard", view)
    got = {name: api.get("/api/logs", headers=h).status_code for name, h in {"visitor": {}, "wrong token": {"X-Ops-Token": "x" * 20}, **crew}.items()}
    assert got == {"visitor": 401, "wrong token": 401, "viewer": 403, "agent": 403, "supervisor": 200, "admin": 200}


def test_a_refused_page_that_reloads_itself_leaves_one_entry(api, crew):
    for _ in range(5):
        assert api.get("/api/logs", headers=crew["agent"]).status_code == 403
        assert api.get("/api/audit", headers=crew["agent"]).status_code == 403
    assert [e.action for e in entries(actor="agent-1", result="denied")] == ["GET /logs", "GET /audit"]
    for _ in range(2):  # an attempt to change something is written down every time
        assert api.post("/api/sync", headers=crew["agent"]).status_code == 403
    assert len(entries(actor="agent-1", action="POST /sync", result="denied")) == 2


def test_system_logs_hold_no_secret_and_no_customer(api, fake, crew):
    awb, cid, _ = talk(api, fake, "ADDRESS_ISSUE")
    say(api, cid, "14 Zubin Heights, Pune 411001, phone 9876501234", "yes")
    text_ = api.get("/api/logs", headers=crew["supervisor"], params={"limit": 1000}).text
    assert awb in text_
    for secret in (fake.api_key, "Bearer", "test-ops-token", "9876501234", "411001", "Zubin"):
        assert secret not in text_, secret


def test_a_failed_sync_tells_the_console_the_kind_of_error_only(api, fake, crew, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("postgresql://ndr_owner:hunter2@db.internal:5432/x said no to 9876501234")
    monkeypatch.setattr(jobs, "make_client", broken)
    monkeypatch.setitem(jobs.sync_state, "last_error", None)
    try:
        asyncio.run(jobs.sync_ndrs(contact_new=False))
    except RuntimeError:
        pass
    seen = api.get("/api/sync/status", headers=crew["viewer"]).text
    assert "RuntimeError" in seen
    for secret in ("hunter2", "ndr_owner", "db.internal", "9876501234"):
        assert secret not in seen
