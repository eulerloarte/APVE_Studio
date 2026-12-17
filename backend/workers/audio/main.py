import asyncio
import os
import socket
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from uuid import uuid4

import httpx

from apve.infrastructure.messaging.rabbit import RabbitBroker
from apve.infrastructure.messaging.worker import (
    WorkContext,
    WorkerFailure,
    WorkerSession,
    report_availability,
    run_until_shutdown,
)
from apve.infrastructure.storage.local import LocalStorage
from apve.modules.audio.public import (
    AudioError,
    ProviderUnavailable,
    SegmentScript,
    audio_worker_availability,
    build_audio_pipeline,
    measure_narration,
)
from apve.shared_kernel.contracts import (
    ArtifactReference,
    CreativePlan,
    MessageEnvelope,
    NarrationPreparation,
    NarrativePlan,
    NormalizedProductionBrief,
    ProductionBrief,
)

_REFERENCE_FIELDS = {"id", "uri", "sha256", "mediaType", "byteSize"}


async def process_audio(
    context: WorkContext, executor: ThreadPoolExecutor
) -> list[ArtifactReference]:
    editorial = context.inputs.editorial_audio
    if editorial is not None:
        if context.job.type != "audio.align":
            raise ValueError("La medición editorial requiere un trabajo de audio.align.")
        references: list[ArtifactReference] = []
        try:
            timeline = await asyncio.get_running_loop().run_in_executor(
                executor,
                partial(
                    measure_narration,
                    context.inputs.work_directory,
                    NormalizedProductionBrief.model_validate(editorial.normalized),
                    NarrativePlan.model_validate(editorial.narrative),
                    NarrationPreparation.model_validate(editorial.preparation),
                    build_audio_pipeline(context.storage),
                    on_artifacts=lambda artifacts: references.extend(artifacts.references),
                ),
            )
        except ProviderUnavailable as exc:
            raise WorkerFailure("audio.provider.unavailable", str(exc)) from exc
        except AudioError as exc:
            raise WorkerFailure("audio.processing.failed", str(exc)) from exc
        return [*references, context.write_document("timeline.json", timeline.wire())]
    brief = ProductionBrief.model_validate(context.inputs.brief)
    plan = (
        CreativePlan.model_validate(context.inputs.plan)
        if context.inputs.plan is not None
        else None
    )
    scene_scripts = (
        tuple(
            SegmentScript(scene.id, narration)
            for scene in plan.scenes
            if (narration := scene.narration) and narration.strip()
        )
        if plan is not None
        else ()
    )
    script = brief.script if brief.script and brief.script.strip() else None
    generated = brief.audio_mode == "generated"
    layout = plan.narrative_layout if plan is not None else None
    original_script = None
    if layout is not None:
        original_script = next(
            (source.text for source in layout.sources if source.kind == "script"), None
        )
        script = (
            None
            if generated
            else original_script
            or ("\n".join(scene.text for scene in scene_scripts) if scene_scripts else None)
        )
    pipeline = build_audio_pipeline(context.storage)
    work = context.inputs.work_directory
    loop = asyncio.get_running_loop()
    try:
        if context.job.type == "audio.generate":
            if script is None and not scene_scripts:
                raise AudioError("La síntesis requiere un guion.")
            if brief.language.split("-")[0] != "es":
                raise ProviderUnavailable("El perfil de síntesis instalado admite español.")
            return [
                await loop.run_in_executor(
                    executor,
                    partial(
                        pipeline.generate,
                        work,
                        script,
                        brief.voice_profile_id,
                        scene_scripts=scene_scripts,
                    ),
                )
            ]
        if context.job.type != "audio.align":
            raise ValueError("El worker recibió un tipo de trabajo no registrado.")
        source = brief.imported_audio
        if generated:
            candidates = [
                artifact
                for artifact in context.inputs.artifacts
                if isinstance(uri := artifact.get("uri"), str) and uri.endswith("/voice.wav")
            ]
            if candidates:
                source = ArtifactReference.model_validate(
                    {
                        key: value
                        for key, value in candidates[-1].items()
                        if key in _REFERENCE_FIELDS
                    }
                )
        if source is None:
            raise AudioError("La alineación requiere una referencia a la narración original.")
        result = await loop.run_in_executor(
            executor,
            partial(
                pipeline.align,
                work,
                source,
                brief.language,
                script,
                voice_id=brief.voice_profile_id,
                generated=generated,
                target_duration_us=None
                if layout is not None
                else round(brief.target_duration_seconds * 1_000_000),
                scene_scripts=scene_scripts,
                original_script=original_script,
            ),
        )
        return list(result.references)
    except ProviderUnavailable as exc:
        raise WorkerFailure("audio.provider.unavailable", str(exc)) from exc
    except AudioError as exc:
        raise WorkerFailure("audio.processing.failed", str(exc)) from exc


async def main(storage: LocalStorage, executor: ThreadPoolExecutor) -> None:
    api = os.environ.get("APVE_INTERNAL_API_URL", "http://127.0.0.1:8000")
    broker = await RabbitBroker.connect(os.environ["RABBITMQ_URL"], prefetch=1)
    try:
        async with httpx.AsyncClient(
            base_url=api,
            headers={"Authorization": f"Bearer {os.environ['APVE_INTERNAL_TOKEN']}"},
            timeout=15,
        ) as client:
            worker = WorkerSession(
                broker, client, storage, f"audio:{socket.gethostname()}:{os.getpid()}"
            )
            slots = asyncio.Semaphore(1)

            async def work(context: WorkContext) -> list[ArtifactReference]:
                return await process_audio(context, executor)

            async def handle(envelope: MessageEnvelope) -> None:
                async with slots:
                    await worker.process(envelope, work)

            worker_id = f"audio-{uuid4()}"
            kinds = ("audio.generate", "audio.align")
            for kind in kinds:
                await broker.consume_jobs(kind, handle, worker_id=worker_id)
            await report_availability(client, worker_id, storage, audio_worker_availability, kinds)
    finally:
        await broker.close()


if __name__ == "__main__":
    repository = Path(__file__).resolve().parents[3]
    storage = LocalStorage(repository / os.environ.get("APVE_STORAGE_DIR", "var/media"))
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ.setdefault("OMP_NUM_THREADS", "2")
    os.environ.setdefault("MKL_NUM_THREADS", "2")
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="apve-audio") as executor:
        asyncio.run(run_until_shutdown(main(storage, executor)))
