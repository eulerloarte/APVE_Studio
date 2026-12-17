from __future__ import annotations

from collections.abc import Iterable, Sequence

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    String,
    Table,
    Text,
    func,
    or_,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from apve.shared_kernel.contracts import (
    AssetRequest,
    ComponentReference,
    CreativePlan,
    ProductionBrief,
    RegistrySnapshot,
    ResourceManifest,
    SceneRequirement,
)

from ..application.seed import builtin_registry, review_catalog
from ..domain.catalog import (
    ApprovalEvidence,
    RegistryError,
    ResourceKey,
    RoutingPolicy,
    normalized_text,
    policy_allows,
    resource_key,
    route_scene,
    snapshot_for,
)

metadata = MetaData()
licenses = Table(
    "licenses",
    metadata,
    Column("ref", String(160), primary_key=True),
    Column("authorized", Boolean, nullable=False),
    Column("source", Text, nullable=False),
    schema="registry",
)
resources = Table(
    "resource_versions",
    metadata,
    Column("resource_id", String(128), primary_key=True),
    Column("version", String(128), primary_key=True),
    Column("kind", String(30), nullable=False),
    Column("status", String(30), nullable=False),
    Column("license_ref", String(160), ForeignKey("registry.licenses.ref"), nullable=False),
    Column("search_text", Text, nullable=False),
    Column(
        "search_vector",
        TSVECTOR,
        Computed("to_tsvector('simple'::regconfig, search_text)", persisted=True),
    ),
    Column("manifest", JSONB, nullable=False),
    CheckConstraint(
        "status IN ('DRAFT','VALIDATING','APPROVED','DEPRECATED','REJECTED')",
        name="resource_versions_status",
    ),
    schema="registry",
)
snapshots = Table(
    "snapshots",
    metadata,
    Column("id", String(128), primary_key=True),
    Column("snapshot", JSONB, nullable=False),
    schema="registry",
)
requests = Table(
    "asset_requests",
    metadata,
    Column("id", String(128), primary_key=True),
    Column("production_id", String(36), nullable=False),
    Column("document", JSONB, nullable=False),
    Column("status", String(30), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint(
        "status IN ('REQUESTED','IN_REVIEW','APPROVED','REJECTED','PUBLISHED')",
        name="asset_requests_status",
    ),
    schema="registry",
)
Index("resource_versions_search_idx", resources.c.search_vector, postgresql_using="gin")
Index("resource_versions_manifest_idx", resources.c.manifest, postgresql_using="gin")
Index("resource_versions_kind_status_idx", resources.c.kind, resources.c.status)
Index("asset_requests_production_idx", requests.c.production_id)
reviews = Table(
    "asset_reviews",
    metadata,
    Column("request_id", String(128), ForeignKey("registry.asset_requests.id"), primary_key=True),
    Column("evidence", JSONB, nullable=False),
    Column("approved_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    schema="registry",
)


async def _insert_manifest(connection: AsyncConnection, manifest: ResourceManifest) -> None:
    if manifest.validation_status != "PASSED" or manifest.status != "APPROVED":
        raise RegistryError("La publicación requiere estado aprobado y validación superada")
    authorized = await connection.scalar(
        select(licenses.c.authorized).where(licenses.c.ref == manifest.license_ref)
    )
    if authorized is not True:
        raise RegistryError(f"Licencia sin autorización: {manifest.license_ref}")
    serialized = manifest.wire()
    await connection.execute(
        insert(resources)
        .values(
            resource_id=manifest.id,
            version=manifest.version,
            kind=manifest.kind,
            status=manifest.status,
            license_ref=manifest.license_ref,
            manifest=serialized,
            search_text=normalized_text(
                " ".join(
                    [manifest.id, manifest.description, *manifest.tags, *manifest.capabilities]
                )
            ),
        )
        .on_conflict_do_nothing(index_elements=[resources.c.resource_id, resources.c.version])
    )
    persisted = await connection.scalar(
        select(resources.c.manifest).where(
            resources.c.resource_id == manifest.id,
            resources.c.version == manifest.version,
        )
    )
    if persisted != serialized:
        raise RegistryError(f"La versión publicada es inmutable: {manifest.id}@{manifest.version}")


async def _write_snapshot(connection: AsyncConnection, value: RegistrySnapshot) -> RegistrySnapshot:
    await connection.execute(
        insert(snapshots)
        .values(id=value.id, snapshot=value.wire())
        .on_conflict_do_nothing(
            index_elements=[snapshots.c.id],
        )
    )
    stored = await connection.scalar(select(snapshots.c.snapshot).where(snapshots.c.id == value.id))
    persisted = RegistrySnapshot.model_validate(stored)
    if persisted.resources != value.resources:
        raise RegistryError(
            f"El identificador del snapshot ya corresponde a otros recursos: {value.id}"
        )
    return persisted


async def install_builtin_registry(engine: AsyncEngine) -> None:
    snapshot, manifests = builtin_registry()
    async with engine.begin() as connection:
        await connection.execute(
            insert(licenses)
            .values(
                ref="APVE-ORIGINAL",
                authorized=True,
                source="Biblioteca original de APVE Generator",
            )
            .on_conflict_do_nothing(index_elements=[licenses.c.ref])
        )
        for manifest in manifests:
            await _insert_manifest(connection, manifest)
        await _write_snapshot(connection, snapshot)


class RegistryStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def search(
        self,
        query: str = "",
        kind: str | None = None,
        tag: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ResourceManifest]:
        listing = (
            select(resources.c.manifest)
            .join(licenses)
            .where(
                resources.c.status == "APPROVED",
                licenses.c.authorized.is_(True),
            )
        )
        order = [resources.c.resource_id.asc(), resources.c.version.asc()]
        if kind is not None:
            listing = listing.where(resources.c.kind == kind)
        if tag is not None:
            listing = listing.where(resources.c.manifest.op("@>")({"tags": [tag]}))
        cleaned = normalized_text(query)
        async with self.engine.connect() as connection:
            if cleaned:
                phrase = func.plainto_tsquery("simple", cleaned)
                matching = resources.c.search_vector.bool_op("@@")(phrase)
                similar = await connection.scalar(
                    select(func.to_regprocedure("public.word_similarity(text,text)").is_not(None))
                )
                if similar:
                    matching = or_(
                        matching, resources.c.search_text.bool_op("OPERATOR(public.%>)")(cleaned)
                    )
                    listing = listing.order_by(
                        func.public.word_similarity(cleaned, resources.c.search_text).desc()
                    )
                listing = listing.where(matching).order_by(
                    func.ts_rank(resources.c.search_vector, phrase).desc()
                )
            rows = await connection.scalars(listing.order_by(*order).limit(limit).offset(offset))
            return [ResourceManifest.model_validate(row) for row in rows]

    async def creative_candidates(
        self, brief: ProductionBrief, *, requirements: Sequence[SceneRequirement] = ()
    ) -> list[ResourceManifest]:
        maximum = min(brief.budget.max_candidates if brief.budget else 12, 200)
        if maximum == 0:
            return []
        resources = await self.search(kind="COMPONENT", limit=200)
        policy = RoutingPolicy()
        routed = {
            key
            for requirement in requirements
            for key in route_scene(requirement, resources, policy).versions
        }
        context = [brief.topic, brief.objective]
        for requirement in requirements:
            context.extend(requirement.concepts)
            if requirement.intent is not None:
                context.extend(requirement.intent.representations or [])
                context.extend(requirement.intent.entities or [])
        terms = set(normalized_text(" ".join(context)).split())

        def ranking(resource: ResourceManifest) -> tuple[bool, int, int, str, str]:
            tokens = set(
                normalized_text(
                    " ".join([resource.id, resource.description, *resource.tags])
                ).split()
            )
            return (
                resource_key(resource) not in routed,
                -len(tokens & terms),
                0
                if resource.id in {"typography.animated-title", "interface.information-card"}
                else 1,
                resource.id,
                resource.version,
            )

        return [
            resource
            for resource in sorted(resources, key=ranking)
            if (
                policy_allows(resource, brief.visual_style, policy)
                if requirements
                else brief.visual_style is None or brief.visual_style in resource.supported_themes
            )
        ][:maximum]

    async def freeze(
        self, keys: Iterable[ResourceKey], *, recipe_keys: Iterable[ResourceKey] = ()
    ) -> RegistrySnapshot:
        recipes = set(recipe_keys)
        pending = sorted(set(keys) | recipes)
        seen: set[ResourceKey] = set()
        selected: list[ResourceManifest] = []
        async with self.engine.begin() as connection:
            while pending:
                identifier, version = pending.pop()
                key = identifier, version
                if key in seen:
                    continue
                seen.add(key)
                value = await connection.scalar(
                    select(resources.c.manifest)
                    .join(licenses)
                    .where(
                        resources.c.resource_id == identifier,
                        resources.c.version == version,
                        resources.c.status == "APPROVED",
                        licenses.c.authorized.is_(True),
                    )
                    .with_for_update(read=True, of=(resources, licenses))
                )
                if value is None:
                    raise RegistryError(f"Recurso no autorizado: {identifier}@{version}")
                manifest = ResourceManifest.model_validate(value)
                if key in recipes:
                    if manifest.kind != "TEMPLATE" or manifest.validation_status != "PASSED":
                        raise RegistryError(f"Receta no aprobada: {identifier}@{version}")
                else:
                    selected.append(manifest)
                pending.extend(
                    sorted((item.component_id, item.version) for item in manifest.dependencies)
                )
            return await _write_snapshot(connection, snapshot_for(selected))

    async def freeze_for_plan(
        self, plan: CreativePlan, *, template: ComponentReference | None = None
    ) -> RegistrySnapshot:
        selected: list[ResourceKey] = (
            [(template.component_id, template.version)] if template else []
        )
        recipes: list[ResourceKey] = []
        for scene in plan.scenes:
            selected.extend((item.component_id, item.version) for item in scene.layers)
            if scene.environment:
                selected.append((scene.environment.component_id, scene.environment.version))
        if plan.cinematic:
            selected.extend(
                (layer.resource.component_id, layer.resource.version)
                for shot in plan.cinematic.shots
                for layer in shot.layers
            )
            recipes.extend(
                (item.recipe.component_id, item.recipe.version)
                for item in plan.cinematic.assignments
                if item.recipe
            )
        return await self.freeze(selected, recipe_keys=recipes)

    async def get_snapshot(self, identifier: str) -> RegistrySnapshot | None:
        async with self.engine.connect() as connection:
            value = await connection.scalar(
                select(snapshots.c.snapshot).where(snapshots.c.id == identifier)
            )
        return None if value is None else RegistrySnapshot.model_validate(value)

    async def create_asset_request(self, request: AssetRequest) -> AssetRequest:
        if request.status != "REQUESTED" or request.approved_resource is not None:
            raise RegistryError("La solicitud inicial requiere estado REQUESTED")
        if len(request.production_id) > 36:
            raise RegistryError("Identificador de producción inválido")
        async with self.engine.begin() as connection:
            await connection.execute(
                insert(requests)
                .values(
                    id=request.id,
                    production_id=request.production_id,
                    document=request.wire(),
                    status=request.status,
                )
                .on_conflict_do_nothing(index_elements=[requests.c.id])
            )
            existing = await connection.scalar(
                select(requests.c.document).where(requests.c.id == request.id)
            )
        if existing != request.wire():
            raise RegistryError(f"La solicitud {request.id} ya identifica otra operación")
        return request

    async def get_asset_request(self, identifier: str) -> AssetRequest | None:
        async with self.engine.connect() as connection:
            value = await connection.scalar(
                select(requests.c.document).where(requests.c.id == identifier)
            )
        return None if value is None else AssetRequest.model_validate(value)

    async def approve_asset_request(
        self,
        identifier: str,
        manifest: ResourceManifest,
        evidence: ApprovalEvidence,
    ) -> AssetRequest:
        registered = {resource_key(item): item for item in review_catalog()}
        approved = registered.get(resource_key(manifest))
        if approved is None or manifest.kind != "COMPONENT" or approved.wire() != manifest.wire():
            raise RegistryError(
                "Una aprobación requiere un recurso publicado en la lista ejecutable verificada"
            )
        evidence.validate(manifest)
        async with self.engine.begin() as connection:
            current = await connection.scalar(
                select(requests.c.document).where(requests.c.id == identifier).with_for_update()
            )
            if current is None:
                raise RegistryError(f"Solicitud inexistente: {identifier}")
            request = AssetRequest.model_validate(current)
            if request.status == "PUBLISHED" and request.approved_resource is not None:
                previous = await connection.scalar(
                    select(reviews.c.evidence).where(reviews.c.request_id == identifier)
                )
                if (
                    request.approved_resource.component_id == manifest.id
                    and request.approved_resource.version == manifest.version
                    and previous == evidence.wire()
                ):
                    return request
            if request.status not in {"REQUESTED", "IN_REVIEW"}:
                raise RegistryError(f"Solicitud fuera de revisión: {identifier}")
            if (
                not set(request.capabilities).issubset(manifest.capabilities)
                or not set(request.actions).issubset(manifest.supported_actions)
                or request.props_schema != manifest.props_schema
            ):
                raise RegistryError(
                    "El recurso publicado no cumple las capacidades, acciones o propiedades solicitadas"
                )
            await _insert_manifest(connection, manifest)
            await connection.execute(
                insert(reviews).values(request_id=identifier, evidence=evidence.wire())
            )
            published = AssetRequest.model_validate(
                request.wire()
                | {
                    "status": "PUBLISHED",
                    "approvedResource": {"componentId": manifest.id, "version": manifest.version},
                }
            )
            await connection.execute(
                update(requests)
                .where(requests.c.id == identifier)
                .values(
                    status=published.status,
                    document=published.wire(),
                    updated_at=func.now(),
                )
            )
            return published
