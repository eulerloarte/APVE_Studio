from datetime import UTC, datetime
from typing import cast
from uuid import uuid4

from pydantic import BaseModel, Field
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    delete,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from ..application.config import (
    ProjectConfigSnapshot,
    ProjectConfigView,
    ProjectConfigWrite,
    ProjectConflict,
    ProjectMissing,
)
from .project_graph import delete_project_graph

metadata = MetaData()
projects = Table(
    "projects",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("name", String(160), nullable=False),
    Column("description", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    schema="core",
)
project_configs = Table(
    "project_configs",
    metadata,
    Column(
        "project_id",
        String(36),
        ForeignKey("core.projects.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("revision", Integer, nullable=False),
    Column("config", JSONB, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("revision >= 1", name="project_config_revision_positive"),
    CheckConstraint("jsonb_typeof(config) = 'object'", name="project_config_json_object"),
    schema="core",
)


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=4000)


class ProjectView(BaseModel):
    id: str
    name: str
    description: str
    created_at: datetime = Field(serialization_alias="createdAt")


class ProjectStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def create(self, project: ProjectCreate) -> ProjectView:
        name = project.name.strip()
        if not name:
            raise ValueError("Project name cannot contain only whitespace")
        values = dict(
            id=str(uuid4()),
            name=name,
            description=project.description,
            created_at=datetime.now(UTC),
        )
        async with self.engine.begin() as connection:
            await connection.execute(insert(projects).values(**values))
        return ProjectView.model_validate(values)

    async def list(self, limit: int, offset: int) -> list[ProjectView]:
        async with self.engine.connect() as connection:
            result = await connection.execute(
                select(projects)
                .order_by(projects.c.created_at.desc(), projects.c.id)
                .limit(limit)
                .offset(offset)
            )
            return [ProjectView.model_validate(row) for row in result.mappings()]

    async def get(self, identifier: str) -> ProjectView | None:
        async with self.engine.connect() as connection:
            row = (
                (await connection.execute(select(projects).where(projects.c.id == identifier)))
                .mappings()
                .one_or_none()
            )
            return None if row is None else ProjectView.model_validate(row)

    async def _lock_project(self, connection: AsyncConnection, identifier: str) -> None:
        found = await connection.scalar(
            select(projects.c.id).where(projects.c.id == identifier).with_for_update()
        )
        if found is None:
            raise ProjectMissing("El proyecto no existe.")

    async def get_config(self, identifier: str) -> ProjectConfigView:
        async with self.engine.connect() as connection:
            result = await connection.execute(
                select(
                    project_configs.c.revision,
                    project_configs.c.config,
                    project_configs.c.updated_at,
                )
                .select_from(projects.outerjoin(project_configs))
                .where(projects.c.id == identifier)
            )
            row = result.one_or_none()
        if row is None:
            raise ProjectMissing("El proyecto no existe.")
        revision, snapshot, updated_at = row
        if revision is None:
            return ProjectConfigView(
                revision=0, plan=None, draftVoiceProfileId=None, skin=None, updated_at=None
            )
        return self._config_view(revision, snapshot, updated_at)

    @staticmethod
    def _config_view(revision: int, snapshot: object, updated_at: datetime) -> ProjectConfigView:
        wire = dict(cast(dict[str, object], snapshot))
        retired = wire.pop("preferences", None)
        if "draftVoiceProfileId" not in wire and isinstance(retired, dict):
            legacy = cast(dict[str, object], retired)
            voice = legacy.get("voiceProfileId")
            if (
                legacy.get("audioMode") == "generated"
                and isinstance(voice, str)
                and 0 < len(voice) <= 128
            ):
                wire["draftVoiceProfileId"] = voice
        configuration = ProjectConfigSnapshot.model_validate(wire)
        return ProjectConfigView(
            revision=revision,
            plan=configuration.plan,
            draftVoiceProfileId=configuration.draft_voice_profile_id,
            skin=configuration.skin,
            updated_at=updated_at,
        )

    async def save_config(self, identifier: str, request: ProjectConfigWrite) -> ProjectConfigView:
        async with self.engine.begin() as connection:
            await self._lock_project(connection, identifier)
            previous = (
                await connection.execute(
                    select(project_configs.c.revision, project_configs.c.config).where(
                        project_configs.c.project_id == identifier
                    )
                )
            ).one_or_none()
            if request.expected_revision != (previous.revision if previous else 0):
                raise ProjectConflict(
                    "La configuración cambió. Vuelve a abrir el proyecto antes de guardar."
                )
            at = datetime.now(UTC)
            content = request.snapshot()
            if previous is not None:
                history = cast(dict[str, object], previous.config)
                if "preferences" in history:
                    content["preferences"] = history["preferences"]
                if "draftVoiceProfileId" in history:
                    content.setdefault("draftVoiceProfileId", history["draftVoiceProfileId"])
            values = {
                "revision": request.expected_revision + 1,
                "config": content,
                "updated_at": at,
            }
            statement = (
                insert(project_configs).values(project_id=identifier, **values)
                if previous is None
                else update(project_configs)
                .where(project_configs.c.project_id == identifier)
                .values(**values)
            )
            await connection.execute(statement)
        return self._config_view(request.expected_revision + 1, content, at)

    async def delete(self, identifier: str) -> None:
        async with self.engine.begin() as connection:
            await self._lock_project(connection, identifier)
            await delete_project_graph(connection, identifier)
            await connection.execute(delete(projects).where(projects.c.id == identifier))
