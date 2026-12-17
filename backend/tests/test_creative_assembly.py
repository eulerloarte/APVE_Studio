import json
import os
import subprocess
from pathlib import Path
from typing import cast

from apve.modules.production.domain.creative_pipeline import (
    CREATIVE_GRAPH,
    artifact_revision,
    dependency_hash,
)
from apve.modules.production.public import (
    CheckpointOutput,
    assemble_creative_plan,
    export_creative_brain,
)
from apve.modules.registry.public import builtin_registry
from apve.shared_kernel.contracts import (
    CinematicHandoff,
    CinematicPlan,
    CompiledVideoDSL,
    CreativeStage,
    CreativeWorkUnit,
    NarrativePlan,
)

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/audits/cp-04/evidence"


def _checkpoints() -> dict[CreativeStage, CheckpointOutput]:
    raw = cast(
        dict[CreativeStage, dict[str, object]],
        json.loads(
            (EVIDENCE / "assembly-inputs.json").read_text(encoding="utf-8"),
        ),
    )
    return {
        stage: CheckpointOutput(CreativeWorkUnit.model_validate(row["unit"]), row["value"])
        for stage, row in raw.items()
    }


def _replace(
    inputs: dict[CreativeStage, CheckpointOutput],
    stage: CreativeStage,
    value: object,
) -> dict[CreativeStage, CheckpointOutput]:
    checkpoint = inputs[stage]
    old = checkpoint.unit.outputs[0]
    ref = artifact_revision(old.id, old.revision, old.contract, value)
    affected = CREATIVE_GRAPH.affected(stage)
    return {
        key: CheckpointOutput(
            item.unit.model_copy(
                update={
                    "outputs": [ref] if key == stage else item.unit.outputs,
                    "inputs": [ref if other == old else other for other in item.unit.inputs],
                }
            )
            if key in affected
            else item.unit,
            value if key == stage else item.value,
        )
        for key, item in inputs.items()
    }


def test_assembly_and_brain_are_deterministic_and_keep_frozen_editorial() -> None:
    inputs = _checkpoints()
    root = inputs["T00"].unit
    first = assemble_creative_plan(root.production_id, root.target_plan_version, inputs)
    assert first.validation.status == "VALIDATED"
    assert first.coverage.covered == first.coverage.required == 1
    assert first.plan and first.plan.cinematic
    narrative = NarrativePlan.model_validate(inputs["T01"].value)
    assert first.plan.scenes == narrative.plan.scenes
    assert first.plan.narrative_layout == narrative.plan.narrative_layout
    reordered = dict(reversed(list(inputs.items())))
    assert assemble_creative_plan(root.production_id, root.target_plan_version, reordered) == first
    assert export_creative_brain(root.production_id, root.target_plan_version, inputs) == (
        export_creative_brain(root.production_id, root.target_plan_version, reordered)
    )
    dsl = CompiledVideoDSL.model_validate(inputs["T07"].value)
    changed = dsl.wire() | {
        "renderManifest": dsl.render_manifest.wire()
        | {
            "createdAt": "2026-12-14T00:00:00Z",
        }
    }
    replayed = assemble_creative_plan(
        root.production_id, root.target_plan_version, _replace(inputs, "T07", changed)
    )
    assert replayed.validation.status == "VALIDATED"
    assert replayed.manifest.content_hash == first.manifest.content_hash


def test_camera_changes_only_visual_descendants_and_stale_sync_is_blocked() -> None:
    inputs = _checkpoints()
    root = inputs["T00"].unit
    cinematic = CinematicPlan.model_validate(inputs["T06"].value)
    revised = cinematic.wire() | {
        "shots": [shot.wire() | {"camera": {"preset": "camera.zoom"}} for shot in cinematic.shots]
    }
    changed = _replace(inputs, "T06", CinematicPlan.model_validate(revised).wire())
    assert all(inputs[key] == changed[key] for key in ("T01", "T02", "T03", "T04", "T05"))
    result = assemble_creative_plan(root.production_id, root.target_plan_version, changed)
    assert result.plan is None
    assert {(item.stage, item.action) for item in result.validation.diagnostics} == {
        ("T07", "RESYNCHRONIZE")
    }
    assert CREATIVE_GRAPH.affected("T06") == ["T06", "T07", "T08"]
    assert CREATIVE_GRAPH.affected("T04") == ["T04", "T05", "T06", "T07", "T08"]


def test_changes_to_script_invalidate_effective_consumers_and_wrong_revision_is_blocked() -> None:
    inputs = _checkpoints()
    root = inputs["T00"].unit
    narrative = NarrativePlan.model_validate(inputs["T01"].value)
    changed = _replace(inputs, "T01", narrative.wire() | {"editorialScript": "Otro guion."})
    assert inputs["T00"] == changed["T00"]
    result = assemble_creative_plan(root.production_id, root.target_plan_version, changed)
    assert result.plan is None
    assert any(
        item.code == "LITERAL_SCRIPT_CHANGED"
        and item.affected_stages
        == [
            "T01",
            "T02",
            "T03",
            "T04",
            "T05",
            "T06",
            "T07",
            "T08",
        ]
        for item in result.validation.diagnostics
    )
    wrong_version = dict(inputs)
    wrong_version["T05"] = CheckpointOutput(
        inputs["T05"].unit.model_copy(update={"target_plan_version": root.target_plan_version + 1}),
        inputs["T05"].value,
    )
    result = assemble_creative_plan(root.production_id, root.target_plan_version, wrong_version)
    assert result.plan is None and any(
        item.code == "CHECKPOINT_IDENTITY" for item in result.validation.diagnostics
    )


def test_measured_cp02_audio_reaches_compiler_through_cinematic_handoff() -> None:
    stage_data = cast(
        dict[str, dict[str, object]],
        json.loads(
            (EVIDENCE.parents[1] / "cp-02/evidence/generated.json").read_text(encoding="utf-8"),
        ),
    )
    inputs = _checkpoints()
    brief = stage_data["normalizedBrief"]
    narrative = NarrativePlan.model_validate(stage_data["narrativePlan"])
    _, manifests = builtin_registry()
    catalog = [item.wire() for item in manifests if item.status == "APPROVED"]
    updates: list[tuple[CreativeStage, object]] = [
        ("T00", brief),
        ("T01", narrative.wire()),
        ("T02", stage_data["speechAndBudget"]),
        ("T03", stage_data["timeline"]),
        ("T05", catalog),
    ]
    for stage, value in updates:
        inputs = _replace(inputs, stage, value)
    work = inputs["T06"].unit
    fence = work.model_copy(
        update={
            "state": "RUNNING",
            "dependency_hash": dependency_hash(work.inputs, {"test": "measured-cp04"}),
        }
    )
    worker = EVIDENCE.parents[3] / "workers/creative"
    process = subprocess.run(
        ["node", "--import", "tsx", "test/run-cp04-fixture.ts"],
        cwd=worker,
        input=json.dumps(
            {
                "input": {
                    "brief": brief["brief"],
                    "narrativePlan": narrative.plan.wire(),
                    "creativeWorkUnit": fence.wire(),
                    "creativeCatalog": catalog,
                    "editorialCheckpoint": narrative.wire(),
                    "audioCheckpoint": stage_data["timeline"],
                }
            }
        ),
        encoding="utf-8",
        capture_output=True,
        check=False,
        timeout=30,
    )
    assert process.returncode == 0, process.stderr
    result = cast(dict[str, object], json.loads(process.stdout))
    handoff = CinematicHandoff.model_validate(result["value"])
    inputs = _replace(inputs, "T06", handoff.cinematic.wire())
    inputs = _replace(inputs, "T07", handoff.synchronized.wire())
    assembled = assemble_creative_plan(work.production_id, work.target_plan_version, inputs)
    assert assembled.plan is not None, assembled.validation.wire()
    assert assembled.coverage.required == assembled.coverage.covered == 3
    assert {track.kind for track in handoff.synchronized.tracks} == {"audio", "captions", "visual"}
    audio_clip = next(
        clip
        for track in handoff.synchronized.tracks
        if track.kind == "audio"
        for clip in track.clips
    )
    assert audio_clip.audio and audio_clip.audio.artifact.sha256 == (
        "650d10e143ff0880e78fb78f4070468b3a52b908aadd4ab84985036efdef87df"
    )
    directory = os.getenv("APVE_CP04_MEASURED_EVIDENCE")
    if directory:
        destination = Path(directory)
        destination.mkdir(parents=True, exist_ok=True)
        for name, asset in (
            ("measured-creative-plan.json", assembled.plan.wire()),
            ("measured-assembly.json", assembled.wire()),
            ("measured-compiled.json", handoff.synchronized.wire()),
        ):
            (destination / name).write_text(
                json.dumps(asset, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
