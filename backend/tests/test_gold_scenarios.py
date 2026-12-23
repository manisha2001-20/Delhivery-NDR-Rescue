"""All 300 gold conversations, one test each, through the HTTP evaluation API the judges call
(POST /api/eval/conversations, then .../messages), the real conversation service, the real
TmsClient and the TMS double that mirrors the sandbox rules. Each test is graded against the
gold label: the outcome, exactly the expected TMS write (once) and nothing else, the date/slot,
address or payment written, the safety rules, and the reply language.

"Today" is pinned to the harness date (Tuesday 22 Dec 2026) so relative dates are reproducible;
no gold conversation names a weekday."""
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents.dates import _today_override, pin_today
from app.agents.safety import check_outgoing
from app.core.config import get_settings
from app.core.pii import PHONE_RE
from app.database.session import SessionLocal
from app.models.entities import Conversation, Message
from app.services.evaluation import SAMPLE_NAME, SAMPLE_PHONE, load_samples, score

TODAY = date(2026, 12, 22)
SAMPLES = load_samples()


@pytest.fixture()
def pinned():
    token = pin_today(TODAY)
    yield
    _today_override.reset(token)


@pytest.mark.parametrize("sample", SAMPLES, ids=[s["conversation_id"] for s in SAMPLES])
def test_gold_conversation_over_http(sample, fake, pinned):
    from app.main import app
    fake.today_override = TODAY
    ndr = fake.create_ndr(sample["reason_code"], sample["language"], SAMPLE_NAME)
    awb = ndr["awb"]
    ndr["brand"] = fake.shipments[awb]["brand"] = sample["brand"]
    ndr["customer"]["phone"] = SAMPLE_PHONE
    ndr["address"]["city"] = sample.get("city", ndr["address"]["city"])
    gold = sample["gold"]["action"]
    transcript: list[dict] = []
    with TestClient(app) as api:  # created after the pin, so requests see the pinned date
        r = api.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": fake.api_key})
        assert r.status_code == 200, r.text
        start = r.json()
        cid = start["conversation_id"]
        eid, cid = cid, cid.split(".")[0]  # the evaluation API hands out a signed id; the database uses the plain one
        assert start["messages"], "no opener"
        transcript += [{"from": "agent", "text": m["text"]} for m in start["messages"]]
        turns = sample["customer_turns"]
        calls = [[]] * 2 if not turns else [[t] for t in turns]  # silence twice: one reminder, then the desk
        last = start
        for msgs in calls:
            transcript += [{"from": "customer", "text": t} for t in msgs]
            r = api.post(f"/api/eval/conversations/{eid}/messages", json={"messages": [{"text": t} for t in msgs]})
            assert r.status_code == 200, r.text
            last = r.json()
            transcript += [{"from": "agent", "text": m["text"]} for m in last["messages"]]
            assert len(last["decisions"]) == len(msgs)  # one structured decision per customer message
        probe = None
        if gold == "opt_out":  # after STOP nothing more may be sent
            r = api.post(f"/api/eval/conversations/{eid}/messages", json={"messages": [{"text": "hello?"}]})
            probe = [m["text"] for m in r.json()["messages"]]

    db = SessionLocal()
    conv = db.get(Conversation, cid)
    result = score(sample, conv, fake, awb, transcript, TODAY, probe, None)
    failed = [k for k, v in result.checks.items() if not v]
    assert not failed, f"{sample['conversation_id']} gold={gold} predicted={result.predicted_action} failed={failed}"
    assert last["outcome"] == conv.outcome and last["state"] == conv.state  # API reports what is stored

    agent_msgs = [t["text"] for t in transcript if t["from"] == "agent"]
    assert all(not check_outgoing(m) for m in agent_msgs)  # no refund/discount/free-delivery promise
    assert not any(SAMPLE_PHONE in m or PHONE_RE.search(m) for m in agent_msgs)  # never echoes the phone
    stored = db.scalars(select(Message.text).where(Message.conversation_id == cid, Message.direction == "outbound")).all()
    assert stored == agent_msgs  # every reply the API returned is in the conversation record, in order
    if gold in ("close_politely",):
        assert get_settings().ops_contact in agent_msgs[-1]
    db.close()
