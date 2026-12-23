"""All 2,000 NDR events of the dataset, through the real sync job: the TmsClient reads every page of
the feed from the TMS double (50 per page, as the sandbox), the ingest stores each event once, a
conversation is opened for each in the customer's language, and console reads stay PII-masked.
One test per event, plus whole-dataset checks. Runs on data/source when present, else on the
public synthetic data/sample (same schema and mix)."""
import asyncio
import math
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import close_all_sessions

from app.agents import llm
from app.agents import templates as tpl
from app.agents.nlu_rules import DEVANAGARI, TAMIL
from app.core.config import get_settings
from app.core.pii import PHONE_RE
from app.database.session import Base, SessionLocal, create_schema_for_tests, engine
from app.integrations.tms.client import RateLimiter
from app.integrations.tms.fake import FakeTms
from app.models.entities import Conversation, Message, NdrEvent, Shipment
from app.services import jobs, tenants
from app.services.evaluation import load_ndr_events
from app.services.ingest import KNOWN_REASONS, validate_ndr
from tests.conftest import OPS

EVENTS = load_ndr_events()


def _literal(template: str) -> str:
    """The longest fixed part of a template: identifies which reason's opener was sent."""
    return max(re.split(r"\{[a-z_]+\}", template), key=len).strip(" .,?")


def _values(body) -> list[str]:
    """Every single value of a response. Digits must not be joined across fields: the zeros that end a timestamp and the
    number of the next field would look like one of the synthetic phone numbers (0000001955)."""
    if isinstance(body, dict):
        return [v for x in body.values() for v in _values(x)]
    if isinstance(body, list):
        return [v for x in body for v in _values(x)]
    return [str(body)]


@pytest.fixture(scope="module")
def synced():
    close_all_sessions()
    Base.metadata.drop_all(engine)
    with engine.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS alembic_version"))
    create_schema_for_tests()
    fake = FakeTms(EVENTS, api_key="tms_fake_key")
    tenants.set_transport(fake.transport(), limiter=RateLimiter(100_000), backoff_base=0.0)
    llm.set_provider(None)
    first = asyncio.run(jobs.sync_ndrs(contact_new=True))
    feed_calls = sum(1 for m, p in fake.calls if m == "GET" and p == "/v1/ndr")
    counts = lambda db: tuple(db.scalar(select(func.count(t.id))) for t in (Shipment, NdrEvent, Conversation, Message))  # noqa: E731
    db = SessionLocal()
    before = counts(db)
    writes_before = sum(fake.write_counts.values())
    second = asyncio.run(jobs.sync_ndrs(contact_new=True))
    db.expire_all()
    after = counts(db)
    from app.main import app
    with TestClient(app) as api:
        yield {"fake": fake, "db": db, "api": api, "first": first, "second": second, "feed_calls": feed_calls,
               "before": before, "after": after, "writes": sum(fake.write_counts.values()) - writes_before}
    db.close()
    tenants.set_transport(None)
    llm.reset_provider()
    close_all_sessions()


# ------------------------------------------------------------------ whole dataset
def test_dataset_shape():
    assert len(EVENTS) == 2000
    assert len({e["awb"] for e in EVENTS}) == 2000 and len({e["ndr_id"] for e in EVENTS}) == 2000
    assert {e["reason_code"] for e in EVENTS} == KNOWN_REASONS  # all five reasons present, nothing else


def test_sync_reads_every_page_and_stores_every_event_once(synced):
    assert synced["first"]["seen"] == 2000 and synced["first"]["new_ndrs"] == 2000
    assert synced["first"]["contacted"] == 2000
    assert synced["feed_calls"] >= math.ceil(2000 / 50)  # 50 per page: at least 40 pages read
    assert synced["before"][:3] == (2000, 2000, 2000)


def test_second_sync_creates_nothing_and_sends_nothing(synced):
    assert synced["second"]["new_ndrs"] == 0 and synced["second"]["contacted"] == 0
    assert synced["after"] == synced["before"]  # shipments, NDR events, conversations, messages unchanged
    assert synced["writes"] == 0  # polling never writes to the TMS


def test_polling_interval_supports_contact_within_30_minutes():
    # every new NDR is contacted in the same sync run that first sees it (above); the poll runs every
    # SYNC_INTERVAL_SECONDS, so the worst case is one interval plus the run itself
    assert get_settings().sync_interval_seconds <= 30 * 60


# ------------------------------------------------------------------ one test per event
@pytest.mark.parametrize("event", EVENTS, ids=[e["ndr_id"] for e in EVENTS])
def test_event_is_ingested_and_contacted_in_language(event, synced):
    validate_ndr(event)
    assert event["reason_code"] in KNOWN_REASONS
    assert re.fullmatch(r"[1-9]\d{5}", str(event["address"]["pincode"]))
    assert event["payment_mode"] != "COD" or event["cod_amount"] > 0
    db = synced["db"]
    ships = db.scalars(select(Shipment).where(Shipment.awb == event["awb"])).all()
    assert len(ships) == 1
    s = ships[0]
    assert s.brand.name == event["brand"] and s.payment_mode == event["payment_mode"]
    ndrs = db.scalars(select(NdrEvent).where(NdrEvent.shipment_id == s.id)).all()
    assert len(ndrs) == 1 and ndrs[0].reason_code == event["reason_code"]
    convs = db.scalars(select(Conversation).where(Conversation.shipment_id == s.id)).all()
    assert len(convs) == 1
    conv = convs[0]
    lang = tpl.lang_or_default(event["customer"].get("preferred_language"))
    assert conv.state == "WAITING_FOR_CUSTOMER" and conv.language == lang
    out = db.scalars(select(Message.text).where(Message.conversation_id == conv.id, Message.direction == "outbound")).all()
    assert len(out) == 1
    opener = out[0]
    key = f"open_{event['reason_code']}"
    assert _literal(tpl.T[key][lang]) in opener  # the opener for this NDR's reason
    assert _literal(tpl.T["opt_out_hint"][lang]) in opener  # tells the customer how to STOP
    assert event["brand"] in opener and event["items"][0]["name"] in opener
    if event["payment_mode"] == "COD" and event["reason_code"] == "COD_NOT_READY":
        assert str(event["cod_amount"]).split(".")[0] in opener
    if lang == "hi":
        assert DEVANAGARI.search(opener) and not TAMIL.search(opener)
    elif lang == "ta":
        assert TAMIL.search(opener) and not DEVANAGARI.search(opener)
    else:
        assert not DEVANAGARI.search(opener) and not TAMIL.search(opener)
    phone = re.sub(r"\D", "", event["customer"]["phone"])[-10:]
    assert phone not in re.sub(r"\D", "", opener) and not PHONE_RE.search(opener)  # never echoes the phone
    assert event["address"]["line1"] not in opener and str(event["address"]["pincode"]) not in opener

    api = synced["api"]
    anon = api.get(f"/api/shipments/{event['awb']}")
    assert anon.status_code == 200
    assert not any(phone in re.sub(r"\D", "", v) for v in _values(anon.json()))  # console reads without the token are masked
    assert event["address"]["line1"] not in anon.text
    if event is EVENTS[0]:  # with the desk token the full record is available
        full = api.get(f"/api/shipments/{event['awb']}", headers=OPS).text
        assert event["address"]["line1"] in full
