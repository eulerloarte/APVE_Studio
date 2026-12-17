"""Expand Production with versioned assisted work units."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0009_creative_work_units"
down_revision = "0008_creative_narratives"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "creative_work_units",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("revision", sa.Integer(), primary_key=True),
        sa.Column("production_id", sa.String(36), nullable=False),
        sa.Column("job_id", sa.String(36), unique=True),
        sa.Column("document", JSONB(), nullable=False),
        sa.Column("value", JSONB()),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("revision >= 1", name="creative_work_unit_revision_positive"),
        sa.ForeignKeyConstraint(
            ["production_id"],
            ["production.productions.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["job_id"], ["production.jobs.id"], ondelete="SET NULL"),
        schema="production",
    )
    op.create_index(
        "ix_creative_work_units_production_id",
        "creative_work_units",
        ["production_id"],
        schema="production",
    )


def downgrade() -> None:
    connection = op.get_bind()
    if connection.execute(sa.text("SELECT 1 FROM production.creative_work_units LIMIT 1")).scalar():
        raise RuntimeError("Creative work unit history requires an explicit migration")
    op.drop_table("creative_work_units", schema="production")
