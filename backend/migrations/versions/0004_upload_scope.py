"""Scope uploaded media to the corresponding project."""

import sqlalchemy as sa
from alembic import op

revision = "0004_upload_scope"
down_revision = "0003_intelligence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("artifacts", sa.Column("project_id", sa.String(length=36)), schema="media")
    op.create_foreign_key(
        "fk_upload_project",
        "artifacts",
        "projects",
        ["project_id"],
        ["id"],
        source_schema="media",
        referent_schema="core",
    )
    op.create_index("ix_media_artifacts_project_id", "artifacts", ["project_id"], schema="media")


def downgrade() -> None:
    op.drop_index("ix_media_artifacts_project_id", table_name="artifacts", schema="media")
    op.drop_constraint("fk_upload_project", "artifacts", schema="media", type_="foreignkey")
    op.drop_column("artifacts", "project_id", schema="media")
