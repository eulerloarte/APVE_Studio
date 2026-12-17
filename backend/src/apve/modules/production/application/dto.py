from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from apve.shared_kernel.contracts import (
    ArtifactReference,
    ChatGPTNarrativeSettings,
    CodexModelSelection,
    CreativePlan,
    NarrativeProfile,
    ProductionBrief,
    Typology,
)

from ..domain.workflow import LEGACY_WORKFLOW_VERSION, ExecutionPolicy, JobKind, PlanOrigin, State


class NewNarrativeProfile(NarrativeProfile):
    typologies: list[Typology] | None = None  # pyright: ignore[reportIncompatibleVariableOverride]


class NewProductionBrief(ProductionBrief):
    mode: Literal["MANUAL", "TEMPLATE", "ASSISTED"]  # pyright: ignore[reportIncompatibleVariableOverride]
    narrative_profile: NewNarrativeProfile | None = Field(  # pyright: ignore[reportIncompatibleVariableOverride]
        default=None, alias="narrativeProfile"
    )


class ProductionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str = Field(alias="projectId", min_length=1, max_length=36)
    brief: NewProductionBrief
    narrative_provider: Literal["CODEX_SDK", "CHATGPT"] | None = Field(
        default=None, alias="narrativeProvider"
    )
    chatgpt_narrative: ChatGPTNarrativeSettings | None = Field(
        default=None, alias="chatgptNarrative"
    )
    codex_selection: CodexModelSelection | None = Field(default=None, alias="codexSelection")
    plan: CreativePlan | None = None
    plan_origin: Literal["provided", "reused", "template"] | None = Field(
        default=None, alias="planOrigin"
    )

    @model_validator(mode="after")
    def validate_route(self) -> "ProductionCreate":
        if self.brief.creative_settings is not None:
            raise ValueError("La configuración efectiva del proveedor la fija APVE.")
        if self.narrative_provider and self.brief.mode != "ASSISTED":
            raise ValueError("El proveedor narrativo requiere el modo Asistido.")
        if self.codex_selection is not None and self.brief.mode != "ASSISTED":
            raise ValueError("La selección de Codex SDK requiere el modo Asistido.")
        if self.chatgpt_narrative is not None and self.narrative_provider != "CHATGPT":
            raise ValueError(
                "Selecciona ChatGPT como proveedor para configurar su modelo narrativo."
            )
        if self.brief.execution_policy and self.brief.mode != "ASSISTED":
            raise ValueError("La política de ejecución es exclusiva del modo Asistido.")
        if self.brief.mode == "TEMPLATE" and self.brief.template is None:
            raise ValueError("Selecciona una versión de plantilla.")
        if self.brief.mode != "TEMPLATE" and self.brief.template_parameters is not None:
            raise ValueError("Los parámetros de plantilla requieren el modo Plantilla.")
        if self.plan_origin and self.plan is None:
            raise ValueError("El origen requiere un plan.")
        if self.plan_origin == "template" and self.brief.mode != "TEMPLATE":
            raise ValueError("El origen de plantilla requiere una referencia de plantilla.")
        return self


class ProductionView(BaseModel):
    id: str
    project_id: str = Field(serialization_alias="projectId")
    state: State
    version: int
    plan_version: int = Field(serialization_alias="planVersion")
    execution_version: int = Field(serialization_alias="executionVersion")
    workflow_type: Literal["GENERATOR"] = Field(serialization_alias="workflowType")
    workflow_version: str = Field(serialization_alias="workflowVersion")
    snapshot_id: str | None = Field(serialization_alias="snapshotId")
    brief: ProductionBrief
    created_at: datetime = Field(serialization_alias="createdAt")
    updated_at: datetime = Field(serialization_alias="updatedAt")

    @property
    def effective_policy(self) -> ExecutionPolicy:
        if self.brief.mode != "ASSISTED":
            return "CONTINUOUS"
        return self.brief.execution_policy or (
            "CONTINUOUS" if self.workflow_version == LEGACY_WORKFLOW_VERSION else "REVIEW_REQUIRED"
        )


class StartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["generate", "render", "approve"]
    expected_version: int = Field(alias="expectedVersion", ge=1)
    expected_plan_version: int | None = Field(default=None, alias="expectedPlanVersion", ge=1)
    codex_selection: CodexModelSelection | None = Field(default=None, alias="codexSelection")
    chatgpt_narrative: ChatGPTNarrativeSettings | None = Field(
        default=None, alias="chatgptNarrative"
    )

    @model_validator(mode="after")
    def require_plan_version(self) -> "StartRequest":
        if self.action != "generate" and self.expected_plan_version is None:
            raise ValueError("Indica la versión vigente del plan.")
        if self.action != "generate" and (
            self.chatgpt_narrative is not None or self.codex_selection is not None
        ):
            raise ValueError("El modelo creativo se configura al generar un plan nuevo.")
        return self


class ExecutionPolicyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(alias="expectedVersion", ge=1)
    execution_policy: ExecutionPolicy = Field(alias="executionPolicy")


class ReadinessIssue(BaseModel):
    category: Literal["infrastructure", "execution", "validation"]
    code: str
    message: str


class ProductionReadiness(BaseModel):
    ready: bool
    issues: list[ReadinessIssue]


class ProductionUnavailable(ValueError):
    def __init__(self, issues: list[ReadinessIssue]) -> None:
        super().__init__(" ".join(issue.message for issue in issues))
        self.readiness = ProductionReadiness(ready=False, issues=issues)


class PlanUpdate(BaseModel):
    expected_version: int = Field(alias="expectedVersion", ge=1)
    plan: CreativePlan


class AudioSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(alias="expectedVersion", ge=1)
    audio_mode: Literal["generated", "none"] = Field(alias="audioMode")
    voice_profile_id: str | None = Field(
        default=None,
        alias="voiceProfileId",
        max_length=128,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$",
    )
    plan: CreativePlan | None = None

    @model_validator(mode="after")
    def validate_voice(self) -> "AudioSettingsUpdate":
        if self.audio_mode == "generated" and self.voice_profile_id is None:
            raise ValueError("Selecciona una voz local para generar la narración.")
        if self.audio_mode == "none" and self.voice_profile_id is not None:
            raise ValueError("Una producción sin narración no admite un perfil de voz.")
        return self


class PlanView(BaseModel):
    version: int
    plan: CreativePlan
    created_at: datetime = Field(serialization_alias="createdAt")
    origin: PlanOrigin | None = None


class WorkerLease(BaseModel):
    worker_id: str = Field(alias="workerId", min_length=1, max_length=128)
    attempt: int = Field(ge=1, le=100)


class WorkerHeartbeat(BaseModel):
    fencing_token: int = Field(alias="fencingToken", ge=1)


class LeaseView(BaseModel):
    fencing_token: int = Field(serialization_alias="fencingToken")
    expires_at: datetime = Field(serialization_alias="expiresAt")
    lease_seconds: int = Field(serialization_alias="leaseSeconds")


class JobRecord(BaseModel):
    id: str
    production_id: str
    execution_version: int
    plan_version: int
    production_version: int
    snapshot_id: str | None
    kind: JobKind
    stage: State
    status: Literal["PENDING", "LEASED", "SUCCEEDED", "FAILED", "CANCELLED"]
    attempt: int
    fencing_token: int
    worker_id: str | None
    lease_until: datetime | None
    deadline: datetime | None
    available_at: datetime
    created_at: datetime
    correlation_id: str


class ArtifactView(BaseModel):
    id: str
    uri: str
    sha256: str
    byte_size: int = Field(serialization_alias="byteSize")
    media_type: str = Field(serialization_alias="mediaType")
    kind: str

    def reference(self) -> ArtifactReference:
        return ArtifactReference.model_validate(self.model_dump(by_alias=True, exclude={"kind"}))


class OutboxRecord(BaseModel):
    id: str
    job_id: str
    routing_key: str
    body: dict[str, object]
    attempt: int
