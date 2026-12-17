"""Record the operator's review when resolving a registry request."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005_asset_reviews"
down_revision = "0004_upload_scope"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "asset_reviews",
        sa.Column(
            "request_id",
            sa.String(128),
            sa.ForeignKey("registry.asset_requests.id"),
            primary_key=True,
        ),
        sa.Column("evidence", postgresql.JSONB(), nullable=False),
        sa.Column(
            "approved_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        schema="registry",
    )


def downgrade() -> None:
    op.drop_table("asset_reviews", schema="registry")
