"""Document hashes. Bytes are not stored. A matched row cannot be edited."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_documents"
down_revision: str | None = "0003_journey_state"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("journeys", sa.Column("applicant_name", sa.String(120)))
    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("journey_id", sa.Uuid(), sa.ForeignKey("journeys.id"), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("media_type", sa.String(32), nullable=False),
        sa.Column("subject_matched", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_documents_user_id", "documents", ["user_id"])
    op.create_index("ix_documents_journey_id", "documents", ["journey_id"])
    _protect_matched_documents()


def downgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS documents_no_edit_after_match")
        op.execute("DROP TRIGGER IF EXISTS documents_no_delete_after_match")
    if dialect == "postgresql":
        op.execute("DROP POLICY IF EXISTS documents_owner ON documents")
        op.execute("DROP TRIGGER IF EXISTS documents_no_edit_after_match ON documents")
        op.execute("DROP FUNCTION IF EXISTS seva_reject_matched_document_edit()")
    op.drop_index("ix_documents_journey_id", table_name="documents")
    op.drop_index("ix_documents_user_id", table_name="documents")
    op.drop_table("documents")
    with op.batch_alter_table("journeys") as batch:
        batch.drop_column("applicant_name")


def _protect_matched_documents() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute(
            """
            CREATE TRIGGER documents_no_edit_after_match
            BEFORE UPDATE ON documents
            FOR EACH ROW
            WHEN OLD.subject_matched = 1
            BEGIN
                SELECT RAISE(ABORT, 'matched documents are immutable');
            END
            """
        )
        op.execute(
            """
            CREATE TRIGGER documents_no_delete_after_match
            BEFORE DELETE ON documents
            FOR EACH ROW
            WHEN OLD.subject_matched = 1
            BEGIN
                SELECT RAISE(ABORT, 'matched documents are immutable');
            END
            """
        )
        return
    if dialect != "postgresql":
        return
    op.execute(
        """
        CREATE OR REPLACE FUNCTION seva_reject_matched_document_edit()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF OLD.subject_matched THEN
                RAISE EXCEPTION 'matched documents are immutable';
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
        CREATE TRIGGER documents_no_edit_after_match
        BEFORE UPDATE OR DELETE ON documents
        FOR EACH ROW
        EXECUTE FUNCTION seva_reject_matched_document_edit()
        """
    )
    op.execute("ALTER TABLE documents ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE documents FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY documents_owner ON documents
        USING (user_id = NULLIF(current_setting('seva.user_id', true), '')::uuid)
        WITH CHECK (user_id = NULLIF(current_setting('seva.user_id', true), '')::uuid)
        """
    )
