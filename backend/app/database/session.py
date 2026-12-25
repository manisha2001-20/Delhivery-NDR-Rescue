from __future__ import annotations

from collections.abc import Iterator
from ipaddress import ip_address
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


def sslmode_for(url: str) -> str | None:
    """Over the public internet the connection must be encrypted, or the database's password and every record can be read on
    the way. What the URL or DATABASE_SSLMODE says comes first."""
    u = make_url(url)
    if not u.drivername.startswith("postgres") or "sslmode" in u.query:
        return None
    if get_settings().database_sslmode:
        return get_settings().database_sslmode
    host = u.host or ""
    try:
        public = ip_address(host).is_global
    except ValueError:
        public = "." in host
    return "require" if public else None


def _make_engine(url: str):
    if url.startswith("postgres://"):  # Render-style URL
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    kwargs: dict = {"pool_pre_ping": True, "hide_parameters": True}  # an SQL error in the log must not quote a customer
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    elif mode := sslmode_for(url):
        kwargs["connect_args"] = {"sslmode": mode}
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
    if not get_settings().run_migrations:
        from alembic.script import ScriptDirectory
        with engine.connect() as conn:
            at, head = conn.execute(text("SELECT version_num FROM alembic_version")).scalar(), ScriptDirectory.from_config(cfg).get_current_head()
        if at != head:
            raise RuntimeError(f"The database is at migration {at}, this version needs {head}: run scripts/migrate.py as the owner")
        return
    with engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            conn.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": MIGRATION_LOCK_ID})
        cfg.attributes["connection"] = conn
        tables = set(inspect(conn).get_table_names())
        if "tenants" in tables and "alembic_version" not in tables:
            # created by create_all: the tables are current if they match the models (0004 adds only triggers, which the models
            # do not know, so it still runs), else the first release
            from alembic.autogenerate import compare_metadata
            from alembic.migration import MigrationContext
            current = not compare_metadata(MigrationContext.configure(conn), Base.metadata)
            command.stamp(cfg, "0003" if current else "0001")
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
