"""Versioned service definitions. A verified row cannot be edited or deleted."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_service_registry"
down_revision: str | None = "0001_accounts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "service_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("service_id", sa.String(64), nullable=False),
        sa.Column("version", sa.String(32), nullable=False),
        sa.Column("display_name", sa.String(160), nullable=False),
        sa.Column("jurisdiction", sa.String(80), nullable=False),
        sa.Column("source_ref", sa.String(120), nullable=False),
        sa.Column("fee_inr", sa.Integer(), nullable=False),
        sa.Column("verification_status", sa.String(32), nullable=False),
        sa.Column("verified_on", sa.Date()),
        sa.Column("max_age_days", sa.Integer(), nullable=False),
        sa.Column("connector_id", sa.String(80), nullable=False),
        sa.Column("connector_kind", sa.String(32), nullable=False),
        sa.Column("destination_origin", sa.String(300), nullable=False),
        sa.Column("official_api_supported", sa.Boolean(), nullable=False),
        sa.Column("browser_permitted", sa.Boolean(), nullable=False),
        sa.Column("handoff_pinned", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_service_versions_service_id", "service_versions", ["service_id"])
    op.create_index(
        "uq_service_versions_service_id_version",
        "service_versions",
        ["service_id", "version"],
        unique=True,
    )
    _protect_verified_rows()


def downgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS service_versions_no_edit_after_verify")
        op.execute("DROP TRIGGER IF EXISTS service_versions_no_delete_after_verify")
    if dialect == "postgresql":
        op.execute(
            "DROP TRIGGER IF EXISTS service_versions_no_edit_after_verify ON service_versions"
        )
        op.execute("DROP FUNCTION IF EXISTS seva_reject_verified_service_edit()")
    op.drop_index("uq_service_versions_service_id_version", table_name="service_versions")
    op.drop_index("ix_service_versions_service_id", table_name="service_versions")
    op.drop_table("service_versions")


def _protect_verified_rows() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute(
            """
            CREATE TRIGGER service_versions_no_edit_after_verify
            BEFORE UPDATE ON service_versions
            FOR EACH ROW
            WHEN OLD.verification_status = 'verified'
            BEGIN
                SELECT RAISE(ABORT, 'verified service versions are immutable');
            END
            """
        )
        op.execute(
            """
            CREATE TRIGGER service_versions_no_delete_after_verify
            BEFORE DELETE ON service_versions
            FOR EACH ROW
            WHEN OLD.verification_status = 'verified'
            BEGIN
                SELECT RAISE(ABORT, 'verified service versions are immutable');
            END
            """
        )
        return
    if dialect != "postgresql":
        return
    op.execute(
        """
        CREATE OR REPLACE FUNCTION seva_reject_verified_service_edit()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF OLD.verification_status = 'verified' THEN
                RAISE EXCEPTION 'verified service versions are immutable';
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER service_versions_no_edit_after_verify
        BEFORE UPDATE OR DELETE ON service_versions
        FOR EACH ROW
        EXECUTE FUNCTION seva_reject_verified_service_edit()
        """
    )
