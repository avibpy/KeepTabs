"""Durable private inbox, immutable versions and metadata-only audit."""

from pathlib import Path

from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.get_bind().exec_driver_sql(Path(__file__).with_suffix(".sql").read_text())


def downgrade() -> None:
    raise RuntimeError("Content erasure requires the authorized purge operation, not a downgrade")
