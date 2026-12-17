"""Local CP-05 bridge to the same editorial, registry and T08 entry points."""

import json
import sys
from collections.abc import Callable
from time import perf_counter
from typing import Any
from uuid import UUID, uuid5

from apve.modules.audio.public import measure_narration, prepare_narration
from apve.modules.production.domain.creative_pipeline import (
    CREATIVE_GRAPH,
    artifact_revision,
    dependency_hash,
    unit_id,
)
from apve.modules.production.public import (
    CheckpointOutput,
    assemble_creative_plan,
    definitive_script,
    normalize_production_brief,
    resolve_narrative,
    validate_narrative,
)
from apve.modules.registry.public import RoutingPolicy, builtin_registry, route_cinematic_slot
from apve.shared_kernel.contracts import (
    CreativeNarrative,
    CreativeStage,
    CreativeWorkUnit,
    NormalizedProductionBrief,
    ProductionBrief,
    SceneRequirement,
)
from apve.shared_kernel.narrative import creative_narrative_inputs


def _timed[T](name: str, times: dict[str, float], work: Callable[[], T]) -> T:
    started = perf_counter()
    try:
        return work()
    finally:
        times[name] = (perf_counter() - started) * 1000


def dispatch(request: dict[str, Any]) -> object:
    match request["action"]:
        case "ping":
            return True
        case "prepare":
            times: dict[str, float] = {}
            brief = ProductionBrief.model_validate(request["brief"])
            normalized = _timed("T00", times, lambda: normalize_production_brief(brief))
            result = {
                "normalized": normalized.wire(),
                "timings": times,
                "segments": [part.wire() for part in creative_narrative_inputs(brief)],
            }
        case "editorial":
            times = {}
            normalized = NormalizedProductionBrief.model_validate(request["normalized"])
            brief = normalized.brief
            identifier = str(request["productionId"])
            proposal = (
                CreativeNarrative.model_validate(request["proposal"])
                if request.get("proposal") is not None
                else None
            )

            def editorial():
                plan = resolve_narrative(brief, proposal) if proposal else definitive_script(brief)
                if plan is None:
                    raise ValueError("El fixture requiere un plan narrativo.")
                return validate_narrative(identifier, normalized, plan, proposal=proposal)

            narrative = _timed("T01", times, editorial)
            speech = _timed(
                "T02", times, lambda: prepare_narration(identifier, normalized, narrative)
            )
            audio = _timed(
                "T03",
                times,
                lambda: measure_narration(
                    f"benchmark/{identifier}",
                    normalized,
                    narrative,
                    speech,
                ),
            )
            result = {
                "narrative": narrative.wire(),
                "speech": speech.wire(),
                "audio": audio.wire(),
                "timings": times,
            }
        case "route":
            _, manifests = builtin_registry()
            available = frozenset((item["id"], item["version"]) for item in request["catalog"])
            policy = RoutingPolicy(available=available)
            result = {
                row["key"]: [
                    {"componentId": ident, "version": version}
                    for ident, version in route_cinematic_slot(
                        SceneRequirement.model_validate(row["requirement"]),
                        frozenset(row["capabilities"]),
                        manifests,
                        policy,
                    )
                ]
                for row in request["queries"]
            }
        case "assemble":
            times = {}
            identifier = str(request["productionId"])
            checkpoints: dict[CreativeStage, CheckpointOutput] = {}
            for stage in CREATIVE_GRAPH.stages["T08"].dependencies:
                content = request["outputs"][stage]
                identity = unit_id(identifier, 1, stage, "production")
                spec = CREATIVE_GRAPH.stages[stage]
                inputs = CREATIVE_GRAPH.inputs(
                    stage, {edge: checkpoints[edge].unit for edge in spec.dependencies}
                )
                contract = (
                    "cinematic-plan"
                    if stage == "T06"
                    else ("compiled-video-dsl" if stage == "T07" else spec.output_contract)
                )
                artifact = artifact_revision(
                    str(uuid5(UUID(identity), "output")), 1, contract, content
                )
                budget = (
                    request["budget"]
                    if stage in {"T01", "T06"}
                    else {
                        "maxCalls": 0,
                        "maxRepairs": 0,
                        "targetTokens": 0,
                        "maxCandidates": 0,
                        "maxContextTokens": 0,
                        "maxSeconds": 1,
                        "maxConcurrency": 1,
                        "allowAssetExtension": False,
                    }
                )
                unit = CreativeWorkUnit.model_validate(
                    {
                        "schemaVersion": "1.0.0",
                        "id": identity,
                        "revision": 1,
                        "productionId": identifier,
                        "productionVersion": 1,
                        "executionVersion": 1,
                        "targetPlanVersion": 1,
                        "stage": stage,
                        "key": "production",
                        "state": "VALIDATED",
                        "attempt": 1,
                        "dependencyHash": dependency_hash(
                            inputs, {"experiment": "cp05-simulation-v1"}
                        ),
                        "inputs": [item.wire() for item in inputs],
                        "outputs": [artifact.wire()],
                        "provider": "CODEX_SDK" if stage in {"T01", "T06"} else "LOCAL",
                        "skills": [],
                        "validations": [spec.validator],
                        "errors": [],
                        "budget": budget,
                        "provenance": "SIMULATED" if stage in {"T01", "T06"} else "DETERMINISTIC",
                    }
                )
                checkpoints[stage] = CheckpointOutput(unit, content)
            assembly = _timed(
                "T08", times, lambda: assemble_creative_plan(identifier, 1, checkpoints)
            )
            result = {"assembly": assembly.wire(), "timings": times}
        case _:
            raise ValueError("Operación desconocida.")
    return result


def main() -> None:
    if "--lines" in sys.argv:
        for line in sys.stdin:
            try:
                response = {"ok": True, "value": dispatch(json.loads(line))}
            except (KeyError, ValueError) as error:
                response = {"ok": False, "error": str(error).splitlines()[0]}
            print(json.dumps(response, ensure_ascii=True), flush=True)
    else:
        print(json.dumps(dispatch(json.load(sys.stdin)), ensure_ascii=True))


if __name__ == "__main__":
    main()
