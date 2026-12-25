"""Dataset, evaluation, sandbox and live records are told apart, and evaluation never counts as customers."""
import asyncio
import csv
import io

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.main import app
from app.models.entities import Conversation, NdrEvent, Shipment
from app.services import jobs
from app.services.evaluation import load_ndr_events, load_samples


@pytest.fixture()
def api(fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "tms_api_key", fake.api_key)
    with TestClient(app) as c:
        yield c


def sync() -> dict:
    return asyncio.run(jobs.sync_ndrs(contact_new=False))


def sandbox_ndr(fake, n: int) -> str:
    """The ids the real sandbox gives to an NDR created on request."""
    e = fake.create_ndr("ADDRESS_ISSUE", "en", "Test")
    fake.ndrs.pop(e["ndr_id"])
    fake.shipments.pop(e["awb"])
    return fake.add_ndr({**e, "awb": f"DLVS5A60BE{n:02X}", "ndr_id": f"NDRS1C2D3E{n:02X}"})["awb"]


def evaluate(api, fake, awb: str) -> None:
    assert api.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": fake.api_key}).status_code == 200


def origins(api) -> dict:
    return {k: v for k, v in api.get("/api/data/summary").json()["ndrs_by_origin"].items() if v}


def test_each_record_has_the_right_source(api, fake):
    created = [sandbox_ndr(fake, n) for n in range(3)]
    evaluate(api, fake, created[0])  # opened before any sync, like the 9 on the live site
    sync()
    assert origins(api) == {"dataset": 120, "evaluation": 1, "sandbox": 2}
    for origin, n in (("dataset", 120), ("evaluation", 1), ("sandbox", 2), ("live", 0), ("demo", 0)):
        r = api.get("/api/shipments", params={"origin": origin, "page_size": 200}).json()
        assert r["total"] == n == len(r["items"]) and {i["origin"] for i in r["items"]} <= {origin}
    assert api.get(f"/api/shipments/{created[0]}").json()["ndr_events"][0]["origin"] == "evaluation"


def test_a_real_tms_gives_live_records(api, fake, monkeypatch):
    sync()
    monkeypatch.setattr(get_settings(), "tms_base_url", "https://tms.example-courier.in")
    assert origins(api) == {"live": 120}


def test_a_dataset_record_stays_one_after_an_evaluation(api, fake):
    awb = next(iter(fake.shipments))
    evaluate(api, fake, awb)
    sync()
    assert origins(api) == {"dataset": 120}


def test_evaluation_conversations_never_count_as_customers(api, fake):
    sync()
    awbs = list(fake.shipments)[:2]
    for a in awbs:
        evaluate(api, fake, a)
    s = api.get("/api/data/summary").json()
    assert s["conversations"] == {"operational": 0, "simulation": 0, "evaluation": 2, "demo": 0}

    def ov(scope):
        o = api.get("/api/metrics/overview", params={"scope": scope}).json()
        lst = api.get("/api/conversations", params={"scope": scope}).json()
        rows = list(csv.DictReader(io.StringIO(api.get("/api/reports/conversations.csv", params={"scope": scope}).text)))
        assert o["conversations"] == lst["total"] == len(rows) and {r["scope"] for r in rows} <= {scope}
        return o["conversations"], o["contacted"], o["total_ndr"], o["not_contacted"]
    assert ov("operational") == (0, 0, 118, 118)
    assert ov("evaluation") == (2, 2, 2, 0)


def test_the_summary_counts_the_database_and_keeps_the_scenarios_out_of_it(api, fake):
    sync()
    sync()
    s = api.get("/api/data/summary").json()
    with SessionLocal() as db:
        assert s["ndr_events"] == db.scalar(select(func.count(NdrEvent.id))) == 120
        assert s["shipments"] == s["unique_awbs"] == db.scalar(select(func.count(Shipment.id))) == 120
        assert db.scalar(select(func.count(Conversation.id))) == 0
    assert s["dataset"] == {"events_in_file": 2000, "imported": 120}
    assert s["scenarios"] == {"total": 300, "last_run": None}


def test_ndrs_closed_before_the_first_sync_are_imported_with_their_status(api, fake):
    """On the live site 2 of the 2,000 were missing for this reason: the sync read open NDRs only."""
    a, b, *_ = list(fake.shipments)
    for awb, status in ((a, "REATTEMPT_SCHEDULED"), (b, "RTO_CONFIRMED")):
        fake.shipments[awb]["status"] = status
        fake._close(awb)
    first = asyncio.run(jobs.sync_ndrs(contact_new=True))
    assert (first["seen"], first["contacted"], first["closed_imported"]) == (118, 118, 2)
    assert asyncio.run(jobs.sync_ndrs(contact_new=True))["closed_imported"] == 0
    with SessionLocal() as db:
        got = {s.awb: s.status for s in db.scalars(select(Shipment).where(Shipment.awb.in_([a, b])))}
        assert got == {a: "REATTEMPT_SCHEDULED", b: "RTO_CONFIRMED"}
        assert db.scalar(select(func.count(NdrEvent.id))) == 120
        for awb in (a, b):  # a finished NDR is imported, its customer is not messaged
            assert db.scalar(select(func.count(Conversation.id)).join(Shipment).where(Shipment.awb == awb)) == 0
    assert not any(fake.write_counts.values())


def test_many_closed_ndrs_arrive_over_several_syncs(api, fake, monkeypatch):
    monkeypatch.setattr(jobs, "CLOSED_PER_RUN", 4)
    for awb in list(fake.shipments)[:10]:
        fake._close(awb)
    assert [sync()["closed_imported"] for _ in range(4)] == [4, 4, 2, 0]
    assert api.get("/api/data/summary").json()["ndr_events"] == 120


def test_pages_cover_every_record_exactly_once(api, fake):
    sync()
    seen = []
    for page in range(1, 7):
        r = api.get("/api/shipments", params={"page": page, "page_size": 25}).json()
        assert r["total"] == 120
        seen += [i["awb"] for i in r["items"]]
    assert len(seen) == len(set(seen)) == 120


def test_the_shipment_export_follows_the_filters_and_holds_no_personal_data(api, fake):
    sync()
    brand = next(iter(fake.ndrs.values()))["brand"]
    text = api.get("/api/reports/shipments.csv", params={"brand": brand}).text
    rows = list(csv.DictReader(io.StringIO(text)))
    assert len(rows) == sum(e["brand"] == brand for e in fake.ndrs.values()) and {r["record_source"] for r in rows} == {"dataset"}
    for e in fake.ndrs.values():
        assert e["customer"]["name"] not in text and e["customer"]["phone"] not in text and e["address"]["line1"] not in text


def test_the_scenario_list_is_the_gold_file(api):
    ids, page = [], 1
    while True:
        r = api.get("/api/eval/scenarios", params={"page": page, "page_size": 100}).json()
        ids += [i["id"] for i in r["items"]]
        if not r["items"]:
            break
        page += 1
    gold = load_samples()
    assert ids == [g["conversation_id"] for g in gold] and len(set(ids)) == 300
    for key, of in (("language", lambda g: g["language"]), ("action", lambda g: g["gold"]["action"]), ("reason", lambda g: g["reason_code"])):
        for v in {of(g) for g in gold}:
            assert api.get("/api/eval/scenarios", params={key: v}).json()["total"] == sum(of(g) == v for g in gold)
    assert api.get("/api/eval/scenarios", params={"search": "CONV001"}).json()["total"] == 1


def test_the_original_dataset_is_whole():
    events = load_ndr_events()
    assert len(events) == len({e["awb"] for e in events}) == len({e["ndr_id"] for e in events}) == 2000
    for key in ("ndr_id", "awb", "brand", "reason_code", "courier_remark", "attempt_no", "attempted_at", "payment_mode", "cod_amount",
                "items"):
        assert all(e.get(key) not in (None, "", []) for e in events), key
    for e in events:
        assert e["customer"]["name"] and e["customer"]["phone"] and all(e["address"][k] for k in ("line1", "city", "pincode"))
