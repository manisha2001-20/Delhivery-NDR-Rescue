"""The brief's pilot targets (app/services/business.py): every figure checked against a hand count,
NOT_YET_MEASURABLE when the data does not exist, sandbox figures never labelled as real-world."""
import asyncio
from datetime import timedelta

from sqlalchemy import select

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.models.entities import Conversation, NdrEvent, Shipment, utcnow
from app.services import jobs
from app.services.business import business_targets
from tests.conftest import OPS
from tests.test_conversation_flows import Chat


def _m(report, key):
    return next(m for m in report["metrics"] if m["key"] == key)


def _booked(fake, n):
    chats = []
    for _ in range(n):
        c = Chat(fake, "CUSTOMER_NOT_REACHABLE", "en")
        c.say("tomorrow evening")
        c.say("yes")
        assert c.writes("reattempt") == 1
        chats.append(c)
    return chats


def test_without_data_every_metric_is_not_yet_measurable(api, fake):
    r = api.get("/api/metrics/business").json()
    assert r["conversations"] == 0
    assert {m["status"] for m in r["metrics"]} == {"NOT_YET_MEASURABLE"}
    assert all(m["value"] is None and m["data_required"] for m in r["metrics"])
    assert api.get("/api/metrics/business", params={"scope": "everything"}).status_code == 422


def test_sandbox_figures_are_never_labelled_real_world(api, fake, monkeypatch):
    _booked(fake, 1)
    r = api.get("/api/metrics/business").json()
    assert r["data_source"] == "sandbox" and r["real_world"] is False and "sandbox" in r["note"]
    assert all("sandbox_value" in m for m in r["metrics"])
    monkeypatch.setattr(get_settings(), "tms_base_url", "https://tms.example-courier.in")
    r = api.get("/api/metrics/business").json()
    assert r["data_source"] == "tms" and r["real_world"] is True
    assert not any("sandbox_value" in m for m in r["metrics"])


def test_contact_within_30_minutes_counts_each_ndr_against_its_failed_attempt(fake):
    asyncio.run(jobs.sync_ndrs(contact_new=True))
    db = SessionLocal()
    convs = db.scalars(select(Conversation).order_by(Conversation.id)).all()[:10]
    first_out = {c.id: min(m.created_at for m in c.messages if m.direction == "outbound") for c in convs}
    for i, c in enumerate(convs):
        ndr = db.get(NdrEvent, c.ndr_event_id)
        # 4 within (incl. exactly 30 min), 6 later
        mins = [5, 15, 29, 30, 31, 45, 60, 120, 240, 600][i]
        ndr.attempted_at = first_out[c.id] - timedelta(minutes=mins)
    db.commit()
    keep = {c.id for c in convs}
    for c in db.scalars(select(Conversation)).all():
        if c.id not in keep:
            db.get(NdrEvent, c.ndr_event_id).attempted_at = None  # no failed-attempt time: not counted
    db.commit()
    m = _m(business_targets(db), "contact_within_30_min")
    assert m["n"] == 10 and m["value"] == 40.0 and m["status"] == "NOT_MET"
    assert m["median_minutes"] == 38.0  # median of the 10 latencies (31 and 45)
    db.close()


def test_reattempt_success_uses_the_tms_view_after_booking(api, fake):
    chats = _booked(fake, 4)
    db = SessionLocal()
    m = _m(business_targets(db), "reattempt_success_rate")
    assert m["status"] == "NOT_YET_MEASURABLE" and "4 booked, 4 awaiting" in m["note"]  # the sandbox never delivers
    awbs = [c.ndr["awb"] for c in chats]
    fake.shipments[awbs[0]]["status"] = "DELIVERED"  # what a TMS reports after a successful re-attempt
    fake.shipments[awbs[1]]["status"] = "DELIVERED"
    assert asyncio.run(jobs.refresh_reattempt_outcomes()) == 4  # the job reads all four back
    db.expire_all()
    assert [db.scalar(select(Shipment.status).where(Shipment.awb == a)) for a in awbs[:2]] == ["DELIVERED"] * 2
    # the third re-attempt failed: the TMS raised a new NDR for the same shipment
    ship = db.scalar(select(Shipment).where(Shipment.awb == awbs[2]))
    old = db.get(NdrEvent, chats[2].conv.ndr_event_id)
    db.add(NdrEvent(tenant_id=ship.tenant_id, ndr_id="NDR-RETRY-1", shipment_id=ship.id, reason_code=old.reason_code,
                    attempt_no=old.attempt_no + 1, created_at=utcnow() + timedelta(seconds=1)))
    db.commit()
    m = _m(business_targets(db), "reattempt_success_rate")
    assert m["n"] == 3 and m["value"] == 66.7 and m["status"] == "NOT_MET"  # 2 of 3 decided; 1 pending
    fake.shipments[awbs[3]]["status"] = "DELIVERED"
    asyncio.run(jobs.refresh_reattempt_outcomes())
    db.expire_all()
    m = _m(business_targets(db), "reattempt_success_rate")
    assert m["n"] == 4 and m["value"] == 75.0 and m["status"] == "MET"
    assert _m(business_targets(db), "reattempt_conversion")["value"] == 100.0
    db.close()


def test_refresh_job_never_rereads_finished_shipments_and_survives_an_outage(api, fake):
    chats = _booked(fake, 2)
    fake.shipments[chats[0].ndr["awb"]]["status"] = "DELIVERED"
    asyncio.run(jobs.refresh_reattempt_outcomes())
    before = len(fake.calls)
    fake.forced = [500] * 50
    assert asyncio.run(jobs.refresh_reattempt_outcomes()) == 0  # TMS down: nothing updated, no crash
    fake.forced = []
    gets = [p for m, p in fake.calls[before:] if m == "GET"]
    assert all(chats[0].ndr["awb"] not in p for p in gets)  # the delivered one is final
    assert sum(1 for (_a, op) in fake.write_counts if op == "reattempt") == 2  # refresh never writes


def test_rto_rate_needs_final_statuses_and_then_counts_them(api, fake):
    c_rto = Chat(fake, "CUSTOMER_REFUSED", "en")
    c_rto.say("I never ordered this")
    c_rto.say("yes")
    assert c_rto.shipment["status"] == "RTO_CONFIRMED"
    db = SessionLocal()
    m = _m(business_targets(db), "rto_rate")
    assert m["status"] == "NOT_YET_MEASURABLE" and m["rto_confirmed"] == 1 and "no delivery reported" in m["note"]
    assert _m(business_targets(db), "delivery_success_rate")["status"] == "NOT_YET_MEASURABLE"  # RTOs alone: no figure
    (c_ok,) = _booked(fake, 1)
    fake.shipments[c_ok.ndr["awb"]]["status"] = "DELIVERED"
    asyncio.run(jobs.refresh_reattempt_outcomes())
    db.expire_all()
    m = _m(business_targets(db), "rto_rate")
    assert m["n"] == 2 and m["value"] == 50.0 and m["status"] == "NOT_MET"  # target < 24 %
    d = _m(business_targets(db), "delivery_success_rate")
    assert d["n"] == 2 and d["value"] == 50.0 and d["status"] == "INFO" and d["note"] == "1 delivered, 1 returned"
    db.close()


def test_response_rate_and_conversions_and_scope(api, fake):
    _booked(fake, 2)  # 2 customers replied and booked
    asyncio.run(jobs.sync_ndrs(contact_new=True))  # the other 118 NDRs contacted, none replied
    ev = next(e for e in fake.ndrs.values() if e["reason_code"] == "COD_NOT_READY"
              and fake.shipments[e["awb"]]["status"] == "NDR" and not fake.shipments[e["awb"]]["opted_out"])
    fake.create_ndr("COD_NOT_READY", "en", "Eval Person")  # an NDR only the evaluator talks to
    eval_awb = list(fake.ndrs.values())[-1]["awb"]
    assert ev  # sanity: data present
    r = api.post("/api/eval/conversations", json={"awb": eval_awb, "tms_api_key": "tms_fake_key"})
    assert r.status_code == 200
    db = SessionLocal()
    real = business_targets(db)
    assert real["conversations"] == 120  # the evaluator's conversation is not business traffic
    resp = _m(real, "response_rate")
    assert resp["n"] == 120 and resp["value"] == round(100 * 2 / 120, 1) and resp["status"] == "INFO"
    assert _m(real, "rescue_conversion")["value"] == round(100 * 2 / 120, 1)
    assert _m(real, "reattempt_conversion")["value"] == round(100 * 2 / 120, 1)
    assert business_targets(db, scope="all")["conversations"] == 121
    db.close()


def test_median_time_to_resolve_against_the_two_hour_target(api, fake):
    chats = _booked(fake, 3)
    db = SessionLocal()
    for c, mins in zip(chats, [30, 90, 300]):
        conv = db.get(Conversation, c.conv.id)
        conv.resolved_at = conv.created_at + timedelta(minutes=mins)
    db.commit()
    m = _m(business_targets(db), "median_minutes_to_resolve")
    assert m["value"] == 90.0 and m["status"] == "MET" and m["n"] == 3
    db.close()


def test_business_endpoint_is_read_only_and_masked(api, fake):
    _booked(fake, 1)
    before = dict(fake.write_counts)
    body = api.get("/api/metrics/business").text
    assert dict(fake.write_counts) == before
    assert "9000000000" not in body and "Test Lane" not in body  # figures only, no customer data
    assert api.get("/api/metrics/business", headers=OPS).status_code == 200
