import asyncio
import hashlib
import json
import logging
import os
import signal
from collections.abc import Awaitable, Callable, Coroutine
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
from pydantic import BaseModel, Field

from apve.infrastructure.storage.local import LocalStorage
from apve.shared_kernel.contracts import (
    ArtifactReference,
    Diagnostic,
    JobResult,
    MessageEnvelope,
    ProductionJob,
)

from .rabbit import RabbitBroker


class ObsoleteWork(RuntimeError):
    """The backend rejected the lease because the work is no longer current."""


class WorkerFailure(RuntimeError):
    def __init__(self, code: str, description: str) -> None:
        super().__init__(description)
        self.code = code


class Lease(BaseModel):
    token: int = Field(alias="fencingToken", ge=1)
    seconds: int = Field(alias="leaseSeconds", ge=3)


class EditorialAudioInput(BaseModel, extra="forbid"):
    normalized: dict[str, object]
    narrative: dict[str, object]
    preparation: dict[str, object]


class WorkerInput(BaseModel):
    stage: str
    brief: dict[str, object]
    plan: dict[str, object] | None
    dsl: dict[str, object] | None
    work_directory: str = Field(alias="workDirectory")
    artifacts: list[dict[str, object]]
    editorial_audio: EditorialAudioInput | None = Field(default=None, alias="editorialAudio")


@dataclass(frozen=True, slots=True)
class WorkContext:
    job: ProductionJob
    inputs: WorkerInput
    storage: LocalStorage

    def write_document(self, filename: str, wire: dict[str, object]) -> ArtifactReference:
        uri = f"{self.inputs.work_directory}/{filename}"
        path = self.storage.path(uri)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = json.dumps(wire, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
        temporary = path.with_suffix(".temporary")
        temporary.write_bytes(data)
        temporary.replace(path)
        return ArtifactReference.model_validate(
            {
                "id": str(uuid4()),
                "uri": uri,
                "sha256": hashlib.sha256(data).hexdigest(),
                "mediaType": "application/json",
                "byteSize": len(data),
            }
        )


type Work = Callable[[WorkContext], Awaitable[list[ArtifactReference]]]


async def run_until_shutdown(worker: Coroutine[Any, Any, None]) -> None:
    loop = asyncio.get_running_loop()
    task = loop.create_task(worker)
    if os.name == "nt":
        await task
        return

    stopping = False

    def stop() -> None:
        nonlocal stopping
        if not stopping:
            stopping = True
            task.cancel()

    loop.add_signal_handler(signal.SIGTERM, stop)
    try:
        await task
    except asyncio.CancelledError:
        if not stopping:
            raise
    finally:
        loop.remove_signal_handler(signal.SIGTERM)


async def report_availability(
    client: httpx.AsyncClient,
    worker_id: str,
    storage: LocalStorage,
    checks: Callable[[], dict[str, object]],
    kinds: tuple[str, ...],
) -> None:
    heartbeat = os.environ.get("APVE_WORKER_HEARTBEAT")
    while True:
        try:
            if storage.root.is_dir() and os.access(storage.root, os.R_OK | os.W_OK):
                status = await asyncio.to_thread(checks)
            else:
                status = {"checks": dict.fromkeys(kinds, "WORKER_STORAGE_UNAVAILABLE")}
            response = await client.put(
                "/internal/v1/workers/availability", json={"workerId": worker_id, **status}
            )
            response.raise_for_status()
            if heartbeat:
                await asyncio.to_thread(Path(heartbeat).touch)
        except (httpx.HTTPError, OSError):
            logging.getLogger(__name__).warning("Worker availability could not be reported")
        await asyncio.sleep(15)


class WorkerSession:
    def __init__(
        self, broker: RabbitBroker, api: httpx.AsyncClient, storage: LocalStorage, worker_id: str
    ) -> None:
        self.broker = broker
        self.api = api
        self.storage = storage
        self.worker_id = worker_id

    async def _request(
        self, method: str, route: str, *, data: dict[str, object] | None = None
    ) -> httpx.Response:
        try:
            response = await self.api.request(method, route, json=data)
            if response.status_code in {404, 409}:
                raise ObsoleteWork("Job or lease is no longer current")
            response.raise_for_status()
            return response
        except httpx.HTTPError as error:
            raise RuntimeError("APVE worker could not reach the lease service") from error

    async def process(self, envelope: MessageEnvelope, work: Work) -> None:
        payload = envelope.payload
        if (
            not isinstance(payload, ProductionJob)
            or payload.id != envelope.job_id
            or payload.execution_version != envelope.execution_version
            or payload.plan_version != envelope.plan_version
            or payload.production_id != envelope.production_id
        ):
            raise ValueError("Job does not match its command envelope")
        path = f"/internal/v1/jobs/{payload.id}"
        try:
            leased = await self._request(
                "POST",
                f"{path}/lease",
                data={"workerId": self.worker_id, "attempt": envelope.attempt},
            )
            lease = Lease.model_validate_json(leased.content)
            response = await self._request("GET", f"{path}/input?fencing_token={lease.token}")
        except ObsoleteWork:
            return
        inputs = WorkerInput.model_validate_json(response.content)
        if inputs.work_directory != f"jobs/{payload.id}/{lease.token}":
            raise ValueError("Worker input points outside the leased work directory")
        state = "SUCCEEDED"
        results: list[ArtifactReference] = []
        diagnostics: list[Diagnostic] = []

        async def renew() -> None:
            while True:
                await asyncio.sleep(lease.seconds / 3)
                await self._request("POST", f"{path}/heartbeat", data={"fencingToken": lease.token})

        async def perform() -> list[ArtifactReference]:
            return await work(WorkContext(payload, inputs, self.storage))

        heartbeat = asyncio.create_task(renew())
        operation = asyncio.create_task(perform())
        try:
            completed, _ = await asyncio.wait(
                {heartbeat, operation}, return_when=asyncio.FIRST_COMPLETED
            )
            if heartbeat in completed:
                await heartbeat
                raise RuntimeError("Worker heartbeat exited unexpectedly")
            results = await operation
        except ObsoleteWork:
            return
        except WorkerFailure as error:
            state = "FAILED"
            diagnostics.append(
                Diagnostic.model_validate(
                    {"code": error.code, "message": str(error), "severity": "error"}
                )
            )
        finally:
            heartbeat.cancel()
            operation.cancel()
            for task in (heartbeat, operation):
                if not task.done():
                    with suppress(asyncio.CancelledError):
                        await task
        result = JobResult.model_validate(
            {
                "schemaVersion": "1.0.0",
                "jobId": payload.id,
                "productionId": payload.production_id,
                "executionVersion": payload.execution_version,
                "planVersion": payload.plan_version,
                "status": state,
                "artifacts": [item.wire() for item in results],
                "fencingToken": lease.token,
                "diagnostics": [item.wire() for item in diagnostics],
            }
        )
        await self.broker.publish_result(
            MessageEnvelope.model_validate(
                {
                    "message_id": str(uuid4()),
                    "message_type": "production.job-result",
                    "schema_version": "1.0.0",
                    "correlation_id": envelope.correlation_id,
                    "causation_id": envelope.message_id,
                    "production_id": payload.production_id,
                    "job_id": payload.id,
                    "plan_version": payload.plan_version,
                    "execution_version": payload.execution_version,
                    "idempotency_key": f"{payload.id}:{lease.token}",
                    "attempt": envelope.attempt,
                    "created_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                    "payload": result.wire(),
                }
            )
        )
