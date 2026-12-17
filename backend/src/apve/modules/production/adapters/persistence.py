import asyncio
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime, timedelta
from random import uniform
from uuid import uuid4

from sqlalchemy import insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from apve.infrastructure.storage.local import LocalStorage
from apve.shared_kernel.contracts import (
    ArtifactReference,
    AudioManifest,
    CaptionTrack,
    ChatGPTNarrativeSettings,
    CinematicHandoff,
    CompiledVideoDSL,
    CreativeAssembly,
    CreativeNarrative,
    CreativePlan,
    CreativeProviderSettings,
    CreativeStage,
    CreativeUnitReceipt,
    JobResult,
    KnowledgeSource,
    KnowledgeSuggestion,
    MessageEnvelope,
    NarrationPreparation,
    NarrationTimeline,
    NormalizedProductionBrief,
    ProductionBrief,
    ProductionEvent,
    ProductionJob,
    QualityReport,
    RegistrySnapshot,
    WordAlignment,
)
from apve.shared_kernel.narrative import creative_narrative_inputs, materialize_narrative

from ..application.creative_assembly import CheckpointOutput
from ..application.creative_handoff import (
    CHATGPT_DIAGNOSTIC,
    CHATGPT_UNAVAILABLE,
    attach_composition,
    context_hash,
    definitive_script,
    provider_defaults,
    resolve_narrative,
)
from ..application.dto import (
    ArtifactView,
    AudioSettingsUpdate,
    ExecutionPolicyUpdate,
    JobRecord,
    LeaseView,
    OutboxRecord,
    PlanUpdate,
    PlanView,
    ProductionCreate,
    ProductionUnavailable,
    ProductionView,
    ReadinessIssue,
    StartRequest,
    WorkerLease,
)
from ..domain.creative_pipeline import content_hash
from ..domain.workflow import (
    BLOCKED,
    EDITABLE,
    EDITORIAL_WORKFLOW_VERSION,
    LEGACY_WORKFLOW_VERSION,
    RENDER_JOBS,
    STAGE_JOBS,
    TERMINAL,
    WORKFLOW_VERSION,
    Conflict,
    JobKind,
    Missing,
    PlanOrigin,
    State,
    validate_transition,
)
from .creative_checkpoints import CandidateReader, CreativeCheckpoints
from .tables import (
    artifacts,
    creative_narratives,
    creative_work_units,
    events,
    inbox,
    jobs,
    outbox,
    plans,
    productions,
)

_LEASE_SECONDS = 60
_JOB_TIMEOUT = timedelta(minutes=45)
_MAX_ATTEMPTS = 3
_MAX_OUTBOX_ATTEMPTS = 30
_MAX_DOCUMENT_BYTES = 16 * 1024 * 1024
_MAX_ARTIFACT_BYTES = 2 * 1024 * 1024 * 1024

type TemplatePlanner = Callable[[ProductionBrief], CreativePlan]
type TemplateMaterializer = Callable[[str, ProductionBrief], Awaitable[CreativePlan]]
type Publisher = Callable[[str, dict[str, object]], Awaitable[None]]
type ReadinessCheck = Callable[
    [tuple[JobKind, ...], ProductionBrief, bool], Awaitable[list[ReadinessIssue]]
]
type KnowledgeReader = Callable[
    [str, str, str, Sequence[str], AsyncConnection], Awaitable[list[KnowledgeSuggestion]]
]


def _now() -> datetime:
    return datetime.now(UTC)


def _timestamp(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _retry_delay(attempt: int) -> timedelta:
    return timedelta(seconds=min(300, 2 ** min(attempt, 8)) + uniform(0, 1))


class ProductionStore:
    def __init__(
        self,
        engine: AsyncEngine,
        storage: LocalStorage,
        template_planner: TemplatePlanner,
        *,
        readiness: ReadinessCheck | None = None,
        template_materializer: TemplateMaterializer | None = None,
        creative_defaults: CreativeProviderSettings | None = None,
        controlled_creative_catalog: CandidateReader | None = None,
        creative_knowledge: KnowledgeReader | None = None,
        chatgpt_readiness: Callable[
            [ChatGPTNarrativeSettings | None], Awaitable[ReadinessIssue | None]
        ]
        | None = None,
    ) -> None:
        self.engine = engine
        self.storage = storage
        self.template_planner = template_planner
        self.readiness = readiness
        self.template_materializer = template_materializer
        self.creative_defaults = creative_defaults
        self.chatgpt_readiness = chatgpt_readiness
        self.controlled_creative = controlled_creative_catalog is not None
        self.creative_checkpoints = CreativeCheckpoints(controlled_creative_catalog)
        self.creative_knowledge = creative_knowledge if self.controlled_creative else None

    async def _lock_project_reference(self, connection: AsyncConnection, identifier: str) -> None:
        project_table = productions.metadata.tables["core.projects"]
        found = await connection.scalar(
            select(project_table.c.id)
            .where(project_table.c.id == identifier)
            .with_for_update(read=True, key_share=True)
        )
        if found is None:
            raise Missing("Project was not found")

    async def create(self, request: ProductionCreate) -> ProductionView:
        if request.plan and request.plan.cinematic:
            raise Conflict("La composición cinematográfica requiere un ensamblaje controlado.")
        brief = request.brief
        plan = request.plan
        origin = request.plan_origin or "provided"
        if brief.mode == "TEMPLATE" and self.template_materializer is not None:
            if plan is not None:
                raise ProductionUnavailable(
                    [
                        ReadinessIssue(
                            category="validation",
                            code="TEMPLATE_PLAN_SUPPLIED",
                            message="Una nueva producción de plantilla requiere sus parámetros. Renderiza un plan vigente desde su producción.",
                        )
                    ]
                )
            try:
                plan = await self.template_materializer(request.project_id, brief)
            except ValueError as error:
                raise ProductionUnavailable(
                    [
                        ReadinessIssue(
                            category="validation",
                            code="TEMPLATE_INVALID",
                            message=str(error),
                        )
                    ]
                ) from error
            brief = brief.model_copy(
                update={"template_parameters": brief.template_parameters or {}}
            )
            origin = "template"
        if brief.mode == "ASSISTED" and brief.execution_policy is None:
            brief = brief.model_copy(update={"execution_policy": "REVIEW_REQUIRED"})
        if brief.mode == "ASSISTED" and (
            request.narrative_provider or request.codex_selection or self.creative_defaults
        ):
            defaults = self.creative_defaults or provider_defaults()
            settings = defaults.model_copy(
                update={
                    "narrative_provider": request.narrative_provider or defaults.narrative_provider,
                    **(
                        {"codex_selection": request.codex_selection}
                        if request.codex_selection
                        else {}
                    ),
                    **(
                        {"chatgpt_narrative": request.chatgpt_narrative}
                        if request.chatgpt_narrative is not None
                        else {}
                    ),
                }
            )
            brief = brief.model_copy(update={"creative_settings": settings})
        if brief.audio_mode == "generated" and not brief.voice_profile_id:
            raise Conflict("Generated narration requires a voice profile")
        if brief.audio_mode == "imported" and brief.imported_audio is None:
            raise Conflict("Imported narration requires an uploaded artifact")
        async with self.engine.begin() as connection:
            await self._lock_project_reference(connection, request.project_id)
            if brief.imported_audio is not None:
                actual = await connection.execute(
                    select(artifacts).where(
                        artifacts.c.id == brief.imported_audio.id,
                        artifacts.c.kind == "upload",
                    )
                )
                row = actual.mappings().one_or_none()
                if (
                    row is None
                    or row["project_id"] not in {None, request.project_id}
                    or ArtifactView.model_validate(row).reference() != brief.imported_audio
                ):
                    raise Conflict("The imported audio reference must identify an APVE upload")
            timestamp = _now()
            result = await connection.execute(
                insert(productions)
                .values(
                    id=str(uuid4()),
                    project_id=request.project_id,
                    brief=brief.wire(),
                    state=State.CREATED,
                    version=1,
                    execution_version=1,
                    plan_version=0,
                    workflow_type="GENERATOR",
                    workflow_version=EDITORIAL_WORKFLOW_VERSION
                    if brief.creative_settings is not None and not self.controlled_creative
                    else WORKFLOW_VERSION,
                    snapshot_id=None,
                    created_at=timestamp,
                    updated_at=timestamp,
                )
                .returning(productions)
            )
            production = ProductionView.model_validate(result.mappings().one())
            await self._event(connection, production, "production.created", {})
            if plan is not None:
                return await self._replace_plan(
                    connection,
                    production,
                    plan,
                    str(uuid4()),
                    reset_execution=False,
                    origin=origin,
                )
            return production

    async def _production(
        self, connection: AsyncConnection, identifier: str, *, lock: bool = False
    ) -> ProductionView:
        query = select(productions).where(productions.c.id == identifier)
        if lock:
            query = query.with_for_update()
        row = (await connection.execute(query)).mappings().one_or_none()
        if row is None:
            raise Missing("Production was not found")
        return ProductionView.model_validate(row)

    async def get(self, identifier: str) -> ProductionView:
        async with self.engine.connect() as connection:
            return await self._production(connection, identifier)

    async def list_productions(
        self, limit: int, offset: int, project_id: str | None
    ) -> list[ProductionView]:
        async with self.engine.connect() as connection:
            query = select(productions)
            if project_id is not None:
                query = query.where(productions.c.project_id == project_id)
            result = await connection.execute(
                query.order_by(
                    productions.c.created_at.desc(),
                    productions.c.id,
                )
                .limit(limit)
                .offset(offset)
            )
            return [ProductionView.model_validate(row) for row in result.mappings()]

    async def list_plans(self, identifier: str) -> list[PlanView]:
        async with self.engine.connect() as connection:
            await self._production(connection, identifier)
            saved = await connection.scalars(
                select(events.c.data["payload"]).where(
                    events.c.production_id == identifier,
                    events.c.data["type"].astext == "production.plan_saved",
                )
            )
            origins = {item.get("planVersion"): item.get("origin") for item in saved}
            result = await connection.execute(
                select(plans)
                .where(
                    plans.c.production_id == identifier,
                )
                .order_by(plans.c.version)
            )
            return [
                PlanView.model_validate({**row, "origin": origins.get(row["version"])})
                for row in result.mappings()
            ]

    async def events_since(self, identifier: str, after: int) -> list[ProductionEvent]:
        async with self.engine.connect() as connection:
            result = await connection.execute(
                select(events.c.data)
                .where(
                    events.c.production_id == identifier,
                    events.c.sequence > after,
                )
                .order_by(events.c.sequence)
                .limit(100)
            )
            return [ProductionEvent.model_validate(value) for value in result.scalars()]

    async def _event(
        self,
        connection: AsyncConnection,
        production: ProductionView,
        kind: str,
        detail: dict[str, object],
    ) -> str:
        identifier = str(uuid4())
        event = ProductionEvent.model_validate(
            {
                "schemaVersion": "1.0.0",
                "id": identifier,
                "productionId": production.id,
                "type": kind,
                "sequence": production.version,
                "createdAt": _timestamp(production.updated_at),
                "executionVersion": production.execution_version,
                "workflowType": production.workflow_type,
                "workflowVersion": production.workflow_version,
                "payload": {"state": production.state.value, **detail},
            }
        )
        await connection.execute(
            insert(events).values(
                id=identifier,
                production_id=production.id,
                sequence=production.version,
                data=event.wire(),
            )
        )
        return identifier

    async def _transition(
        self,
        connection: AsyncConnection,
        production: ProductionView,
        target: State,
        correlation_id: str,
        *,
        detail: dict[str, object] | None = None,
        plan_version: int | None = None,
        execution_version: int | None = None,
        snapshot_id: str | None = None,
        reset_snapshot: bool = False,
        kind: str = "production.state_changed",
        job_kind: JobKind | None = None,
        brief: ProductionBrief | None = None,
        dispatch: bool = True,
    ) -> ProductionView:
        validate_transition(production.state, target)
        result = await connection.execute(
            update(productions)
            .where(
                productions.c.id == production.id,
                productions.c.version == production.version,
            )
            .values(
                state=target,
                version=production.version + 1,
                updated_at=_now(),
                plan_version=production.plan_version if plan_version is None else plan_version,
                execution_version=production.execution_version
                if execution_version is None
                else execution_version,
                snapshot_id=None if reset_snapshot else (snapshot_id or production.snapshot_id),
                **({"brief": brief.wire()} if brief is not None else {}),
            )
            .returning(productions)
        )
        updated = ProductionView.model_validate(result.mappings().one())
        event = await self._event(
            connection, updated, kind, {"previousState": production.state.value, **(detail or {})}
        )
        if dispatch and target in STAGE_JOBS:
            await self._schedule(connection, updated, correlation_id, event, job_kind)
        return updated

    async def _schedule(
        self,
        connection: AsyncConnection,
        production: ProductionView,
        correlation_id: str,
        causation_id: str,
        job_kind: JobKind | None,
    ) -> None:
        kind = job_kind or STAGE_JOBS[production.state]
        now = _now()
        result = await connection.execute(
            insert(jobs)
            .values(
                id=str(uuid4()),
                production_id=production.id,
                execution_version=production.execution_version,
                plan_version=production.plan_version,
                production_version=production.version,
                snapshot_id=production.snapshot_id,
                kind=kind,
                stage=production.state,
                status="PENDING",
                attempt=1,
                fencing_token=0,
                worker_id=None,
                lease_until=None,
                deadline=None,
                available_at=now,
                created_at=now,
                correlation_id=correlation_id,
            )
            .returning(jobs)
        )
        job = JobRecord.model_validate(result.mappings().one())
        if self.controlled_creative and kind in {"creative.narrative", "creative.compose"}:
            narrative = (
                await self._creative_narrative(connection, production)
                if kind == "creative.compose"
                else None
            )
            await self.creative_checkpoints.schedule(connection, job, production, narrative)
        await self._enqueue(connection, job, causation_id)

    async def _enqueue(
        self, connection: AsyncConnection, job: JobRecord, causation_id: str | None
    ) -> None:
        identifier = str(uuid4())
        job_payload = ProductionJob.model_validate(
            {
                "schemaVersion": "1.0.0",
                "id": job.id,
                "productionId": job.production_id,
                "type": job.kind,
                "planVersion": job.plan_version,
                "executionVersion": job.execution_version,
                "productionVersion": job.production_version,
                "snapshotId": job.snapshot_id,
                "inputs": [],
            }
        )
        message = MessageEnvelope.model_validate(
            {
                "message_id": identifier,
                "message_type": "production.job",
                "schema_version": "1.0.0",
                "correlation_id": job.correlation_id,
                "causation_id": causation_id,
                "production_id": job.production_id,
                "job_id": job.id,
                "plan_version": job.plan_version,
                "execution_version": job.execution_version,
                "idempotency_key": f"{job.id}:{job.attempt}",
                "attempt": job.attempt,
                "created_at": _timestamp(_now()),
                "payload": job_payload.wire(),
            }
        )
        await connection.execute(
            insert(outbox).values(
                id=identifier,
                job_id=job.id,
                routing_key=f"{job.kind}.v1",
                body=message.wire(),
                attempt=0,
                available_at=job.available_at,
            )
        )

    async def _replace_plan(
        self,
        connection: AsyncConnection,
        production: ProductionView,
        plan: CreativePlan,
        correlation_id: str,
        *,
        reset_execution: bool,
        origin: PlanOrigin = "provided",
        narrative_resolved: bool = False,
        cinematic_validated: bool = False,
    ) -> ProductionView:
        if plan.cinematic and not (self.controlled_creative and cinematic_validated):
            raise Conflict("La composición cinematográfica requiere un ensamblaje controlado.")
        if production.workflow_version != LEGACY_WORKFLOW_VERSION and not narrative_resolved:
            try:
                plan = materialize_narrative(production.brief, plan, assisted=origin == "assisted")
            except ValueError as error:
                raise ProductionUnavailable(
                    [
                        ReadinessIssue(
                            category="validation", code="NARRATIVE_INVALID", message=str(error)
                        ),
                    ]
                ) from error
        version = production.plan_version + 1
        wire = plan.wire()
        wire["planVersion"] = version
        await connection.execute(
            insert(plans).values(
                production_id=production.id, version=version, plan=wire, created_at=_now()
            )
        )
        return await self._transition(
            connection,
            production,
            State.PLAN_VALIDATED,
            correlation_id,
            plan_version=version,
            reset_snapshot=reset_execution,
            execution_version=production.execution_version + int(reset_execution),
            kind="production.plan_saved",
            detail={"planVersion": version, "origin": origin},
        )

    async def update_plan(
        self, identifier: str, request: PlanUpdate, correlation_id: str
    ) -> ProductionView:
        async with self.engine.begin() as connection:
            production = await self._production(connection, identifier, lock=True)
            if production.version != request.expected_version or production.state not in EDITABLE:
                raise Conflict("The plan changed or the production can no longer be edited")
            return await self._replace_plan(
                connection,
                production,
                request.plan,
                correlation_id,
                reset_execution=production.plan_version > 0,
            )

    async def update_audio_settings(
        self, identifier: str, request: AudioSettingsUpdate, correlation_id: str
    ) -> ProductionView:
        async with self.engine.begin() as connection:
            production = await self._production(connection, identifier, lock=True)
            if production.version != request.expected_version or production.state not in EDITABLE:
                raise Conflict("La producción cambió o su narración ya no se puede editar.")

            brief = production.brief.wire()
            brief["audioMode"] = request.audio_mode
            brief.pop("voiceProfileId", None)
            brief.pop("importedAudio", None)
            if request.audio_mode == "generated":
                brief["voiceProfileId"] = request.voice_profile_id
                if production.workflow_version == LEGACY_WORKFLOW_VERSION:
                    brief.pop("script", None)

            updated_brief = ProductionBrief.model_validate(brief)
            update_brief = (
                update(productions)
                .where(productions.c.id == identifier, productions.c.version == production.version)
                .values(brief=updated_brief.wire())
            )
            if request.plan is not None:
                await connection.execute(update_brief)
                return await self._replace_plan(
                    connection,
                    production.model_copy(update={"brief": updated_brief}),
                    request.plan,
                    correlation_id,
                    reset_execution=production.plan_version > 0,
                )

            row = await connection.execute(
                update_brief.values(version=production.version + 1, updated_at=_now()).returning(
                    productions
                )
            )
            updated = ProductionView.model_validate(row.mappings().one())
            await self._event(
                connection,
                updated,
                "production.audio_settings_saved",
                {"audioMode": request.audio_mode},
            )
            return updated

    async def update_execution_policy(
        self, identifier: str, request: ExecutionPolicyUpdate
    ) -> ProductionView:
        async with self.engine.begin() as connection:
            production = await self._production(connection, identifier, lock=True)
            if production.version != request.expected_version or production.state not in EDITABLE:
                raise Conflict("La producción cambió o su política ya no se puede editar.")
            if production.brief.mode != "ASSISTED":
                raise Conflict("Solo el modo Asistido admite cambios de política.")
            if production.effective_policy == request.execution_policy:
                return production
            brief = production.brief.model_copy(
                update={"execution_policy": request.execution_policy}
            )
            row = await connection.execute(
                update(productions)
                .where(productions.c.id == identifier)
                .values(brief=brief.wire(), version=production.version + 1, updated_at=_now())
                .returning(productions)
            )
            updated = ProductionView.model_validate(row.mappings().one())
            await self._event(
                connection,
                updated,
                "production.execution_policy_saved",
                {"executionPolicy": request.execution_policy},
            )
            return updated

    async def _current_plan(
        self, connection: AsyncConnection, production: ProductionView
    ) -> CreativePlan:
        document = await connection.scalar(
            select(plans.c.plan).where(
                plans.c.production_id == production.id, plans.c.version == production.plan_version
            )
        )
        if document is None:
            raise Conflict("La producción todavía no tiene un plan vigente.")
        return CreativePlan.model_validate(document)

    async def _check_readiness(
        self,
        production: ProductionView,
        *,
        creative: bool,
        audiovisual: bool,
        plan: CreativePlan | None = None,
        narrative_needed: bool = False,
        editorial_audio: bool = False,
    ) -> None:
        required: list[JobKind] = []
        if creative:
            required.append(
                "creative.compose"
                if production.brief.creative_settings is not None
                else "creative.plan"
            )
        if narrative_needed:
            settings = production.brief.creative_settings
            if settings is not None and settings.narrative_provider == "CHATGPT":
                issue = (
                    await self.chatgpt_readiness(settings.chatgpt_narrative)
                    if self.chatgpt_readiness is not None
                    else ReadinessIssue(
                        category="execution", code=CHATGPT_UNAVAILABLE, message=CHATGPT_DIAGNOSTIC
                    )
                )
                if issue is not None:
                    raise ProductionUnavailable([issue])
            required.append("creative.narrative")
        brief = production.brief
        transcribe = False
        if audiovisual:
            required.extend(RENDER_JOBS)
        if audiovisual or editorial_audio:
            if brief.audio_mode in {"generated", "imported"}:
                if brief.language.split("-")[0] != "es":
                    raise ProductionUnavailable(
                        [
                            ReadinessIssue(
                                category="validation",
                                code="AUDIO_LANGUAGE",
                                message="Selecciona español para procesar la narración.",
                            )
                        ]
                    )
                required.append("audio.align")
            if brief.audio_mode == "generated":
                required.append("audio.generate")
                if not brief.voice_profile_id:
                    raise ProductionUnavailable(
                        [
                            ReadinessIssue(
                                category="validation",
                                code="AUDIO_VOICE_REQUIRED",
                                message="Selecciona un perfil de voz local.",
                            )
                        ]
                    )
                if (
                    plan is not None
                    and not (brief.script and brief.script.strip())
                    and not any(
                        scene.narration and scene.narration.strip() for scene in plan.scenes
                    )
                ):
                    raise ProductionUnavailable(
                        [
                            ReadinessIssue(
                                category="validation",
                                code="AUDIO_SCRIPT_REQUIRED",
                                message="Escribe la narración de una escena antes de generar el audio.",
                            )
                        ]
                    )
            if brief.audio_mode == "imported":
                if brief.imported_audio is None:
                    raise ProductionUnavailable(
                        [
                            ReadinessIssue(
                                category="validation",
                                code="AUDIO_UPLOAD_REQUIRED",
                                message="Importa la narración antes de iniciar la producción.",
                            )
                        ]
                    )
                try:
                    exists = self.storage.path(brief.imported_audio.uri).is_file()
                except (ValueError, OSError):
                    exists = False
                if not exists:
                    raise ProductionUnavailable(
                        [
                            ReadinessIssue(
                                category="execution",
                                code="AUDIO_UPLOAD_UNAVAILABLE",
                                message="El archivo de narración guardado no está accesible. Vuelve a importarlo.",
                            )
                        ]
                    )
                transcribe = not (brief.script and brief.script.strip()) and not (
                    plan is not None
                    and plan.narrative_layout is not None
                    and any(scene.narration for scene in plan.scenes)
                )
        if self.readiness is not None:
            issues = await self.readiness(tuple(required), brief, transcribe)
            if issues:
                raise ProductionUnavailable(issues)

    async def _after_plan(
        self, connection: AsyncConnection, production: ProductionView, correlation_id: str
    ) -> ProductionView:
        if await self._approved_voice(connection, production) is not None:
            ready = await self._transition(
                connection,
                production,
                State.AUDIO_READY,
                correlation_id,
                detail={"audio": "measured-before-composition"},
            )
            return await self._transition(connection, ready, State.COMPILING, correlation_id)
        if production.brief.audio_mode == "generated":
            if not (production.brief.script and production.brief.script.strip()):
                plan = await self._current_plan(connection, production)
                if not any(scene.narration and scene.narration.strip() for scene in plan.scenes):
                    raise Conflict("Escribe la narración de una escena antes de generar el audio.")
            return await self._transition(
                connection, production, State.AUDIO_GENERATING, correlation_id
            )
        if production.brief.audio_mode == "imported":
            return await self._transition(
                connection, production, State.AUDIO_ALIGNING, correlation_id
            )
        ready = await self._transition(
            connection, production, State.AUDIO_READY, correlation_id, detail={"audio": "omitted"}
        )
        return await self._transition(connection, ready, State.COMPILING, correlation_id)

    async def _approved_voice(
        self, connection: AsyncConnection, production: ProductionView
    ) -> AudioManifest | None:
        if production.workflow_version != EDITORIAL_WORKFLOW_VERSION or production.plan_version < 1:
            return None
        stages = await self.creative_checkpoints.outputs(
            connection, production.id, production.plan_version
        )
        if "T00" not in stages or "T03" not in stages or stages["T03"].unit.state != "VALIDATED":
            return None
        original = NormalizedProductionBrief.model_validate(stages["T00"].value).brief
        current = production.brief
        if (original.audio_mode, original.voice_profile_id, original.imported_audio) != (
            current.audio_mode,
            current.voice_profile_id,
            current.imported_audio,
        ):
            raise Conflict(
                "La voz del brief cambió. Genera un nuevo plan para medirla antes de componer."
            )
        return NarrationTimeline.model_validate(stages["T03"].value).manifest

    async def _editorial_stages(
        self, connection: AsyncConnection, production: ProductionView
    ) -> dict[CreativeStage, CheckpointOutput] | None:
        if production.workflow_version != EDITORIAL_WORKFLOW_VERSION:
            return None
        stages = await self.creative_checkpoints.outputs(
            connection, production.id, production.plan_version + 1
        )
        speech = stages.get("T02")
        if speech is None or speech.unit.execution_version != production.execution_version:
            return None
        return stages

    async def _after_narrative(
        self,
        connection: AsyncConnection,
        production: ProductionView,
        correlation_id: str,
        narrative: CreativePlan,
        proposal: CreativeNarrative | None = None,
    ) -> ProductionView:
        editorial = await self.creative_checkpoints.editorial(
            connection, production, narrative, proposal=proposal
        )
        if editorial.status != "READY":
            return await self._transition(
                connection,
                production,
                State.NEEDS_REPAIR,
                correlation_id,
                kind="production.narrative_blocked",
                detail={
                    "code": editorial.status,
                    "diagnostics": [note.code for note in editorial.diagnostics],
                },
            )
        await self._save_creative_narrative(connection, production, editorial.plan)
        with_voice = production.brief.audio_mode in {"generated", "imported"}
        return await self._transition(
            connection,
            production,
            State.AUDIO_ALIGNING if with_voice else State.PLANNING,
            correlation_id,
            job_kind="audio.align" if with_voice else "creative.compose",
            kind="production.narrative_validated",
        )

    async def start(
        self,
        identifier: str,
        correlation_id: str,
        *,
        retry: bool = False,
        request: StartRequest | None = None,
    ) -> ProductionView:
        async with self.engine.begin() as connection:
            production = await self._production(connection, identifier, lock=True)
            states = BLOCKED if retry else {State.CREATED, State.PLAN_VALIDATED}
            if production.state not in states:
                raise Conflict("Production cannot start from its current state")
            if request is None and production.workflow_version != LEGACY_WORKFLOW_VERSION:
                raise Conflict("Indica si quieres generar, renderizar o aprobar un plan.")
            if request is not None and (
                request.expected_version != production.version
                or (
                    request.expected_plan_version is not None
                    and request.expected_plan_version != production.plan_version
                )
            ):
                raise Conflict(
                    "El plan o la producción cambió. Vuelve a cargar la versión vigente."
                )
            action = (
                request.action
                if request is not None
                else ("render" if production.plan_version else "generate")
            )
            revised_brief = None
            if request is not None and (
                request.chatgpt_narrative is not None or request.codex_selection is not None
            ):
                settings = production.brief.creative_settings
                if settings is None or production.brief.mode != "ASSISTED":
                    raise Conflict("La selección de modelo requiere una producción Asistida.")
                if (
                    request.chatgpt_narrative is not None
                    and settings.narrative_provider != "CHATGPT"
                ):
                    raise Conflict("Esta producción requiere ChatGPT como proveedor narrativo.")
                choices: dict[str, object] = {}
                if (
                    request.chatgpt_narrative is not None
                    and settings.chatgpt_narrative != request.chatgpt_narrative
                ):
                    choices["chatgpt_narrative"] = request.chatgpt_narrative
                if (
                    request.codex_selection is not None
                    and settings.codex_selection != request.codex_selection
                ):
                    choices["codex_selection"] = request.codex_selection
                if choices:
                    revised_brief = production.brief.model_copy(
                        update={"creative_settings": settings.model_copy(update=choices)}
                    )
                    production = production.model_copy(update={"brief": revised_brief})
            if action != "generate":
                plan = await self._current_plan(connection, production)
                review = production.effective_policy == "REVIEW_REQUIRED"
                if action == "approve" and not review:
                    raise Conflict("Esta producción no requiere aprobación del plan.")
                if review and action != "approve":
                    approval = await connection.scalar(
                        select(events.c.id)
                        .where(
                            events.c.production_id == identifier,
                            events.c.data.contains(
                                {
                                    "type": "production.plan_approved",
                                    "payload": {"planVersion": production.plan_version},
                                }
                            ),
                        )
                        .limit(1)
                    )
                    if approval is None:
                        raise Conflict("Aprueba la versión vigente del plan antes de renderizar.")
                await self._check_readiness(production, creative=False, audiovisual=True, plan=plan)
                if retry or action == "approve":
                    production = await self._transition(
                        connection,
                        production,
                        State.PLAN_VALIDATED,
                        correlation_id,
                        execution_version=production.execution_version + int(retry),
                        reset_snapshot=retry,
                        kind="production.plan_approved"
                        if action == "approve"
                        else "production.state_changed",
                        detail={"planVersion": production.plan_version},
                    )
                return await self._after_plan(connection, production, correlation_id)
            if production.brief.mode == "TEMPLATE":
                try:
                    template_plan = (
                        await self.template_materializer(production.project_id, production.brief)
                        if self.template_materializer is not None
                        and production.brief.template_parameters is not None
                        else self.template_planner(production.brief)
                    )
                except ValueError as error:
                    raise ProductionUnavailable(
                        [
                            ReadinessIssue(
                                category="validation", code="TEMPLATE_INVALID", message=str(error)
                            )
                        ]
                    ) from error
                await self._check_readiness(
                    production, creative=False, audiovisual=True, plan=template_plan
                )
                production = await self._replace_plan(
                    connection,
                    production,
                    template_plan,
                    correlation_id,
                    reset_execution=retry or production.plan_version > 0,
                    origin="template",
                )
                return await self._after_plan(connection, production, correlation_id)
            if production.brief.mode == "MANUAL":
                raise Conflict("Guarda un plan explícito y elige renderizar el plan vigente.")
            resolved = None
            separate = production.brief.creative_settings is not None
            if (
                self.controlled_creative
                and separate
                and (
                    production.brief.audio_mode != "none"
                    or production.effective_policy != "REVIEW_REQUIRED"
                )
            ):
                raise Conflict("La ruta simulada requiere revisión y modo sin audio.")
            if separate:
                resolved = await self._creative_narrative(connection, production) if retry else None
                if resolved is None:
                    try:
                        resolved = definitive_script(production.brief)
                    except ValueError as error:
                        raise ProductionUnavailable(
                            [
                                ReadinessIssue(
                                    category="validation",
                                    code="NARRATIVE_INVALID",
                                    message=str(error),
                                )
                            ]
                        ) from error
            narrative_needed = separate and resolved is None
            await self._check_readiness(
                production,
                creative=True,
                audiovisual=production.effective_policy == "CONTINUOUS",
                narrative_needed=narrative_needed,
                editorial_audio=production.workflow_version == EDITORIAL_WORKFLOW_VERSION,
            )
            if resolved is not None and production.workflow_version == EDITORIAL_WORKFLOW_VERSION:
                planning = await self._transition(
                    connection,
                    production,
                    State.PLANNING,
                    correlation_id,
                    brief=revised_brief,
                    dispatch=False,
                    execution_version=production.execution_version
                    + int(retry or production.plan_version > 0),
                    reset_snapshot=production.plan_version > 0,
                )
                return await self._after_narrative(connection, planning, correlation_id, resolved)
            if resolved is not None:
                if self.controlled_creative:
                    validated = await self.creative_checkpoints.editorial(
                        connection, production, resolved
                    )
                    if validated.status != "READY":
                        planning = await self._transition(
                            connection,
                            production,
                            State.PLANNING,
                            correlation_id,
                            brief=revised_brief,
                            dispatch=False,
                            execution_version=production.execution_version
                            + int(retry or production.plan_version > 0),
                        )
                        return await self._transition(
                            connection,
                            planning,
                            State.NEEDS_REPAIR,
                            correlation_id,
                            kind="production.narrative_blocked",
                            detail={
                                "code": validated.status,
                                "diagnostics": [note.code for note in validated.diagnostics],
                            },
                        )
                    resolved = validated.plan
                await self._save_creative_narrative(connection, production, resolved)
            return await self._transition(
                connection,
                production,
                State.PLANNING,
                correlation_id,
                execution_version=production.execution_version
                + int(retry or production.plan_version > 0),
                reset_snapshot=production.plan_version > 0,
                job_kind="creative.narrative"
                if narrative_needed
                else "creative.compose"
                if separate
                else None,
                brief=revised_brief,
            )

    async def cancel(self, identifier: str, correlation_id: str) -> ProductionView:
        async with self.engine.begin() as connection:
            production = await self._production(connection, identifier, lock=True)
            if production.state == State.CANCELLED:
                return production
            updated = await self._transition(
                connection, production, State.CANCELLED, correlation_id
            )
            await connection.execute(
                update(jobs)
                .where(jobs.c.production_id == identifier, jobs.c.status.in_(["PENDING", "LEASED"]))
                .values(status="CANCELLED")
            )
            if self.controlled_creative:
                await self.creative_checkpoints.cancel(connection, identifier)
            return updated

    async def _job(
        self, connection: AsyncConnection, identifier: str, *, lock: bool = False
    ) -> JobRecord:
        query = select(jobs).where(jobs.c.id == identifier)
        if lock:
            query = query.with_for_update()
        row = (await connection.execute(query)).mappings().one_or_none()
        if row is None:
            raise Missing("Job was not found")
        return JobRecord.model_validate(row)

    async def _job_in_current_execution(
        self, connection: AsyncConnection, identifier: str, *, lock: bool = True
    ) -> tuple[JobRecord, ProductionView]:
        existing = await self._job(connection, identifier)
        production = await self._production(connection, existing.production_id, lock=lock)
        job = await self._job(connection, identifier, lock=lock)
        if (
            production.state in TERMINAL
            or production.version != job.production_version
            or production.execution_version != job.execution_version
            or production.plan_version != job.plan_version
        ):
            raise Conflict("Job belongs to an obsolete production state")
        return job, production

    async def lease(self, identifier: str, request: WorkerLease) -> LeaseView:
        async with self.engine.begin() as connection:
            job, _ = await self._job_in_current_execution(connection, identifier)
            now = _now()
            if job.status != "PENDING" or job.attempt != request.attempt or job.available_at > now:
                raise Conflict("Job is not available for this attempt")
            expires = now + timedelta(seconds=_LEASE_SECONDS)
            fence = job.fencing_token + 1
            await connection.execute(
                update(jobs)
                .where(jobs.c.id == identifier)
                .values(
                    status="LEASED",
                    worker_id=request.worker_id,
                    fencing_token=fence,
                    lease_until=expires,
                    deadline=now + _JOB_TIMEOUT,
                )
            )
            await self.creative_checkpoints.begin(connection, job)
            return LeaseView(fencing_token=fence, expires_at=expires, lease_seconds=_LEASE_SECONDS)

    def _require_lease(self, job: JobRecord, token: int, *, now: datetime) -> None:
        if (
            job.status != "LEASED"
            or token != job.fencing_token
            or job.lease_until is None
            or job.lease_until <= now
            or job.deadline is None
            or job.deadline <= now
        ):
            raise Conflict("The job lease expired or its fencing token is obsolete")

    async def heartbeat(self, identifier: str, token: int) -> LeaseView:
        async with self.engine.begin() as connection:
            job, _ = await self._job_in_current_execution(connection, identifier)
            now = _now()
            self._require_lease(job, token, now=now)
            assert job.deadline is not None
            expires = min(now + timedelta(seconds=_LEASE_SECONDS), job.deadline)
            await connection.execute(
                update(jobs).where(jobs.c.id == identifier).values(lease_until=expires)
            )
            return LeaseView(fencing_token=token, expires_at=expires, lease_seconds=_LEASE_SECONDS)

    async def _artifact_rows(
        self, connection: AsyncConnection, identifier: str, execution: int | None = None
    ) -> list[ArtifactView]:
        query = select(artifacts).where(artifacts.c.production_id == identifier)
        if execution is not None:
            query = query.where(artifacts.c.execution_version == execution)
        result = await connection.execute(query.order_by(artifacts.c.created_at, artifacts.c.id))
        return [ArtifactView.model_validate(row) for row in result.mappings()]

    async def get_artifacts(self, identifier: str, *, current: bool = False) -> list[ArtifactView]:
        async with self.engine.connect() as connection:
            production = await self._production(connection, identifier)
            return await self._artifact_rows(
                connection, identifier, production.execution_version if current else None
            )

    async def knowledge_source(
        self, project_id: str, identifier: str
    ) -> tuple[KnowledgeSource, CreativeAssembly, RegistrySnapshot]:
        """Read the final gate and the assembly of the same completed execution."""
        async with self.engine.connect() as connection:
            production = await self._production(connection, identifier)
            if production.project_id != project_id or production.state != State.COMPLETED:
                raise Conflict("La extracción requiere una producción completada del proyecto")
            checkpoints = await self.creative_checkpoints.outputs(
                connection, identifier, production.plan_version
            )
            assembly_output, sync_output = checkpoints.get("T08"), checkpoints.get("T07")
            if not assembly_output or not sync_output:
                raise Conflict("La producción carece de un ensamblaje cinematográfico")
            for checkpoint, contract in (
                (assembly_output, "creative-assembly"),
                (sync_output, "compiled-video-dsl"),
            ):
                if (
                    checkpoint.unit.state != "VALIDATED"
                    or len(checkpoint.unit.outputs) != 1
                    or checkpoint.unit.outputs[0].contract != contract
                    or content_hash(checkpoint.value) != checkpoint.unit.outputs[0].content_hash
                ):
                    raise Conflict("Los checkpoints cinematográficos no son verificables")
            rows = (
                (
                    await connection.execute(
                        select(artifacts)
                        .join(jobs)
                        .where(
                            artifacts.c.production_id == identifier,
                            artifacts.c.execution_version == production.execution_version,
                            jobs.c.plan_version == production.plan_version,
                            jobs.c.status == "SUCCEEDED",
                            (
                                (artifacts.c.kind == "quality")
                                & (jobs.c.stage == State.FINAL_VALIDATING.value)
                            )
                            | (
                                (artifacts.c.kind == "final")
                                & (jobs.c.stage == State.RENDERING.value)
                            ),
                        )
                    )
                )
                .mappings()
                .all()
            )
        media = {row["kind"]: ArtifactView.model_validate(row) for row in rows}
        if len(rows) != 2 or "quality" not in media or "final" not in media:
            raise Conflict("Falta evidencia del Quality Gate final de la ejecución")
        final, quality = media["final"], media["quality"]
        await asyncio.to_thread(self.storage.verify, final.uri, final.sha256, final.byte_size)
        report_file = await asyncio.to_thread(
            self.storage.verify, quality.uri, quality.sha256, quality.byte_size
        )
        report = QualityReport.model_validate_json(await asyncio.to_thread(report_file.read_bytes))
        assembly = CreativeAssembly.model_validate(assembly_output.value)
        synced = CompiledVideoDSL.model_validate(sync_output.value)
        if (
            report.status != "passed"
            or report.artifact_id != final.id
            or report.duration_in_frames != synced.duration_in_frames
        ):
            raise Conflict("El Quality Gate no corresponde al medio final ensamblado")
        refs = [
            entry.artifact.wire()
            for entry in assembly.manifest.inputs
            if entry.stage in {"T01", "T06", "T07"}
        ]
        refs.append(assembly_output.unit.outputs[0].wire())
        source = KnowledgeSource.model_validate(
            {
                "productionId": identifier,
                "planVersion": production.plan_version,
                "executionVersion": production.execution_version,
                "origin": "CONTROLLED",
                "artifacts": refs,
                "finalArtifact": {"id": final.id, "contentHash": final.sha256},
                "qualityArtifact": {"id": quality.id, "contentHash": quality.sha256},
            }
        )
        return source, assembly, synced.registry_snapshot

    async def get_artifact(self, identifier: str) -> ArtifactView:
        async with self.engine.connect() as connection:
            row = (
                (await connection.execute(select(artifacts).where(artifacts.c.id == identifier)))
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise Missing("Artifact was not found")
            artifact = ArtifactView.model_validate(row)
            if artifact.kind == "final" and row["production_id"] is not None:
                production_id = str(row["production_id"])
                production = await self._production(connection, production_id)
                if (
                    production.state != State.COMPLETED
                    or row["execution_version"] != production.execution_version
                ):
                    raise Missing("The final artifact has not been approved for publication")
            return artifact

    async def register_upload(
        self, reference: ArtifactReference, project_id: str | None
    ) -> ArtifactView:
        async with self.engine.begin() as connection:
            if project_id is not None:
                await self._lock_project_reference(connection, project_id)
            result = await connection.execute(
                insert(artifacts)
                .values(
                    id=reference.id,
                    project_id=project_id,
                    uri=reference.uri,
                    sha256=reference.sha256,
                    media_type=reference.media_type,
                    byte_size=reference.byte_size,
                    kind="upload",
                    created_at=_now(),
                )
                .returning(artifacts)
            )
            return ArtifactView.model_validate(result.mappings().one())

    async def _creative_narrative(
        self, connection: AsyncConnection, production: ProductionView
    ) -> CreativePlan | None:
        stored = await connection.scalar(
            select(creative_narratives.c.plan).where(
                creative_narratives.c.production_id == production.id,
                creative_narratives.c.plan_version == production.plan_version + 1,
                creative_narratives.c.context_hash == context_hash(production.brief),
            )
        )
        return CreativePlan.model_validate(stored) if stored is not None else None

    async def _save_creative_narrative(
        self, connection: AsyncConnection, production: ProductionView, plan: CreativePlan
    ) -> None:
        await connection.execute(
            pg_insert(creative_narratives)
            .values(
                production_id=production.id,
                plan_version=production.plan_version + 1,
                context_hash=context_hash(production.brief),
                plan=plan.wire(),
            )
            .on_conflict_do_nothing()
        )

    async def job_input(self, identifier: str, token: int) -> dict[str, object]:
        async with self.engine.connect() as connection:
            job, production = await self._job_in_current_execution(
                connection, identifier, lock=False
            )
            self._require_lease(job, token, now=_now())
            plan = await connection.scalar(
                select(plans.c.plan).where(
                    plans.c.production_id == production.id,
                    plans.c.version == production.plan_version,
                )
            )
            inputs = await self._artifact_rows(
                connection, production.id, production.execution_version
            )
            if (
                job.kind == "render.compile"
                and production.workflow_version == EDITORIAL_WORKFLOW_VERSION
            ):
                voice = await self._approved_voice(connection, production)
                audio = next((item for item in reversed(inputs) if item.kind == "audio"), None)
                if voice is not None:
                    uri = voice.alignment.uri.rpartition("/")[0] + "/audio.json"
                    media = [uri, voice.alignment.uri]
                    if voice.captions is not None:
                        media.append(voice.captions.uri)
                    rows = await connection.execute(
                        select(artifacts).where(
                            artifacts.c.production_id == production.id, artifacts.c.uri.in_(media)
                        )
                    )
                    pinned = [ArtifactView.model_validate(row) for row in rows.mappings()]
                    if len(pinned) != len(media):
                        raise Conflict("Faltan artefactos de la voz fijada en T03.")
                    inputs = [
                        item
                        for item in inputs
                        if item.kind not in {"audio", "alignment", "captions"}
                    ] + pinned
                elif production.brief.audio_mode not in {"generated", "imported"}:
                    inputs = [
                        item
                        for item in inputs
                        if item.kind not in {"audio", "alignment", "captions"}
                    ]
                elif audio is not None:
                    folder = audio.uri.rpartition("/")[0]
                    inputs = [
                        item
                        for item in inputs
                        if item.kind not in {"audio", "alignment", "captions"}
                        or item.uri.rpartition("/")[0] == folder
                    ]
            compiled = next((item for item in inputs if item.kind == "compiled"), None)
            dsl = (
                None if compiled is None else await asyncio.to_thread(self._parse_dsl, compiled.uri)
            )
            narrative = None
            if job.kind == "creative.compose":
                narrative = await self._creative_narrative(connection, production)
                if narrative is None:
                    raise Conflict("La planificación audiovisual requiere una narrativa validada.")
            unit = await self.creative_checkpoints.for_job(connection, job)
            cinematic_input: dict[str, object] = {}
            if job.kind in {"audio.align", "creative.compose"}:
                editorial_stages = await self._editorial_stages(connection, production)
                if job.kind == "audio.align" and editorial_stages is not None:
                    cinematic_input["editorialAudio"] = {
                        "normalized": editorial_stages["T00"].value,
                        "narrative": editorial_stages["T01"].value,
                        "preparation": editorial_stages["T02"].value,
                    }
                if (
                    job.kind == "creative.compose"
                    and production.workflow_version == EDITORIAL_WORKFLOW_VERSION
                ):
                    if (
                        editorial_stages is None
                        or "T03" not in editorial_stages
                        or editorial_stages["T03"].unit.state != "VALIDATED"
                    ):
                        raise Conflict(
                            "La composición requiere la barrera factual y el reloj T03 de esta ejecución."
                        )
                    cinematic_input |= {
                        "editorialCheckpoint": editorial_stages["T01"].value,
                        "audioCheckpoint": editorial_stages["T03"].value,
                    }
            if (
                self.creative_knowledge
                and unit
                and unit.provenance == "SIMULATED"
                and unit.stage in {"T01", "T06"}
            ):
                knowledge = await self._knowledge_for(connection, production, unit.stage)
                if knowledge:
                    cinematic_input["creativeKnowledge"] = [item.wire() for item in knowledge]
            if unit and unit.stage in {"T06", "T07"}:
                stages = await self.creative_checkpoints.outputs(
                    connection, production.id, unit.target_plan_version
                )
                cinematic_input |= {
                    "editorialCheckpoint": stages["T01"].value,
                    "audioCheckpoint": stages["T03"].value,
                }
                if unit.stage == "T07":
                    # The initial synchronized output pins the registry used by the same T06.
                    first = await connection.scalar(
                        select(creative_work_units.c.value).where(
                            creative_work_units.c.id == unit.id,
                            creative_work_units.c.revision == 1,
                        )
                    )
                    if first is None:
                        raise Conflict("Falta el registro congelado de la primera sincronización.")
                    cinematic_input["creativeSynchronization"] = {
                        "cinematic": stages["T06"].value,
                        "registry": CompiledVideoDSL.model_validate(first).registry_snapshot.wire(),
                    }
            return {
                "stage": job.stage.value,
                "jobKind": job.kind,
                **(
                    {"editorialWorkflow": True}
                    if production.workflow_version == EDITORIAL_WORKFLOW_VERSION
                    else {}
                ),
                "brief": production.brief.wire(),
                "plan": plan,
                "dsl": dsl,
                "workDirectory": f"jobs/{job.id}/{token}",
                "artifacts": [artifact.model_dump(by_alias=True) for artifact in inputs],
                **({"creativeWorkUnit": unit.wire()} if unit else {}),
                **cinematic_input,
                **(
                    {
                        "creativeCatalog": await self.creative_checkpoints.catalog_for(
                            connection, unit
                        )
                    }
                    if unit and unit.stage == "T06"
                    else {}
                ),
                **({"narrativePlan": narrative.wire()} if narrative is not None else {}),
                **(
                    {
                        "narrativeSegments": [
                            part.wire() for part in creative_narrative_inputs(production.brief)
                        ]
                    }
                    if job.kind in {"creative.narrative", "creative.plan"}
                    and production.workflow_version != LEGACY_WORKFLOW_VERSION
                    else {}
                ),
            }

    async def _knowledge_for(
        self, connection: AsyncConnection, production: ProductionView, stage: str
    ) -> list[KnowledgeSuggestion]:
        if self.creative_knowledge is None or production.brief.mode != "ASSISTED":
            return []
        profile = production.brief.narrative_profile
        typologies = (profile.typologies or []) if profile and stage == "T01" else []
        return await self.creative_knowledge(
            production.project_id, production.id, stage, typologies, connection
        )

    async def authorize_creative(
        self, identifier: str, token: int, operation: str | None = None
    ) -> tuple[str, ProductionBrief]:
        async with self.engine.connect() as connection:
            job, production = await self._job_in_current_execution(
                connection, identifier, lock=False
            )
            self._require_lease(job, token, now=_now())
            if await self.creative_checkpoints.for_job(connection, job) is not None:
                raise Conflict(
                    "La unidad creativa controlada admite únicamente resultados simulados."
                )
            if (
                job.kind == "creative.compose"
                and production.workflow_version == EDITORIAL_WORKFLOW_VERSION
            ):
                stages = await self._editorial_stages(connection, production)
                if stages is None or "T03" not in stages or stages["T03"].unit.state != "VALIDATED":
                    raise Conflict("La composición requiere un T03 validado.")
            operations = {
                "creative.narrative": {"narrative"},
                "creative.plan": {"plan", "repair"},
                "creative.compose": {"plan", "repair"},
                "creative.repair": {"repair"},
                "creative.review": {"review"},
            }.get(job.kind, set())
            if not operations or (operation is not None and operation not in operations):
                raise Conflict("The current job is not authorized for creative use")
            return production.id, production.brief

    def _parse_dsl(self, uri: str) -> dict[str, object]:
        return CompiledVideoDSL.model_validate_json(self.storage.path(uri).read_bytes()).wire()

    def _verify_outputs(
        self, job: JobRecord, result: JobResult
    ) -> tuple[list[ArtifactView], dict[str, bytes]]:
        outputs: list[ArtifactView] = []
        documents: dict[str, bytes] = {}
        kinds = {
            "narrative.json": "narrative",
            "plan.json": "plan",
            "compiled.json": "compiled",
            "preview.mp4": "preview",
            "final.mp4": "final",
            "quality.json": "quality",
            "voice.wav": "voice",
            "audio.json": "audio",
            "alignment.json": "alignment",
            "captions.json": "captions",
            "timeline.json": "timeline",
            "usage.json": "usage",
            "mix.wav": "mix",
            "narration.wav": "narration",
            "cinematic.json": "cinematic",
            "synchronized.json": "synchronized",
        }
        root = f"jobs/{job.id}/{job.fencing_token}"
        has_timeline = job.kind == "audio.align" and any(
            artifact.uri == f"{root}/timeline.json" for artifact in result.artifacts
        )
        for artifact in result.artifacts:
            folder, _, filename = artifact.uri.rpartition("/")
            kind = kinds.get(filename)
            if (
                (
                    folder != root
                    and not (
                        has_timeline
                        and folder == f"{root}/adjusted"
                        and kind in {"audio", "alignment", "captions", "mix", "narration"}
                    )
                )
                or kind is None
                or artifact.media_type is None
                or (kind == "timeline" and not has_timeline)
                or (kind in {"cinematic", "synchronized"} and job.kind != "creative.compose")
            ):
                raise ValueError(
                    "Job artifact is outside its work directory or has an unsupported filename"
                )
            size = artifact.byte_size
            limit = _MAX_DOCUMENT_BYTES if filename.endswith(".json") else _MAX_ARTIFACT_BYTES
            if size is None or not 0 < size <= limit or any(item.kind == kind for item in outputs):
                raise ValueError("Job artifact size is invalid or its kind is duplicated")
            path = self.storage.verify(artifact.uri, artifact.sha256, size)
            outputs.append(
                ArtifactView(
                    id=artifact.id,
                    uri=artifact.uri,
                    sha256=artifact.sha256,
                    byte_size=size,
                    media_type=artifact.media_type,
                    kind=kind,
                )
            )
            if filename.endswith(".json"):
                documents[kind] = path.read_bytes()
        return outputs, documents

    async def _save_outputs(
        self, connection: AsyncConnection, job: JobRecord, outputs: Sequence[ArtifactView]
    ) -> None:
        for artifact in outputs:
            await connection.execute(
                insert(artifacts).values(
                    **artifact.model_dump(),
                    production_id=job.production_id,
                    job_id=job.id,
                    execution_version=job.execution_version,
                    created_at=_now(),
                )
            )

    async def relay_once(self, publish: Publisher) -> bool:
        async with self.engine.begin() as connection:
            row = (
                (
                    await connection.execute(
                        select(outbox)
                        .where(
                            outbox.c.published_at.is_(None),
                            outbox.c.available_at <= _now(),
                            outbox.c.attempt < _MAX_OUTBOX_ATTEMPTS,
                        )
                        .order_by(outbox.c.available_at)
                        .limit(1)
                        .with_for_update(skip_locked=True)
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                return False
            record = OutboxRecord.model_validate(row)
            try:
                await publish(record.routing_key, record.body)
            except (OSError, TimeoutError, RuntimeError) as error:
                next_attempt = record.attempt + 1
                await connection.execute(
                    update(outbox)
                    .where(outbox.c.id == record.id)
                    .values(
                        attempt=next_attempt,
                        available_at=_now() + _retry_delay(next_attempt),
                        last_error=type(error).__name__,
                    )
                )
                if next_attempt == _MAX_OUTBOX_ATTEMPTS:
                    try:
                        job, production = await self._job_in_current_execution(
                            connection, record.job_id
                        )
                    except Conflict:
                        return True
                    if job.status == "PENDING":
                        await self._mark_job(connection, job, "FAILED")
                        await self._transition(
                            connection,
                            production,
                            State.FAILED,
                            job.correlation_id,
                            detail={"jobId": job.id, "reason": "broker-publish-exhausted"},
                        )
            else:
                await connection.execute(
                    update(outbox).where(outbox.c.id == record.id).values(published_at=_now())
                )
            return True

    async def _mark_job(self, connection: AsyncConnection, job: JobRecord, status: str) -> None:
        await connection.execute(update(jobs).where(jobs.c.id == job.id).values(status=status))

    async def _retry_job(
        self,
        connection: AsyncConnection,
        job: JobRecord,
        production: ProductionView,
        reason: str,
        causation_id: str | None,
    ) -> None:
        if job.kind.startswith("creative."):
            await self.creative_checkpoints.fail(connection, job, ["CREATIVE_OUTCOME_UNCERTAIN"])
            await self._mark_job(connection, job, "FAILED")
            await self._transition(
                connection,
                production,
                State.NEEDS_REPAIR,
                job.correlation_id,
                detail={"jobId": job.id, "reason": "creative-outcome-uncertain"},
            )
            return
        if job.attempt >= _MAX_ATTEMPTS:
            await self._mark_job(connection, job, "FAILED")
            await self._transition(
                connection,
                production,
                State.FAILED,
                job.correlation_id,
                detail={"jobId": job.id, "reason": reason},
            )
            return
        result = await connection.execute(
            update(jobs)
            .where(jobs.c.id == job.id)
            .values(
                status="PENDING",
                attempt=job.attempt + 1,
                worker_id=None,
                lease_until=None,
                available_at=_now() + _retry_delay(job.attempt),
                deadline=None,
            )
            .returning(jobs)
        )
        await self._enqueue(
            connection, JobRecord.model_validate(result.mappings().one()), causation_id
        )

    async def recover_expired(self) -> int:
        async with self.engine.connect() as connection:
            expired = (
                (
                    await connection.execute(
                        select(jobs.c.id)
                        .where(jobs.c.status == "LEASED", jobs.c.lease_until <= _now())
                        .order_by(jobs.c.lease_until)
                        .limit(20)
                    )
                )
                .scalars()
                .all()
            )
        recovered = 0
        for value in expired:
            identifier = str(value)
            async with self.engine.begin() as connection:
                try:
                    job, production = await self._job_in_current_execution(connection, identifier)
                except Conflict:
                    continue
                if (
                    job.status == "LEASED"
                    and job.lease_until is not None
                    and job.lease_until <= _now()
                ):
                    await self._retry_job(connection, job, production, "lease-expired", None)
                    recovered += 1
        return recovered

    async def receive(self, message: MessageEnvelope) -> None:
        result = message.payload
        if (
            message.message_type != "production.job-result"
            or not isinstance(result, JobResult)
            or result.fencing_token is None
            or message.job_id != result.job_id
            or message.production_id != result.production_id
            or message.plan_version != result.plan_version
            or message.execution_version != result.execution_version
        ):
            raise ValueError("Job result does not match its envelope")
        token = result.fencing_token
        key = f"{result.job_id}:{token}"
        async with self.engine.begin() as connection:
            try:
                job, production = await self._job_in_current_execution(connection, result.job_id)
                self._require_lease(job, token, now=_now())
            except (Conflict, Missing):
                return
            if (
                job.production_id != result.production_id
                or job.plan_version != result.plan_version
                or job.execution_version != result.execution_version
                or job.attempt != message.attempt
                or job.correlation_id != message.correlation_id
            ):
                return
            receipt = result.creative_unit
            if receipt is not None:
                current = await self.creative_checkpoints.for_job(connection, job)
                if current is None or (receipt.id, receipt.revision, receipt.dependency_hash) != (
                    current.id,
                    current.revision,
                    current.dependency_hash,
                ):
                    return
            accepted = await connection.scalar(
                pg_insert(inbox)
                .values(
                    message_id=message.message_id,
                    idempotency_key=key,
                    received_at=_now(),
                )
                .on_conflict_do_nothing()
                .returning(inbox.c.message_id)
            )
            if accepted is None:
                return
            if result.status == "SUCCEEDED":
                try:
                    async with connection.begin_nested():
                        outputs, documents = await asyncio.to_thread(
                            self._verify_outputs, job, result
                        )
                        await self._finish_success(
                            connection, job, production, outputs, documents, receipt
                        )
                except (ValueError, KeyError, OSError) as error:
                    await self._mark_job(connection, job, "FAILED")
                    await self.creative_checkpoints.fail(connection, job, ["INVALID_JOB_OUTPUT"])
                    await self._transition(
                        connection,
                        production,
                        State.NEEDS_REPAIR,
                        job.correlation_id,
                        detail={"jobId": job.id, "reason": str(error)[:500]},
                    )
                return
            diagnostics = [entry.code for entry in result.diagnostics or []]
            if result.status == "FAILED" and set(diagnostics).intersection(
                {"IO_TEMPORARY", "RENDER_INTERRUPTED", "WORKER_UNAVAILABLE"}
            ):
                await self._retry_job(
                    connection, job, production, "worker-failure", message.message_id
                )
                return
            await self._mark_job(connection, job, "FAILED")
            await self.creative_checkpoints.fail(connection, job, diagnostics or [result.status])
            await self._transition(
                connection,
                production,
                State(result.status),
                job.correlation_id,
                detail={"jobId": job.id, "diagnostics": diagnostics},
            )

    async def _finish_success(
        self,
        connection: AsyncConnection,
        job: JobRecord,
        production: ProductionView,
        outputs: Sequence[ArtifactView],
        documents: dict[str, bytes],
        receipt: CreativeUnitReceipt | None = None,
    ) -> None:
        stage = production.state
        correlation = job.correlation_id
        related = {item.kind: item for item in outputs}
        if receipt and receipt.knowledge:
            unit = await self.creative_checkpoints.for_job(connection, job)
            if unit is None or unit.provenance != "SIMULATED":
                raise ValueError("El uso de conocimiento requiere una unidad creativa controlada")
            allowed = {
                (
                    item.id,
                    item.version,
                    item.content_hash,
                    item.source_production_id,
                    item.source_plan_version,
                    item.fragment.stage,
                )
                for item in await self._knowledge_for(connection, production, unit.stage)
            }
            if any(
                (
                    use.id,
                    use.version,
                    use.content_hash,
                    use.source_production_id,
                    use.source_plan_version,
                    use.stage,
                )
                not in allowed
                for use in receipt.knowledge
            ):
                raise ValueError(
                    "La evidencia de conocimiento dejó de estar autorizada para este trabajo"
                )
        await self._mark_job(connection, job, "SUCCEEDED")
        await self._save_outputs(connection, job, outputs)
        if stage == State.PLANNING:
            if job.kind == "creative.narrative":
                proposed = CreativeNarrative.model_validate_json(documents["narrative"])
                narrative = resolve_narrative(production.brief, proposed)
                if production.workflow_version == EDITORIAL_WORKFLOW_VERSION:
                    await self._after_narrative(
                        connection, production, correlation, narrative, proposed
                    )
                    return
                editorial = await self.creative_checkpoints.finish(
                    connection, job, narrative, receipt, production=production, proposal=proposed
                )
                if editorial is not None and editorial.status != "READY":
                    await self._transition(
                        connection,
                        production,
                        State.NEEDS_REPAIR,
                        correlation,
                        kind="production.narrative_blocked",
                        detail={
                            "jobId": job.id,
                            "code": editorial.status,
                            "diagnostics": [note.code for note in editorial.diagnostics],
                        },
                    )
                    return
                if editorial is not None:
                    narrative = editorial.plan
                await self._save_creative_narrative(connection, production, narrative)
                next_state = State.PLANNING
                issues: list[ReadinessIssue] = []
                try:
                    await self._check_readiness(production, creative=True, audiovisual=False)
                except ProductionUnavailable as error:
                    issues = error.readiness.issues
                    codes = {issue.code for issue in issues}
                    next_state = State.FAILED
                    if "CODEX_AUTH_REQUIRED" in codes:
                        next_state = State.WAITING_FOR_AUTH
                    elif "CODEX_QUOTA_EXHAUSTED" in codes:
                        next_state = State.WAITING_FOR_QUOTA
                await self._transition(
                    connection,
                    production,
                    next_state,
                    correlation,
                    kind="production.narrative_validated",
                    job_kind="creative.compose",
                    detail={
                        "contextHash": context_hash(production.brief),
                        "planVersion": production.plan_version + 1,
                        "issues": [issue.model_dump() for issue in issues],
                    },
                )
                return
            locked = None
            plan: CreativePlan | None = None
            assembly: CreativeAssembly | None = None
            if job.kind == "creative.compose":
                locked = await self._creative_narrative(connection, production)
                if locked is None:
                    raise ValueError("Falta la revisión narrativa validada.")
                unit = await self.creative_checkpoints.for_job(connection, job)
                if unit and unit.stage == "T07":
                    if set(documents) != {"synchronized"} or receipt is not None:
                        raise ValueError("T07 solo admite su resultado determinista.")
                    assembly = await self.creative_checkpoints.synchronize_and_assemble(
                        connection,
                        production,
                        CompiledVideoDSL.model_validate_json(documents["synchronized"]),
                        retry_unit=unit,
                    )
                elif "cinematic" in documents:
                    if not unit or receipt is None or set(documents) != {"cinematic"}:
                        raise ValueError(
                            "El handoff cinematográfico requiere una unidad simulada vigente."
                        )
                    handoff = CinematicHandoff.model_validate_json(documents["cinematic"])
                    await self.creative_checkpoints.finish(
                        connection, job, locked, receipt, cinematic=handoff
                    )
                    assembly = await self.creative_checkpoints.synchronize_and_assemble(
                        connection,
                        production,
                        handoff.synchronized,
                    )
                else:
                    plan = attach_composition(
                        locked, CreativePlan.model_validate_json(documents["plan"])
                    )
                    await self.creative_checkpoints.finish(connection, job, plan, receipt)
                    if receipt is not None:
                        await self.creative_checkpoints.assemble(connection, production, plan)
            else:
                plan = CreativePlan.model_validate_json(documents["plan"])
            if assembly is not None:
                if assembly.plan is None:
                    await self._transition(
                        connection,
                        production,
                        State.NEEDS_REPAIR,
                        correlation,
                        kind="production.assembly_blocked",
                        detail={
                            "jobId": job.id,
                            "diagnostics": [
                                item.wire() for item in assembly.validation.diagnostics
                            ],
                        },
                    )
                    return
                plan = assembly.plan
            if plan is None:
                raise ValueError("Falta el Creative Plan validado.")
            validated = await self._replace_plan(
                connection,
                production,
                plan,
                correlation,
                reset_execution=False,
                origin="assisted",
                narrative_resolved=locked is not None,
                cinematic_validated=assembly is not None,
            )
            if validated.effective_policy == "REVIEW_REQUIRED":
                return
            if validated.workflow_version != LEGACY_WORKFLOW_VERSION:
                try:
                    await self._check_readiness(
                        validated,
                        creative=False,
                        audiovisual=True,
                        plan=await self._current_plan(connection, validated),
                    )
                except ProductionUnavailable as error:
                    await self._transition(
                        connection,
                        validated,
                        State.PLAN_VALIDATED,
                        correlation,
                        kind="production.readiness_blocked",
                        detail={"issues": [issue.model_dump() for issue in error.readiness.issues]},
                    )
                    return
            await self._after_plan(connection, validated, correlation)
            return
        if stage == State.AUDIO_GENERATING:
            if related["voice"].media_type not in {"audio/wav", "audio/x-wav"}:
                raise ValueError("Invalid generated voice media type")
            await self._transition(connection, production, State.AUDIO_ALIGNING, correlation)
            return
        if stage == State.AUDIO_ALIGNING:
            editorial = await self._editorial_stages(connection, production)
            if editorial is not None:
                timeline = NarrationTimeline.model_validate_json(documents["timeline"])
                expected = NarrationPreparation.model_validate(editorial["T02"].value)
                manifest = AudioManifest.model_validate_json(documents["audio"])
                alignment = WordAlignment.model_validate_json(documents["alignment"])
                captions = (
                    CaptionTrack.model_validate_json(documents["captions"])
                    if "captions" in documents
                    else None
                )
                caption_ref = related["captions"].reference() if captions is not None else None
                if (
                    timeline.speech_revision != expected.revision
                    or timeline.audio_mode != production.brief.audio_mode
                    or timeline.manifest != manifest
                    or timeline.alignment != alignment
                    or timeline.caption_plan != captions
                    or timeline.duration_us != manifest.duration_us
                    or alignment.duration_us != timeline.duration_us
                    or manifest.voice != related["narration"].reference()
                    or manifest.alignment != related["alignment"].reference()
                    or manifest.captions != caption_ref
                    or alignment.audio_hash != manifest.voice.sha256
                    or (captions is not None and captions.alignment_id != alignment.id)
                ):
                    raise ValueError(
                        "T03 no corresponde a la revisión editorial y sus artefactos fijados."
                    )
                await self.creative_checkpoints.store_timeline(connection, production, timeline)
                detail: dict[str, object] = {
                    "audioDurationUs": timeline.duration_us,
                    "status": timeline.status,
                    "diagnostics": [note.code for note in timeline.diagnostics],
                }
                if timeline.status != "READY":
                    await self._transition(
                        connection,
                        production,
                        State.NEEDS_REPAIR,
                        correlation,
                        kind="production.narration_blocked",
                        detail=detail,
                    )
                    return
                ready = await self._transition(
                    connection,
                    production,
                    State.AUDIO_READY,
                    correlation,
                    kind="production.narration_measured",
                    detail=detail,
                )
                await self._transition(
                    connection, ready, State.PLANNING, correlation, job_kind="creative.compose"
                )
                return
            manifest = AudioManifest.model_validate_json(documents["audio"])
            alignment = WordAlignment.model_validate_json(documents["alignment"])
            captions = CaptionTrack.model_validate_json(documents["captions"])
            if (
                manifest.alignment != related["alignment"].reference()
                or manifest.captions != related["captions"].reference()
                or alignment.audio_hash != manifest.voice.sha256
                or (captions.alignment_id is not None and captions.alignment_id != alignment.id)
            ):
                raise ValueError("Narration, alignment and captions refer to different artifacts")
            ready = await self._transition(connection, production, State.AUDIO_READY, correlation)
            await self._transition(connection, ready, State.COMPILING, correlation)
            return
        if stage == State.COMPILING:
            dsl = CompiledVideoDSL.model_validate_json(documents["compiled"])
            if self.controlled_creative:
                current = await self._current_plan(connection, production)
                if current.cinematic:
                    stage_outputs = await self.creative_checkpoints.outputs(
                        connection, production.id, production.plan_version
                    )
                    expected = CompiledVideoDSL.model_validate(stage_outputs["T07"].value)
                    if (dsl.width, dsl.height, dsl.fps, dsl.duration_in_frames, dsl.tracks) != (
                        expected.width,
                        expected.height,
                        expected.fps,
                        expected.duration_in_frames,
                        expected.tracks,
                    ):
                        raise ValueError("La compilación difiere de la sincronización aprobada.")
                    await self.creative_checkpoints.record_brain(
                        connection,
                        production.id,
                        production.plan_version,
                        stage.value,
                        evidence={
                            "artifact": related["compiled"].reference().wire(),
                            "compiler": dsl.render_manifest.wire(),
                        },
                    )
            ready = await self._transition(
                connection,
                production,
                State.COMPILED,
                correlation,
                snapshot_id=dsl.registry_snapshot.id,
            )
            await self._transition(connection, ready, State.PREVIEW_RENDERING, correlation)
            return
        if stage == State.PREVIEW_RENDERING:
            if related["preview"].media_type != "video/mp4":
                raise ValueError("Invalid preview media type")
            if self.controlled_creative:
                await self.creative_checkpoints.record_brain(
                    connection,
                    production.id,
                    production.plan_version,
                    stage.value,
                    evidence={"artifact": related["preview"].reference().wire()},
                )
            ready = await self._transition(connection, production, State.PREVIEW_READY, correlation)
            await self._transition(connection, ready, State.QUALITY_CHECKING, correlation)
            return
        if stage == State.RENDERING:
            if related["final"].media_type != "video/mp4":
                raise ValueError("Invalid final render media type")
            if self.controlled_creative:
                await self.creative_checkpoints.record_brain(
                    connection,
                    production.id,
                    production.plan_version,
                    stage.value,
                    evidence={"artifact": related["final"].reference().wire()},
                )
            await self._transition(connection, production, State.FINAL_VALIDATING, correlation)
            return
        if stage in {State.QUALITY_CHECKING, State.FINAL_VALIDATING}:
            report = QualityReport.model_validate_json(documents["quality"])
            media_kind = "final" if stage == State.FINAL_VALIDATING else "preview"
            artifact_id = await connection.scalar(
                select(artifacts.c.id).where(
                    artifacts.c.production_id == job.production_id,
                    artifacts.c.execution_version == job.execution_version,
                    artifacts.c.kind == media_kind,
                )
            )
            if artifact_id is None or report.artifact_id != artifact_id:
                raise ValueError("Quality report does not identify the expected video")
            if self.controlled_creative:
                await self.creative_checkpoints.record_brain(
                    connection,
                    production.id,
                    production.plan_version,
                    stage.value,
                    evidence={
                        "artifact": related["quality"].reference().wire(),
                        "report": report.wire(),
                    },
                )
            if report.status != "passed":
                await self._transition(
                    connection,
                    production,
                    State.NEEDS_REPAIR,
                    correlation,
                    detail={"qualityReportId": related["quality"].id, "reason": report.status},
                )
            elif stage == State.FINAL_VALIDATING:
                await self._transition(connection, production, State.COMPLETED, correlation)
            else:
                approved = await self._transition(
                    connection, production, State.QUALITY_APPROVED, correlation
                )
                await self._transition(connection, approved, State.RENDERING, correlation)
            return
        raise ValueError(f"Unsupported job stage {stage.value}")
