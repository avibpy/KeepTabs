"""Private workspace, OIDC transactions and server-side sessions."""

from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    sql = Path(__file__).with_name("0001_identity_workspace.sql").read_text()
    op.get_bind().exec_driver_sql(sql)


def downgrade() -> None:
    raise RuntimeError("Identity/audit deletion requires an explicitly reviewed recovery procedure")
