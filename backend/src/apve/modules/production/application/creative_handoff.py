import hashlib
import json

from apve.shared_kernel.contracts import (
    CreativeNarrative,
    CreativePlan,
    CreativeProviderSettings,
    ProductionBrief,
)
from apve.shared_kernel.narrative import creative_narrative_inputs, materialize_narrative

CHATGPT_UNAVAILABLE = "CHATGPT_PLAN_AUTHORIZATION_UNVERIFIED"
CHATGPT_DIAGNOSTIC = (
    "Conecta ChatGPT y autoriza a APVE a usar tu plan en Configuración → Proveedores creativos."
)


def provider_defaults(**settings: object) -> CreativeProviderSettings:
    return CreativeProviderSettings.model_validate(
        {
            "schemaVersion": "1.0.0",
            "narrativeProvider": "CODEX_SDK",
            "audiovisualProvider": "CODEX_SDK",
            "timeoutSeconds": 120,
            "concurrency": 1,
            **settings,
        }
    )


def context_hash(brief: ProductionBrief) -> str:
    context = brief.wire()
    for key in ("executionPolicy", "importedAudio", "voiceProfileId"):
        context.pop(key, None)
    settings = brief.creative_settings
    if (
        settings is not None
        and settings.narrative_provider == "CHATGPT"
        and settings.codex_selection is not None
    ):
        context["creativeSettings"] = {
            key: value for key, value in settings.wire().items() if key != "codexSelection"
        }
    return hashlib.sha256(
        json.dumps(context, sort_keys=True, ensure_ascii=True).encode()
    ).hexdigest()


def definitive_script(brief: ProductionBrief) -> CreativePlan | None:
    if (
        not brief.script
        or not brief.script.strip()
        or brief.creative_prompt
        or brief.narrative_description
    ):
        return None
    count = min(12, sum(part.source_id == "script" for part in creative_narrative_inputs(brief)))
    return materialize_narrative(
        brief,
        CreativePlan.model_validate(
            {
                "schemaVersion": "1.0.0",
                "title": brief.topic,
                "narrative": brief.objective,
                "scenes": [
                    {
                        "id": f"scene-{index + 1}",
                        "narrativePurpose": brief.objective[:512],
                        "strategy": "composition",
                        "targetDurationSeconds": brief.target_duration_seconds / count,
                        "datasetIds": [table.id for table in brief.datasets or []]
                        if index == count - 1
                        else [],
                        "layers": [],
                    }
                    for index in range(count)
                ],
            }
        ),
    )


def resolve_narrative(brief: ProductionBrief, proposal: CreativeNarrative) -> CreativePlan:
    if brief.script and any(unit.narration for unit in proposal.units):
        raise ValueError("El proveedor narrativo intentó reescribir el guion original.")
    total = sum(unit.estimated_duration_seconds for unit in proposal.units)
    plan = CreativePlan.model_validate(
        {
            "schemaVersion": "1.0.0",
            "title": brief.topic,
            "narrative": proposal.narrative,
            "scenes": [
                {
                    "id": unit.id,
                    "narrativePurpose": unit.narrative_purpose,
                    "strategy": "composition",
                    "targetDurationSeconds": unit.estimated_duration_seconds
                    * brief.target_duration_seconds
                    / total,
                    "datasetIds": unit.dataset_ids,
                    "intent": unit.intent.wire(),
                    "layers": [],
                    **({"narration": unit.narration} if unit.narration else {}),
                }
                for unit in proposal.units
            ],
        }
    )
    if (
        brief.audio_mode == "generated"
        and not brief.script
        and not any(scene.narration for scene in plan.scenes)
    ):
        raise ValueError("El resultado narrativo requiere texto para la voz generada.")
    return materialize_narrative(brief, plan, assisted=True)


def attach_composition(narrative: CreativePlan, proposal: CreativePlan) -> CreativePlan:
    if [scene.id for scene in proposal.scenes] != [scene.id for scene in narrative.scenes]:
        raise ValueError("El plan audiovisual cambió el orden o los segmentos de escena.")
    layout = narrative.narrative_layout
    if layout is None:
        raise ValueError("El plan audiovisual requiere una narrativa validada.")
    requirements = {requirement.id: requirement.wire() for requirement in layout.scene_requirements}
    scenes: list[dict[str, object]] = []
    for original, visual in zip(narrative.scenes, proposal.scenes, strict=True):
        if visual.strategy != "composition" or (not visual.layers and visual.environment is None):
            raise ValueError(f"La escena {original.id} requiere una composición audiovisual.")
        for layer in ([visual.environment] if visual.environment else []) + visual.layers:
            binding = layer.props.get("dataset")
            if isinstance(binding, dict) and binding.get("id") not in (original.dataset_ids or []):
                raise ValueError(
                    f"La escena {original.id} usa un dataset ajeno al requisito narrativo."
                )
        trace = original.narrative_trace
        assert trace is not None
        wire = original.wire()
        visual_wire = visual.wire()
        for key in ("layers", "environment", "transition", "camera", "anchors"):
            if key in visual_wire:
                wire[key] = visual_wire[key]
        wire["narrativeTrace"] = trace.wire() | {
            "shots": [
                {
                    "id": trace.shots[0].id,
                    **({"camera": visual.camera.wire()} if visual.camera else {}),
                }
            ],
        }
        for identifier in trace.requirement_ids:
            requirements[identifier]["anchorIds"] = [anchor.id for anchor in visual.anchors or []]
        scenes.append(wire)
    return CreativePlan.model_validate(
        narrative.wire()
        | {
            "scenes": scenes,
            "narrativeLayout": layout.wire() | {"sceneRequirements": list(requirements.values())},
        }
    )
