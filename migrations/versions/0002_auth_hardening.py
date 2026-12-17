"""Focused Slice 1 review corrections and bounded IdP sign-in freshness."""

from pathlib import Path

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.get_bind().exec_driver_sql(Path(__file__).with_suffix(".sql").read_text())


def downgrade() -> None:
    raise RuntimeError("Authentication hardening is not downgraded automatically")
