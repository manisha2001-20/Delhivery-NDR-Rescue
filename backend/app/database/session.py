from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


def _make_engine(url: str):
    if url.startswith("postgres://"):  # Render-style URL
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    kwargs: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _pragmas(dbapi_conn, _):  # pragma: no cover - driver hook
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()
    return engine


engine = _make_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def configure_engine(url: str) -> None:
    """Used by tests to point the app at a throwaway database."""
    global engine
    engine = _make_engine(url)
    SessionLocal.configure(bind=engine)


BACKEND_DIR = Path(__file__).resolve().parents[2]
MIGRATION_LOCK_ID = 7240019  # pg advisory lock: only one instance migrates at a time


def init_db() -> None:
    """Bring the schema to the latest Alembic revision (SQLite and PostgreSQL alike).

    A database created without migrations (tables present, no alembic_version) is stamped at the
    revision it matches and then upgraded, so existing data is kept.
    """
    from alembic import command
    from alembic.config import Config

    from app.models import entities  # noqa: F401  (register tables)

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    with engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": MIGRATION_LOCK_ID})
        cfg.attributes["connection"] = conn
        tables = set(inspect(conn).get_table_names())
        if "tenants" in tables and "alembic_version" not in tables:
            # created by create_all: already current if it matches the models, else the first release
            from alembic.autogenerate import compare_metadata
            from alembic.migration import MigrationContext
            current = not compare_metadata(MigrationContext.configure(conn), Base.metadata)
            command.stamp(cfg, "head" if current else "0001")
        command.upgrade(cfg, "head")


def create_schema_for_tests() -> None:
    from app.models import entities  # noqa: F401

    Base.metadata.create_all(bind=engine)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
