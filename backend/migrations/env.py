"""Alembic environment: uses the app's engine (DATABASE_URL), so SQLite and PostgreSQL share one path."""
from alembic import context

from app.database.session import Base, engine
from app.models import entities  # noqa: F401  (register tables)

target_metadata = Base.metadata


def run_migrations_online() -> None:
    connectable = context.config.attributes.get("connection")
    if connectable is not None:
        _run(connectable)
        return
    with engine.connect() as connection:
        _run(connection)


def _run(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata,
                      render_as_batch=connection.dialect.name == "sqlite", compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


run_migrations_online()
