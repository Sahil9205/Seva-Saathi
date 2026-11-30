"""Browser profile rows. There is no cookie column."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_browser_sessions"
down_revision: str | None = "0005_jobs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "browser_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("journey_id", sa.Uuid(), sa.ForeignKey("journeys.id"), nullable=False),
        sa.Column("origin", sa.String(300), nullable=False),
        sa.Column("closed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_browser_sessions_user_id", "browser_sessions", ["user_id"])
    op.create_index("ix_browser_sessions_journey_id", "browser_sessions", ["journey_id"])
    _protect_rows()


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS browser_sessions_owner ON browser_sessions")
    op.drop_index("ix_browser_sessions_journey_id", table_name="browser_sessions")
    op.drop_index("ix_browser_sessions_user_id", table_name="browser_sessions")
    op.drop_table("browser_sessions")


def _protect_rows() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("ALTER TABLE browser_sessions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE browser_sessions FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY browser_sessions_owner ON browser_sessions
        USING (user_id = NULLIF(current_setting('seva.user_id', true), '')::uuid)
        WITH CHECK (user_id = NULLIF(current_setting('seva.user_id', true), '')::uuid)
        """
    )
