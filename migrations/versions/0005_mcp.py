"""Fixed MCP connections, exact-version disclosure and private proposals."""

from pathlib import Path

from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    op.get_bind().exec_driver_sql(Path(__file__).with_suffix(".sql").read_text())


def downgrade() -> None:
    raise RuntimeError("MCP attribution must not be discarded by an automatic downgrade")
