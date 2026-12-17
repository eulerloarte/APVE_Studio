"""Deterministic Markdown projection. Structured checkpoints remain authoritative."""

import json
import re
from collections.abc import Mapping, Sequence

from apve.shared_kernel.contracts import (
    CinematicPlan,
    CreativeAssembly,
    CreativeStage,
    NarrativePlan,
)

from .creative_assembly import CheckpointOutput


def _json(value: object) -> str:
    if value is None:
        return "No disponible."
    document = json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False)
    fence = "\u0060" * max(
        3, 1 + max((len(run) for run in re.findall("\u0060+", document)), default=0)
    )
    return f"{fence}json\n{document}\n{fence}"


def export_creative_brain(
    production_id: str,
    plan_version: int,
    checkpoints: Mapping[CreativeStage, CheckpointOutput],
    *,
    history: Sequence[dict[str, object]] = (),
    execution: dict[str, object] | None = None,
) -> str:
    def value(stage: CreativeStage) -> object:
        result = checkpoints.get(stage)
        return result.value if result else None

    t01 = value("T01")
    t06 = value("T06")
    t08 = value("T08")
    narrative = NarrativePlan.model_validate(t01) if t01 else None
    cinematic = (
        CinematicPlan.model_validate(t06)
        if (
            t06
            and checkpoints["T06"].unit.outputs
            and checkpoints["T06"].unit.outputs[0].contract == "cinematic-plan"
        )
        else None
    )
    assembly = (
        CreativeAssembly.model_validate(t08)
        if (
            t08
            and checkpoints["T08"].unit.outputs
            and checkpoints["T08"].unit.outputs[0].contract == "creative-assembly"
        )
        else None
    )
    layout = narrative.plan.narrative_layout if narrative else None
    ordered = [checkpoints[key].unit for key in sorted(checkpoints)]
    sections = [
        (
            "Identificación, revisión y configuración",
            {"productionId": production_id, "planVersion": plan_version},
        ),
        ("Production Brief y tipología", value("T00")),
        (
            "Guion, StoryBeats y Claims Ledger",
            {
                "script": narrative.editorial_script,
                "storyBeats": [item.wire() for item in layout.story_beats] if layout else [],
                "claims": [item.wire() for item in narrative.claims],
                "classifications": [item.wire() for item in narrative.classifications],
                "relations": [item.wire() for item in narrative.relations],
            }
            if narrative
            else None,
        ),
        (
            "Narración y referencias temporales",
            {"speech": value("T02"), "timeline": value("T03")} if value("T02") else None,
        ),
        ("Dirección cinematográfica", cinematic.direction.wire() if cinematic else value("T04")),
        (
            "Scene Requirements y Visual Intent",
            [item.wire() for item in layout.scene_requirements] if layout else None,
        ),
        (
            "Recursos, estrategias y Scene Recipes",
            [item.wire() for item in cinematic.assignments] if cinematic else value("T05"),
        ),
        (
            "Escenas, shots y Scene Graph",
            {
                "scenes": [item.wire() for item in narrative.plan.scenes] if narrative else [],
                "shots": [item.wire() for item in cinematic.shots] if cinematic else [],
            }
            if narrative
            else None,
        ),
        (
            "Personajes, objetos, cámaras e interacciones",
            {
                "entities": [item.wire() for item in cinematic.direction.entities],
                "cameras": {shot.id: shot.camera.wire() for shot in cinematic.shots if shot.camera},
                "interactions": {
                    shot.id: [action.wire() for action in shot.actions if action.with_slot_id]
                    for shot in cinematic.shots
                },
            }
            if cinematic
            else None,
        ),
        (
            "Acciones, animaciones y Semantic Anchors",
            {
                shot.id: {
                    "actions": [action.wire() for action in shot.actions],
                    "layers": [item.wire() for item in shot.layers],
                }
                for shot in cinematic.shots
            }
            if cinematic
            else None,
        ),
        (
            "Decisiones y justificaciones registradas",
            [
                {
                    "shotId": shot.id,
                    "slotId": slot.id,
                    "purpose": slot.purpose,
                    "justification": slot.text_rationale or "No disponible.",
                }
                for scene in cinematic.direction.scenes
                for shot in scene.shots
                for slot in shot.slots
            ]
            if cinematic
            else None,
        ),
        (
            "Proveedores, skills y versiones",
            [
                {
                    "stage": unit.stage,
                    "provider": unit.provider,
                    "provenance": unit.provenance,
                    "model": unit.model,
                    "skills": [skill.wire() for skill in unit.skills],
                    "batches": [batch.wire() for batch in unit.batches or []],
                    **(
                        {"knowledge": [use.wire() for use in unit.knowledge]}
                        if unit.knowledge
                        else {}
                    ),
                }
                for unit in ordered
            ],
        ),
        (
            "Capacidades faltantes y restricciones",
            {
                "constraints": cinematic.direction.constraints,
                "missing": {row.scene_id: row.missing for row in cinematic.assignments},
                "reuse": "Las versiones y licencias deben verificarse en Registry para cada producción.",
            }
            if cinematic
            else None,
        ),
        (
            "Validación y Quality Gates",
            {
                "structural": assembly.validation.wire() if assembly else None,
                "coverage": assembly.coverage.wire() if assembly else None,
                "execution": execution,
            },
        ),
        (
            "Historial y referencias a artefactos estructurados",
            {
                "history": list(history),
                "contentHash": assembly.manifest.content_hash if assembly else None,
                "checkpoints": [
                    {
                        "stage": unit.stage,
                        "workUnitId": unit.id,
                        "revision": unit.revision,
                        "state": unit.state,
                        "outputs": [ref.wire() for ref in unit.outputs],
                    }
                    for unit in ordered
                ],
            },
        ),
    ]
    return (
        "# Creative Brain\n\n"
        + "\n\n".join(f"## {heading}\n\n{_json(content)}" for heading, content in sections)
        + "\n"
    )
