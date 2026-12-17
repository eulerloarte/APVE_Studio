import os

from alembic import context
from sqlalchemy import ForeignKeyConstraint, create_engine, text
from sqlalchemy.pool import NullPool

from apve.infrastructure.database.connection import verified_url
from apve.modules.production.adapters.tables import metadata, productions
from apve.modules.projects.adapters.persistence import project_configs
from apve.modules.projects.public import project_template_versions, project_templates
from apve.modules.registry.adapters.persistence import metadata as registry_metadata
from apve.modules.registry.adapters.persistence import requests

requests.append_constraint(ForeignKeyConstraint([requests.c.production_id], [productions.c.id]))
project_configs.to_metadata(metadata)
project_templates.to_metadata(metadata)
project_template_versions.to_metadata(metadata)


def migrate() -> None:
    if context.is_offline_mode():
        raise RuntimeError("An inspected live APVE target is required to verify migration safety")
    expected_identity = os.environ["APVE_POSTGRES_SYSTEM_ID"]
    url = verified_url(os.environ["MIGRATION_DATABASE_URL"], "apve_migrator")
    engine = create_engine(url, poolclass=NullPool)
    try:
        with engine.connect() as connection:
            with connection.begin():
                identity = connection.execute(text(
                    "SELECT current_database(), current_user, system_identifier::text "
                    "FROM pg_catalog.pg_control_system()"
                )).one()
                if tuple(identity) != ("apve", "apve_migrator", expected_identity):
                    raise RuntimeError("The migration target differs from the inspected APVE instance")
                context.configure(connection=connection, target_metadata=[metadata, registry_metadata],
                                  version_table_schema="production", include_schemas=True)
                with context.begin_transaction():
                    context.run_migrations()
    finally:
        engine.dispose()


migrate()
