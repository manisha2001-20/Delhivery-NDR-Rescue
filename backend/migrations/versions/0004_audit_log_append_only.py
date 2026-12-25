"""the audit log can only be added to

Triggers, no change to a table or a row. They bind every user of the database, the owner of the tables too: before, only the
restricted user ndr_app was kept from changing entries, and only once the server uses it. The owner can still remove the triggers
(`downgrade`), so this protects against the app, a stolen app login and a slip of the hand, not against the owner on purpose.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-25
"""
from alembic import op

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None

MESSAGE = "the audit log is only ever added to"


def _drop() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS audit_log_rows ON audit_log")
        op.execute("DROP TRIGGER IF EXISTS audit_log_all ON audit_log")
        op.execute("DROP FUNCTION IF EXISTS audit_log_refuse()")
    else:
        op.execute("DROP TRIGGER IF EXISTS audit_log_update")
        op.execute("DROP TRIGGER IF EXISTS audit_log_delete")


def upgrade() -> None:
    _drop()
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f"CREATE FUNCTION audit_log_refuse() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION '{MESSAGE}'; END $$")
        op.execute("CREATE TRIGGER audit_log_rows BEFORE UPDATE OR DELETE ON audit_log FOR EACH ROW EXECUTE FUNCTION audit_log_refuse()")
        op.execute("CREATE TRIGGER audit_log_all BEFORE TRUNCATE ON audit_log FOR EACH STATEMENT EXECUTE FUNCTION audit_log_refuse()")
    else:
        for what in ("update", "delete"):
            op.execute(f"CREATE TRIGGER audit_log_{what} BEFORE {what.upper()} ON audit_log BEGIN SELECT RAISE(ABORT, '{MESSAGE}'); END")


def downgrade() -> None:
    _drop()
