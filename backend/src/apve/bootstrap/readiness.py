from time import monotonic
from typing import Annotated

import httpx
from pydantic import BaseModel, ConfigDict, Field

from apve.infrastructure.messaging.rabbit import (
    COMMANDS,
    EVENTS,
    RESULTS,
    RESULTS_KEY,
    RabbitBroker,
    inspect_topology,
)
from apve.modules.audio.public import known_voice
from apve.modules.production.public import JobKind, ReadinessIssue
from apve.shared_kernel.contracts import CodexModelSelection, ProductionBrief

type CheckCode = Annotated[str, Field(pattern=r"^[A-Z_]{3,64}$")]
_ISSUE_MESSAGES = {
    "CODEX_AUTH_REQUIRED": "Inicia sesión con ChatGPT mediante codex:login en el worker creativo.",
    "CODEX_QUOTA_EXHAUSTED": "La cuenta de Codex alcanzó su cuota. Comprueba cuándo se restablece.",
    "CODEX_UNAVAILABLE": "Comprueba la CLI de Codex y la conectividad de su worker con ChatGPT.",
    "CODEX_VERSION_INCOMPATIBLE": "Usa el binario de Codex 0.172.0 incluido con el SDK.",
    "CHATGPT_WORKER_UPDATE_REQUIRED": "Reinicia el Creative Worker con la versión que admite narrativa con ChatGPT.",
    "AUDIO_ENGINE_UNAVAILABLE": "Instala FFmpeg, WhisperX, el modelo CTC y Punkt en el worker de audio.",
    "AUDIO_PIPER_UNAVAILABLE": "Instala el motor Piper en el worker de audio.",
    "AUDIO_TRANSCRIPTION_UNAVAILABLE": "Instala el modelo ASR en el worker de audio o aporta el guion.",
    "AUDIO_VOICE_UNAVAILABLE": "Instala el perfil de voz seleccionado en el worker de audio.",
    "QUALITY_MEDIA_TOOLS_UNAVAILABLE": "Instala FFmpeg y FFprobe en el entorno del worker de calidad.",
    "RENDER_BROWSER_UNAVAILABLE": "Comprueba el ejecutable del navegador configurado para render.",
    "RENDER_CONFIGURATION_INVALID": "Configura APVE_RENDER_CONCURRENCY con un entero entre 1 y 12.",
    "WORKER_STORAGE_UNAVAILABLE": "Comprueba la ruta y permisos del almacenamiento compartido.",
}


type CheckEffort = Annotated[str, Field(min_length=1, max_length=8)]


class CodexModelInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: Annotated[str, Field(pattern=r"^[A-Za-z0-9_.:-]{1,128}$")]
    display_name: str = Field(alias="displayName", min_length=1, max_length=200)
    reasoning_efforts: list[CheckEffort] = Field(alias="reasoningEfforts", max_length=6)
    default_reasoning_effort: CheckEffort | None = Field(
        default=None, alias="defaultReasoningEffort"
    )


class WorkerAvailability(BaseModel):
    model_config = ConfigDict(extra="forbid")

    worker_id: str = Field(alias="workerId", pattern=r"^[a-z]+-[0-9a-f-]{36}$", max_length=64)
    checks: dict[JobKind, CheckCode | None] = Field(min_length=1, max_length=5)
    voices: list[Annotated[str, Field(max_length=128)]] = Field(
        default_factory=list, max_length=100
    )
    transcription: bool = False
    chatgpt_narrative: bool = Field(default=False, alias="chatgptNarrative")
    chatgpt_narrative_settings: bool = Field(default=False, alias="chatgptNarrativeSettings")
    codex_models: list[CodexModelInfo] = Field(
        default_factory=list[CodexModelInfo], max_length=100, alias="codexModels"
    )


class ProductionReadinessCheck:
    def __init__(self, broker: RabbitBroker, amqp_url: str, management_url: str | None) -> None:
        self.broker = broker
        self.amqp_url = amqp_url
        self.management_url = management_url
        self.workers: dict[str, tuple[float, WorkerAvailability]] = {}

    def record(self, worker: WorkerAvailability) -> None:
        now = monotonic()
        for identifier, (expiry, _) in tuple(self.workers.items()):
            if expiry <= now:
                del self.workers[identifier]
        self.workers[worker.worker_id] = (now + 50, worker)

    def codex_models(self) -> list[CodexModelInfo]:
        now = monotonic()
        current = [
            (expiry, worker.codex_models)
            for expiry, worker in self.workers.values()
            if expiry > now and "creative.compose" in worker.checks and worker.codex_models
        ]
        return max(current, key=lambda item: item[0])[1] if current else []

    @staticmethod
    def _codex_model_issue(
        worker: WorkerAvailability, selection: CodexModelSelection
    ) -> ReadinessIssue | None:
        if not worker.codex_models:
            return ReadinessIssue(
                category="execution",
                code="CODEX_MODEL_CATALOG_UNAVAILABLE",
                message="Actualiza el estado del Creative Worker y el catálogo de Codex SDK.",
            )
        model = next((item for item in worker.codex_models if item.slug == selection.model), None)
        if model is None:
            return ReadinessIssue(
                category="validation",
                code="CODEX_MODEL_UNAVAILABLE",
                message="El modelo seleccionado ya no aparece en el catálogo de Codex SDK.",
            )
        if (
            selection.reasoning_effort is not None
            and selection.reasoning_effort not in model.reasoning_efforts
        ):
            return ReadinessIssue(
                category="validation",
                code="CODEX_REASONING_UNSUPPORTED",
                message="Selecciona un nivel de razonamiento compatible con el modelo de Codex SDK.",
            )
        return None

    async def check(
        self,
        required: tuple[JobKind, ...],
        brief: ProductionBrief | None,
        transcribe: bool,
    ) -> list[ReadinessIssue]:
        if "audio.generate" in required and not known_voice(
            brief.voice_profile_id if brief else None
        ):
            return [
                ReadinessIssue(
                    category="validation",
                    code="AUDIO_VOICE_UNKNOWN",
                    message="Selecciona un perfil de voz local reconocido.",
                )
            ]
        if not self.broker.connection.connected.is_set():
            return [
                ReadinessIssue(
                    category="infrastructure",
                    code="RABBITMQ_UNAVAILABLE",
                    message="Comprueba que RabbitMQ esté disponible para la API de APVE.",
                )
            ]
        try:
            topology = await inspect_topology(self.amqp_url, self.management_url)
        except (TimeoutError, httpx.HTTPError, ValueError, KeyError, TypeError):
            return [
                ReadinessIssue(
                    category="infrastructure",
                    code="RABBITMQ_TOPOLOGY_UNAVAILABLE",
                    message="Comprueba el endpoint de gestión de RabbitMQ y el acceso al vhost de APVE.",
                )
            ]

        issues: list[ReadinessIssue] = []
        now = monotonic()
        routes = [(COMMANDS, f"apve.{kind}", f"{kind}.v1", kind) for kind in required]
        for exchange, queue, key, kind in [*routes, (EVENTS, RESULTS, RESULTS_KEY, None)]:
            if queue not in topology.queues:
                issues.append(
                    ReadinessIssue(
                        category="execution",
                        code="QUEUE_MISSING",
                        message=f"Falta la cola {queue}. Inicia el servicio que consume {key}.",
                    )
                )
                continue
            if (exchange, queue, key) not in topology.bindings:
                issues.append(
                    ReadinessIssue(
                        category="infrastructure",
                        code="BINDING_MISSING",
                        message=f"Falta el binding {key} hacia {queue}. Restablece la topología de APVE.",
                    )
                )
                continue
            consumers = topology.consumers.get(queue, set())
            if not consumers:
                issues.append(
                    ReadinessIssue(
                        category="execution",
                        code="CONSUMER_MISSING",
                        message=f"La cola {queue} no tiene consumidores. Inicia su servicio.",
                    )
                )
                continue
            if kind is None:
                continue
            for tag in sorted(consumers):
                identifier, _, tag_kind = tag.partition(":")
                expiry, worker = self.workers.get(identifier, (0, None))
                if worker is None or expiry <= now or tag_kind != kind or kind not in worker.checks:
                    issues.append(
                        ReadinessIssue(
                            category="execution",
                            code="WORKER_UNVERIFIED",
                            message=f"Verifica la versión, conexión con la API y credenciales del worker de {kind}.",
                        )
                    )
                    continue
                code = worker.checks[kind]
                settings = brief.creative_settings if brief is not None else None
                chatgpt_job = (
                    kind == "creative.narrative"
                    and settings is not None
                    and settings.narrative_provider == "CHATGPT"
                )
                if chatgpt_job:
                    if not worker.chatgpt_narrative_settings:
                        code = "CHATGPT_WORKER_UPDATE_REQUIRED"
                    elif code and code.startswith("CODEX_"):
                        code = None
                elif (
                    not code
                    and kind.startswith("creative.")
                    and settings is not None
                    and settings.codex_selection is not None
                ):
                    issue = self._codex_model_issue(worker, settings.codex_selection)
                    if issue is not None:
                        issues.append(issue)
                if (
                    not code
                    and kind == "audio.generate"
                    and brief is not None
                    and brief.voice_profile_id not in worker.voices
                ):
                    code = "AUDIO_VOICE_UNAVAILABLE"
                if not code and kind == "audio.align" and transcribe and not worker.transcription:
                    code = "AUDIO_TRANSCRIPTION_UNAVAILABLE"
                if code:
                    issues.append(
                        ReadinessIssue(
                            category="execution",
                            code=code,
                            message=_ISSUE_MESSAGES.get(
                                code, f"Revisa los diagnósticos del worker de {kind}."
                            ),
                        )
                    )
        return list({(issue.code, issue.message): issue for issue in issues}.values())
