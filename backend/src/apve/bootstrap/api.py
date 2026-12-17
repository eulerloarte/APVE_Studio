import asyncio
import hashlib
import json
import logging
import re
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from secrets import compare_digest
from typing import Annotated, cast
from uuid import UUID, uuid4

import httpx
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.datastructures import UploadFile
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from apve.infrastructure.database.connection import runtime_engine, verify_runtime
from apve.infrastructure.messaging.rabbit import RabbitBroker
from apve.infrastructure.storage.local import LocalStorage
from apve.modules.analytics.public import analytics_router
from apve.modules.audio.public import (
    AudioError,
    SubtitleReview,
    SubtitleReviewConflict,
    SubtitleReviewEdit,
    SubtitleReviewSource,
    audio_router,
    list_voices,
    read_subtitle_review,
    write_subtitle_review,
)
from apve.modules.intelligence.public import intelligence_router
from apve.modules.production.public import (
    CHATGPT_UNAVAILABLE,
    ArtifactView,
    AudioSettingsUpdate,
    Conflict,
    ExecutionPolicyUpdate,
    LeaseView,
    Missing,
    PlanUpdate,
    PlanView,
    ProductionCreate,
    ProductionReadiness,
    ProductionStore,
    ProductionUnavailable,
    ProductionView,
    ReadinessIssue,
    StartRequest,
    State,
    WorkerHeartbeat,
    WorkerLease,
    provider_defaults,
)
from apve.modules.projects.public import (
    ProjectConfigView,
    ProjectConfigWrite,
    ProjectConflict,
    ProjectCreate,
    ProjectMissing,
    ProjectStore,
    ProjectTemplateStore,
    ProjectView,
    TemplateMissing,
    project_templates_router,
)
from apve.modules.registry.public import (
    PARAMETRIC_VERSION,
    KnowledgeStore,
    RegistryError,
    RegistryStore,
    create_project_template_plan,
    create_template_plan,
    install_builtin_registry,
    project_template_profile,
    registry_router,
)
from apve.shared_kernel.contracts import (
    ArtifactReference,
    AudioManifest,
    CreativePlan,
    CreativeProviderSettings,
    MessageEnvelope,
    ProductionBrief,
    ResourceManifest,
    SceneRequirement,
    WordAlignment,
)

from .chatgpt import ChatGPTError, ChatGPTSession, ChatGPTStatus
from .chatgpt_http import chatgpt_router
from .config import STUDIO_ORIGINS, ApiConfig
from .readiness import CodexModelInfo, ProductionReadinessCheck, WorkerAvailability

_LOGGER = logging.getLogger("apve.api")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
_UPLOAD_LIMIT = 128 * 1024 * 1024
_AUDIO_UPLOADS = {
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/mpeg": "mp3",
    "audio/mp4": "m4a",
    "audio/ogg": "ogg",
    "audio/flac": "flac",
    "audio/webm": "webm",
}


@dataclass(frozen=True, slots=True)
class Services:
    engine: AsyncEngine
    projects: ProjectStore
    productions: ProductionStore
    broker: RabbitBroker
    storage: LocalStorage
    config: ApiConfig
    production_readiness: ProductionReadinessCheck


class CreativeProvidersView(BaseModel):
    defaults: CreativeProviderSettings
    chatGPT: ChatGPTStatus
    codex: "CodexReadiness"


class CodexReadiness(BaseModel):
    narrative: list[ReadinessIssue]
    audiovisual: list[ReadinessIssue]
    models: list[CodexModelInfo]


def services(request: Request) -> Services:
    return cast(Services, request.app.state.services)


def _registry_engine(request: Request) -> AsyncEngine:
    return services(request).engine


def correlation(request: Request) -> str:
    return cast(str, request.state.correlation_id)


def require_worker(request: Request, authorization: str | None) -> None:
    prefix, _, presented = (authorization or "").partition(" ")
    if prefix.lower() != "bearer" or not compare_digest(
        presented.encode(), services(request).config.token.encode()
    ):
        raise HTTPException(
            401, "Valid worker credentials required", headers={"WWW-Authenticate": "Bearer"}
        )


async def authorize_creative(
    identifier: str, fencing_token: int, request: Request, operation: str
) -> tuple[str, ProductionBrief]:
    return await services(request).productions.authorize_creative(
        identifier, fencing_token, operation
    )


async def _relay(store: ProductionStore, broker: RabbitBroker) -> None:
    while True:
        try:
            had_work = await store.relay_once(broker.publish_command)
        except (OSError, RuntimeError, SQLAlchemyError):
            _LOGGER.exception("Outbox relay could not process a command")
            had_work = False
        if not had_work:
            await asyncio.sleep(0.5)


async def _reap(store: ProductionStore) -> None:
    while True:
        try:
            await store.recover_expired()
        except (OSError, RuntimeError, SQLAlchemyError):
            _LOGGER.exception("Job lease recovery failed")
        await asyncio.sleep(2)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    config = cast(ApiConfig | None, app.state.config) or ApiConfig.from_env()
    engine = runtime_engine(config.database_url)
    storage = LocalStorage(config.storage_root)
    broker: RabbitBroker | None = None
    provider_http = httpx.AsyncClient(timeout=5, trust_env=False, follow_redirects=False)
    chatgpt = (
        ChatGPTSession(config.chatgpt_directory, config.chatgpt_callback_origin, provider_http)
        if config.chatgpt_directory is not None
        else None
    )
    app.state.chatgpt = chatgpt
    try:
        await verify_runtime(engine)
        await install_builtin_registry(engine)
        broker = await RabbitBroker.connect(config.rabbitmq_url, prefetch=4)
        readiness = ProductionReadinessCheck(
            broker, config.rabbitmq_url, config.rabbitmq_management_url
        )

        async def materialize_template(project_id: str, brief: ProductionBrief) -> CreativePlan:
            reference = brief.template
            if reference is None:
                raise RegistryError("Selecciona la versión de plantilla.")
            if reference.component_id.startswith("template."):
                if reference.version != PARAMETRIC_VERSION:
                    raise RegistryError(
                        f"Selecciona la versión parametrizable {PARAMETRIC_VERSION} para una producción nueva."
                    )
                plan = create_template_plan(brief)
            else:
                try:
                    identifier = str(UUID(reference.component_id))
                    revision = int(reference.version.split(".")[0])
                    if reference.version != f"{revision}.0.0" or not 1 <= revision < 2_147_483_648:
                        raise ValueError
                except ValueError as error:
                    raise RegistryError(
                        "La referencia requiere un identificador y una revisión de plantilla de proyecto."
                    ) from error
                try:
                    authored = await ProjectTemplateStore(engine).get(
                        project_id, identifier, revision
                    )
                except TemplateMissing as error:
                    raise RegistryError(str(error)) from error
                plan = create_project_template_plan(brief, authored.plan)
            await RegistryStore(engine).freeze_for_plan(
                plan, template=reference if reference.component_id.startswith("template.") else None
            )
            return plan

        async def controlled_candidates(
            production: ProductionView, requirements: list[SceneRequirement]
        ) -> list[ResourceManifest]:
            return await RegistryStore(engine).creative_candidates(
                production.brief, requirements=requirements
            )

        production = ProductionStore(
            engine,
            storage,
            create_template_plan,
            readiness=readiness.check,
            template_materializer=materialize_template,
            creative_defaults=config.creative_defaults,
            controlled_creative_catalog=controlled_candidates
            if config.controlled_creative_pipeline
            else None,
            creative_knowledge=KnowledgeStore(engine).retrieve
            if config.controlled_creative_pipeline
            else None,
            chatgpt_readiness=chatgpt.readiness if chatgpt is not None else None,
        )

        async def process_result(message: MessageEnvelope) -> None:
            try:
                await production.receive(message)
            except SQLAlchemyError as error:
                _LOGGER.warning(
                    "Persistence failed while processing a result",
                    extra={
                        "correlation_id": message.correlation_id,
                        "message_id": message.message_id,
                        "job_id": message.job_id,
                    },
                )
                raise RuntimeError("Production result could not be committed") from error

        await broker.consume_results(process_result)
        app.state.services = Services(
            engine, ProjectStore(engine), production, broker, storage, config, readiness
        )
        tasks = [
            asyncio.create_task(_relay(production, broker)),
            asyncio.create_task(_reap(production)),
        ]
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            for task in tasks:
                with suppress(asyncio.CancelledError):
                    await task
    finally:
        await provider_http.aclose()
        if broker is not None:
            await broker.close()
        await engine.dispose()


def create_app(config: ApiConfig | None = None) -> FastAPI:
    app = FastAPI(
        title="APVE Generator",
        version="1.0.0",
        lifespan=lifespan,
        max_body_size=_UPLOAD_LIMIT + 8192,
    )
    app.state.config = config
    app.state.chatgpt = None
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "[::1]", "testserver", "api"]
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(STUDIO_ORIGINS),
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Last-Event-ID", "X-Correlation-ID"],
    )
    app.include_router(registry_router(_registry_engine))
    app.include_router(project_templates_router(_registry_engine, project_template_profile))
    app.include_router(analytics_router(_registry_engine))
    app.include_router(audio_router())
    app.include_router(intelligence_router(_registry_engine, require_worker, authorize_creative))
    app.include_router(chatgpt_router())

    @app.middleware("http")
    async def identify_request(request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get("X-Correlation-ID", "")
        request.state.correlation_id = incoming if _ID.fullmatch(incoming) else str(uuid4())
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = correlation(request)
        return response

    @app.exception_handler(Conflict)
    async def conflict_response(request: Request, error: Conflict) -> JSONResponse:
        _LOGGER.info("Production conflict", extra={"correlation_id": correlation(request)})
        return JSONResponse(status_code=409, content={"detail": str(error)})

    @app.exception_handler(ProductionUnavailable)
    async def unavailable_response(request: Request, error: ProductionUnavailable) -> JSONResponse:
        return JSONResponse(
            status_code=422
            if all(issue.category == "validation" for issue in error.readiness.issues)
            else 503,
            content=error.readiness.model_dump(),
        )

    @app.exception_handler(Missing)
    async def missing_response(request: Request, error: Missing) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(error)})

    @app.get("/health/live")
    async def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready")
    async def ready(request: Request) -> dict[str, str]:
        runtime = services(request)
        try:
            async with runtime.engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except SQLAlchemyError as error:
            raise HTTPException(503, "APVE database is unavailable") from error
        if not runtime.broker.connection.connected.is_set():
            raise HTTPException(503, "APVE broker is unavailable")
        return {"status": "ready"}

    @app.post("/api/v1/projects", status_code=201)
    async def create_project(request: Request, body: ProjectCreate) -> ProjectView:
        try:
            return await services(request).projects.create(body)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.get("/api/v1/projects")
    async def list_projects(
        request: Request,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> list[ProjectView]:
        return await services(request).projects.list(limit, offset)

    @app.get("/api/v1/projects/{identifier}")
    async def project(request: Request, identifier: UUID) -> ProjectView:
        found = await services(request).projects.get(str(identifier))
        if found is None:
            raise Missing("Project was not found")
        return found

    @app.exception_handler(ProjectMissing)
    async def project_missing(_request: Request, error: ProjectMissing) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(error)})

    @app.exception_handler(ProjectConflict)
    async def project_conflict(_request: Request, error: ProjectConflict) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(error)})

    @app.get("/api/v1/projects/{identifier}/config", response_model_exclude_unset=True)
    async def project_config(request: Request, identifier: UUID) -> ProjectConfigView:
        return await services(request).projects.get_config(str(identifier))

    @app.put("/api/v1/projects/{identifier}/config", response_model_exclude_unset=True)
    async def save_project_config(
        request: Request, identifier: UUID, body: ProjectConfigWrite
    ) -> ProjectConfigView:
        return await services(request).projects.save_config(str(identifier), body)

    @app.delete("/api/v1/projects/{identifier}", status_code=204, response_class=Response)
    async def delete_project(request: Request, identifier: UUID) -> Response:
        await services(request).projects.delete(str(identifier))
        return Response(status_code=204)

    @app.post("/api/v1/productions", status_code=201, response_model_exclude_unset=True)
    async def create_production(request: Request, body: ProductionCreate) -> ProductionView:
        return await services(request).productions.create(body)

    @app.get("/api/v1/productions", response_model_exclude_unset=True)
    async def list_productions(
        request: Request,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
        project_id: Annotated[UUID | None, Query(alias="projectId")] = None,
    ) -> list[ProductionView]:
        return await services(request).productions.list_productions(
            limit, offset, None if project_id is None else str(project_id)
        )

    @app.get("/api/v1/productions/{identifier}", response_model_exclude_unset=True)
    async def production(request: Request, identifier: UUID) -> ProductionView:
        return await services(request).productions.get(str(identifier))

    async def start_route(
        request: Request, identifier: UUID, body: StartRequest | None, *, retry: bool = False
    ) -> ProductionView:
        try:
            return await services(request).productions.start(
                str(identifier), correlation(request), retry=retry, request=body
            )
        except SQLAlchemyError as error:
            _LOGGER.warning("Production readiness could not verify PostgreSQL", exc_info=True)
            raise ProductionUnavailable(
                [
                    ReadinessIssue(
                        category="infrastructure",
                        code="POSTGRES_UNAVAILABLE",
                        message="Comprueba la conexión de PostgreSQL de APVE antes de volver a iniciar.",
                    )
                ]
            ) from error

    route_responses: dict[int | str, dict[str, object]] = {
        503: {"model": ProductionReadiness},
        422: {
            "description": "Request or production input validation failed",
            "content": {
                "application/json": {
                    "schema": {
                        "anyOf": [
                            {"$ref": "#/components/schemas/HTTPValidationError"},
                            {"$ref": "#/components/schemas/ProductionReadiness"},
                        ]
                    }
                }
            },
        },
    }

    @app.post(
        "/api/v1/productions/{identifier}/start",
        status_code=202,
        response_model_exclude_unset=True,
        responses=route_responses,
    )
    async def start(
        request: Request, identifier: UUID, body: StartRequest | None = None
    ) -> ProductionView:
        """Start an explicit action. Workflow 1.0 productions also accept the historical empty body."""
        return await start_route(request, identifier, body)

    @app.post(
        "/api/v1/productions/{identifier}/retry",
        status_code=202,
        response_model_exclude_unset=True,
        responses=route_responses,
    )
    async def retry(
        request: Request, identifier: UUID, body: StartRequest | None = None
    ) -> ProductionView:
        """Retry an explicit action. Workflow 1.0 productions also accept the historical empty body."""
        return await start_route(request, identifier, body, retry=True)

    @app.put("/api/v1/productions/{identifier}/execution-policy", response_model_exclude_unset=True)
    async def execution_policy(
        request: Request, identifier: UUID, body: ExecutionPolicyUpdate
    ) -> ProductionView:
        return await services(request).productions.update_execution_policy(str(identifier), body)

    @app.post("/api/v1/productions/{identifier}/cancel", response_model_exclude_unset=True)
    async def cancel(request: Request, identifier: UUID) -> ProductionView:
        return await services(request).productions.cancel(str(identifier), correlation(request))

    @app.get("/api/v1/productions/{identifier}/plans", response_model_exclude_unset=True)
    async def list_plans(request: Request, identifier: UUID) -> list[PlanView]:
        return await services(request).productions.list_plans(str(identifier))

    @app.post(
        "/api/v1/productions/{identifier}/plans", status_code=201, response_model_exclude_unset=True
    )
    async def add_plan(request: Request, identifier: UUID, body: PlanUpdate) -> ProductionView:
        return await services(request).productions.update_plan(
            str(identifier), body, correlation(request)
        )

    @app.put("/api/v1/productions/{identifier}/audio-settings", response_model_exclude_unset=True)
    async def set_audio_settings(
        request: Request, identifier: UUID, body: AudioSettingsUpdate
    ) -> ProductionView:
        """Save audio settings and an optional plan revision on an editable production.

        Generated audio uses the scene text and replaces any brief-wide script.
        Rendering requires narration in at least one scene when local audio is selected.
        """
        if body.voice_profile_id is not None and not any(
            profile.id == body.voice_profile_id for profile in await asyncio.to_thread(list_voices)
        ):
            raise HTTPException(422, "El perfil de voz local no existe.")
        return await services(request).productions.update_audio_settings(
            str(identifier), body, correlation(request)
        )

    @app.get("/api/v1/productions/{identifier}/events", response_class=StreamingResponse)
    async def event_stream(
        request: Request,
        identifier: UUID,
        last_event_id: Annotated[int | None, Header(ge=0)] = None,
        after: Annotated[int, Query(ge=0)] = 0,
    ) -> StreamingResponse:
        store = services(request).productions
        await store.get(str(identifier))

        async def stream() -> AsyncIterator[str]:
            cursor = max(after, last_event_id or 0)
            elapsed = 0
            while not await request.is_disconnected():
                batch = await store.events_since(str(identifier), cursor)
                for event in batch:
                    cursor = event.sequence
                    wire = json.dumps(event.wire(), separators=(",", ":"), ensure_ascii=False)
                    yield f"id: {cursor}\ndata: {wire}\n\n"
                if len(batch) == 100:
                    continue
                if elapsed % 10 == 0:
                    yield ": heartbeat\n\n"
                await asyncio.sleep(1)
                elapsed += 1

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/v1/productions/{identifier}/artifacts")
    async def list_artifacts(request: Request, identifier: UUID) -> list[ArtifactView]:
        return await services(request).productions.get_artifacts(str(identifier))

    @app.get("/api/v1/media/artifacts/{identifier}", response_class=FileResponse)
    async def download(
        request: Request, identifier: str, download_file: bool = False
    ) -> FileResponse:
        runtime = services(request)
        item = await runtime.productions.get_artifact(identifier)
        path = await asyncio.to_thread(runtime.storage.path, item.uri)
        if not await asyncio.to_thread(path.is_file):
            raise Missing("Artifact file is unavailable")
        return FileResponse(
            path,
            media_type=item.media_type,
            filename=path.name,
            content_disposition_type="attachment" if download_file else "inline",
        )

    async def persist_upload(
        runtime: Services, mime: str, project_id: str | None, chunks: AsyncIterator[bytes]
    ) -> ArtifactReference:
        extension = _AUDIO_UPLOADS.get(mime)
        if extension is None:
            raise HTTPException(
                415, "Send an audio file as the request body with its audio Content-Type"
            )
        if project_id is not None and await runtime.projects.get(project_id) is None:
            raise Missing("Project was not found")
        identifier = str(uuid4())
        uri = f"uploads/{identifier}.{extension}"
        path = await asyncio.to_thread(runtime.storage.path, uri)
        await asyncio.to_thread(path.parent.mkdir, parents=True, exist_ok=True)
        size = 0
        checksum = hashlib.sha256()
        target = await asyncio.to_thread(path.open, "xb")
        committed = False
        try:
            async for chunk in chunks:
                size += len(chunk)
                if size > _UPLOAD_LIMIT:
                    raise HTTPException(413, "Audio upload exceeds the allowed size")
                checksum.update(chunk)
                await asyncio.to_thread(target.write, chunk)
            await asyncio.to_thread(target.close)
            if size == 0:
                raise HTTPException(422, "The uploaded audio body is empty")
            reference = ArtifactReference.model_validate(
                {
                    "id": identifier,
                    "uri": uri,
                    "sha256": checksum.hexdigest(),
                    "mediaType": mime,
                    "byteSize": size,
                }
            )
            await runtime.productions.register_upload(reference, project_id)
            committed = True
            return reference
        finally:
            await asyncio.to_thread(target.close)
            if not committed:
                await asyncio.to_thread(path.unlink, missing_ok=True)

    @app.post(
        "/api/v1/media/uploads",
        status_code=201,
        response_model_exclude_unset=True,
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {
                    "multipart/form-data": {
                        "schema": {
                            "type": "object",
                            "required": ["file", "project_id"],
                            "properties": {
                                "file": {"type": "string", "format": "binary"},
                                "project_id": {"type": "string", "format": "uuid"},
                            },
                        },
                    }
                },
            }
        },
    )
    async def upload(request: Request, project_id: UUID | None = None) -> ArtifactReference:
        runtime = services(request)
        mime = request.headers.get("content-type", "").partition(";")[0].lower()
        if mime != "multipart/form-data":
            return await persist_upload(
                runtime, mime, None if project_id is None else str(project_id), request.stream()
            )
        async with request.form(max_files=1, max_fields=1, max_part_size=8192) as form:
            file = form.get("file")
            form_project = form.get("project_id")
            if not isinstance(file, UploadFile) or not isinstance(form_project, str):
                raise HTTPException(422, "Send file and project_id in the upload form")
            try:
                project = str(UUID(form_project))
            except ValueError as error:
                raise HTTPException(422, "project_id must be a valid UUID") from error

            async def file_chunks() -> AsyncIterator[bytes]:
                while chunk := await file.read(64 * 1024):
                    yield chunk

            return await persist_upload(
                runtime, (file.content_type or "").lower(), project, file_chunks()
            )

    async def audio_document(request: Request, identifier: UUID, kind: str) -> bytes:
        runtime = services(request)
        items = await runtime.productions.get_artifacts(str(identifier), current=True)
        item = next((item for item in reversed(items) if item.kind == kind), None)
        if item is None:
            raise Missing(f"The production has no {kind} artifact")
        path = await asyncio.to_thread(runtime.storage.path, item.uri)
        return await asyncio.to_thread(path.read_bytes)

    @app.get("/api/v1/productions/{identifier}/audio", response_model_exclude_unset=True)
    async def audio(request: Request, identifier: UUID) -> AudioManifest:
        return AudioManifest.model_validate_json(await audio_document(request, identifier, "audio"))

    @app.get("/api/v1/productions/{identifier}/alignment", response_model_exclude_unset=True)
    async def alignment(request: Request, identifier: UUID) -> WordAlignment:
        return WordAlignment.model_validate_json(
            await audio_document(request, identifier, "alignment")
        )

    async def subtitle_source(runtime: Services, identifier: UUID) -> SubtitleReviewSource:
        production = await runtime.productions.get(str(identifier))
        if production.state != State.COMPLETED:
            raise Missing("Los subtítulos editables estarán disponibles al completar el render.")
        artifacts = await runtime.productions.get_artifacts(str(identifier), current=True)
        captions = next((item for item in reversed(artifacts) if item.kind == "captions"), None)
        aligned = next((item for item in reversed(artifacts) if item.kind == "alignment"), None)
        if captions is None or aligned is None:
            raise Missing("La producción no tiene subtítulos y alineación registrados.")
        return SubtitleReviewSource(
            identifier, production.execution_version, captions.reference(), aligned.reference()
        )

    @app.get("/api/v1/productions/{identifier}/subtitle-review", response_model_exclude_unset=True)
    async def get_subtitle_review(request: Request, identifier: UUID) -> SubtitleReview:
        """Read the latest Inspector review of a completed execution's captions."""
        runtime = services(request)
        source = await subtitle_source(runtime, identifier)
        try:
            return await asyncio.to_thread(read_subtitle_review, runtime.storage, source)
        except (AudioError, ValueError, OSError) as error:
            raise Missing("No se pudo leer la revisión de subtítulos.") from error

    @app.put("/api/v1/productions/{identifier}/subtitle-review", response_model_exclude_unset=True)
    async def set_subtitle_review(
        request: Request, identifier: UUID, body: SubtitleReviewEdit
    ) -> SubtitleReview:
        """Save an independent caption review. Published render artifacts retain their hashes."""
        runtime = services(request)
        source = await subtitle_source(runtime, identifier)
        try:
            return await asyncio.to_thread(write_subtitle_review, runtime.storage, source, body)
        except SubtitleReviewConflict as error:
            raise Conflict(str(error)) from error
        except AudioError as error:
            raise HTTPException(422, str(error)) from error
        except (ValueError, FileNotFoundError) as error:
            raise Missing("No se pudo abrir la pista de subtítulos de la producción.") from error

    @app.put("/internal/v1/workers/availability", status_code=204)
    async def worker_availability(
        request: Request,
        body: WorkerAvailability,
        authorization: Annotated[str | None, Header()] = None,
    ) -> Response:
        require_worker(request, authorization)
        services(request).production_readiness.record(body)
        return Response(status_code=204)

    @app.post("/internal/v1/jobs/{identifier}/lease")
    async def lease(
        request: Request,
        identifier: UUID,
        body: WorkerLease,
        authorization: Annotated[str | None, Header()] = None,
    ) -> LeaseView:
        require_worker(request, authorization)
        return await services(request).productions.lease(str(identifier), body)

    @app.post("/internal/v1/jobs/{identifier}/heartbeat")
    async def heartbeat(
        request: Request,
        identifier: UUID,
        body: WorkerHeartbeat,
        authorization: Annotated[str | None, Header()] = None,
    ) -> LeaseView:
        require_worker(request, authorization)
        return await services(request).productions.heartbeat(str(identifier), body.fencing_token)

    @app.get("/internal/v1/jobs/{identifier}/input")
    async def job_input(
        request: Request,
        identifier: UUID,
        fencing_token: Annotated[int, Query(ge=1)],
        authorization: Annotated[str | None, Header()] = None,
    ) -> dict[str, object]:
        require_worker(request, authorization)
        runtime = services(request)
        data = await runtime.productions.job_input(str(identifier), fencing_token)
        registry = RegistryStore(runtime.engine)
        if (
            data["jobKind"] in {"creative.plan", "creative.compose"}
            and "creativeCatalog" not in data
        ):
            brief = ProductionBrief.model_validate(data["brief"])
            locked = (
                CreativePlan.model_validate(data["narrativePlan"])
                if "narrativePlan" in data
                else None
            )
            layout = locked.narrative_layout if locked else None
            candidates = await registry.creative_candidates(
                brief,
                requirements=layout.scene_requirements if layout else (),
            )
            data["creativeCatalog"] = [item.wire() for item in candidates]
        if data["stage"] == "COMPILING":
            plan = CreativePlan.model_validate(data["plan"])
            try:
                # The renderer must use the approved catalogue as it existed when compiling this plan.
                data["registrySnapshot"] = (await registry.freeze_for_plan(plan)).wire()
            except RegistryError as error:
                data["registryValidationError"] = str(error)
        return data

    @app.get("/internal/v1/jobs/{identifier}/chatgpt-access", include_in_schema=False)
    async def chatgpt_access(
        request: Request,
        identifier: UUID,
        fencing_token: Annotated[int, Query(ge=1)],
        authorization: Annotated[str | None, Header()] = None,
    ) -> JSONResponse:
        require_worker(request, authorization)
        _, brief = await authorize_creative(str(identifier), fencing_token, request, "narrative")
        if (
            brief.creative_settings is None
            or brief.creative_settings.narrative_provider != "CHATGPT"
        ):
            raise HTTPException(
                403, "El trabajo no tiene autorizado el proveedor narrativo ChatGPT."
            )
        chatgpt: ChatGPTSession | None = request.app.state.chatgpt
        private = {"Cache-Control": "no-store"}
        if chatgpt is None:
            return JSONResponse({"code": CHATGPT_UNAVAILABLE}, status_code=503, headers=private)
        try:
            access = await chatgpt.access(brief.creative_settings.chatgpt_narrative)
        except ChatGPTError as error:
            return JSONResponse({"code": error.code}, status_code=503, headers=private)
        return JSONResponse(
            {
                "accessToken": access.access_token,
                "model": access.model,
                **(
                    {"reasoningEffort": access.reasoning_effort}
                    if access.reasoning_effort is not None
                    else {}
                ),
            },
            headers=private,
        )

    @app.get("/api/v1/creative/providers", response_model_exclude_none=True)
    async def creative_providers(request: Request, response: Response) -> CreativeProvidersView:
        runtime = services(request)
        defaults: CreativeProviderSettings = runtime.config.creative_defaults or provider_defaults()
        narrative_issues, visual_issues = await asyncio.gather(
            runtime.production_readiness.check(("creative.narrative",), None, False),
            runtime.production_readiness.check(("creative.compose",), None, False),
        )
        chatgpt: ChatGPTSession | None = request.app.state.chatgpt
        status = (
            await chatgpt.status()
            if chatgpt is not None
            else ChatGPTStatus(
                configured=False,
                message="Configura el directorio privado de ChatGPT en la API local.",
            )
        )
        response.headers["Cache-Control"] = "no-store"
        return CreativeProvidersView(
            defaults=defaults,
            chatGPT=status,
            codex=CodexReadiness(
                narrative=narrative_issues,
                audiovisual=visual_issues,
                models=runtime.production_readiness.codex_models(),
            ),
        )

    return app


app = create_app()
