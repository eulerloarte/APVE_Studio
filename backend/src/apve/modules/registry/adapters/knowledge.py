"""Persistence and human review in the existing Registry schema."""

from collections.abc import Collection, Iterable, Sequence
from contextlib import nullcontext
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
    or_,
    select,
    tuple_,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from apve.shared_kernel.contracts import (
    CreativeKnowledge,
    KnowledgeStatus,
    KnowledgeSuggestion,
    ResourceManifest,
    SnapshotResource,
)
from apve.shared_kernel.typologies import matching_stored_typologies, normalize_typologies

from ..domain.catalog import RegistryError
from ..domain.knowledge import STAGES, TRANSITIONS, pattern_hash
from .persistence import licenses, metadata, resources

patterns = Table(
    "knowledge_versions",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("version", Integer, primary_key=True),
    Column("content_hash", String(64), nullable=False),
    Column("project_id", String(36), nullable=False),
    Column("status", String(16), nullable=False),
    Column("document", JSONB, nullable=False),
    UniqueConstraint("id", "content_hash", name="knowledge_unique_content"),
    CheckConstraint("version > 0", name="knowledge_positive_version"),
    CheckConstraint(
        "status IN ('CANDIDATE','VALIDATED','APPROVED','DEPRECATED','REJECTED','REVOKED')",
        name="knowledge_status",
    ),
    Index("knowledge_project_status", "project_id", "status"),
    schema="registry",
)

reviews = Table(
    "knowledge_reviews",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("version", Integer, primary_key=True),
    Column("sequence", Integer, primary_key=True),
    Column("actor", String(200), nullable=False),
    Column("status", String(16), nullable=False),
    Column("reason", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
    ForeignKeyConstraint(
        ["id", "version"], ["registry.knowledge_versions.id", "registry.knowledge_versions.version"]
    ),
    schema="registry",
)


async def _lock(connection: AsyncConnection, pattern_id: str) -> None:
    key = int.from_bytes(UUID(pattern_id).bytes[:8], byteorder="big", signed=True)
    await connection.execute(select(func.pg_advisory_xact_lock(key)))


class KnowledgeStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    @staticmethod
    async def _resources(
        connection: AsyncConnection, keys: Collection[tuple[str, str]]
    ) -> dict[tuple[str, str], ResourceManifest]:
        if not keys:
            return {}
        available = await connection.scalars(
            select(resources.c.manifest)
            .join(licenses)
            .where(
                tuple_(resources.c.resource_id, resources.c.version).in_(keys),
                resources.c.status == "APPROVED",
                licenses.c.authorized.is_(True),
            )
        )
        manifests = [ResourceManifest.model_validate(document) for document in available]
        return {
            (item.id, item.version): item
            for item in manifests
            if item.status == "APPROVED" and item.validation_status == "PASSED"
        }

    async def snapshot_resources(
        self, snapshot: Sequence[SnapshotResource]
    ) -> dict[tuple[str, str], ResourceManifest]:
        pinned = {(item.resource_id, item.version): item.content_hash for item in snapshot}
        async with self.engine.connect() as connection:
            available = await self._resources(connection, pinned.keys())
        return {key: item for key, item in available.items() if pinned[key] == item.content_hash}

    @classmethod
    async def _eligible(
        cls, connection: AsyncConnection, entries: Sequence[CreativeKnowledge]
    ) -> list[CreativeKnowledge]:
        if not entries:
            return []
        allowed = set(
            await connection.scalars(
                select(licenses.c.ref).where(
                    licenses.c.ref.in_({entry.license_ref for entry in entries}),
                    licenses.c.authorized.is_(True),
                )
            )
        )
        available = await cls._resources(
            connection,
            {
                (dep.resource.component_id, dep.resource.version)
                for entry in entries
                for dep in entry.dependencies
            },
        )

        def matches(entry: CreativeKnowledge) -> bool:
            if entry.license_ref not in allowed or pattern_hash(entry) != entry.content_hash:
                return False
            for dep in entry.dependencies:
                item = available.get((dep.resource.component_id, dep.resource.version))
                if not item or (item.content_hash, item.license_ref) != (
                    dep.content_hash,
                    dep.license_ref,
                ):
                    return False
            return True

        return [entry for entry in entries if matches(entry)]

    async def add_candidates(self, entries: Iterable[CreativeKnowledge]) -> list[CreativeKnowledge]:
        result: list[CreativeKnowledge] = []
        async with self.engine.begin() as connection:
            for entry in sorted(entries, key=lambda item: item.id):
                if (
                    entry.status != "CANDIDATE"
                    or entry.version != 1
                    or pattern_hash(entry) != entry.content_hash
                    or STAGES[entry.fragment.category] != entry.fragment.stage
                ):
                    raise RegistryError("La extracción solo admite candidatos válidos")
                await _lock(connection, entry.id)
                prior = await connection.scalar(
                    select(patterns.c.document).where(
                        patterns.c.id == entry.id,
                        patterns.c.content_hash == entry.content_hash,
                    )
                )
                if prior is not None:
                    result.append(CreativeKnowledge.model_validate(prior))
                    continue
                last = await connection.scalar(
                    select(func.max(patterns.c.version)).where(patterns.c.id == entry.id)
                )
                entry = entry.model_copy(update={"version": (last or 0) + 1})
                await connection.execute(
                    insert(patterns).values(
                        id=entry.id,
                        version=entry.version,
                        content_hash=entry.content_hash,
                        project_id=entry.project_id,
                        status=entry.status,
                        document=entry.wire(),
                    )
                )
                result.append(entry)
        return result

    @staticmethod
    async def _transition(
        connection: AsyncConnection,
        entry: CreativeKnowledge,
        status: KnowledgeStatus,
        actor: str,
        reason: str,
    ) -> CreativeKnowledge:
        match = (reviews.c.id == entry.id, reviews.c.version == entry.version)
        sequence = (
            await connection.scalar(select(func.max(reviews.c.sequence)).where(*match)) or 0
        ) + 1
        updated = entry.model_copy(update={"status": status})
        await connection.execute(
            update(patterns)
            .where(patterns.c.id == entry.id, patterns.c.version == entry.version)
            .values(status=status, document=updated.wire())
        )
        await connection.execute(
            insert(reviews).values(
                id=entry.id,
                version=entry.version,
                sequence=sequence,
                actor=actor,
                status=status,
                reason=reason,
            )
        )
        return updated

    async def review(
        self,
        project_id: str,
        pattern_id: str,
        version: int,
        status: KnowledgeStatus,
        *,
        actor: str,
        reason: str,
    ) -> CreativeKnowledge:
        if not actor.strip() or len(actor) > 200 or not reason.strip() or len(reason) > 2000:
            raise RegistryError("La revisión requiere identidad de operador y motivo")
        async with self.engine.begin() as connection:
            await _lock(connection, pattern_id)
            scoped = (patterns.c.project_id == project_id, patterns.c.id == pattern_id)
            document = await connection.scalar(
                select(patterns.c.document).where(*scoped, patterns.c.version == version)
            )
            if document is None:
                raise RegistryError("Versión de conocimiento inexistente en el proyecto")
            entry = CreativeKnowledge.model_validate(document)
            if status not in TRANSITIONS[entry.status]:
                raise RegistryError(f"Transición no permitida desde {entry.status}")
            if status in {"VALIDATED", "APPROVED"} and not await self._eligible(
                connection, [entry]
            ):
                raise RegistryError("Licencia, contenido o dependencias sin validar")
            if status == "APPROVED":
                latest = await connection.scalar(
                    select(func.max(patterns.c.version)).where(*scoped)
                )
                if latest != version:
                    raise RegistryError("Solo se puede aprobar la revisión más reciente")
                active = await connection.scalars(
                    select(patterns.c.document).where(*scoped, patterns.c.status == "APPROVED")
                )
                for previous in map(CreativeKnowledge.model_validate, active):
                    if previous.version >= version:
                        raise RegistryError("Ya existe una versión aprobada posterior")
                    await self._transition(
                        connection,
                        previous,
                        "DEPRECATED",
                        actor,
                        f"Sustituida por la revisión {version}",
                    )
            return await self._transition(connection, entry, status, actor, reason)

    async def retrieve(
        self,
        project_id: str,
        target_production_id: str,
        stage: str,
        typologies: Sequence[str],
        connection: AsyncConnection | None = None,
    ) -> list[KnowledgeSuggestion]:
        if stage not in {"T01", "T06"}:
            return []
        scope = normalize_typologies(typologies)
        if not scope and (typologies or stage == "T01"):
            return []
        stages = {"T01"} if stage == "T01" else {"T04", "T05", "T06", "T07"}
        fragment = patterns.c.document["fragment"]
        conditions = [
            patterns.c.project_id == project_id,
            patterns.c.status == "APPROVED",
            fragment["stage"].astext.in_(stages),
        ]
        if scope:
            conditions.append(
                or_(
                    *(
                        fragment["typologies"].contains([typology])
                        for typology in matching_stored_typologies(scope)
                    )
                )
            )
        async with (
            self.engine.connect() if connection is None else nullcontext(connection)
        ) as active:
            documents = await active.scalars(
                select(patterns.c.document)
                .where(*conditions)
                .order_by(patterns.c.id, patterns.c.version.desc())
            )
            entries = [
                entry
                for entry in map(CreativeKnowledge.model_validate, documents)
                if entry.source.production_id != target_production_id
                and entry.status == "APPROVED"
                and normalize_typologies(entry.fragment.typologies)
            ]
            approved = await self._eligible(active, entries)
        # Bound the projection per category so a higher volume of shots cannot hide other decisions.
        count: dict[str, int] = {}
        results: list[KnowledgeSuggestion] = []
        for entry in sorted(
            approved,
            key=lambda item: (
                -len(set(normalize_typologies(item.fragment.typologies)).intersection(scope)),
                -item.version,
                item.id,
            ),
        ):
            category = entry.fragment.category
            if count.get(category, 0) >= 12:
                continue
            count[category] = count.get(category, 0) + 1
            results.append(
                KnowledgeSuggestion.model_validate(
                    {
                        "id": entry.id,
                        "version": entry.version,
                        "contentHash": entry.content_hash,
                        "sourceProductionId": entry.source.production_id,
                        "sourcePlanVersion": entry.source.plan_version,
                        "fragment": entry.fragment.wire(),
                        "dependencies": [dep.wire() for dep in entry.dependencies],
                    }
                )
            )
        return results
