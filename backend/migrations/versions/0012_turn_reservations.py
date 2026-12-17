"""Record turn reservations without a precomputed token estimate."""

import sqlalchemy as sa
from alembic import op

revision = "0012_turn_reservations"
down_revision = "0011_creative_knowledge"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "budget_reservations",
        "context_tokens",
        existing_type=sa.Integer(),
        nullable=True,
        schema="intelligence",
    )


def downgrade() -> None:
    op.alter_column(
        "budget_reservations",
        "context_tokens",
        existing_type=sa.Integer(),
        nullable=False,
        schema="intelligence",
    )
