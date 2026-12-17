"""Pure T08 assembly over fenced, typed outputs. No delivery or provider ports."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import cast
from uuid import UUID, uuid5

from apve.shared_kernel.contracts import (
    CinematicPlan,
    CompiledVideoDSL,
    ContractModel,
    CreativeAssembly,
    CreativePlan,
    CreativeStage,
    CreativeWorkUnit,
    NarrationPreparation,
    NarrationTimeline,
    NarrativePlan,
    NormalizedProductionBrief,
    ResourceManifest,
    TimelineClip,
    validate_contract,
)

from ..domain.creative_pipeline import CREATIVE_GRAPH, content_hash, unit_id

_ACTIONS = {
    "T00": "REVIEW_BRIEF",
    "T01": "REVIEW_NARRATIVE",
    "T02": "PREPARE_SPEECH",
    "T03": "MEASURE_AUDIO",
    "T04": "REVISE_DIRECTION",
    "T05": "ROUTE_APPROVED",
    "T06": "REVISE_SHOTS",
    "T07": "RESYNCHRONIZE",
    "T08": "REASSEMBLE",
}
_OUTPUTS = {"T06": "cinematic-plan", "T07": "compiled-video-dsl"}


@dataclass(frozen=True, slots=True)
class CheckpointOutput:
    unit: CreativeWorkUnit
    value: object


def _same_ids(a: Sequence[str], b: Sequence[str]) -> bool:
    return len(a) == len(b) == len(set(a)) and set(a) == set(b)


def _approved_dependencies(
    resource: ResourceManifest, catalog: Mapping[tuple[str, str], ResourceManifest]
) -> dict[tuple[str, str], str] | None:
    pending = list(resource.dependencies)
    seen = {(resource.id, resource.version)}
    pins: dict[tuple[str, str], str] = {}
    while pending:
        reference = pending.pop()
        key = (reference.component_id, reference.version)
        if key == (resource.id, resource.version):
            return None
        if key in seen:
            continue
        dependency = catalog.get(key)
        if (
            not dependency
            or dependency.status != "APPROVED"
            or dependency.validation_status != "PASSED"
        ):
            return None
        seen.add(key)
        pins[key] = dependency.content_hash
        pending.extend(dependency.dependencies)
    return pins


def _synchronization_content(value: CompiledVideoDSL) -> dict[str, object]:
    """Exclude timestamps and the execution-dependent identifiers derived from them."""
    manifest = value.render_manifest.wire()
    snapshot = value.registry_snapshot.wire()
    for field in ("id", "sourceHash", "createdAt", "registrySnapshotId"):
        manifest.pop(field, None)
    snapshot.pop("createdAt", None)
    return value.wire() | {"renderManifest": manifest, "registrySnapshot": snapshot}


def assemble_creative_plan(
    production_id: str,
    plan_version: int,
    outputs: Mapping[CreativeStage, CheckpointOutput],
) -> CreativeAssembly:
    diagnostics: list[dict[str, object]] = []
    coverage: list[dict[str, object]] = []
    manifest: list[dict[str, object]] = []
    checks: list[str] = []

    def report(stage: CreativeStage, code: str, field: str) -> None:
        checkpoint = outputs.get(stage)
        expected_id = unit_id(production_id, plan_version, stage, "production")
        ref = checkpoint.unit.outputs[0] if checkpoint and checkpoint.unit.outputs else None
        diagnostics.append(
            {
                "stage": stage,
                "code": code,
                "field": field,
                "severity": "error",
                "workUnitId": expected_id,
                "revision": checkpoint.unit.revision if checkpoint else 1,
                "artifactId": ref.id if ref else str(uuid5(UUID(expected_id), "output")),
                "affectedStages": CREATIVE_GRAPH.affected(stage),
                "action": _ACTIONS[stage],
            }
        )

    stages = CREATIVE_GRAPH.stages["T08"].dependencies
    for stage in stages:
        item = outputs.get(stage)
        if item is None:
            report(stage, "MISSING_CHECKPOINT", "/")
            continue
        unit = item.unit
        if (
            unit.stage != stage
            or unit.production_id != production_id
            or unit.target_plan_version != plan_version
            or unit.id != unit_id(production_id, plan_version, stage, "production")
            or unit.state != "VALIDATED"
            or len(unit.outputs) != 1
        ):
            report(stage, "CHECKPOINT_IDENTITY", "/workUnit")
            continue
        ref = unit.outputs[0]
        if ref.contract != _OUTPUTS.get(stage, CREATIVE_GRAPH.stages[stage].output_contract):
            report(stage, "ARTIFACT_CONTRACT", "/contract")
        if (
            ref.revision != unit.revision
            or ref.id != str(uuid5(UUID(unit.id), "output"))
            or ref.content_hash != content_hash(item.value)
        ):
            report(stage, "ARTIFACT_HASH", "/contentHash")
        if stage in {"T04", "T05"}:
            try:
                validate_contract("creative-stage-artifact", {"stage": stage, "value": item.value})
            except ValueError:
                report(stage, "ARTIFACT_SCHEMA", "/")
        for edge in CREATIVE_GRAPH.stages[stage].dependencies:
            parent = outputs.get(edge)
            if parent and (
                any(ref not in unit.inputs for ref in parent.unit.outputs)
                or parent.unit.execution_version > unit.execution_version
                or parent.unit.production_version > unit.production_version
            ):
                report(stage, "OBSOLETE_DEPENDENCY", f"/inputs/{edge}")
        manifest.append({"stage": stage, "workUnitId": unit.id, "artifact": ref.wire()})

    def read[T: ContractModel](stage: CreativeStage, contract: type[T]) -> T | None:
        checkpoint = outputs.get(stage)
        if checkpoint is None:
            return None
        try:
            return contract.model_validate(checkpoint.value)
        except ValueError:
            report(stage, "ARTIFACT_SCHEMA", "/")
            return None

    normalized = read("T00", NormalizedProductionBrief)
    narrative = read("T01", NarrativePlan)
    speech = read("T02", NarrationPreparation)
    audio = read("T03", NarrationTimeline)
    cinematic = read("T06", CinematicPlan)
    sync = read("T07", CompiledVideoDSL)
    if all(stage in outputs for stage in stages):
        checks.append("checkpoint-lineage")
    if normalized and narrative and speech and audio:
        _validate_editorial(normalized, narrative, speech, audio, report)
        checks.extend(["literal-fidelity", "factual-verification", "audio-and-duration"])
    if normalized and narrative and cinematic and audio:
        _validate_visual(normalized, narrative, audio, cinematic, outputs, coverage, report)
        checks.extend(["requirements", "continuity", "registry", "semantic-anchors"])
    if cinematic and sync and audio and normalized:
        _validate_sync(cinematic, sync, audio, normalized, report)
        checks.extend(["synchronization", "visual-coverage", "compiler-contract"])

    plan = None
    if not diagnostics and narrative and cinematic:
        plan = CreativePlan.model_validate(
            narrative.plan.wire()
            | {
                "planVersion": plan_version,
                "cinematic": cinematic.wire(),
            }
        )
    validation = {
        "status": "VALIDATED" if plan else "BLOCKED",
        "checks": checks,
        "diagnostics": diagnostics,
        "semantic": "REVIEW_REQUIRED",
        "perceptual": "REVIEW_REQUIRED",
    }
    covered = sum(row["status"] == "COVERED" for row in coverage)
    logical = {
        stage: _synchronization_content(sync) if stage == "T07" and sync else item.value
        for stage, item in outputs.items()
    }
    return CreativeAssembly.model_validate(
        {
            "schemaVersion": "1.0.0",
            **({"plan": plan.wire()} if plan else {}),
            "manifest": {
                "productionId": production_id,
                "planVersion": plan_version,
                "inputs": manifest,
                "contentHash": content_hash(
                    {
                        "schemaVersion": "1.0.0",
                        "productionId": production_id,
                        "planVersion": plan_version,
                        "inputs": logical,
                        "validation": validation,
                    }
                ),
            },
            "coverage": {"required": len(coverage), "covered": covered, "requirements": coverage},
            "validation": validation,
        }
    )


type Reporter = Callable[[CreativeStage, str, str], None]


def _validate_editorial(
    normalized: NormalizedProductionBrief,
    narrative: NarrativePlan,
    speech: NarrationPreparation,
    audio: NarrationTimeline,
    report: Reporter,
) -> None:
    plan = narrative.plan
    exact = "".join(scene.narration or "" for scene in plan.scenes)
    expected = normalized.brief.script
    if expected is not None and (expected != exact or expected != narrative.editorial_script):
        report("T01", "LITERAL_SCRIPT_CHANGED", "/editorialScript")
    if narrative.status != "READY" or any(
        claim.status == "CONTRADICTED" or (claim.status == "VERIFIED" and not claim.evidence_ids)
        for claim in narrative.claims
    ):
        report("T01", "FACTUAL_REVIEW_PENDING", "/claims")
    if speech.narrative_revision != narrative.revision:
        report("T02", "SPEECH_REVISION_MISMATCH", "/narrativeRevision")
    if audio.audio_mode != "none" and narrative.editorial_script != speech.script.editorial:
        report("T02", "SPEECH_EDITORIAL_MISMATCH", "/script/editorial")
    if (
        audio.speech_revision != speech.revision
        or audio.audio_mode != normalized.required_constraints.audio_mode
    ):
        report("T03", "AUDIO_REVISION_MISMATCH", "/speechRevision")
    if audio.status != "READY":
        report("T03", "AUDIO_REVIEW_PENDING", "/status")
    if audio.audio_mode == "none":
        if (
            audio.duration_us != normalized.derived.target_us
            or audio.alignment
            or audio.caption_plan
        ):
            report("T03", "SILENT_CLOCK_MISMATCH", "/durationUs")
        return
    manifest, timeline = audio.manifest, audio.alignment
    if (
        not manifest
        or not timeline
        or manifest.voice.sha256 != timeline.audio_hash
        or (manifest.alignment.id, manifest.duration_us, timeline.duration_us)
        != (timeline.id, audio.duration_us, audio.duration_us)
    ):
        report("T03", "AUDIO_REFERENCE_MISMATCH", "/alignment")
        return
    if normalized.required_constraints.duration_strict and (
        abs(audio.duration_us - speech.budget.target_us) > speech.budget.tolerance_us
    ):
        report("T03", "AUDIO_DURATION", "/durationUs")
    if speech.script.words and [
        (word.id, word.scene_id, word.original, word.spoken) for word in speech.script.words
    ] != [
        (word.word_id, word.segment_id, word.original, word.normalized) for word in timeline.words
    ]:
        report("T03", "WORD_TIMELINE_INCOMPLETE", "/alignment/words")
    captions = audio.caption_plan
    if (normalized.preferences.captions.enabled is not False) != (captions is not None) or (
        (manifest.captions.id if manifest.captions else None) != (captions.id if captions else None)
        or (captions and captions.alignment_id not in (None, timeline.id))
    ):
        report("T03", "CAPTION_POLICY", "/captionPlan")


def _validate_visual(
    normalized: NormalizedProductionBrief,
    narrative: NarrativePlan,
    audio: NarrationTimeline,
    cinematic: CinematicPlan,
    outputs: Mapping[CreativeStage, CheckpointOutput],
    coverage: list[dict[str, object]],
    report: Reporter,
) -> None:
    plan, direction = narrative.plan, cinematic.direction
    layout = plan.narrative_layout
    if layout is None:
        report("T01", "NARRATIVE_LAYOUT_MISSING", "/plan/narrativeLayout")
        return
    format_ = normalized.preferences.format
    if (format_.width, format_.height, format_.fps) != (
        direction.format.width,
        direction.format.height,
        direction.format.fps,
    ) or not set(normalized.required_constraints.constraints).issubset(direction.constraints):
        report("T04", "VISUAL_FORMAT_OR_CONSTRAINTS", "/direction")
    if [item.scene_id for item in direction.scenes] != [scene.id for scene in plan.scenes]:
        report("T04", "SCENE_SEQUENCE_CHANGED", "/direction/scenes")
    if not _same_ids(
        [item.beat_id for item in direction.beats], [beat.id for beat in layout.story_beats]
    ):
        report("T04", "STORY_BEAT_COVERAGE", "/direction/beats")
    verified = {
        claim.id: set(claim.beat_ids) for claim in narrative.claims if claim.status == "VERIFIED"
    }
    if any(
        beat.beat_id not in verified.get(identifier, set())
        for beat in direction.beats
        for identifier in beat.claim_ids
    ):
        report("T04", "INVALID_VISUAL_CLAIM", "/direction/beats/claimIds")
    scenes = {scene.id: scene for scene in plan.scenes}
    shots = {item.id: item for item in cinematic.shots}
    assignments = {item.scene_id: item for item in cinematic.assignments}
    requirements = {item.id: item for item in layout.scene_requirements}
    entities = {item.id: item for item in direction.entities}
    timeline = audio.alignment
    words = (
        {word.word_id: word.segment_id for word in timeline.words if word.status == "aligned"}
        if timeline
        else {}
    )
    segments: set[str] = (
        {
            segment.id
            for segment in timeline.segments
            if segment.start_us is not None and segment.end_us is not None
        }
        if timeline
        else set()
    )
    catalog: dict[tuple[str, str], ResourceManifest] = {}
    listing = outputs.get("T05")
    catalog_value = listing.value if listing else None
    if isinstance(catalog_value, list):
        try:
            for row in cast(list[object], catalog_value):
                candidate = ResourceManifest.model_validate(row)
                catalog[candidate.id, candidate.version] = candidate
        except ValueError:
            report("T05", "CATALOG_SCHEMA", "/catalog")
    else:
        report("T05", "CATALOG_SCHEMA", "/catalog")
    used_requirements: set[str] = set()
    if not _same_ids(list(assignments), list(scenes)) or len(assignments) != len(
        cinematic.assignments
    ):
        report("T05", "ASSIGNMENT_SCOPE", "/assignments")
    expected_shots = [item.id for scene in direction.scenes for item in scene.shots]
    if len(set(expected_shots)) != len(expected_shots) or expected_shots != [
        item.id for item in cinematic.shots
    ]:
        report("T06", "SHOT_SCOPE", "/shots")
    for index, visual in enumerate(direction.scenes):
        scene = scenes.get(visual.scene_id)
        trace = scene.narrative_trace if scene else None
        scope = f"/direction/scenes/{index}"
        ordered = [item.scene_id for item in direction.scenes]
        if (
            not trace
            or not _same_ids(visual.requirement_ids, trace.requirement_ids)
            or not _same_ids(visual.beat_ids, trace.story_beat_ids)
            or visual.direction_id != direction.id
            or visual.previous_scene_id != (ordered[index - 1] if index else None)
            or visual.next_scene_id != (ordered[index + 1] if index + 1 < len(ordered) else None)
        ):
            report("T04", "INVALID_SCENE_DIRECTION", scope)
            continue
        assignment = assignments.get(visual.scene_id)
        assigned = (
            {(slot.shot_id, slot.slot_id): slot for slot in assignment.slots} if assignment else {}
        )
        required_slots = {(shot.id, slot.id) for shot in visual.shots for slot in shot.slots}
        available = bool(
            assignment
            and assignment.strategy != "C"
            and not assignment.missing
            and (assignment.strategy == "A")
            == (assignment.recipe is not None or assignment.knowledge_recipe is not None)
            and (assignment.recipe is None or assignment.knowledge_recipe is None)
            and set(assigned) == required_slots
            and len(assigned) == len(assignment.slots)
        )
        if not available:
            report("T05", "REQUIRED_RESOURCE_MISSING", f"/assignments/{visual.scene_id}")
        valid_shots: list[str] = []
        for spec in visual.shots:
            shot = shots.get(spec.id)
            spec_slots = {slot.id: slot for slot in spec.slots}
            if (
                not shot
                or shot.scene_id != visual.scene_id
                or shot.direction_id != direction.id
                or not _same_ids(shot.beat_ids, spec.beat_ids)
                or not set(shot.beat_ids).issubset(visual.beat_ids)
                or not _same_ids([layer.slot_id for layer in shot.layers], list(spec_slots))
            ):
                report("T06", "INVALID_SHOT", f"/shots/{spec.id}")
                continue
            valid = available
            for layer in shot.layers:
                slot = spec_slots[layer.slot_id]
                pinned = assigned.get((shot.id, slot.id))
                candidate = catalog.get((layer.resource.component_id, layer.resource.version))
                if (
                    not pinned
                    or pinned.resource != layer.resource
                    or not candidate
                    or candidate.kind != "COMPONENT"
                    or candidate.status != "APPROVED"
                    or candidate.validation_status != "PASSED"
                    or candidate.content_hash != pinned.content_hash
                    or not set(slot.capabilities).issubset(candidate.capabilities)
                    or not set(slot.actions).issubset(candidate.supported_actions)
                    or _approved_dependencies(candidate, catalog)
                    != {
                        (dep.resource.component_id, dep.resource.version): dep.content_hash
                        for dep in pinned.dependency_refs
                    }
                ):
                    report(
                        "T05",
                        "RESOURCE_OUTSIDE_APPROVED_CATALOG",
                        f"/assignments/{shot.id}/{slot.id}",
                    )
                    valid = False
                if slot.entity_id:
                    entity = entities.get(slot.entity_id)
                    if not entity or (
                        entity.kind == "character" and layer.props.get("name") != entity.label
                    ):
                        report("T06", "ENTITY_CONTINUITY", f"/shots/{shot.id}/layers/{slot.id}")
                        valid = False
                if not set(slot.actions).issubset(
                    action.action for action in shot.actions if action.slot_id == slot.id
                ):
                    report("T06", "REQUIRED_SHOT_ACTION", f"/shots/{shot.id}/layers/{slot.id}")
                    valid = False
            for action in shot.actions:
                anchor = action.at
                reference = anchor.reference or ""
                if (
                    action.slot_id not in spec_slots
                    or action.beat_id not in shot.beat_ids
                    or (action.with_slot_id and action.with_slot_id not in spec_slots)
                    or (anchor.kind == "word" and words.get(reference) != visual.scene_id)
                    or (
                        anchor.kind == "segment"
                        and (reference != visual.scene_id or reference not in segments)
                    )
                    or (anchor.kind == "beat" and reference not in visual.beat_ids)
                    or (
                        anchor.kind == "action"
                        and reference not in {item.id for item in shot.actions}
                    )
                ):
                    report(
                        "T06", "SEMANTIC_ANCHOR_UNKNOWN", f"/shots/{shot.id}/actions/{action.id}"
                    )
                    valid = False
            if valid:
                valid_shots.append(shot.id)
        for identifier in visual.requirement_ids:
            requirement = requirements.get(identifier)
            if requirement is None or identifier in used_requirements:
                report("T04", "UNKNOWN_VISUAL_REQUIREMENT", scope)
                continue
            used_requirements.add(identifier)
            required_beats = set(requirement.story_beat_ids or [])
            required_actions = set(requirement.required_actions or [])
            matching = [
                shot_id
                for shot_id in valid_shots
                if not required_beats or required_beats.intersection(shots[shot_id].beat_ids)
            ]
            covered_beats = {beat for shot_id in matching for beat in shots[shot_id].beat_ids}
            actions = {action.action for shot_id in matching for action in shots[shot_id].actions}
            covered = bool(
                matching
                and required_beats.issubset(covered_beats)
                and required_actions.issubset(actions)
            )
            coverage.append(
                {
                    "sceneId": visual.scene_id,
                    "requirementId": identifier,
                    "shotIds": matching,
                    "status": "COVERED" if covered else "MISSING",
                }
            )
            if not covered:
                report("T06", "UNCOVERED_REQUIREMENT", f"/requirements/{identifier}")
    for identifier in sorted(set(requirements) - used_requirements):
        report("T04", "UNREFERENCED_REQUIREMENT", f"/requirements/{identifier}")
        owner = next(
            (
                item.id
                for item in plan.scenes
                if item.narrative_trace and identifier in item.narrative_trace.requirement_ids
            ),
            plan.scenes[0].id,
        )
        coverage.append(
            {"sceneId": owner, "requirementId": identifier, "shotIds": [], "status": "MISSING"}
        )
    coverage.sort(key=lambda row: str(row["requirementId"]))


def _validate_sync(
    plan: CinematicPlan,
    dsl: CompiledVideoDSL,
    audio: NarrationTimeline,
    normalized: NormalizedProductionBrief,
    report: Reporter,
) -> None:
    format_ = plan.direction.format
    if (dsl.width, dsl.height, dsl.fps) != (format_.width, format_.height, format_.fps):
        report("T07", "TIMELINE_FORMAT", "/format")
    if dsl.registry_snapshot.id != dsl.render_manifest.registry_snapshot_id:
        report("T07", "TIMELINE_REGISTRY", "/registrySnapshot")
    registry = {
        (item.resource_id, item.version): item.content_hash
        for item in dsl.registry_snapshot.resources
    }
    if any(
        registry.get((item.resource.component_id, item.resource.version)) != item.content_hash
        for scene in plan.assignments
        for slot in scene.slots
        for item in (slot, *slot.dependency_refs)
    ):
        report("T07", "TIMELINE_RESOURCE_HASH", "/registrySnapshot/resources")
    visual = [track for track in dsl.tracks if track.kind == "visual"]
    clips = {clip.id: clip for track in visual for clip in track.clips}
    expected = {f"{shot.id}:{layer.slot_id}" for shot in plan.shots for layer in shot.layers}
    if len(visual) != 1 or len(clips) != len(visual[0].clips) or set(clips) != expected:
        report("T07", "TIMELINE_LAYER_SCOPE", "/tracks/visual")
    cursor = 0
    for shot in plan.shots:
        shot_clips: list[TimelineClip] = []
        for layer in shot.layers:
            identifier = f"{shot.id}:{layer.slot_id}"
            clip = clips.get(identifier)
            if not clip:
                continue
            shot_clips.append(clip)
            action_ids = [item.id for item in shot.actions if item.slot_id == layer.slot_id]
            events = clip.events or []
            if (
                clip.component != layer.resource
                or clip.camera != shot.camera
                or not _same_ids(action_ids, [event.anchor_id for event in events])
                or any(
                    not clip.start_frame <= event.frame < clip.start_frame + clip.duration_in_frames
                    for event in events
                )
            ):
                report("T07", "TIMELINE_ACTION_OR_LAYER", f"/tracks/visual/{identifier}")
        spans = {(clip.start_frame, clip.duration_in_frames) for clip in shot_clips}
        if len(spans) != 1 or any(start != cursor for start, _ in spans):
            report("T07", "VISUAL_GAP_OR_OVERLAP", f"/tracks/visual/{shot.id}")
        if spans:
            cursor = max(start + duration for start, duration in spans)
    if cursor != dsl.duration_in_frames:
        report("T07", "VISUAL_DURATION", "/durationInFrames")
    voices = [clip for track in dsl.tracks if track.kind == "audio" for clip in track.clips]
    caption_tracks = [track for track in dsl.tracks if track.kind == "captions"]
    if audio.audio_mode == "none":
        if voices or caption_tracks or abs(cursor - round(audio.duration_us * dsl.fps / 1e6)) > 1:
            report("T07", "DECLARED_CLOCK_MISMATCH", "/tracks")
    elif audio.manifest:
        voice = audio.manifest.mix or audio.manifest.voice
        if not voices or any(not clip.audio or clip.audio.artifact != voice for clip in voices):
            report("T07", "TIMELINE_VOICE_MISMATCH", "/tracks/audio")
        if (normalized.preferences.captions.enabled is not False) != bool(caption_tracks):
            report("T07", "TIMELINE_CAPTION_POLICY", "/tracks/captions")
