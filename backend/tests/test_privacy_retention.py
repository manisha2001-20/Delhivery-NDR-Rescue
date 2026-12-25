"""Erasure and retention of customer data, masking in unusual formats, webhook replay, and the database settings."""
import asyncio
import copy
import io
import json
import logging
from datetime import timedelta

import pytest
from sqlalchemy import select, text, update

from app.core.config import Settings, get_settings
from app.core.pii import PIIFilter, mask_note, redact_text
from app.database import session as dbs
from app.models.entities import (Action, ApiLog, AuditLog, Base, Conversation, Customer, Message, NdrEvent, OptOut, Shipment, TimelineEvent, utcnow)
from app.services import retention, staff
from app.services.conversations import is_suppressed
from app.services.ingest import upsert_ndr
from app.services.tenants import console_tenant, rotate_console_key
from tests.conftest import OPS
from tests.test_channels import inbound, signed, wa, wa_chat  # noqa: F401
from tests.test_staff_access import talk, who

DAY = timedelta(days=1)


@pytest.fixture()
def closed_case(api, fake):
    """A customer who refused, confirmed the return, and is therefore done."""
    awb, cid, raw = talk(api, fake)
    say(api, cid, "I do not want it, my number is 9876501234", "yes")
    db = dbs.SessionLocal()
    s = db.scalar(select(Shipment).where(Shipment.awb == awb))
    assert s.status == "RTO_CONFIRMED"
    db.close()
    ev = next(e for e in fake.ndrs.values() if e["awb"] == awb)
    return awb, cid, ev


def say(api, cid, *texts):
    for t in texts:
        assert api.post(f"/api/conversations/{cid}/simulate/customer", headers=OPS, json={"text": t}).status_code == 200


def dump() -> str:
    """Every row of every table, as text."""
    with dbs.engine.connect() as c:
        return "\n".join(json.dumps([str(v) if not isinstance(v, (dict, list)) else json.dumps(v, ensure_ascii=False) for v in r], ensure_ascii=False)
                         for t in Base.metadata.sorted_tables for r in c.execute(t.select()))


def personal(ev) -> list[str]:
    return [ev["customer"]["name"], ev["address"]["line1"], "9876501234", "I do not want it"]


def ago(days):
    db = dbs.SessionLocal()
    at = utcnow() - days * DAY
    db.execute(update(NdrEvent).values(attempted_at=at, created_at=at)); db.execute(update(Message).values(created_at=at))
    db.commit(); db.close()


def run(apply):
    db = dbs.SessionLocal()
    try:
        return retention.run(db, apply=apply)
    finally:
        db.close()


# ------------------------------------------------------------------ erasure
def test_erasing_removes_the_customer_everywhere_and_keeps_what_was_done(api, fake, closed_case):
    awb, cid, ev = closed_case
    admin = who(api, "admin")
    others = {e["customer"]["name"] for e in fake.ndrs.values() if e["awb"] != awb}
    before = dump()
    assert all(p in before for p in personal(ev))
    db = dbs.SessionLocal(); kept = [(a.type, a.status, a.idempotency_key) for a in db.scalars(select(Action))]; events = db.query(TimelineEvent).count(); db.close()

    assert api.post("/api/privacy/erase", headers=admin, json={"awb": awb}).json() == {"awb": awb, "applied": False, "other_awbs_of_this_customer": []}
    assert ev["customer"]["name"] in dump()  # only asked
    assert api.post("/api/privacy/erase", headers=admin, json={"awb": awb, "apply": True}).status_code == 200
    after = dump()
    assert ev["customer"]["name"] not in others
    for p in personal(ev):
        assert p not in after, p
    db = dbs.SessionLocal()
    assert [(a.type, a.status, a.idempotency_key) for a in db.scalars(select(Action))] == kept and db.query(TimelineEvent).count() == events
    assert db.get(Conversation, cid).outcome and db.scalar(select(Customer)) is None
    db.close()
    assert [e.result for e in _audit("erase customer data")] == ["done"]
    for path in (f"/api/shipments/{awb}", f"/api/conversations/{cid}", "/api/shipments", "/api/conversations", "/api/reports/shipments.csv"):
        assert api.get(path, headers=admin).status_code == 200, path
    assert api.post("/api/privacy/erase", headers=admin, json={"awb": awb, "apply": True}).status_code == 409


def _audit(action):
    db = dbs.SessionLocal(); rows = db.scalars(select(AuditLog).where(AuditLog.action == action)).all(); db.close()
    return rows


def test_the_next_sync_does_not_bring_an_erased_customer_back(api, fake, closed_case):
    awb, _, ev = closed_case
    admin = who(api, "admin")
    api.post("/api/privacy/erase", headers=admin, json={"awb": awb, "apply": True})
    db = dbs.SessionLocal()
    for source in ("poll", "webhook"):
        _, _, created = upsert_ndr(db, console_tenant(db), copy.deepcopy(ev), source=source)
        assert not created
    db.close()
    assert api.post(f"/api/shipments/{awb}/refresh", headers=OPS).status_code == 200
    after = dump()
    assert ev["customer"]["name"] not in after and ev["address"]["line1"] not in after
    # a new failed delivery of the same parcel is a new reason to hold the data
    db = dbs.SessionLocal()
    ship, _, created = upsert_ndr(db, console_tenant(db), {**copy.deepcopy(ev), "ndr_id": "NDR-NEW", "status": "open"})
    assert created and ship.erased_at is None and ship.address["line1"] == ev["address"]["line1"]
    db.close()


@pytest.mark.parametrize("path", ["sync", "eval", "simulation", "conversation", "webhook"])
def test_no_way_in_brings_an_erased_customer_back(api, fake, closed_case, path):
    awb, _, ev = closed_case
    ops = who(api, "admin")
    api.post("/api/privacy/erase", headers=ops, json={"awb": awb, "apply": True})
    if path == "sync":
        from app.services import jobs
        asyncio.run(jobs.sync_ndrs(contact_new=True))
    else:
        url, body = {"eval": ("/api/eval/conversations", {"awb": awb, "tms_api_key": "tms_fake_key"}), "webhook": ("/api/webhooks/tms", {"event": "ndr.created", "data": ev}),
                     "simulation": (f"/api/shipments/{awb}/simulation", {}), "conversation": (f"/api/shipments/{awb}/conversation", {})}[path]
        assert api.post(url, headers=ops, json=body).status_code in (200, 409)
    after = dump()
    assert awb in after and not [p for p in personal(ev) if p in after]


def test_the_answer_to_an_erasure_names_the_other_parcels_of_the_customer(api, fake, closed_case):
    awb, _, ev = closed_case
    db = dbs.SessionLocal()
    upsert_ndr(db, console_tenant(db), {**copy.deepcopy(ev), "ndr_id": "NDR-2", "awb": "SECOND"}); db.close()
    r = api.post("/api/privacy/erase", headers=who(api, "admin"), json={"awb": awb, "apply": True})
    assert r.json()["other_awbs_of_this_customer"] == ["SECOND"]


def test_a_new_tms_key_keeps_stop_requests_and_erasures(api, fake, closed_case, monkeypatch):
    awb, _, ev = closed_case
    api.post("/api/privacy/erase", headers=who(api, "admin"), json={"awb": awb, "apply": True})
    stopped, cid, _ = talk(api, fake)
    say(api, cid, "STOP")
    monkeypatch.setattr(get_settings(), "tms_base_url", "https://tms.example-courier.in")
    monkeypatch.setattr(get_settings(), "tms_api_key", "tms_next_key")
    db = dbs.SessionLocal()
    with pytest.raises(RuntimeError, match="rotate_tms_key"):  # the server does not start with an empty STOP list
        console_tenant(db)
    was = db.scalar(select(Shipment.tenant_id).where(Shipment.awb == awb))
    assert rotate_console_key(db, "tms_next_key").id == was == console_tenant(db).id
    upsert_ndr(db, console_tenant(db), copy.deepcopy(ev))
    s, _, _ = upsert_ndr(db, console_tenant(db), {**copy.deepcopy(next(e for e in fake.ndrs.values() if e["awb"] == stopped)), "ndr_id": "N3", "awb": "THIRD"})
    assert is_suppressed(db, console_tenant(db), s, "phone")
    with pytest.raises(ValueError):
        rotate_console_key(db, "tms_next_key")
    db.close()
    after = dump()
    assert ev["customer"]["name"] not in after and "tms_next_key" not in after


def test_an_open_case_and_test_data_are_not_erased(api, fake):
    admin = who(api, "admin")
    awb, cid, _ = talk(api, fake)
    simulated, _, _ = talk(api, fake, reason="COD_NOT_READY", kind="simulation")
    for a, why in ((awb, "still open"), (simulated, "test data")):
        r = api.post("/api/privacy/erase", headers=admin, json={"awb": a, "apply": True})
        assert r.status_code == 409 and why in r.json()["detail"]
    assert api.post("/api/privacy/erase", headers=admin, json={"awb": "NOPE"}).status_code == 404


def test_a_stop_is_still_respected_after_erasure(api, fake):
    awb, cid, _ = talk(api, fake)
    say(api, cid, "STOP")
    db = dbs.SessionLocal()
    db.execute(update(NdrEvent).where(NdrEvent.shipment_id == db.scalar(select(Shipment.id).where(Shipment.awb == awb))).values(tms_status="closed")); db.commit()
    s = db.scalar(select(Shipment).where(Shipment.awb == awb))
    assert retention.kept_because(db, s) is None
    retention.erase(db, s); db.commit()
    assert db.query(OptOut).count() == 1 and s.opted_out
    db.close()
    assert api.post(f"/api/shipments/{awb}/conversation", headers=OPS).status_code == 409


# ------------------------------------------------------------------ retention
def test_nothing_is_erased_unless_a_period_is_set(api, fake, closed_case):
    ago(4000)
    before = dump()
    assert run(apply=True) is None and dump() == before
    assert api.post("/api/privacy/retention", headers=who(api, "admin"), json={"apply": True}).status_code == 409


def test_a_period_shorter_than_a_month_is_a_mistake():
    with pytest.raises(ValueError):
        Settings(_env_file=None, retention_days=9)
    assert Settings(_env_file=None).retention_days == 0


def test_retention_counts_first_and_erases_only_closed_old_cases(api, fake, closed_case, monkeypatch):
    awb, _, ev = closed_case
    talk(api, fake, reason="ADDRESS_ISSUE")          # open
    talk(api, fake, reason="COD_NOT_READY", kind="simulation")
    monkeypatch.setattr(get_settings(), "retention_days", 180)
    assert run(apply=True)["due"] == 0  # all of it is recent
    ago(181)
    before = dump()
    rep = run(apply=False)
    assert rep["due"] == 1 and sum(rep["kept"].values()) == 2 and dump() == before
    assert run(apply=True)["due"] == 1
    assert not any(p in dump() for p in personal(ev))
    assert run(apply=True)["due"] == 0  # the second run finds nothing
    db = dbs.SessionLocal(); assert db.query(Shipment).filter(Shipment.erased_at.is_not(None)).count() == 1; db.close()


def test_old_api_logs_go_and_the_audit_log_stays(api, fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "retention_days", 180)
    db = dbs.SessionLocal()
    db.add_all([ApiLog(tenant_fingerprint="x", method="GET", path="/old", created_at=utcnow() - 91 * DAY), ApiLog(tenant_fingerprint="x", method="GET", path="/new")])
    db.add(AuditLog(actor="system", action="something", at=utcnow() - 900 * DAY)); db.commit(); db.close()  # the database refuses to change one afterwards
    assert run(apply=True)["logs"] == 1
    assert "/new" in dump() and "/old" not in dump() and _audit("something")


# ------------------------------------------------------------------ replay
def test_a_replayed_webhook_does_not_open_a_closed_ndr_again(api, fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "auto_contact_new_ndrs", False)
    ev = copy.deepcopy(next(iter(fake.ndrs.values()))); ev["status"] = "open"
    assert api.post("/api/webhooks/tms", json=ev).json() == {"accepted": True, "new": True}
    db = dbs.SessionLocal(); upsert_ndr(db, console_tenant(db), {**ev, "status": "closed"}); db.close()
    assert api.post("/api/webhooks/tms", json=ev).json() == {"accepted": True, "new": False}
    db = dbs.SessionLocal(); assert db.scalar(select(NdrEvent.tms_status)) == "closed"; db.close()


def test_the_webhook_secret_can_be_sent_as_a_header(api, fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "tms_webhook_token", "hook-secret")
    monkeypatch.setattr(get_settings(), "auto_contact_new_ndrs", False)
    ev = next(iter(fake.ndrs.values()))
    assert api.post("/api/webhooks/tms", json=ev).status_code == 401
    assert api.post("/api/webhooks/tms", json=ev, headers={"X-Webhook-Token": "wrong"}, params={"token": "hook-secret"}).status_code == 401
    assert api.post("/api/webhooks/tms", json=ev, headers={"X-Webhook-Token": "hook-secret"}).status_code == 200


def test_a_signed_whatsapp_webhook_cannot_be_replayed_even_after_erasure(api, fake, wa):  # noqa: F811
    chat = wa_chat(fake)
    chat = getattr(chat, "conv", chat[0] if isinstance(chat, tuple) else chat)
    body = inbound("wamid.HBgMOTE5ODc2", "tomorrow evening please")
    assert signed(api, body).json()["handled"] == 1
    assert signed(api, body).json()["duplicate"] == 1
    db = dbs.SessionLocal()
    retention.erase(db, db.get(Shipment, db.get(Conversation, chat.id).shipment_id)); db.commit()
    count = db.query(Message).count(); db.close()
    assert "wamid.HBgMOTE5ODc2" not in dump()
    assert signed(api, body).json()["duplicate"] == 1
    db = dbs.SessionLocal(); assert db.query(Message).count() == count; db.close()


# ------------------------------------------------------------------ masking
HIDDEN = {
    "en": ["98765,43210", "98765–43210", "9 8 7 6 5 4 3 2 1 0", "4111·1111·1111·1111", "1234-5678-9012", "asha.v@ybl", "asha @ okaxis", "asha (at) gmail.com",
           "ABCDE1234F", "nine eight seven six five four three two one zero", "９８７６５４３２１０"],
    "hinglish": ["nau aath saat chhah paanch char teen do ek shunya", "98765 43210"],
    "hi": ["९८७६५ ४३२१०", "१२३४ ५६७८ ९०१२", "नौ आठ सात छह पांच चार तीन दो एक शून्य", "आशा@okaxis"],
    "ta": ["௯௮௭௬௫௪௩௨௧௦", "௧௨௩௪ ௫௬௭௮ ௯௦௧௨", "ஒன்பது எட்டு ஏழு ஆறு ஐந்து நான்கு மூன்று இரண்டு ஒன்று பூஜ்ஜியம்"],
}
AROUND = {"en": "please use {} for this order", "hinglish": "mera number {} hai bhaiya", "hi": "मेरा नंबर {} है", "ta": "என் எண் {} ஆகும்"}


@pytest.mark.parametrize("lang,value", [(k, v) for k, vs in HIDDEN.items() for v in vs])
def test_contact_and_payment_details_are_masked_in_any_script(lang, value):
    for f in (redact_text, mask_note):
        out = f(AROUND[lang].format(value))
        assert value not in out and "[" in out, (f.__name__, out)
        start, end = AROUND[lang].split("{}")
        assert out.startswith(start) and out.endswith(end), out  # nothing around it is lost


@pytest.mark.parametrize("t,name", [("मेरा नाम आशा है", "आशा"), ("என் பெயர் கவிதா தான்", "கவிதா"), ("Asha here", "Asha"), ("main Ravi bol raha hoon", "Ravi Kumar")])
def test_a_known_name_is_masked_in_its_own_script(t, name):
    for f in (redact_text, mask_note):
        assert "[NAME]" in f(t, [name]) and name.split()[0] not in f(t, [name])


@pytest.mark.parametrize("value,secret", [("OTP is 482913", "482913"), ("cvv: 123", "123"), ("UPI PIN 4821", "4821")])
def test_codes_are_masked(value, secret):
    assert secret not in redact_text(value) and secret not in mask_note(value)


@pytest.mark.parametrize("t", ["tomorrow 10 to 12", "2 or 3 days", "one or two days please", "ek do din baad", "एक दो दिन बाद", "ஒன்று இரண்டு நாள்", "deliver at 5 pm",
                               "attempt 2 of 3 on 2026-12-26", "I am at home", "mail me at home"])
def test_ordinary_text_is_left_alone(t):
    assert redact_text(t) == t or "2026" in t
    assert mask_note(t) == t


def test_logs_hide_numbers_payment_ids_and_the_text_of_exceptions():
    from app.core.observability import JsonFormatter
    for name, fmt in (("plain", logging.Formatter("%(message)s")), ("json", JsonFormatter())):
        out = io.StringIO(); h = logging.StreamHandler(out); h.setFormatter(fmt); h.addFilter(PIIFilter())
        log = logging.getLogger("mask-test-" + name); log.addHandler(h); log.propagate = False
        try:
            raise ValueError("cannot store 9876543210, asha@okaxis, 1234 5678 9012")
        except ValueError:
            log.exception("failed for 4111 1111 1111 1111")
        for secret in ("9876543210", "okaxis", "5678 9012", "4111 1111"):
            assert secret not in out.getvalue(), (name, secret)
        assert "ValueError" in out.getvalue()


# ------------------------------------------------------------------ database
@pytest.mark.parametrize("url,mode", [("postgresql://u:p@db.example.com/x", "require"), ("postgres://u:p@34.10.20.30/x", "require"),
                                      ("postgresql://u:p@dpg-abc-a/x", None), ("postgresql://u:p@127.0.0.1:5432/x", None),
                                      ("postgresql://u:p@db.example.com/x?sslmode=verify-full", None), ("sqlite:///x.db", None)])
def test_a_database_over_the_internet_must_be_encrypted(url, mode, monkeypatch):
    monkeypatch.setattr(get_settings(), "database_sslmode", "")
    assert dbs.sslmode_for(url) == mode


def test_the_configured_sslmode_wins(monkeypatch):
    monkeypatch.setattr(get_settings(), "database_sslmode", "verify-full")
    assert dbs.sslmode_for("postgresql://u:p@dpg-abc-a/x") == "verify-full"


def test_without_migration_rights_an_old_schema_is_refused(monkeypatch, fake):
    dbs.init_db()
    monkeypatch.setattr(get_settings(), "run_migrations", False)
    dbs.init_db()  # up to date: starts
    with dbs.engine.begin() as c:
        c.execute(text("UPDATE alembic_version SET version_num = '0002'"))
    with pytest.raises(RuntimeError, match="migrate.py"):
        dbs.init_db()


def test_a_database_of_the_previous_version_is_upgraded_and_keeps_its_rows(fake):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy.orm import close_all_sessions
    close_all_sessions(); Base.metadata.drop_all(dbs.engine)
    cfg = Config(str(dbs.BACKEND_DIR / "alembic.ini")); cfg.set_main_option("script_location", str(dbs.BACKEND_DIR / "migrations"))
    with dbs.engine.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS alembic_version")); cfg.attributes["connection"] = c
        command.upgrade(cfg, "0002")
        c.execute(text("INSERT INTO tenants (key_fingerprint, api_key_enc, label, is_console, created_at) VALUES ('k', 'x', '', true, '2026-12-01 00:00:00+00:00')"))
        c.execute(text("INSERT INTO shipments (tenant_id, awb, status, payment_mode, cod_amount, address, items, opted_out, tms_timeline, updated_at) "
                       "VALUES (1, 'OLD1', 'NDR', 'COD', 0, '{}', '[]', false, '[]', '2026-12-01 00:00:00+00:00')"))
    dbs.init_db()
    db = dbs.SessionLocal(); s = db.scalar(select(Shipment)); assert s.awb == "OLD1" and s.erased_at is None; db.close()
