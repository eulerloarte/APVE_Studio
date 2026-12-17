from enum import StrEnum
from typing import Literal


class State(StrEnum):
    CREATED = "CREATED"
    PLANNING = "PLANNING"
    PLAN_VALIDATED = "PLAN_VALIDATED"
    AUDIO_GENERATING = "AUDIO_GENERATING"
    AUDIO_ALIGNING = "AUDIO_ALIGNING"
    AUDIO_READY = "AUDIO_READY"
    COMPILING = "COMPILING"
    COMPILED = "COMPILED"
    PREVIEW_RENDERING = "PREVIEW_RENDERING"
    PREVIEW_READY = "PREVIEW_READY"
    QUALITY_CHECKING = "QUALITY_CHECKING"
    QUALITY_APPROVED = "QUALITY_APPROVED"
    RENDERING = "RENDERING"
    FINAL_VALIDATING = "FINAL_VALIDATING"
    COMPLETED = "COMPLETED"
    WAITING_FOR_AUTH = "WAITING_FOR_AUTH"
    WAITING_FOR_QUOTA = "WAITING_FOR_QUOTA"
    WAITING_FOR_ASSET = "WAITING_FOR_ASSET"
    NEEDS_REPAIR = "NEEDS_REPAIR"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


type JobKind = Literal[
    "creative.plan",
    "creative.narrative",
    "creative.compose",
    "creative.repair",
    "creative.review",
    "audio.generate",
    "audio.transcribe",
    "audio.align",
    "audio.captions",
    "audio.mix",
    "render.compile",
    "render.preview",
    "render.scene",
    "render.final",
    "quality.validate",
]

type ExecutionPolicy = Literal["REVIEW_REQUIRED", "CONTINUOUS"]
type PlanOrigin = Literal["provided", "reused", "template", "assisted"]

WORKFLOW_VERSION = "1.2.0"
EDITORIAL_WORKFLOW_VERSION = "1.3.0"
LEGACY_WORKFLOW_VERSION = "1.0.0"
RENDER_JOBS: tuple[JobKind, ...] = (
    "render.compile",
    "render.preview",
    "quality.validate",
    "render.final",
)

TERMINAL = frozenset({State.COMPLETED, State.CANCELLED})
BLOCKED = frozenset(
    {
        State.WAITING_FOR_AUTH,
        State.WAITING_FOR_QUOTA,
        State.WAITING_FOR_ASSET,
        State.NEEDS_REPAIR,
        State.FAILED,
    }
)
EDITABLE = frozenset({State.CREATED, State.PLAN_VALIDATED, *BLOCKED})

SUCCESS_TRANSITIONS: dict[State, tuple[State, ...]] = {
    State.PLANNING: (State.PLANNING, State.PLAN_VALIDATED, State.AUDIO_ALIGNING),
    State.AUDIO_GENERATING: (State.AUDIO_ALIGNING,),
    State.AUDIO_ALIGNING: (State.AUDIO_READY,),
    State.COMPILING: (State.COMPILED, State.PREVIEW_RENDERING),
    State.PREVIEW_RENDERING: (State.PREVIEW_READY, State.QUALITY_CHECKING),
    State.QUALITY_CHECKING: (State.QUALITY_APPROVED, State.RENDERING),
    State.RENDERING: (State.FINAL_VALIDATING,),
    State.FINAL_VALIDATING: (State.COMPLETED,),
}

STAGE_JOBS: dict[State, JobKind] = {
    State.PLANNING: "creative.plan",
    State.AUDIO_GENERATING: "audio.generate",
    State.AUDIO_ALIGNING: "audio.align",
    State.COMPILING: "render.compile",
    State.PREVIEW_RENDERING: "render.preview",
    State.QUALITY_CHECKING: "quality.validate",
    State.RENDERING: "render.final",
    State.FINAL_VALIDATING: "quality.validate",
}


class Conflict(ValueError):
    """The requested action is incompatible with the current workflow version or state."""


class Missing(LookupError):
    """An APVE resource could not be found."""


def validate_transition(current: State, target: State) -> None:
    if current in TERMINAL:
        raise Conflict(f"A {current.value} production cannot transition")
    if target == State.CANCELLED:
        return
    if current in STAGE_JOBS and target in BLOCKED:
        return
    if current in EDITABLE and target in {State.PLANNING, State.PLAN_VALIDATED}:
        return
    if current == State.PLAN_VALIDATED and target in {
        State.AUDIO_GENERATING,
        State.AUDIO_ALIGNING,
        State.AUDIO_READY,
    }:
        return
    if current == State.AUDIO_READY and target in {State.COMPILING, State.PLANNING}:
        return
    steps = SUCCESS_TRANSITIONS.get(current, ())
    if target in steps:
        return
    if (current, target) in {
        (State.COMPILED, State.PREVIEW_RENDERING),
        (State.PREVIEW_READY, State.QUALITY_CHECKING),
        (State.QUALITY_APPROVED, State.RENDERING),
    }:
        return
    raise Conflict(f"Invalid production transition: {current.value} → {target.value}")
