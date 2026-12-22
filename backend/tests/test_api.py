"""HTTP contract: evaluation endpoints, console auth, PII masking, metrics, takeover."""
from tests.conftest import OPS


def first(fake, reason):
    return next(e for e in fake.ndrs.values() if e["reason_code"] == reason)


def test_eval_endpoints_contract_and_write_back(api, fake):
    ndr = first(fake, "CUSTOMER_NOT_REACHABLE")
    r = api.post("/api/eval/conversations", json={"awb": ndr["awb"], "tms_api_key": "tms_fake_key"})
    assert r.status_code == 200
    body = r.json()
    assert set(body) >= {"conversation_id", "messages"} and body["messages"][0]["text"]
    cid = body["conversation_id"]
    r = api.post(f"/api/eval/conversations/{cid}/messages", json={"messages": [{"text": "tomorrow evening please"}]})
    assert r.status_code == 200 and "confirm" in r.json()["messages"][0]["text"].lower()
    r = api.post(f"/api/eval/conversations/{cid}/messages", json={"messages": [{"text": "Yes, correct"}]})
    assert r.json()["outcome"] == "reattempt"
    assert fake.shipments[ndr["awb"]]["status"] == "REATTEMPT_SCHEDULED"   # written to the TMS before replying


def test_eval_start_is_idempotent_per_ndr(api, fake):
    ndr = first(fake, "ADDRESS_ISSUE")
    a = api.post("/api/eval/conversations", json={"awb": ndr["awb"], "tms_api_key": "tms_fake_key"}).json()
    b = api.post("/api/eval/conversations", json={"awb": ndr["awb"], "tms_api_key": "tms_fake_key"}).json()
    assert a["conversation_id"] == b["conversation_id"] and a["messages"] == b["messages"]


def test_eval_multiple_messages_in_one_call(api, fake):
    ndr = first(fake, "CUSTOMER_REFUSED")
    cid = api.post("/api/eval/conversations", json={"awb": ndr["awb"], "tms_api_key": "tms_fake_key"}).json()["conversation_id"]
    r = api.post(f"/api/eval/conversations/{cid}/messages",
                 json={"messages": [{"text": "I never ordered this. Cancel it."}, {"text": "Yes, correct"}]})
    assert len(r.json()["messages"]) == 2 and fake.shipments[ndr["awb"]]["status"] == "RTO_CONFIRMED"


def test_eval_empty_messages_means_silence(api, fake):
    ndr = first(fake, "COD_NOT_READY")
    cid = api.post("/api/eval/conversations", json={"awb": ndr["awb"], "tms_api_key": "tms_fake_key"}).json()["conversation_id"]
    assert len(api.post(f"/api/eval/conversations/{cid}/messages", json={"messages": []}).json()["messages"]) == 1
    r = api.post(f"/api/eval/conversations/{cid}/messages", json={"messages": []}).json()
    assert r["messages"] == [] and r["state"] == "HUMAN_HANDOFF"


def test_eval_errors(api, fake):
    assert api.post("/api/eval/conversations", json={"awb": "NOPE", "tms_api_key": "tms_fake_key"}).status_code == 404
    assert api.post("/api/eval/conversations", json={"awb": "X", "tms_api_key": "bad"}).status_code == 401
    assert api.post("/api/eval/conversations/unknown/messages", json={"messages": []}).status_code == 404


def test_mutations_require_ops_token(api, fake):
    ndr = first(fake, "CUSTOMER_NOT_REACHABLE")
    cid = api.post("/api/eval/conversations", json={"awb": ndr["awb"], "tms_api_key": "tms_fake_key"}).json()["conversation_id"]
    assert api.post(f"/api/conversations/{cid}/takeover").status_code == 401
    assert api.post(f"/api/conversations/{cid}/takeover", headers={"X-Ops-Token": "wrong"}).status_code == 401
    assert api.post("/api/sync").status_code == 401
    assert api.put("/api/brands/1", json={}).status_code in (401, 422)


def test_takeover_over_http_blocks_ai_and_allows_operator(api, fake):
    ndr = first(fake, "CUSTOMER_NOT_REACHABLE")
    cid = api.post("/api/eval/conversations", json={"awb": ndr["awb"], "tms_api_key": "tms_fake_key"}).json()["conversation_id"]
    assert api.post(f"/api/conversations/{cid}/takeover", headers=OPS).json()["mode"] == "human"
    r = api.post(f"/api/eval/conversations/{cid}/messages", json={"messages": [{"text": "tomorrow morning"}]})
    assert r.json()["messages"] == []
    assert api.post(f"/api/conversations/{cid}/operator-message", headers=OPS,
                    json={"text": "Free delivery next time!"}).status_code == 422
    assert api.post(f"/api/conversations/{cid}/operator-message", headers=OPS,
                    json={"text": "Hi, I'm from the NDR desk. Tomorrow morning works."}).status_code == 200
    from app.agents.dates import allowed_dates
    d = allowed_dates()[1].isoformat()
    r = api.post(f"/api/conversations/{cid}/actions", headers=OPS,
                 json={"action": "reattempt", "payload": {"date": d, "slot": "morning"}})
    assert r.status_code == 200 and fake.shipments[ndr["awb"]]["next_attempt"]["slot"] == "morning"
    r = api.post(f"/api/conversations/{cid}/actions", headers=OPS,
                 json={"action": "reattempt", "payload": {"date": "2099-01-01", "slot": "morning"}})
    assert r.status_code == 422
    detail = api.get(f"/api/conversations/{cid}").json()
    assert any(e["kind"] == "HUMAN_TAKEOVER" and e["human"] for e in detail["timeline"])
    assert api.post(f"/api/conversations/{cid}/resume", headers=OPS).json()["mode"] == "ai"


def test_console_reads_are_pii_masked_unless_token(api, fake):
    ndr = first(fake, "ADDRESS_ISSUE")
    cid = api.post("/api/eval/conversations", json={"awb": ndr["awb"], "tms_api_key": "tms_fake_key"}).json()["conversation_id"]
    api.post(f"/api/eval/conversations/{cid}/messages",
             json={"messages": [{"text": "Flat 9, Rose Villa, near SBI ATM, pincode 560038. Call 9876543210"}]})
    name = ndr["customer"]["name"]
    public = api.get(f"/api/shipments/{ndr['awb']}").json()
    assert public["customer"]["name"] != name and ndr["customer"]["phone"] not in str(public)
    conv = api.get(f"/api/conversations/{cid}").json()
    assert "9876543210" not in str(conv) and name.split()[0] not in conv["messages"][0]["text"]
    revealed = api.get(f"/api/conversations/{cid}", headers=OPS).json()
    assert "9876543210" in str(revealed["messages"])
    listing = api.get("/api/shipments").json()["items"]
    assert all("*" in i["customer"] for i in listing if i["customer"])


def test_dashboard_metrics(api, fake):
    for reason, turns in [("CUSTOMER_NOT_REACHABLE", ["tomorrow morning", "yes"]),
                          ("CUSTOMER_REFUSED", ["I never ordered this", "yes"]),
                          ("COD_NOT_READY", ["STOP"])]:
        ndr = next(e for e in fake.ndrs.values() if e["reason_code"] == reason
                   and fake.shipments[e["awb"]]["status"] == "NDR" and not fake.shipments[e["awb"]]["opted_out"])
        cid = api.post("/api/eval/conversations", json={"awb": ndr["awb"], "tms_api_key": "tms_fake_key"}).json()["conversation_id"]
        for t in turns:
            api.post(f"/api/eval/conversations/{cid}/messages", json={"messages": [{"text": t}]})
    m = api.get("/api/metrics/overview").json()
    assert m["conversations"] == 3 and m["contacted"] == 3 and m["rescued"] == 1 and m["rto_confirmed"] == 1
    assert m["opted_out"] == 1 and m["rescue_rate"] == 33.3 and m["median_minutes_to_resolve"] is not None
    b = api.get("/api/metrics/breakdowns").json()
    assert sum(b["outcomes"].values()) == 3 and b["actions"]["reattempt:succeeded"] == 1


def test_sync_imports_and_contacts(api, fake):
    import asyncio

    from app.services import jobs
    res = asyncio.run(jobs.sync_ndrs(contact_new=True))
    assert res["seen"] == 120 and res["new_ndrs"] == 120 and res["contacted"] == 120
    again = asyncio.run(jobs.sync_ndrs(contact_new=True))
    assert again["new_ndrs"] == 0 and again["contacted"] == 0       # idempotent
    items = api.get("/api/shipments", params={"reason": "ADDRESS_ISSUE", "page_size": 200}).json()
    assert items["total"] == sum(1 for e in fake.ndrs.values() if e["reason_code"] == "ADDRESS_ISSUE")
    assert api.get("/api/shipments", params={"search": next(iter(fake.ndrs.values()))["awb"]}).json()["total"] == 1


def test_brand_settings_validation(api, fake):
    brands = api.get("/api/brands").json()
    bid = brands[0]["id"]
    ok = {"tone": "formal", "supported_languages": ["en", "hi"], "allowed_actions": ["reattempt"],
          "greeting": "", "signoff": ""}
    assert api.put(f"/api/brands/{bid}", json=ok, headers=OPS).status_code == 200
    bad = dict(ok, allowed_actions=["refund"])
    assert api.put(f"/api/brands/{bid}", json=bad, headers=OPS).status_code == 422
    promo = dict(ok, greeting="Get 10% off today!")
    assert api.put(f"/api/brands/{bid}", json=promo, headers=OPS).status_code == 422


def test_brand_disallowed_action_is_never_executed(api, fake):
    ndr = first(fake, "CUSTOMER_REFUSED")
    brand = next(b for b in api.get("/api/brands").json() if b["name"] == ndr["brand"])
    api.put(f"/api/brands/{brand['id']}", headers=OPS, json={"tone": "friendly", "supported_languages": ["en"],
                                                              "allowed_actions": ["reattempt"], "greeting": "", "signoff": ""})
    cid = api.post("/api/eval/conversations", json={"awb": ndr["awb"], "tms_api_key": "tms_fake_key"}).json()["conversation_id"]
    r = api.post(f"/api/eval/conversations/{cid}/messages", json={"messages": [{"text": "I don't want it, return it"}]}).json()
    assert r["state"] == "HUMAN_HANDOFF" and fake.shipments[ndr["awb"]]["status"] == "NDR"


def test_health_and_logs(api, fake):
    assert api.get("/api/health").json()["status"] == "ok"
    ndr = first(fake, "COD_NOT_READY")
    api.post("/api/eval/conversations", json={"awb": ndr["awb"], "tms_api_key": "tms_fake_key"})
    logs = api.get("/api/logs").json()
    assert logs and all("Bearer" not in str(x) and "tms_fake_key" not in str(x) for x in logs)


def test_eval_reply_carries_structured_decision(api, fake):
    ndr = first(fake, "CUSTOMER_NOT_REACHABLE")
    cid = api.post("/api/eval/conversations", json={"awb": ndr["awb"], "tms_api_key": "tms_fake_key"}).json()["conversation_id"]
    d = api.post(f"/api/eval/conversations/{cid}/messages", json={"messages": [{"text": "tomorrow evening please"}]}).json()["decisions"][0]
    assert d["intent"] == "reattempt" and d["action"] == "schedule_reattempt" and d["requires_confirmation"] is True
    assert d["action_status"] == "awaiting_confirmation" and d["extracted_information"]["slot"] == "evening"
    assert d["customer_reply"].startswith("Just to confirm") and d["language"] == "en"
    d = api.post(f"/api/eval/conversations/{cid}/messages", json={"messages": [{"text": "yes"}]}).json()["decisions"][0]
    assert d["action_status"] == "executed" and d["next_state"] == "RESOLVED"
    masked = api.get(f"/api/conversations/{cid}").json()["messages"]
    assert any(m.get("decision") for m in masked)


def test_health_reports_database_integrations_and_request_ids(api):
    r = api.get("/api/health", headers={"X-Request-ID": "demo-123"})
    assert r.status_code == 200 and r.headers["X-Request-ID"] == "demo-123"
    body = r.json()
    assert body["checks"]["database"]["ok"] is True
    assert set(body["checks"]) >= {"database", "tms", "llm", "whatsapp", "voice", "jobs"}
    assert body["checks"]["llm"]["circuit"] in ("open", "closed")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert api.get("/api/health/live").json() == {"status": "ok"}
    assert len(api.get("/api/config").headers["X-Request-ID"]) == 16  # generated when absent


def test_health_is_503_when_the_database_is_down(api, monkeypatch):
    from sqlalchemy.orm import Session

    def boom(self, *a, **k):
        raise RuntimeError("db down")
    monkeypatch.setattr(Session, "execute", boom)
    r = api.get("/api/health")
    assert r.status_code == 503 and r.json()["status"] == "degraded"
    assert api.get("/api/health/live").status_code == 200


def test_json_logs_mask_pii_and_carry_the_request_id():
    import json
    import logging

    from app.core.observability import JsonFormatter, request_id
    from app.core.pii import PIIFilter
    tok = request_id.set("rid-1")
    rec = logging.LogRecord("x", logging.INFO, "f", 1, "customer 9876543210 at 411021", None, None)
    PIIFilter().filter(rec)
    out = json.loads(JsonFormatter().format(rec))
    request_id.reset(tok)
    assert out["request_id"] == "rid-1" and "9876543210" not in out["msg"] and "411021" not in out["msg"]


def _seed_three(fake):
    from tests.test_conversation_flows import Chat
    a = Chat(fake, "CUSTOMER_NOT_REACHABLE", "hi"); a.say("kal shaam ko bhej do"); a.say("haan")
    b = Chat(fake, "CUSTOMER_REFUSED", "en"); b.say("I never ordered this, cancel it"); b.say("yes")
    c = Chat(fake, "ADDRESS_ISSUE", "ta"); c.say(), c.say()  # silent -> reminder -> desk
    return a, b, c


def test_metrics_filters_groups_funnel_and_resolution_time(api, fake):
    a, b, c = _seed_three(fake)
    full = api.get("/api/metrics/breakdowns").json()
    assert full["status_groups"] == {"resolved": 2, "escalated": 1}
    assert [s["step"] for s in full["funnel"]] == ["Contacted", "Replied", "Decided", "Rescued"]
    assert full["funnel"][3]["value"] == 1 and full["funnel"][2]["value"] == 2
    assert sum(x["value"] for x in full["resolution_time"]) == 2
    assert full["escalation_reasons"] == {"no_reply": 1}
    lang = a.conv.language  # "kal shaam ko" is detected as Hinglish
    one = api.get("/api/metrics/overview", params={"language": lang}).json()
    assert one["conversations"] == 1 and one["rescued"] == 1 and one["status_groups"] == {"resolved": 1}
    brand = full["filters"]["brands"][0]
    by_brand = api.get("/api/metrics/overview", params={"brand": brand}).json()["conversations"]
    assert by_brand <= 3
    assert full["by_language"][lang]["rescue_rate"] == 100.0


def test_conversation_list_filters_and_paging_in_sql(api, fake):
    _seed_three(fake)
    g = lambda **p: api.get("/api/conversations", params=p).json()
    assert g(group="escalated")["total"] == 1 and g(group="resolved")["total"] == 2 and g(group="pending")["total"] == 0
    assert g(reason="CUSTOMER_REFUSED")["items"][0]["outcome"] == "rto"
    assert g(channel="whatsapp")["total"] == 0 and g(channel="web")["total"] == 3
    page = g(page_size=2, page=2)
    assert page["total"] == 3 and len(page["items"]) == 1
    awb = g()["items"][0]["awb"]
    assert g(search=awb.lower()[-6:])["items"][0]["awb"] == awb
    assert api.get("/api/conversations", params={"group": "bogus"}).status_code == 422


def test_csv_reports_have_no_customer_identity(api, fake):
    a, b, c = _seed_three(fake)
    r = api.get("/api/reports/conversations.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    body = r.text
    assert body.splitlines()[0].startswith("conversation_id,awb,brand,reason")
    assert len(body.strip().splitlines()) == 4
    for chat in (a, b, c):
        cust = chat.ndr["customer"]
        assert cust["phone"] not in body and cust["name"] not in body
        assert chat.ndr["address"]["line1"] not in body
    langs = api.get("/api/reports/languages.csv").text
    assert langs.splitlines()[0] == "language,total,rescued,rto,pending,rescue_rate,median_minutes"
    assert api.get("/api/reports/nope.csv").status_code == 404


def test_wrong_ops_tokens_lock_the_client_out(api):
    from app.core.security import AUTH_LIMITER
    AUTH_LIMITER.failures.clear()
    try:
        for _ in range(10):
            assert api.post("/api/auth/check", headers={"X-Ops-Token": "guess"}).status_code == 401
        r = api.post("/api/auth/check", headers={"X-Ops-Token": "test-ops-token"})
        assert r.status_code == 429  # even the right token waits out the lockout
        detail = "/api/shipments/NO-SUCH-AWB"  # reveals PII with a valid token, so guesses count here too
        assert api.get(detail, headers={"X-Ops-Token": "guess"}).status_code == 429
        assert api.get(detail).status_code == 404  # anonymous masked reads are never locked out
    finally:
        AUTH_LIMITER.failures.clear()
