"""Persist versioned Studio settings for each project."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006_project_configs"
down_revision = "0005_asset_reviews"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_configs",
        sa.Column(
            "project_id",
            sa.String(36),
            sa.ForeignKey("core.projects.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("config", postgresql.JSONB, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("revision >= 1", name="project_config_revision_positive"),
        sa.CheckConstraint("jsonb_typeof(config) = 'object'", name="project_config_json_object"),
        schema="core",
    )


def downgrade() -> None:
    op.drop_table("project_configs", schema="core")
