"""Persist deterministic documentation revisions alongside creative checkpoints."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0010_creative_brains"
down_revision = "0009_creative_work_units"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "creative_brains",
        sa.Column("production_id", sa.String(36), primary_key=True),
        sa.Column("plan_version", sa.Integer(), primary_key=True),
        sa.Column("revision", sa.Integer(), primary_key=True),
        sa.Column("checkpoint", sa.String(36), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("markdown", sa.Text(), nullable=False),
        sa.Column("execution", JSONB()),
        sa.ForeignKeyConstraint(
            ["production_id"], ["production.productions.id"], ondelete="CASCADE"
        ),
        schema="production",
    )


def downgrade() -> None:
    connection = op.get_bind()
    if connection.execute(sa.text("SELECT 1 FROM production.creative_brains LIMIT 1")).scalar():
        raise RuntimeError("Creative Brain history requires an explicit migration")
    op.drop_table("creative_brains", schema="production")
