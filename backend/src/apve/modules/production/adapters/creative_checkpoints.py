"""Keep assisted stage revisions in the Production transaction and job lifecycle."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from hashlib import sha256
from time import perf_counter
from typing import cast
from uuid import UUID, uuid5

from sqlalchemy import Integer, insert, select, update
from sqlalchemy.ext.asyncio import AsyncConnection

from apve.modules.audio.public import measure_narration, prepare_narration
from apve.shared_kernel.contracts import (
    CinematicHandoff,
    CompiledVideoDSL,
    CreativeAssembly,
    CreativeNarrative,
    CreativePlan,
    CreativeStage,
    CreativeUnitReceipt,
    CreativeWorkUnit,
    NarrationPreparation,
    NarrationTimeline,
    NarrativePlan,
    ResourceManifest,
    SceneRequirement,
    validate_contract,
)

from ..application.creative_assembly import CheckpointOutput, assemble_creative_plan
from ..application.creative_brain import export_creative_brain
from ..application.dto import JobRecord, ProductionView
from ..application.narrative_validation import normalize_production_brief, validate_narrative
from ..domain.creative_pipeline import (
    CREATIVE_GRAPH,
    artifact_revision,
    dependency_hash,
    unit_id,
)
from ..domain.workflow import EDITORIAL_WORKFLOW_VERSION, Conflict
from .tables import creative_brains
from .tables import creative_work_units as units

type CandidateReader = Callable[
    [ProductionView, list[SceneRequirement]], Awaitable[list[ResourceManifest]]
]


class CreativeCheckpoints:
    def __init__(self, catalog: CandidateReader | None = None) -> None:
        self.catalog = catalog

    async def _checkpoint(
        self,
        connection: AsyncConnection,
        production: ProductionView,
        stage: CreativeStage,
        *,
        key: str = "production",
        direct: object = None,
        value: object = None,
        job: JobRecord | None = None,
        simulated: bool = False,
        blocked: bool = False,
        contract: str | None = None,
    ) -> CreativeWorkUnit:
        started = perf_counter()
        target = production.plan_version + 1
        spec = CREATIVE_GRAPH.stages[stage]
        identity = unit_id(production.id, target, stage, key)
        dependencies: dict[CreativeStage, CreativeWorkUnit] = {}
        for edge in spec.dependencies:
            # CP-01 has a production-scoped batch. Later batching can bind individual units here.
            parent = await self._latest(
                connection, unit_id(production.id, target, edge, "production")
            )
            if parent is None:
                raise ValueError(f"Missing creative dependency {edge}")
            dependencies[edge] = parent
        inputs = CREATIVE_GRAPH.inputs(stage, dependencies)
        previous = await self._latest(connection, identity)
        current_revision = previous.revision + 1 if previous else 1
        if direct is not None:
            inputs.append(
                artifact_revision(
                    str(uuid5(UUID(identity), "input")),
                    current_revision,
                    spec.input_contract,
                    direct,
                )
            )

        settings = production.brief.creative_settings
        provider = "LOCAL"
        if simulated:
            if settings is None:
                raise ValueError("Controlled creative work requires assisted provider settings")
            provider = (
                settings.narrative_provider if stage == "T01" else settings.audiovisual_provider
            )
        base_budget = production.brief.budget
        local_context = 8000 if stage == "T06" else 14000
        budget = {
            "maxCalls": min(2, base_budget.max_calls)
            if base_budget and simulated
            else 2 * int(simulated),
            "maxRepairs": min(1, base_budget.max_repairs)
            if base_budget and simulated
            else int(simulated),
            "maxContextTokens": min(local_context, base_budget.max_context_tokens)
            if base_budget
            else local_context,
            "targetTokens": min(24000, base_budget.target_tokens) if base_budget else 24000,
            "maxCandidates": min(12, base_budget.max_candidates) if base_budget else 12,
            "maxSeconds": min(120, base_budget.max_seconds) if base_budget else 120,
            "maxConcurrency": 1,
            "allowAssetExtension": False,
        }
        if not simulated:
            budget = {
                **budget,
                "maxContextTokens": 0,
                "targetTokens": 0,
                "maxSeconds": 1,
                "maxCandidates": budget["maxCandidates"] if stage == "T05" else 0,
            }
        fingerprint = dependency_hash(
            inputs,
            {
                "version": "1.1.0" if stage in {"T00", "T01", "T02", "T03"} else "1.0.0",
                "stage": stage,
                "provider": provider,
                "budget": budget,
                **(
                    {"execution": production.execution_version}
                    if production.workflow_version == EDITORIAL_WORKFLOW_VERSION
                    else {}
                ),
            },
        )
        if previous and previous.state == "VALIDATED" and previous.dependency_hash == fingerprint:
            if job is not None:
                raise ValueError("A validated creative unit cannot be scheduled again")
            return previous
        if job is None:
            validate_contract("creative-stage-artifact", {"stage": stage, "value": value})
        result = CreativeWorkUnit.model_validate(
            {
                "schemaVersion": "1.0.0",
                "id": identity,
                "revision": current_revision,
                "productionId": production.id,
                "productionVersion": production.version,
                "executionVersion": production.execution_version,
                "targetPlanVersion": target,
                "stage": stage,
                "key": key,
                "state": "PENDING" if job else "FAILED" if blocked else "VALIDATED",
                "attempt": previous.attempt + 1
                if job and previous and previous.dependency_hash == fingerprint
                else 1,
                "dependencyHash": fingerprint,
                "inputs": [ref.wire() for ref in inputs],
                "outputs": []
                if job
                else [
                    artifact_revision(
                        str(uuid5(UUID(identity), "output")),
                        current_revision,
                        contract or spec.output_contract,
                        value,
                    ).wire()
                ],
                "provider": provider,
                "skills": [],
                "budget": budget,
                "errors": ["BLOCKED_REVIEW"] if blocked else [],
                "validations": [] if job or blocked else [spec.validator],
                "provenance": "SIMULATED" if simulated else "DETERMINISTIC",
                **({"durationMs": int((perf_counter() - started) * 1000)} if job is None else {}),
            }
        )
        await connection.execute(
            insert(units).values(
                id=identity,
                revision=current_revision,
                production_id=production.id,
                job_id=job.id if job else None,
                document=result.wire(),
                value=value,
            )
        )
        if job is None:
            await self.record_brain(connection, production.id, target, stage)
        return result

    @staticmethod
    async def _latest(connection: AsyncConnection, identity: str) -> CreativeWorkUnit | None:
        value = await connection.scalar(
            select(units.c.document)
            .where(units.c.id == identity)
            .order_by(units.c.revision.desc())
            .limit(1)
        )
        return CreativeWorkUnit.model_validate(value) if value is not None else None

    @staticmethod
    async def for_job(connection: AsyncConnection, job: JobRecord) -> CreativeWorkUnit | None:
        if job.kind not in {"creative.narrative", "creative.compose"}:
            return None
        value = await connection.scalar(select(units.c.document).where(units.c.job_id == job.id))
        return CreativeWorkUnit.model_validate(value) if value is not None else None

    async def schedule(
        self,
        connection: AsyncConnection,
        job: JobRecord,
        production: ProductionView,
        narrative: CreativePlan | None,
    ) -> None:
        brief = production.brief
        if job.kind == "creative.narrative":
            normalized = normalize_production_brief(brief).wire()
            await self._checkpoint(
                connection, production, "T00", direct=normalized, value=normalized
            )
            provider = brief.creative_settings
            assert provider is not None
            request = {
                key: brief.wire().get(key)
                for key in (
                    "topic",
                    "objective",
                    "audience",
                    "constraints",
                    "script",
                    "creativePrompt",
                    "narrativeDescription",
                    "datasets",
                    "audioMode",
                )
            }
            provider_data = provider.wire()
            setting_keys = (
                ("chatgptNarrative", "timeoutSeconds")
                if provider.narrative_provider == "CHATGPT"
                else (
                    "codexSelection",
                    "model",
                    "reasoningEffort",
                    "timeoutSeconds",
                )
            )
            request["modelSettings"] = {key: provider_data.get(key) for key in setting_keys}
            await self._checkpoint(
                connection, production, "T01", direct=request, job=job, simulated=True
            )
            return

        if narrative is None or narrative.narrative_layout is None or self.catalog is None:
            raise ValueError("Controlled composition requires a validated narrative and catalog")
        editorial = await self.editorial(connection, production, narrative)
        if editorial.status != "READY":
            raise ValueError("La narrativa requiere revisión antes de la composición.")
        target = production.plan_version + 1
        frozen = await self.outputs(connection, production.id, target)
        local = frozen.get("T06")
        if (
            local
            and local.unit.state == "VALIDATED"
            and local.unit.outputs
            and local.unit.outputs[0].contract == "cinematic-plan"
        ):
            gate = frozen.get("T08")
            timing = frozen.get("T07")
            if gate and gate.value and timing and timing.unit.revision == 1:
                validation = CreativeAssembly.model_validate(gate.value).validation
                if validation.diagnostics and all(
                    item.stage == "T07" for item in validation.diagnostics
                ):
                    await self._checkpoint(
                        connection, production, "T07", job=job, direct="resynchronize-once"
                    )
                    return
            raise Conflict(
                "La revisión creativa requiere corregir la etapa propietaria antes de reintentar."
            )
        direction = {
            "objective": brief.objective,
            "style": brief.visual_style,
            "constraints": brief.constraints or [],
        }
        await self._checkpoint(connection, production, "T04", direct=direction, value=direction)
        candidates = await self.catalog(production, narrative.narrative_layout.scene_requirements)
        if any(
            item.status != "APPROVED" or item.validation_status != "PASSED" for item in candidates
        ):
            raise ValueError("Creative candidates must be approved")
        manifest = [item.wire() for item in candidates]
        await self._checkpoint(connection, production, "T05", direct=manifest, value=manifest)
        settings = brief.creative_settings
        assert settings is not None
        codex_settings = {
            key: settings.wire().get(key)
            for key in ("codexSelection", "model", "reasoningEffort", "timeoutSeconds")
        }
        await self._checkpoint(
            connection, production, "T06", direct=codex_settings, job=job, simulated=True
        )

    async def editorial(
        self,
        connection: AsyncConnection,
        production: ProductionView,
        narrative: CreativePlan,
        *,
        proposal: CreativeNarrative | None = None,
    ) -> NarrativePlan:
        normalized = normalize_production_brief(
            production.brief,
            verify_generated=production.workflow_version == EDITORIAL_WORKFLOW_VERSION,
        )
        normalized_value = normalized.wire()
        t00 = await self._checkpoint(
            connection, production, "T00", direct=normalized_value, value=normalized_value
        )
        target = production.plan_version + 1
        previous = await self._latest(
            connection, unit_id(production.id, target, "T01", "production")
        )
        stored = await self._narrative_value(connection, previous)
        if (
            proposal is None
            and stored
            and stored.plan == narrative
            and previous
            and t00.outputs[0] in previous.inputs
        ):
            result = stored
        else:
            result = validate_narrative(
                production.id,
                normalized,
                narrative,
                revision=previous.revision + 1 if previous else 1,
                proposal=proposal,
                reuse=stored or await self._prior_narrative(connection, production.id),
            )
            await self._checkpoint(
                connection,
                production,
                "T01",
                direct=narrative.wire(),
                value=result.wire(),
                blocked=result.status != "READY",
            )
        if result.status == "READY":
            t02_id = unit_id(production.id, target, "T02", "production")
            prior_preparation = await self._latest(connection, t02_id)
            raw = (
                await connection.scalar(
                    select(units.c.value).where(
                        units.c.id == t02_id,
                        units.c.revision == prior_preparation.revision,
                        units.c.document["outputs"][0]["contract"].astext
                        == "narration-preparation",
                    )
                )
                if prior_preparation
                else None
            )
            previous_speech = NarrationPreparation.model_validate(raw) if raw else None
            revision = 1
            if prior_preparation:
                changed = (
                    previous_speech is None or previous_speech.narrative_revision != result.revision
                )
                revision = prior_preparation.revision + int(changed)
            speech = prepare_narration(
                production.id,
                normalized,
                result,
                revision=revision,
                previous=previous_speech,
            )
            await self._checkpoint(connection, production, "T02", value=speech.wire())
            if normalized.required_constraints.audio_mode == "none":
                timeline = measure_narration(
                    f"{production.id}/editorial", normalized, result, speech
                )
                await self.store_timeline(connection, production, timeline)
        return result

    async def store_timeline(
        self, connection: AsyncConnection, production: ProductionView, timeline: NarrationTimeline
    ) -> None:
        await self._checkpoint(
            connection,
            production,
            "T03",
            value=timeline.wire(),
            direct=timeline.wire()
            if production.workflow_version == EDITORIAL_WORKFLOW_VERSION
            else None,
            blocked=timeline.status != "READY",
        )

    @staticmethod
    async def _prior_narrative(
        connection: AsyncConnection, production_id: str
    ) -> NarrativePlan | None:
        value = await connection.scalar(
            select(units.c.value)
            .where(
                units.c.production_id == production_id,
                units.c.document["stage"].astext == "T01",
                units.c.document["outputs"][0]["contract"].astext == "narrative-plan",
            )
            .order_by(
                units.c.document["targetPlanVersion"].astext.cast(Integer).desc(),
                units.c.revision.desc(),
            )
            .limit(1)
        )
        return NarrativePlan.model_validate(value) if value is not None else None

    @staticmethod
    async def _narrative_value(
        connection: AsyncConnection, unit: CreativeWorkUnit | None
    ) -> NarrativePlan | None:
        if unit is None or not any(ref.contract == "narrative-plan" for ref in unit.outputs):
            return None
        value = await connection.scalar(
            select(units.c.value).where(units.c.id == unit.id, units.c.revision == unit.revision)
        )
        if value is None:
            raise ValueError("Falta el artefacto persistido del plan narrativo.")
        return NarrativePlan.model_validate(value)

    async def catalog_for(
        self,
        connection: AsyncConnection,
        unit: CreativeWorkUnit,
    ) -> list[dict[str, object]]:
        identity = unit_id(unit.production_id, unit.target_plan_version, "T05", "production")
        artifact_id = str(uuid5(UUID(identity), "output"))
        reference = next(ref for ref in unit.inputs if ref.id == artifact_id)
        row = await connection.scalar(
            select(units.c.value).where(
                units.c.id == identity,
                units.c.revision == reference.revision,
                units.c.document["outputs"][0]["contentHash"].astext == reference.content_hash,
            )
        )
        if row is None:
            raise ValueError("Missing frozen creative candidates")
        return cast(list[dict[str, object]], row)

    async def begin(self, connection: AsyncConnection, job: JobRecord) -> None:
        unit = await self.for_job(connection, job)
        if unit:
            document = unit.wire() | {"state": "RUNNING"}
            await connection.execute(
                update(units)
                .where(units.c.job_id == job.id)
                .values(
                    document=document,
                    started_at=datetime.now(UTC),
                )
            )

    @staticmethod
    async def outputs(
        connection: AsyncConnection, production_id: str, target: int
    ) -> dict[CreativeStage, CheckpointOutput]:
        ids = [unit_id(production_id, target, key, "production") for key in CREATIVE_GRAPH.stages]
        rows = await connection.execute(
            select(units.c.document, units.c.value)
            .where(units.c.id.in_(ids))
            .order_by(units.c.revision.desc())
        )
        results: dict[CreativeStage, CheckpointOutput] = {}
        for document, value in rows:
            unit = CreativeWorkUnit.model_validate(document)
            results.setdefault(unit.stage, CheckpointOutput(unit, value))
        return results

    async def record_brain(
        self,
        connection: AsyncConnection,
        production_id: str,
        target: int,
        checkpoint: str,
        *,
        evidence: dict[str, object] | None = None,
    ) -> None:
        current = await self.outputs(connection, production_id, target)
        if not current:
            return
        previous = (
            await connection.execute(
                select(
                    creative_brains.c.revision,
                    creative_brains.c.content_hash,
                    creative_brains.c.checkpoint,
                    creative_brains.c.execution,
                )
                .where(
                    creative_brains.c.production_id == production_id,
                    creative_brains.c.plan_version == target,
                )
                .order_by(creative_brains.c.revision)
            )
        ).all()
        history: list[dict[str, object]] = [
            {"revision": row.revision, "checkpoint": row.checkpoint, "sha256": row.content_hash}
            for row in previous
        ]
        execution = cast(dict[str, object], previous[-1].execution or {}) if previous else {}
        if evidence is not None:
            execution = execution | {checkpoint: evidence}
        markdown = export_creative_brain(
            production_id,
            target,
            current,
            history=history,
            execution=execution or None,
        )
        await connection.execute(
            insert(creative_brains).values(
                production_id=production_id,
                plan_version=target,
                revision=len(previous) + 1,
                checkpoint=checkpoint,
                content_hash=sha256(markdown.encode()).hexdigest(),
                markdown=markdown,
                execution=execution,
            )
        )

    async def finish(
        self,
        connection: AsyncConnection,
        job: JobRecord,
        value: CreativePlan,
        receipt: CreativeUnitReceipt | None,
        *,
        production: ProductionView | None = None,
        proposal: CreativeNarrative | None = None,
        cinematic: CinematicHandoff | None = None,
    ) -> NarrativePlan | None:
        unit = await self.for_job(connection, job)
        if unit is None:
            if receipt is not None:
                raise ValueError("Unexpected creative work unit receipt")
            return None
        if (
            unit.state != "RUNNING"
            or receipt is None
            or (receipt.id, receipt.revision, receipt.dependency_hash)
            != (unit.id, unit.revision, unit.dependency_hash)
        ):
            raise ValueError("Obsolete or missing creative work unit receipt")
        if len({skill.id for skill in receipt.skills}) != len(receipt.skills):
            raise ValueError("Duplicate creative skill in receipt")
        shot_ids = [shot_id for batch in receipt.batches for shot_id in batch.shot_ids]
        if (
            len(shot_ids) != len(set(shot_ids))
            or (cinematic is None and bool(shot_ids) != (unit.stage == "T06"))
            or (
                cinematic is not None
                and (
                    unit.stage != "T06"
                    or (cinematic.work_unit_id, cinematic.work_revision, cinematic.dependency_hash)
                    != (unit.id, unit.revision, unit.dependency_hash)
                    or set(shot_ids)
                    != {
                        slot.shot_id
                        for scene in cinematic.cinematic.assignments
                        if scene.strategy == "B"
                        for slot in scene.slots
                    }
                )
            )
            or {skill.id for skill in receipt.skills}
            != {skill_id for batch in receipt.batches for skill_id in batch.skill_ids}
            or any(
                batch.id != f"{unit.id}:batch-{index}"
                or batch.estimated_tokens > unit.budget.max_context_tokens
                for index, batch in enumerate(receipt.batches, 1)
            )
        ):
            raise ValueError("Invalid batches for creative work unit receipt")
        usage = receipt.usage
        local_recipes = [use for use in receipt.knowledge or [] if use.reason == "LOCAL_RECIPE"]
        declared_recipes = (
            [
                item.knowledge_recipe
                for item in cinematic.cinematic.assignments
                if item.knowledge_recipe
            ]
            if cinematic
            else []
        )
        if local_recipes != declared_recipes or any(
            use.stage != "T05" or not use.scene_id for use in local_recipes
        ):
            raise ValueError("La resolución local de recetas no coincide con el recibo")
        if (
            usage is None
            or usage.production_id != unit.production_id
            or usage.mode != "ASSISTED"
            or usage.creative_calls > unit.budget.max_calls
            or usage.creative_calls != len(receipt.batches) + usage.repairs
            or usage.repairs > unit.budget.max_repairs
            or usage.context_tokens_estimated > unit.budget.target_tokens
            or usage.context_tokens_estimated
            < sum(batch.estimated_tokens for batch in receipt.batches)
            or usage.llm_api_cost_usd not in (None, 0)
            or usage.audio_api_cost_usd != 0
        ):
            raise ValueError("Creative unit receipt exceeds its simulated authorization")
        plan_value = value.wire()
        output_contract = CREATIVE_GRAPH.stages[unit.stage].output_contract
        if cinematic:
            plan_value = cinematic.cinematic.wire()
            output_contract = "cinematic-plan"
        editorial = None
        if unit.stage == "T01":
            if production is None or proposal is None:
                raise ValueError("T01 requiere el brief y la propuesta vinculados al trabajo.")
            editorial = validate_narrative(
                production.id,
                normalize_production_brief(production.brief),
                value,
                revision=unit.revision,
                proposal=proposal,
                reuse=await self._prior_narrative(connection, production.id),
            )
            plan_value = editorial.wire()
        blocked = editorial is not None and editorial.status != "READY"
        validate_contract("creative-stage-artifact", {"stage": unit.stage, "value": plan_value})
        await self._complete(
            connection,
            unit,
            "FAILED" if blocked else "VALIDATED",
            {
                "outputs": [
                    artifact_revision(
                        str(uuid5(UUID(unit.id), "output")),
                        unit.revision,
                        output_contract,
                        plan_value,
                    ).wire()
                ],
                "validations": [] if blocked else [CREATIVE_GRAPH.stages[unit.stage].validator],
                "errors": ["BLOCKED_REVIEW"] if blocked else [],
                "skills": [skill.wire() for skill in receipt.skills],
                "batches": [batch.wire() for batch in receipt.batches],
                "model": receipt.model,
                "usage": usage.wire(),
                **(
                    {"knowledge": [use.wire() for use in receipt.knowledge]}
                    if receipt.knowledge
                    else {}
                ),
            },
            value=plan_value,
        )
        await self.record_brain(
            connection, unit.production_id, unit.target_plan_version, unit.stage
        )
        return editorial

    async def synchronize_and_assemble(
        self,
        connection: AsyncConnection,
        production: ProductionView,
        dsl: CompiledVideoDSL,
        retry_unit: CreativeWorkUnit | None = None,
    ) -> CreativeAssembly:
        target = production.plan_version + 1
        if retry_unit:
            if retry_unit.stage != "T07" or retry_unit.state != "RUNNING":
                raise ValueError("La resincronización requiere una unidad T07 vigente.")
            await self._complete(
                connection,
                retry_unit,
                "VALIDATED",
                {
                    "outputs": [
                        artifact_revision(
                            str(uuid5(UUID(retry_unit.id), "output")),
                            retry_unit.revision,
                            "compiled-video-dsl",
                            dsl.wire(),
                        ).wire()
                    ],
                    "validations": ["declarative-scenes"],
                },
                value=dsl.wire(),
            )
            await self.record_brain(connection, production.id, target, "T07")
        else:
            await self._checkpoint(
                connection, production, "T07", value=dsl.wire(), contract="compiled-video-dsl"
            )
        inputs = await self.outputs(connection, production.id, target)
        result = assemble_creative_plan(production.id, target, inputs)
        await self._checkpoint(
            connection,
            production,
            "T08",
            value=result.wire(),
            contract="creative-assembly",
            blocked=result.plan is None,
        )
        errors = [item.code for item in result.validation.diagnostics if item.stage == "T07"]
        if errors:
            await self._complete(
                connection,
                inputs["T07"].unit,
                "FAILED",
                {
                    "errors": list(dict.fromkeys(errors)),
                    "validations": [],
                },
            )
            await self.record_brain(connection, production.id, target, "T07_BLOCKED")
        return result

    async def assemble(
        self,
        connection: AsyncConnection,
        production: ProductionView,
        plan: CreativePlan,
    ) -> None:
        motion = {scene.id: [anchor.id for anchor in scene.anchors or []] for scene in plan.scenes}
        await self._checkpoint(connection, production, "T07", value=motion)
        await self._checkpoint(
            connection,
            production,
            "T08",
            value=plan.wire()
            | {
                "planVersion": production.plan_version + 1,
            },
        )

    async def fail(self, connection: AsyncConnection, job: JobRecord, codes: list[str]) -> None:
        unit = await self.for_job(connection, job)
        if unit and unit.state in {"PENDING", "RUNNING"}:
            await self._complete(connection, unit, "FAILED", {"errors": codes})
            await self.record_brain(
                connection, unit.production_id, unit.target_plan_version, unit.stage
            )

    async def cancel(self, connection: AsyncConnection, production_id: str) -> None:
        rows = await connection.scalars(
            select(units.c.document).where(
                units.c.production_id == production_id,
                units.c.document["state"].astext.in_(("PENDING", "RUNNING")),
            )
        )
        for row in rows:
            await self._complete(connection, CreativeWorkUnit.model_validate(row), "CANCELLED", {})

    @staticmethod
    async def _complete(
        connection: AsyncConnection,
        unit: CreativeWorkUnit,
        state: str,
        detail: dict[str, object],
        *,
        value: object = None,
    ) -> None:
        match = (units.c.id == unit.id) & (units.c.revision == unit.revision)
        started = await connection.scalar(select(units.c.started_at).where(match))
        elapsed = (
            max(0, int((datetime.now(UTC) - started).total_seconds() * 1000)) if started else 0
        )
        document = CreativeWorkUnit.model_validate(
            unit.wire()
            | detail
            | {
                "state": state,
                "durationMs": elapsed,
            }
        )
        await connection.execute(
            update(units)
            .where(match)
            .values(
                document=document.wire(),
                **({"value": value} if value is not None else {}),
            )
        )
