"""Persist the audiovisual resource catalog and frozen snapshot references."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002_registry"
down_revision = "0001_projects_production"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "licenses",
        sa.Column("ref", sa.String(160), primary_key=True),
        sa.Column("authorized", sa.Boolean(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        schema="registry",
    )
    op.create_table(
        "resource_versions",
        sa.Column("resource_id", sa.String(128), primary_key=True),
        sa.Column("version", sa.String(128), primary_key=True),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column(
            "license_ref", sa.String(160), sa.ForeignKey("registry.licenses.ref"), nullable=False
        ),
        sa.Column("search_text", sa.Text(), nullable=False),
        sa.Column(
            "search_vector",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('simple'::regconfig, search_text)", persisted=True),
        ),
        sa.Column("manifest", postgresql.JSONB(), nullable=False),
        sa.CheckConstraint(
            "status IN ('DRAFT','VALIDATING','APPROVED','DEPRECATED','REJECTED')",
            name="resource_versions_status",
        ),
        schema="registry",
    )
    op.create_index(
        "resource_versions_search_idx",
        "resource_versions",
        ["search_vector"],
        schema="registry",
        postgresql_using="gin",
    )
    op.create_index(
        "resource_versions_manifest_idx",
        "resource_versions",
        ["manifest"],
        schema="registry",
        postgresql_using="gin",
    )
    op.create_index(
        "resource_versions_kind_status_idx",
        "resource_versions",
        ["kind", "status"],
        schema="registry",
    )
    op.execute("""
        CREATE FUNCTION registry.guard_published_resource() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $body$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'Published resource versions are immutable';
            END IF;
            IF NEW.manifest IS DISTINCT FROM OLD.manifest
                OR NEW.resource_id IS DISTINCT FROM OLD.resource_id
                OR NEW.version IS DISTINCT FROM OLD.version
                OR NEW.kind IS DISTINCT FROM OLD.kind
                OR NEW.license_ref IS DISTINCT FROM OLD.license_ref
                OR NEW.search_text IS DISTINCT FROM OLD.search_text THEN
                RAISE EXCEPTION 'Published resource versions are immutable';
            END IF;
            RETURN NEW;
        END
        $body$
    """)
    op.execute("""
        CREATE TRIGGER guard_published_resource BEFORE UPDATE OR DELETE ON registry.resource_versions
        FOR EACH ROW EXECUTE FUNCTION registry.guard_published_resource()
    """)
    op.execute("""
        DO $body$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM pg_opclass AS classes JOIN pg_namespace AS namespaces
                    ON namespaces.oid = classes.opcnamespace
                WHERE classes.opcname = 'gin_trgm_ops' AND namespaces.nspname = 'public'
            ) THEN
                CREATE INDEX resource_versions_trgm_idx ON registry.resource_versions
                    USING gin (search_text public.gin_trgm_ops);
            END IF;
        END
        $body$
    """)
    op.create_table(
        "snapshots",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False),
        schema="registry",
    )
    op.execute("""
        CREATE FUNCTION registry.guard_frozen_snapshot() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $body$
        BEGIN
            RAISE EXCEPTION 'Registry snapshots are immutable';
        END
        $body$
    """)
    op.execute("""
        CREATE TRIGGER guard_frozen_snapshot BEFORE UPDATE OR DELETE ON registry.snapshots
        FOR EACH ROW EXECUTE FUNCTION registry.guard_frozen_snapshot()
    """)
    op.create_table(
        "asset_requests",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column(
            "production_id",
            sa.String(36),
            sa.ForeignKey("production.productions.id"),
            nullable=False,
        ),
        sa.Column("document", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "status IN ('REQUESTED','IN_REVIEW','APPROVED','REJECTED','PUBLISHED')",
            name="asset_requests_status",
        ),
        schema="registry",
    )
    op.create_index(
        "asset_requests_production_idx", "asset_requests", ["production_id"], schema="registry"
    )


def downgrade() -> None:
    op.drop_table("asset_requests", schema="registry")
    op.drop_table("snapshots", schema="registry")
    op.drop_table("resource_versions", schema="registry")
    op.drop_table("licenses", schema="registry")
    op.execute("DROP FUNCTION registry.guard_frozen_snapshot()")
    op.execute("DROP FUNCTION registry.guard_published_resource()")
