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
