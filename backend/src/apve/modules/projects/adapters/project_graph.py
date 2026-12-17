from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from ..application.config import ProjectConflict

_DELETIONS = (
    """DELETE FROM intelligence.budget_reservations WHERE production_id IN (
           SELECT id FROM production.productions WHERE project_id = :project_id)""",
    """DELETE FROM intelligence.budget_limits WHERE production_id IN (
           SELECT id FROM production.productions WHERE project_id = :project_id)""",
    """DELETE FROM registry.asset_reviews WHERE request_id IN (
           SELECT request.id FROM registry.asset_requests AS request
           JOIN production.productions AS production ON production.id = request.production_id
           WHERE production.project_id = :project_id)""",
    """DELETE FROM registry.asset_requests WHERE production_id IN (
           SELECT id FROM production.productions WHERE project_id = :project_id)""",
    """DELETE FROM media.artifacts WHERE project_id = :project_id OR production_id IN (
           SELECT id FROM production.productions WHERE project_id = :project_id)""",
    """DELETE FROM production.inbox_messages WHERE split_part(idempotency_key, ':', 1) IN (
           SELECT job.id FROM production.jobs AS job
           JOIN production.productions AS production ON production.id = job.production_id
           WHERE production.project_id = :project_id)""",
    """DELETE FROM production.outbox_events WHERE job_id IN (
           SELECT job.id FROM production.jobs AS job
           JOIN production.productions AS production ON production.id = job.production_id
           WHERE production.project_id = :project_id)""",
    """DELETE FROM production.jobs WHERE production_id IN (
           SELECT id FROM production.productions WHERE project_id = :project_id)""",
    """DELETE FROM production.state_events WHERE production_id IN (
           SELECT id FROM production.productions WHERE project_id = :project_id)""",
    """DELETE FROM production.plan_versions WHERE production_id IN (
           SELECT id FROM production.productions WHERE project_id = :project_id)""",
    "DELETE FROM production.productions WHERE project_id = :project_id",
)


async def delete_project_graph(connection: AsyncConnection, project_id: str) -> None:
    parameters = {"project_id": project_id}
    # The outbox relay can lock its row before the production on publish exhaustion.
    await connection.execute(
        text("""SELECT event.id FROM production.outbox_events AS event
                JOIN production.jobs AS job ON job.id = event.job_id
                JOIN production.productions AS production ON production.id = job.production_id
                WHERE production.project_id = :project_id ORDER BY event.id FOR UPDATE OF event"""),
        parameters,
    )
    await connection.execute(
        text("""SELECT id FROM production.productions WHERE project_id = :project_id
                ORDER BY id FOR UPDATE"""),
        parameters,
    )
    active = await connection.scalar(
        text("""SELECT 1 FROM production.jobs AS job
                JOIN production.productions AS production ON production.id = job.production_id
                WHERE production.project_id = :project_id AND job.status IN ('PENDING', 'LEASED')
                LIMIT 1"""),
        parameters,
    )
    if active is not None:
        raise ProjectConflict(
            "El proyecto tiene producciones activas. Cancélalas antes de eliminarlo."
        )
    for statement in _DELETIONS:
        await connection.execute(text(statement), parameters)
