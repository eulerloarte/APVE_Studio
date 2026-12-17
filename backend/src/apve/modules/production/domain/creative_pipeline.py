"""Stage contracts and effective dependencies for the assisted handoff."""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from uuid import NAMESPACE_URL, uuid5

from apve.shared_kernel.contracts import CreativeArtifactRevision, CreativeStage, CreativeWorkUnit


@dataclass(frozen=True, slots=True)
class CreativeStageSpec:
    stage: CreativeStage
    dependencies: tuple[CreativeStage, ...]
    executor: str
    input_contract: str
    output_contract: str
    validator: str
    unit: str
    budget: str


CREATIVE_STAGES = (
    CreativeStageSpec(
        "T00",
        (),
        "Production",
        "production-brief",
        "normalized-production-brief",
        "brief-schema",
        "production",
        "deterministic",
    ),
    CreativeStageSpec(
        "T01",
        ("T00",),
        "creative.narrative",
        "production-brief",
        "narrative-plan",
        "narrative-handoff",
        "production",
        "narrative",
    ),
    CreativeStageSpec(
        "T02",
        ("T01",),
        "Production",
        "narrative-plan",
        "narration-preparation",
        "speech-and-duration-budget",
        "production",
        "deterministic",
    ),
    CreativeStageSpec(
        "T03",
        ("T02",),
        "Audio",
        "narration-preparation",
        "narration-timeline",
        "audio-timeline",
        "production",
        "deterministic",
    ),
    CreativeStageSpec(
        "T04",
        ("T01",),
        "Production",
        "creative-plan",
        "direction-reference",
        "direction-constraints",
        "production",
        "audiovisual-global",
    ),
    CreativeStageSpec(
        "T05",
        ("T04",),
        "Registry",
        "scene-requirement",
        "resource-manifests",
        "approved-candidates",
        "production",
        "deterministic",
    ),
    CreativeStageSpec(
        "T06",
        ("T01", "T03", "T04", "T05"),
        "creative.compose",
        "creative-plan",
        "creative-plan",
        "visual-handoff",
        "shot-batch",
        "audiovisual-local",
    ),
    CreativeStageSpec(
        "T07",
        ("T03", "T06"),
        "Production",
        "creative-plan",
        "motion-reference",
        "declarative-scenes",
        "shot-batch",
        "deterministic",
    ),
    CreativeStageSpec(
        "T08",
        ("T00", "T01", "T02", "T03", "T04", "T05", "T06", "T07"),
        "Production",
        "creative-plan",
        "creative-plan",
        "assembled-plan",
        "production",
        "deterministic",
    ),
)


class CreativeGraph:
    def __init__(self, stages: Sequence[CreativeStageSpec]) -> None:
        self.stages: dict[CreativeStage, CreativeStageSpec] = {spec.stage: spec for spec in stages}
        if len(self.stages) != len(stages):
            raise ValueError("Duplicate creative stage")
        visiting: set[CreativeStage] = set()
        visited: set[CreativeStage] = set()

        def visit(stage: CreativeStage) -> None:
            if stage in visiting:
                raise ValueError("Cyclic creative dependency")
            if stage in visited:
                return
            if stage not in self.stages:
                raise ValueError("Unknown creative dependency")
            visiting.add(stage)
            for dependency in self.stages[stage].dependencies:
                visit(dependency)
            visiting.remove(stage)
            visited.add(stage)

        for stage in self.stages:
            visit(stage)

    def inputs(
        self, stage: CreativeStage, dependencies: Mapping[CreativeStage, CreativeWorkUnit]
    ) -> list[CreativeArtifactRevision]:
        required = self.stages[stage].dependencies
        if set(dependencies) != set(required):
            raise ValueError("Creative stage requires its effective dependencies")
        inputs: list[CreativeArtifactRevision] = []
        for edge in required:
            unit = dependencies[edge]
            if unit.stage != edge or unit.state != "VALIDATED" or not unit.outputs:
                raise ValueError("Creative dependencies must be validated")
            inputs.extend(unit.outputs)
        return inputs

    def affected(self, stage: CreativeStage) -> list[CreativeStage]:
        """Return the changed stage and its transitive consumers in execution order."""
        found = {stage}
        for candidate in self.stages:
            if any(edge in found for edge in self.stages[candidate].dependencies):
                found.add(candidate)
        return [candidate for candidate in self.stages if candidate in found]


CREATIVE_GRAPH = CreativeGraph(CREATIVE_STAGES)


def content_hash(value: object) -> str:
    data = json.dumps(
        value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(data.encode()).hexdigest()


def unit_id(production_id: str, target_plan_version: int, stage: CreativeStage, key: str) -> str:
    return str(
        uuid5(NAMESPACE_URL, f"apve:unit:{production_id}:{target_plan_version}:{stage}:{key}")
    )


def artifact_revision(
    identity: str, revision: int, contract: str, value: object
) -> CreativeArtifactRevision:
    return CreativeArtifactRevision.model_validate(
        {
            "id": identity,
            "revision": revision,
            "contract": contract,
            "contractVersion": "1.0.0",
            "contentHash": content_hash(value),
        }
    )


def dependency_hash(inputs: Sequence[CreativeArtifactRevision], policy: object) -> str:
    # Revalidating identical bytes does not invalidate downstream work.
    references = sorted(
        {(item.id, item.contract, item.contract_version, item.content_hash) for item in inputs}
    )
    return content_hash({"inputs": references, "policy": policy})
