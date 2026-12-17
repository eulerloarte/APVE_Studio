"""Reserve creative calls transactionally per production and retain usage telemetry."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003_intelligence"
down_revision = "0002_registry"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "budget_limits",
        sa.Column(
            "production_id",
            sa.String(36),
            sa.ForeignKey("production.productions.id"),
            primary_key=True,
        ),
        sa.Column("limits", postgresql.JSONB(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        schema="intelligence",
    )
    op.create_table(
        "budget_reservations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "production_id",
            sa.String(36),
            sa.ForeignKey("intelligence.budget_limits.production_id"),
            nullable=False,
        ),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("production.jobs.id"), nullable=False),
        sa.Column("fencing_token", sa.Integer(), nullable=False),
        sa.Column("operation", sa.String(16), nullable=False),
        sa.Column("context_tokens", sa.Integer(), nullable=False),
        sa.Column("candidate_count", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("reported_tokens", sa.Integer()),
        sa.Column("report", postgresql.JSONB()),
        sa.CheckConstraint(
            "operation IN ('plan','repair','review')", name="budget_operation_check"
        ),
        sa.CheckConstraint(
            "status IN ('reserved','succeeded','failed','auth','quota','cancelled')",
            name="budget_status_check",
        ),
        sa.CheckConstraint(
            "fencing_token >= 1 AND context_tokens >= 1 AND candidate_count >= 0 AND (reported_tokens IS NULL OR reported_tokens >= 0)",
            name="budget_range_check",
        ),
        schema="intelligence",
    )
    op.create_index(
        "budget_reservations_production_idx",
        "budget_reservations",
        ["production_id"],
        schema="intelligence",
    )


def downgrade() -> None:
    op.drop_table("budget_reservations", schema="intelligence")
    op.drop_table("budget_limits", schema="intelligence")
