"""Journey state, idempotency key, and the citizen's browser acceptance flag."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_journey_state"
down_revision: str | None = "0002_service_registry"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "journeys",
        sa.Column("state", sa.String(32), nullable=False, server_default="draft"),
    )
    op.add_column("journeys", sa.Column("submitted_payload_hash", sa.String(64)))
    op.add_column("journeys", sa.Column("idempotency_key", sa.String(64)))
    op.add_column("journeys", sa.Column("submission_reference", sa.String(120)))
    op.add_column(
        "journeys",
        sa.Column("browser_accepted", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index(
        "ux_journeys_user_idempotency",
        "journeys",
        ["user_id", "idempotency_key"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ux_journeys_user_idempotency", table_name="journeys")
    with op.batch_alter_table("journeys") as batch:
        batch.drop_column("browser_accepted")
        batch.drop_column("submission_reference")
        batch.drop_column("idempotency_key")
        batch.drop_column("submitted_payload_hash")
        batch.drop_column("state")
