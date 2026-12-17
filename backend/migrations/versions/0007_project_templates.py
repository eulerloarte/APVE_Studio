"""Store editable Studio project templates as immutable revisions."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007_project_templates"
down_revision = "0006_project_configs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_templates",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(36),
            sa.ForeignKey("core.projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("revision > 0", name="project_template_revision_positive"),
        schema="core",
    )
    op.create_index(
        "project_template_project_idx", "project_templates", ["project_id"], schema="core"
    )
    op.create_table(
        "project_template_versions",
        sa.Column(
            "template_id",
            sa.String(36),
            sa.ForeignKey("core.project_templates.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("revision", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("plan", postgresql.JSONB(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("revision > 0", name="project_template_version_revision_positive"),
        schema="core",
    )


def downgrade() -> None:
    op.drop_table("project_template_versions", schema="core")
    op.drop_table("project_templates", schema="core")
