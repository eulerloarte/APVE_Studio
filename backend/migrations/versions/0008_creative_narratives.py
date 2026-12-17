"""Store validated narratives and allow the narrative budget operation."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0008_creative_narratives"
down_revision = "0007_project_templates"
branch_labels = None
depends_on = None


def _operations(operations: str) -> None:
    op.drop_constraint(
        "budget_operation_check", "budget_reservations", schema="intelligence", type_="check"
    )
    op.create_check_constraint(
        "budget_operation_check",
        "budget_reservations",
        f"operation IN ({operations})",
        schema="intelligence",
    )


def upgrade() -> None:
    op.create_table(
        "creative_narratives",
        sa.Column(
            "production_id",
            sa.String(36),
            sa.ForeignKey("production.productions.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("plan_version", sa.Integer(), primary_key=True),
        sa.Column("context_hash", sa.String(64), primary_key=True),
        sa.Column("plan", JSONB(), nullable=False),
        schema="production",
    )
    _operations("'narrative','plan','repair','review'")


def downgrade() -> None:
    connection = op.get_bind()
    if connection.scalar(
        sa.text("""
        SELECT EXISTS (SELECT 1 FROM production.creative_narratives)
            OR EXISTS (SELECT 1 FROM intelligence.budget_reservations WHERE operation='narrative')
    """)
    ):
        raise RuntimeError(
            "Keep this additive revision when rolling back an application with narrative history."
        )
    _operations("'plan','repair','review'")
    op.drop_table("creative_narratives", schema="production")
