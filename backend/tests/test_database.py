"""Schema migrations and database behaviour. Runs on SQLite by default and on PostgreSQL
with TEST_DATABASE_URL=postgresql://... (same tests, real server)."""
import asyncio

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import close_all_sessions

from app.database import session as dbs
from app.models.entities import Action, Base, Shipment, Tenant


def _fresh_schema_via_migrations():
    close_all_sessions()
    Base.metadata.drop_all(dbs.engine)
    with dbs.engine.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS alembic_version"))
    dbs.init_db()


def test_migrations_build_the_exact_model_schema():
    _fresh_schema_via_migrations()
    with dbs.engine.connect() as c:
        diff = compare_metadata(MigrationContext.configure(c), Base.metadata)
        assert diff == [], diff
        assert c.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0004"
    dbs.init_db()  # idempotent on restart


def test_legacy_create_all_database_is_stamped_not_recreated():
    close_all_sessions()
    Base.metadata.drop_all(dbs.engine)
    with dbs.engine.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS alembic_version"))
    Base.metadata.create_all(dbs.engine)
    db = dbs.SessionLocal()
    db.add(Tenant(key_fingerprint="legacy", api_key_enc="x", is_console=True))
    db.commit(); db.close()
    dbs.init_db()
    db = dbs.SessionLocal()
    assert db.scalar(select(Tenant.key_fingerprint)) == "legacy"  # data kept
    db.close()
    assert "alembic_version" in inspect(dbs.engine).get_table_names()


def test_idempotency_key_is_unique_at_the_database_level(fake):
    db = dbs.SessionLocal()
    t = Tenant(key_fingerprint="t1", api_key_enc="x", is_console=True)
    db.add(t); db.commit()
    sh = Shipment(tenant_id=t.id, awb="AWBTEST1")
    db.add(sh); db.commit()
    db.add(Action(tenant_id=t.id, shipment_id=sh.id, type="reattempt", payload={}, idempotency_key="same", status="pending"))
    db.commit()
    db.add(Action(tenant_id=t.id, shipment_id=sh.id, type="reattempt", payload={}, idempotency_key="same", status="pending"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback(); db.close()


def test_transaction_rollback_leaves_no_partial_rows(fake):
    db = dbs.SessionLocal()
    db.add(Tenant(key_fingerprint="rb", api_key_enc="x", is_console=True))
    db.flush()
    db.rollback()
    assert db.scalar(select(Tenant).where(Tenant.key_fingerprint == "rb")) is None
    db.close()


def test_concurrent_writes_from_parallel_requests(api, fake):
    """20 parallel eval starts (10 AWBs, each twice) on one database: every request succeeds,
    and the same AWB never gets two conversations, even when the requests race."""
    import concurrent.futures as cf

    awbs = list(fake.shipments)[:10]

    def start(awb):
        r = api.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": "tms_fake_key"})
        return r.status_code, r.json().get("conversation_id")

    targets = awbs * 2
    with cf.ThreadPoolExecutor(8) as ex:
        res = list(ex.map(start, targets))
    assert all(code == 200 for code, _ in res), res
    by_awb: dict[str, set] = {}
    for awb, (_, cid) in zip(targets, res):
        by_awb.setdefault(awb, set()).add(cid)
    assert all(len(ids) == 1 for ids in by_awb.values()), by_awb
