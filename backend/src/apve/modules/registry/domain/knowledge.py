"""Project-scoped knowledge derived from validated structured checkpoints."""

import hashlib
import json
from collections.abc import Mapping
from uuid import NAMESPACE_URL, uuid5

from apve.shared_kernel.contracts import (
    CinematicSceneRequirement,
    CreativeAssembly,
    CreativeKnowledge,
    CreativeStage,
    KnowledgeCategory,
    KnowledgeDependency,
    KnowledgeFragment,
    KnowledgeSource,
    KnowledgeStatus,
    ResourceManifest,
)
from apve.shared_kernel.typologies import normalize_typologies

from .catalog import RegistryError

STAGES: Mapping[KnowledgeCategory, CreativeStage] = {
    "NARRATIVE_RECIPE": "T01",
    "STORYTELLING": "T01",
    "HOOK": "T01",
    "SCENE_RECIPE": "T05",
    "SHOT": "T06",
    "CAMERA": "T06",
    "MOTION": "T07",
    "CHARACTER_INTERACTION": "T06",
    "STYLE": "T04",
    "VISUAL_METAPHOR": "T04",
    "TECHNICAL_VISUALIZATION": "T06",
    "SEMANTIC_SYNC": "T07",
}
TRANSITIONS: Mapping[KnowledgeStatus, frozenset[KnowledgeStatus]] = {
    "CANDIDATE": frozenset(("VALIDATED", "REJECTED")),
    "VALIDATED": frozenset(("APPROVED", "REJECTED")),
    "APPROVED": frozenset(("DEPRECATED", "REVOKED")),
    "DEPRECATED": frozenset(("REVOKED",)),
    "REJECTED": frozenset(),
    "REVOKED": frozenset(),
}
CAMERAS = frozenset(
    (
        "camera.orbit",
        "camera.dolly-forward",
        "camera.pan",
        "camera.zoom",
        "camera.fixed",
    )
)
THEMES = frozenset(("minimal", "technical", "cinematic", "documentary", "editorial", "abstract"))
TECHNICAL = frozenset(("terminal", "code", "interface", "ui", "chart", "plot", "bar-chart-3d"))


def pattern_hash(pattern: CreativeKnowledge) -> str:
    inputs = [
        pattern.fragment.wire(),
        [ref.wire() for ref in pattern.dependencies],
        pattern.license_ref,
    ]
    return hashlib.sha256(
        json.dumps(
            inputs, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


def extract_patterns(
    project_id: str,
    source: KnowledgeSource,
    assembly: CreativeAssembly,
    approved: Mapping[tuple[str, str], ResourceManifest],
    license_ref: str,
) -> list[CreativeKnowledge]:
    plan = assembly.plan
    cinema = plan.cinematic if plan else None
    layout = plan.narrative_layout if plan else None
    if (
        not cinema
        or not layout
        or assembly.validation.status != "VALIDATED"
        or assembly.coverage.covered != assembly.coverage.required
        or assembly.manifest.production_id != source.production_id
        or assembly.manifest.plan_version != source.plan_version
        or not any(ref.contract == "creative-assembly" for ref in source.artifacts)
    ):
        raise RegistryError(
            "La extracción requiere una revisión cinematográfica ensamblada y cubierta"
        )
    beats = {beat.id: beat.purpose for beat in layout.story_beats if beat.purpose is not None}
    assignments = {item.scene_id: item for item in cinema.assignments}
    shots = {item.id: item for item in cinema.shots}
    niches = {
        scene.scene_id: sorted(normalize_typologies(scene.typologies))
        for scene in cinema.direction.scenes
    }
    patterns: list[CreativeKnowledge] = []

    def add(
        scene: CinematicSceneRequirement,
        category: KnowledgeCategory,
        parameters: dict[str, object],
        *,
        key: str = "scene",
        capabilities: tuple[str, ...] = (),
        dependencies: tuple[KnowledgeDependency, ...] = (),
        beat_ids: list[str] | None = None,
    ) -> None:
        purposes = [
            beats[id_]
            for id_ in (beat_ids if beat_ids is not None else scene.beat_ids)
            if id_ in beats
        ]
        fragment = KnowledgeFragment.model_validate(
            {
                "category": category,
                "stage": STAGES[category],
                "typologies": niches[scene.scene_id],
                "capabilities": sorted(set(capabilities)),
                "beats": sorted(set(purposes)),
                "parameters": parameters,
            }
        )
        pattern = CreativeKnowledge.model_validate(
            {
                "schemaVersion": "1.0.0",
                "id": str(
                    uuid5(
                        NAMESPACE_URL,
                        "apve:knowledge:"
                        + json.dumps(
                            [source.production_id, scene.scene_id, category, key],
                            separators=(",", ":"),
                        ),
                    )
                ),
                "version": 1,
                "contentHash": "0" * 64,
                "status": "CANDIDATE",
                "projectId": project_id,
                "source": source.wire() | {"sceneId": scene.scene_id},
                "licenseRef": license_ref,
                "fragment": fragment.wire(),
                "dependencies": [ref.wire() for ref in dependencies],
            }
        )
        patterns.append(pattern.model_copy(update={"content_hash": pattern_hash(pattern)}))

    for scene in cinema.direction.scenes:
        scene_niches = niches[scene.scene_id]
        if not scene_niches:
            continue
        purposes = [beats[id_] for id_ in scene.beat_ids if id_ in beats]
        if scene.beat_ids:
            narrative: dict[str, object] = {"beatCount": len(scene.beat_ids)}
            if purposes:
                narrative["beatSequence"] = purposes[:12]
            add(scene, "NARRATIVE_RECIPE", narrative)
        if "Hook" in purposes:
            add(
                scene,
                "HOOK",
                {"cue": "OPENING"},
                beat_ids=[id_ for id_ in scene.beat_ids if beats.get(id_) == "Hook"],
            )
        if "historia-tecnologica" in scene_niches and purposes:
            add(scene, "STORYTELLING", {"cue": "CHRONOLOGY", "beatSequence": purposes[:12]})
        theme = (scene.theme or cinema.direction.style).strip().lower()
        if theme in THEMES:
            add(scene, "STYLE", {"theme": theme})
        assignment = assignments[scene.scene_id]
        for requirement in scene.shots:
            shot = shots[requirement.id]
            slots = [slot for slot in assignment.slots if slot.shot_id == shot.id]
            refs = {
                (slot.resource.component_id, slot.resource.version): (
                    slot.resource,
                    slot.content_hash,
                )
                for slot in slots
            }
            for slot in slots:
                refs.update(
                    {
                        (ref.resource.component_id, ref.resource.version): (
                            ref.resource,
                            ref.content_hash,
                        )
                        for ref in slot.dependency_refs
                    }
                )
            if (
                not refs
                or len(refs) > 32
                or any(
                    identity not in approved or approved[identity].content_hash != digest
                    for identity, (_, digest) in refs.items()
                )
            ):
                continue
            dependencies = tuple(
                KnowledgeDependency.model_validate(
                    {
                        "resource": resource.wire(),
                        "contentHash": digest,
                        "licenseRef": approved[identity].license_ref,
                    }
                )
                for identity, (resource, digest) in sorted(refs.items())
            )
            capabilities = tuple(
                sorted(
                    {
                        cap
                        for slot in requirement.slots
                        for cap in slot.capabilities
                        if any(cap in approved[identity].capabilities for identity in refs)
                    }
                )
            )
            if len(capabilities) > 24:
                continue

            def shot_pattern(category: KnowledgeCategory, parameters: dict[str, object]) -> None:
                add(
                    scene,
                    category,
                    parameters,
                    key=shot.id,
                    capabilities=capabilities,
                    dependencies=dependencies,
                    beat_ids=shot.beat_ids,
                )

            shot_pattern("SHOT", {"layerCount": len(shot.layers)})
            if shot.camera and shot.camera.preset in CAMERAS:
                shot_pattern("CAMERA", {"cameraPreset": shot.camera.preset})
            if shot.transition:
                shot_pattern("MOTION", {"transition": shot.transition.wire()})
            if shot.actions:
                shot_pattern(
                    "SEMANTIC_SYNC",
                    {"anchors": sorted({action.at.kind for action in shot.actions})},
                )
            interactions = sum(action.with_slot_id is not None for action in shot.actions)
            if interactions:
                shot_pattern(
                    "CHARACTER_INTERACTION", {"cue": "INTERACTION", "actionCount": interactions}
                )
            if TECHNICAL.intersection(capabilities):
                cue = (
                    "INTERFACE"
                    if TECHNICAL.intersection(capabilities)
                    & {"terminal", "code", "interface", "ui"}
                    else "COMPARISON"
                )
                shot_pattern("TECHNICAL_VISUALIZATION", {"cue": cue})
            if "historia-tecnologica" in scene_niches and "world" in capabilities:
                shot_pattern("VISUAL_METAPHOR", {"cue": "RECONSTRUCTION"})
            if (
                len(scene.shots) == len(shot.layers) == 1
                and not shot.actions
                and not shot.camera
                and not shot.transition
                and capabilities == ("title",)
                and shot.layers[0].resource.component_id == "typography.animated-title"
                and set(shot.layers[0].props) == {"text"}
                and shot.layers[0].easing is None
                and shot.layers[0].initial.wire()
                == shot.layers[0].final.wire()
                == {"x": 0.5, "y": 0.5, "scale": 1, "opacity": 1}
            ):
                shot_pattern(
                    "SCENE_RECIPE", {"cue": "TITLE_FROM_BRIEF", "shotCount": 1, "layerCount": 1}
                )
    return patterns
