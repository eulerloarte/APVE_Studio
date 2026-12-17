import asyncio
import os
from shutil import which
from uuid import uuid4

import httpx

from apve.bootstrap.config import internal_token, workspace_path
from apve.infrastructure.messaging.rabbit import RabbitBroker
from apve.infrastructure.messaging.worker import (
    WorkContext,
    WorkerFailure,
    WorkerSession,
    report_availability,
    run_until_shutdown,
)
from apve.infrastructure.storage.local import LocalStorage
from apve.modules.quality.public import validate_video
from apve.shared_kernel.contracts import ArtifactReference, CompiledVideoDSL, MessageEnvelope


async def check(work: WorkContext) -> list[ArtifactReference]:
    if work.inputs.dsl is None:
        raise WorkerFailure("QUALITY_DSL_MISSING", "Compiled video evidence is unavailable.")
    final = work.inputs.stage == "FINAL_VALIDATING"
    kind = "final" if final else "preview"
    artifact = next((item for item in work.inputs.artifacts if item.get("kind") == kind), None)
    if artifact is None:
        raise WorkerFailure("QUALITY_ARTIFACT_MISSING", "The expected MP4 artifact is unavailable.")
    reference = ArtifactReference.model_validate(
        {key: value for key, value in artifact.items() if key != "kind"}
    )
    dsl = CompiledVideoDSL.model_validate(work.inputs.dsl)
    path = await asyncio.to_thread(work.storage.path, reference.uri)
    try:
        report = await validate_video(path, reference.id, dsl, final=final)
    except FileNotFoundError as error:
        raise WorkerFailure(
            "QUALITY_FFPROBE_MISSING", "FFprobe is required for multimedia validation."
        ) from error
    evidence = await asyncio.to_thread(work.write_document, "quality.json", report.wire())
    return [evidence]


async def main() -> None:
    broker = await RabbitBroker.connect(os.environ["RABBITMQ_URL"])
    try:
        async with httpx.AsyncClient(
            base_url=os.environ.get("APVE_API_URL", "http://127.0.0.1:8000"),
            headers={"Authorization": f"Bearer {internal_token()}"},
            timeout=15,
        ) as client:
            storage = LocalStorage(workspace_path(os.environ.get("APVE_STORAGE_DIR", "var/media")))
            worker = WorkerSession(broker, client, storage, "quality-worker")

            async def handle(envelope: MessageEnvelope) -> None:
                await worker.process(envelope, check)

            worker_id = f"quality-{uuid4()}"
            await broker.consume_jobs("quality.validate", handle, worker_id=worker_id)
            await report_availability(
                client,
                worker_id,
                storage,
                lambda: {
                    "checks": {
                        "quality.validate": None
                        if which("ffprobe") and which("ffmpeg")
                        else "QUALITY_MEDIA_TOOLS_UNAVAILABLE"
                    }
                },
                ("quality.validate",),
            )
    finally:
        await broker.close()


if __name__ == "__main__":
    asyncio.run(run_until_shutdown(main()))
