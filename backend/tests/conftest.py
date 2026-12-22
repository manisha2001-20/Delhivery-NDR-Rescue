"""Test configuration: an isolated SQLite file, the in-memory FakeTms behind the real
TmsClient, no background jobs, no LLM unless a test injects one."""
import os
import tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="ndr-tests-"))
os.environ.update({
    # TEST_DATABASE_URL=postgresql://... runs the same suite against PostgreSQL
    "DATABASE_URL": os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(_tmp / 'test.db').as_posix()}",
    "ENABLE_BACKGROUND_JOBS": "false",
    "TMS_API_KEY": "tms_fake_key",
    "OPS_TOKEN": "test-ops-token",
    "ANTHROPIC_API_KEY": "",
    "LLM_PROVIDER": "none",
    "AUTO_CONTACT_NEW_NDRS": "true",
    "SECRET_KEY": "test-secret",
})

import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import close_all_sessions  # noqa: E402

from app.agents import llm  # noqa: E402
from app.database.session import Base, create_schema_for_tests, engine  # noqa: E402
from app.integrations.tms.client import RateLimiter  # noqa: E402
from app.integrations.tms.fake import FakeTms  # noqa: E402
from app.services import tenants  # noqa: E402
from app.services.evaluation import load_ndr_events  # noqa: E402

OPS = {"X-Ops-Token": "test-ops-token"}


@pytest.fixture()
def fake():
    """Fresh database + FakeTms seeded with the first 120 NDR events from the dataset."""
    close_all_sessions()  # PostgreSQL: an open test session would block DROP TABLE
    Base.metadata.drop_all(engine)
    with engine.begin() as c:  # keep the migration stamp consistent with create_all
        c.execute(text("DROP TABLE IF EXISTS alembic_version"))
    create_schema_for_tests()
    from app.services import actions
    actions._pin_cache.clear()
    f = FakeTms(load_ndr_events()[:120], api_key="tms_fake_key")
    tenants.set_transport(f.transport(), limiter=RateLimiter(100_000), backoff_base=0.0)
    llm.set_provider(None)
    yield f
    tenants.set_transport(None)
    llm.reset_provider()
    close_all_sessions()


@pytest.fixture()
def api(fake):
    from fastapi.testclient import TestClient

    from app.main import app
    with TestClient(app) as c:
        yield c
