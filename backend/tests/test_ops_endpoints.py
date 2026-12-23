"""Desk endpoints that had no direct HTTP test: manual TMS actions and their validation, the sandbox
NDR simulator, the sync trigger, the understanding probe and offline evaluation runs."""
import time
from datetime import timedelta

from app.agents.dates import allowed_dates, today_ist
from app.services import jobs
from tests.conftest import OPS


def _open_conversation(api, fake, reason):
    ev = next(e for e in fake.ndrs.values() if e["reason_code"] == reason
              and fake.shipments[e["awb"]]["status"] == "NDR" and not fake.shipments[e["awb"]]["opted_out"])
    cid = api.post("/api/eval/conversations", json={"awb": ev["awb"], "tms_api_key": "tms_fake_key"}).json()["conversation_id"]
    eid, cid = cid, cid.split(".")[0]  # the evaluation API hands out a signed id; the database uses the plain one
    assert api.post(f"/api/conversations/{cid}/takeover", headers=OPS).status_code == 200
    return cid, ev["awb"]


def _act(api, cid, action, payload=None):
    return api.post(f"/api/conversations/{cid}/actions", headers=OPS, json={"action": action, "payload": payload or {}})


# ------------------------------------------------------------------ manual desk actions
def test_desk_reattempt_rejects_bad_dates_and_slots_without_writing(api, fake):
    cid, awb = _open_conversation(api, fake, "CUSTOMER_NOT_REACHABLE")
    before = dict(fake.write_counts)
    sunday = next(today_ist() + timedelta(days=i) for i in range(1, 8) if (today_ist() + timedelta(days=i)).weekday() == 6)
    cases = [
        ({"date": "tomorrow", "slot": "morning"}, "YYYY-MM-DD"),
        ({"slot": "morning"}, "YYYY-MM-DD"),
        ({"date": allowed_dates()[0].isoformat(), "slot": "midnight"}, "BAD_SLOT"),
        ({"date": (today_ist() - timedelta(days=1)).isoformat(), "slot": "morning"}, "PAST_DATE"),
        ({"date": (today_ist() + timedelta(days=30)).isoformat(), "slot": "morning"}, "TOO_FAR"),
        ({"date": sunday.isoformat(), "slot": "morning"}, None),  # SUNDAY, or TOO_FAR when Sunday is > 3 days away
    ]
    for payload, why in cases:
        r = _act(api, cid, "reattempt", payload)
        assert r.status_code == 422, payload
        if why:
            assert why in r.json()["detail"], (payload, r.json())
    assert dict(fake.write_counts) == before  # nothing reached the TMS
    assert fake.shipments[awb].get("next_attempt") is None


def test_desk_cannot_run_an_unsupported_action(api, fake):
    cid, _ = _open_conversation(api, fake, "CUSTOMER_REFUSED")
    before = dict(fake.write_counts)
    for action in ("refund", "discount", "delete"):
        r = _act(api, cid, action)
        assert r.status_code == 422 and "Unsupported action" in r.json()["detail"], action
    assert dict(fake.write_counts) == before


def test_desk_address_update_checks_the_pincode_first(api, fake):
    cid, awb = _open_conversation(api, fake, "ADDRESS_ISSUE")
    old = dict(fake.shipments[awb]["address"])
    for pin in ("999999", "012345", "12ab56"):  # unserviceable, invalid, malformed
        r = _act(api, cid, "address_update", {"line1": "12 MG Road", "city": "Bengaluru", "pincode": pin})
        assert r.status_code == 422 and "not serviceable" in r.json()["detail"], pin
    assert fake.shipments[awb]["address"] == old
    r = _act(api, cid, "address_update", {"line1": "  12 MG Road ", "landmark": "Near metro", "city": "Bengaluru", "pincode": "560001"})
    assert r.status_code == 200 and r.json()["ok"] is True
    addr = fake.shipments[awb]["address"]
    assert addr["pincode"] == "560001" and addr["line1"] == "12 MG Road"  # trimmed before sending
    conv = api.get(f"/api/conversations/{cid}", headers=OPS).json()
    assert conv["state"] == "RESOLVED"


def test_desk_rto_and_prepaid_are_written_and_close_the_conversation(api, fake):
    cid, awb = _open_conversation(api, fake, "CUSTOMER_REFUSED")
    r = _act(api, cid, "rto", {"reason": "x" * 500})
    assert r.status_code == 200
    assert fake.shipments[awb]["status"] == "RTO_CONFIRMED"  # sandbox vocabulary, docs/tms_api_notes.md
    assert api.get(f"/api/conversations/{cid}", headers=OPS).json()["state"] == "RTO_CONFIRMED"
    assert fake.shipments[awb]["timeline"][-1]["detail"] == "x" * 200  # reason capped before sending

    cid2, awb2 = _open_conversation(api, fake, "COD_NOT_READY")
    assert fake.shipments[awb2]["payment_mode"] == "COD"
    assert _act(api, cid2, "prepaid", {"amount": 1}).status_code == 200  # extra payload is ignored
    assert fake.shipments[awb2]["payment_mode"] == "PREPAID_PENDING"


def test_desk_action_during_a_tms_outage_reports_failure_not_success(api, fake):
    cid, awb = _open_conversation(api, fake, "CUSTOMER_NOT_REACHABLE")
    fake.forced = [500] * 20
    r = _act(api, cid, "reattempt", {"date": allowed_dates()[1].isoformat(), "slot": "evening"})
    fake.forced = []
    assert r.status_code == 503 and "TMS did not accept" in r.json()["detail"]
    assert fake.shipments[awb].get("next_attempt") is None
    conv = api.get(f"/api/conversations/{cid}", headers=OPS).json()
    assert conv["state"] not in ("RESOLVED", "RTO_CONFIRMED")  # never marked done


def test_desk_action_on_unknown_conversation_is_404(api, fake):
    assert _act(api, "does-not-exist", "prepaid").status_code == 404


# ------------------------------------------------------------------ sandbox simulator
def test_sandbox_ndr_creates_a_tms_ndr_and_opens_a_web_conversation(api, fake):
    n = len(fake.ndrs)
    r = api.post("/api/sandbox/ndr", headers=OPS, json={"reason_code": "COD_NOT_READY", "language": "hi"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(fake.ndrs) == n + 1 and body["awb"] in fake.shipments
    assert body["channel"] == "web" and body["whatsapp"] is None and body["messages"]
    conv = api.get(f"/api/conversations/{body['conversation_id']}", headers=OPS).json()
    assert conv["source"] == "simulator" and conv["language"] == "hi"


def test_sandbox_whatsapp_is_refused_until_the_pilot_is_configured(api, fake):
    n = len(fake.ndrs)
    r = api.post("/api/sandbox/ndr", headers=OPS, json={"reason_code": "CUSTOMER_NOT_REACHABLE", "channel": "whatsapp"})
    assert r.status_code == 400 and "PILOT_TEST_PHONE" in r.json()["detail"]
    assert len(fake.ndrs) == n  # nothing created
    assert api.post("/api/sandbox/ndr", headers=OPS, json={"reason_code": "X", "channel": "sms"}).status_code == 422
    assert api.post("/api/sandbox/ndr", json={"reason_code": "COD_NOT_READY"}).status_code == 401


def test_sandbox_tms_error_is_reported_as_502(api, fake):
    fake.forced = [400]
    r = api.post("/api/sandbox/ndr", headers=OPS, json={"reason_code": "COD_NOT_READY"})
    fake.forced = []
    assert r.status_code == 502 and r.json()["detail"].startswith("TMS error")


# ------------------------------------------------------------------ sync trigger
def test_sync_trigger_runs_once_and_refuses_while_running(api, fake):
    jobs.sync_state["running"] = True
    try:
        assert api.post("/api/sync", headers=OPS).json() == {"started": False, "reason": "already running"}
    finally:
        jobs.sync_state["running"] = False
    assert api.post("/api/sync", headers=OPS).json() == {"started": True}  # background task runs after the response
    status = api.get("/api/sync/status").json()
    assert status["running"] is False and status["last_result"]["seen"] == 120


# ------------------------------------------------------------------ understanding probe
def test_understand_endpoint_extracts_without_acting(api, fake):
    before = dict(fake.write_counts)
    d = api.post("/api/agent/understand", json={"text": "Kal subah 10 baje aa jaana"}).json()
    assert d["language"] == "hinglish" and d["intent"] == "reattempt" and d["slot"] == "morning"
    assert isinstance(d["address"], dict)
    assert api.post("/api/agent/understand", json={"text": ""}).status_code == 422
    assert api.post("/api/agent/understand", json={"text": "a" * 2001}).status_code == 422
    assert dict(fake.write_counts) == before


# ------------------------------------------------------------------ evaluation runs
def test_offline_eval_run_lifecycle_and_csv(api, fake):
    assert api.post("/api/eval/runs").status_code == 401
    r = api.post("/api/eval/runs", params={"use_llm": "true"}, headers=OPS)
    assert r.status_code == 422 and "ANTHROPIC_API_KEY" in r.json()["detail"]  # no LLM configured: refuse, don't fake

    run = api.post("/api/eval/runs", headers=OPS).json()
    assert run["status"] == "running"
    deadline = time.time() + 120
    while time.time() < deadline:
        d = api.get(f"/api/eval/runs/{run['id']}").json()
        if d["status"] != "running":
            break
        time.sleep(0.5)
    assert d["status"] == "finished", d.get("summary")
    assert d["nlu"] == "rules" and len(d["results"]) == d["summary"]["total"] > 0
    assert d["summary"]["passed"] == sum(1 for x in d["results"] if x["passed"])  # summary matches the rows
    listed = api.get("/api/eval/runs").json()
    assert listed[0]["id"] == run["id"] and listed[0]["overall_accuracy"] == d["summary"]["overall_accuracy"]

    csv = api.get(f"/api/eval/runs/{run['id']}/results.csv")
    assert csv.status_code == 200 and "text/csv" in csv.headers["content-type"]
    lines = csv.text.strip().splitlines()
    assert lines[0].strip() == "sample_id,language,reason,gold_action,predicted_action,passed,failed_checks"
    assert len(lines) == 1 + len(d["results"])
    assert api.get("/api/eval/runs/999999").status_code == 404
    assert api.get("/api/eval/runs/999999/results.csv").status_code == 404


def test_csv_exports_neutralise_spreadsheet_formulas():
    """A brand name or reason from the TMS that starts like a formula is exported as text, not run by Excel."""
    import csv, io
    from app.api.routes_ops import _csv
    body = _csv("x.csv", ["a", "b", "c"], [['=HYPERLINK("http://x")', "+91 call", -3.5], ["@SUM(A1)", "Wakefit", 0],
                                            ["-2+3", "\tTab", "fine"]]).body.decode()
    rows = list(csv.reader(io.StringIO(body)))
    assert rows[1] == ['\'=HYPERLINK("http://x")', "'+91 call", "-3.5"]  # the number stays a number
    assert rows[2] == ["'@SUM(A1)", "Wakefit", "0"]
    assert rows[3] == ["'-2+3", "'\tTab", "fine"]


def test_health_reports_the_deployed_commit_when_render_provides_it(api, monkeypatch):
    monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)
    assert api.get("/api/health").json()["commit"] is None
    monkeypatch.setenv("RENDER_GIT_COMMIT", "654fcab0123456789abcdef")
    assert api.get("/api/health").json()["commit"] == "654fcab01234"
