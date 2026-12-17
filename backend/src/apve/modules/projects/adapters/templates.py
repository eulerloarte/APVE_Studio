from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    and_,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from ..application.templates import (
    ProjectTemplateUpdate,
    ProjectTemplateView,
    ProjectTemplateWrite,
    TemplateConflict,
    TemplateMissing,
)
from .persistence import projects

project_templates = Table(
    "project_templates",
    projects.metadata,
    Column("id", String(36), primary_key=True),
    Column(
        "project_id", String(36), ForeignKey("core.projects.id", ondelete="CASCADE"), nullable=False
    ),
    Column("revision", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("revision > 0", name="project_template_revision_positive"),
    schema="core",
)
project_template_versions = Table(
    "project_template_versions",
    projects.metadata,
    Column(
        "template_id",
        String(36),
        ForeignKey("core.project_templates.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("revision", Integer, primary_key=True),
    Column("name", String(160), nullable=False),
    Column("plan", JSONB, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("revision > 0", name="project_template_version_revision_positive"),
    schema="core",
)
Index("project_template_project_idx", project_templates.c.project_id)


class ProjectTemplateStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def _require_project(
        self, connection: AsyncConnection, project_id: str, *, lock: bool = False
    ) -> None:
        query = select(projects.c.id).where(projects.c.id == project_id)
        if lock:
            query = query.with_for_update(read=True, key_share=True)
        if await connection.scalar(query) is None:
            raise TemplateMissing("El proyecto no existe")

    async def _write_version(
        self,
        connection: AsyncConnection,
        identifier: str,
        revision: int,
        value: ProjectTemplateWrite,
        saved_at: datetime,
    ) -> None:
        plan = value.plan.wire()
        plan.pop("planVersion", None)
        await connection.execute(
            insert(project_template_versions).values(
                template_id=identifier,
                revision=revision,
                name=value.name,
                plan=plan,
                updated_at=saved_at,
            )
        )

    @staticmethod
    def _view_query(project_id: str, revision: int | None = None):
        template = project_templates.c
        version = project_template_versions.c
        return (
            select(
                template.id,
                template.project_id,
                template.created_at,
                version.revision,
                version.name,
                version.plan,
                version.updated_at,
            )
            .join(
                project_template_versions,
                and_(
                    version.template_id == template.id,
                    version.revision == (template.revision if revision is None else revision),
                ),
            )
            .where(template.project_id == project_id)
        )

    async def _get(
        self,
        connection: AsyncConnection,
        project_id: str,
        identifier: str,
        revision: int | None = None,
    ) -> ProjectTemplateView:
        result = await connection.execute(
            self._view_query(project_id, revision).where(project_templates.c.id == identifier)
        )
        row = result.mappings().one_or_none()
        if row is None:
            raise TemplateMissing("La plantilla o revisión no existe en el proyecto")
        return ProjectTemplateView.model_validate(row)

    async def create(self, project_id: str, value: ProjectTemplateWrite) -> ProjectTemplateView:
        now, identifier = datetime.now(UTC), str(uuid4())
        async with self.engine.begin() as connection:
            await self._require_project(connection, project_id, lock=True)
            await connection.execute(
                insert(project_templates).values(
                    id=identifier, project_id=project_id, revision=1, created_at=now
                )
            )
            await self._write_version(connection, identifier, 1, value, now)
            return await self._get(connection, project_id, identifier)

    async def list(self, project_id: str, limit: int, offset: int) -> list[ProjectTemplateView]:
        async with self.engine.connect() as connection:
            await self._require_project(connection, project_id)
            result = await connection.execute(
                self._view_query(project_id)
                .order_by(
                    project_template_versions.c.updated_at.desc(),
                    project_templates.c.id,
                )
                .limit(limit)
                .offset(offset)
            )
            return [ProjectTemplateView.model_validate(row) for row in result.mappings()]

    async def get(
        self, project_id: str, identifier: str, revision: int | None = None
    ) -> ProjectTemplateView:
        async with self.engine.connect() as connection:
            return await self._get(connection, project_id, identifier, revision)

    async def update(
        self, project_id: str, identifier: str, value: ProjectTemplateUpdate
    ) -> ProjectTemplateView:
        async with self.engine.begin() as connection:
            stored_revision = await connection.scalar(
                select(project_templates.c.revision)
                .where(
                    project_templates.c.id == identifier,
                    project_templates.c.project_id == project_id,
                )
                .with_for_update()
            )
            if stored_revision is None:
                raise TemplateMissing("La plantilla no existe en el proyecto")
            if stored_revision != value.expected_revision:
                raise TemplateConflict("La plantilla se modificó. Carga su revisión vigente.")
            revision = value.expected_revision + 1
            await self._write_version(connection, identifier, revision, value, datetime.now(UTC))
            await connection.execute(
                update(project_templates)
                .where(project_templates.c.id == identifier)
                .values(revision=revision)
            )
            return await self._get(connection, project_id, identifier)
