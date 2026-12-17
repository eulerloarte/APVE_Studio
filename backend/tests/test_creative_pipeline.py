from dataclasses import replace

import pytest

from apve.modules.production.domain.creative_pipeline import (
    CREATIVE_GRAPH,
    CREATIVE_STAGES,
    CreativeGraph,
    artifact_revision,
    dependency_hash,
    unit_id,
)
from apve.shared_kernel.contracts import CreativeWorkUnit


def test_creative_dag_rejects_a_cycle() -> None:
    with pytest.raises(ValueError, match="Cyclic creative dependency"):
        CreativeGraph((replace(CREATIVE_STAGES[0], dependencies=("T08",)), *CREATIVE_STAGES[1:]))


def test_creative_barrier_and_effective_dependency_changes() -> None:
    with pytest.raises(ValueError, match="effective dependencies"):
        CREATIVE_GRAPH.inputs("T05", {})
    identity = unit_id("production", 1, "T04", "production")
    first = artifact_revision(identity, 1, "direction-reference", {"style": "editorial"})
    repeated = artifact_revision(identity, 2, "direction-reference", {"style": "editorial"})
    edited = artifact_revision(identity, 3, "direction-reference", {"style": "documental"})
    assert first.id == edited.id and first.revision != edited.revision
    assert dependency_hash([first], "v1") == dependency_hash([repeated], "v1")
    assert dependency_hash([first], "v1") != dependency_hash([edited], "v1")
    pending = CreativeWorkUnit.model_construct(stage="T04", state="RUNNING", outputs=[first])
    with pytest.raises(ValueError, match="must be validated"):
        CREATIVE_GRAPH.inputs("T05", {"T04": pending})
    checkpoint = pending.model_copy(update={"state": "VALIDATED"})
    assert CREATIVE_GRAPH.inputs("T05", {"T04": checkpoint}) == [first]
    assert "T04" not in CREATIVE_GRAPH.stages["T03"].dependencies
