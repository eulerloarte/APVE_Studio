"""Version project-scoped creative knowledge in the Registry."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0011_creative_knowledge"
down_revision = "0010_creative_brains"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "knowledge_versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("document", JSONB(), nullable=False),
        sa.UniqueConstraint("id", "content_hash", name="knowledge_unique_content"),
        sa.CheckConstraint("version > 0", name="knowledge_positive_version"),
        sa.CheckConstraint(
            "status IN ('CANDIDATE','VALIDATED','APPROVED','DEPRECATED','REJECTED','REVOKED')",
            name="knowledge_status",
        ),
        schema="registry",
    )
    op.create_index(
        "knowledge_project_status",
        "knowledge_versions",
        ["project_id", "status"],
        schema="registry",
    )
    op.create_table(
        "knowledge_reviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("sequence", sa.Integer(), primary_key=True),
        sa.Column("actor", sa.String(200), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["id", "version"],
            ["registry.knowledge_versions.id", "registry.knowledge_versions.version"],
        ),
        schema="registry",
    )


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM registry.knowledge_versions LIMIT 1")).scalar():
        raise RuntimeError("Creative knowledge history requires explicit archival before downgrade")
    op.drop_table("knowledge_reviews", schema="registry")
    op.drop_table("knowledge_versions", schema="registry")
