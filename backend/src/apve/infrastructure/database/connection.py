from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine


def verified_url(value: str, role: str) -> str:
    url = make_url(value)
    if url.drivername not in {"postgresql", "postgresql+psycopg"}:
        raise ValueError("APVE requires PostgreSQL using psycopg")
    if url.database != "apve" or url.username != role or not url.host:
        raise ValueError(f"APVE requires database apve and the {role} login role")
    if set(url.query) - {"sslmode", "sslrootcert", "sslcert", "sslkey", "connect_timeout"}:
        raise ValueError("Unsupported PostgreSQL connection options")
    return url.set(drivername="postgresql+psycopg").render_as_string(hide_password=False)


def runtime_engine(value: str) -> AsyncEngine:
    return create_async_engine(
        verified_url(value, "apve_app"),
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        hide_parameters=True,
        connect_args={"options": "-c timezone=UTC -c application_name=apve-api"},
    )


async def verify_runtime(engine: AsyncEngine) -> None:
    async with engine.connect() as connection:
        identity = (
            await connection.execute(
                text(
                    "SELECT current_database(), current_user, "
                    "has_schema_privilege(current_user, 'production', 'CREATE')"
                )
            )
        ).one()
        if tuple(identity) != ("apve", "apve_app", False):
            raise RuntimeError("Unexpected runtime PostgreSQL identity or privileges")
