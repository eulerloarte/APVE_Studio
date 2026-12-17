import asyncio
import math
import os

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from apve.infrastructure.database.connection import runtime_engine
from apve.modules.registry.public import (
    RegistryError,
    RegistryStore,
    RoutingPolicy,
    builtin_registry,
    create_template_plan,
    install_builtin_registry,
    route_cinematic_slot,
    route_scene,
)
from apve.shared_kernel.contracts import ProductionBrief, SceneRequirement


def brief(**overrides: object) -> ProductionBrief:
    return ProductionBrief.model_validate(
        {
            "schemaVersion": "1.0.0",
            "topic": "Automatización de procesos",
            "objective": "Explicar un proceso de trabajo",
            "audience": "Operadores",
            "language": "es-PE",
            "targetDurationSeconds": 70,
            "mode": "TEMPLATE",
            **overrides,
        }
    )


def requirement(concepts: list[str], **overrides: object) -> SceneRequirement:
    return SceneRequirement.model_validate(
        {
            "schemaVersion": "1.0.0",
            "id": "s1",
            "narrativePurpose": "Exposición",
            "targetDurationSeconds": 6,
            "concepts": concepts,
            **overrides,
        }
    )


def test_default_and_business_templates_are_deterministic() -> None:
    assert create_template_plan(brief()) == create_template_plan(brief())
    plan = create_template_plan(brief(script="Texto dado por el productor."), "template.business")
    assert plan.scenes[0].narration == "Texto dado por el productor."
    assert plan.scenes[1].layers[0].component_id == "environment.office"
    assert math.isclose(sum(scene.target_duration_seconds for scene in plan.scenes), 70)


def test_cinematic_slot_requires_the_capability_action_license_and_available_exact_version() -> (
    None
):
    _, catalog = builtin_registry()
    available = frozenset({("character.vector", "1.0.0")})
    policy = RoutingPolicy(available=available)
    requested = requirement(["character", "vector"], requiredActions=["Point"])
    assert route_cinematic_slot(requested, frozenset({"character", "vector"}), catalog, policy) == (
        ("character.vector", "1.0.0"),
    )
    assert not route_cinematic_slot(requested, frozenset({"map-topology"}), catalog, policy)
    assert not route_cinematic_slot(
        requirement(["character"], requiredActions=["CollisionSimulation"]),
        frozenset({"character"}),
        catalog,
        policy,
    )
    restricted = RoutingPolicy(available=available, licenses=frozenset())
    assert not route_cinematic_slot(requested, frozenset({"character"}), catalog, restricted)


def test_narrated_builtin_versions_retain_each_scene_and_duration() -> None:
    _, manifests = builtin_registry()
    for identifier, expected in {
        "template.technology": 80,
        "template.business": 70,
        "template.data-story": 90,
    }.items():
        versions = {item.version: item for item in manifests if item.id == identifier}
        assert set(versions) == {"1.0.0", "2.0.0", "3.0.0"}
        assert versions["1.0.0"].content_hash != versions["2.0.0"].content_hash
        plan = create_template_plan(
            brief(
                targetDurationSeconds=expected,
                audioMode="generated",
                voiceProfileId="es_MX-ald-medium",
                template={"componentId": identifier, "version": "2.0.0"},
            )
        )
        assert sum(scene.target_duration_seconds for scene in plan.scenes) == expected
        assert len({scene.id for scene in plan.scenes}) == len(plan.scenes)
        assert all(scene.narration for scene in plan.scenes)
        assert all(
            scene.template is not None and scene.template.version == "2.0.0"
            for scene in plan.scenes
        )
        assert all(
            layer.component_id != "typography.caption-track"
            for scene in plan.scenes
            for layer in scene.layers
        )


def test_data_template_preserves_values_without_fabrication() -> None:
    with pytest.raises(RegistryError, match="requiere un dataset"):
        create_template_plan(brief(), "template.data-story")
    dataset: dict[str, object] = {
        "schemaVersion": "1.0.0",
        "id": "datos",
        "title": "Ventas",
        "source": {"name": "Registro interno"},
        "columns": [
            {"key": "item", "label": "Producto", "kind": "category"},
            {"key": "neto", "label": "Neto", "kind": "number", "unit": "S/"},
        ],
        "rows": [{"item": "A", "neto": -20}, {"item": "B", "neto": 30}],
    }
    plan = create_template_plan(brief(datasets=[dataset]), "template.data-story")
    assert plan.scenes[1].layers[0].props["data"] == [
        {"label": "A", "value": -20},
        {"label": "B", "value": 30},
    ]
    assert plan.scenes[1].dataset_ids == ["datos"]


def test_router_uses_approved_template_then_composition_and_gates_extension() -> None:
    _, manifests = builtin_registry()
    first = route_scene(requirement(["tecnología"]), manifests, RoutingPolicy())
    assert first.strategy == "template"
    assert first.versions == (("template.technology", "1.0.0"),)
    composed = route_scene(
        requirement(["terminal", "pixel"], requiredActions=["Walk"]), manifests, RoutingPolicy()
    )
    assert composed.strategy == "composition"
    assert {key[0] for key in composed.versions} == {"interface.terminal", "character.pixel"}
    missing = requirement(["orbital"], theme="unavailable")
    assert route_scene(missing, manifests, RoutingPolicy()).strategy == "unavailable"
    assert (
        route_scene(missing, manifests, RoutingPolicy(allow_asset_extension=True)).strategy
        == "asset-extension"
    )
    assert (
        route_scene(requirement(["office"]), manifests, RoutingPolicy(max_cost="LOW")).strategy
        == "unavailable"
    )


@pytest.mark.integration
def test_registry_seed_search_freeze_and_immutable_history() -> None:
    url = os.environ.get("APVE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("APVE_TEST_DATABASE_URL must point to an isolated migrated database")
    asyncio.run(_registry_flow(url), loop_factory=asyncio.SelectorEventLoop)


async def _registry_flow(url: str) -> None:
    engine = runtime_engine(url)
    try:
        store = RegistryStore(engine)
        await install_builtin_registry(engine)
        await install_builtin_registry(engine)
        catalog_snapshot, manifests = builtin_registry()
        assert await store.get_snapshot(catalog_snapshot.id) == catalog_snapshot
        matches = await store.search("automatizacion", kind="TEMPLATE")
        assert {(item.id, item.version) for item in matches} == {
            ("template.business", "1.0.0"),
            ("template.business", "2.0.0"),
            ("template.business", "3.0.0"),
        }
        partial = await store.freeze_for_plan(create_template_plan(brief()))
        assert len(partial.resources) == 3
        assert partial == await store.freeze_for_plan(create_template_plan(brief()))
        recipe = await store.freeze(
            [("typography.animated-title", "1.0.0")],
            recipe_keys=[("template.technology", "2.0.0")],
        )
        declared = next(
            item
            for item in manifests
            if (item.id, item.version) == ("template.technology", "2.0.0")
        )
        executable = {(row.resource_id, row.version) for row in recipe.resources}
        assert {
            ("typography.animated-title", "1.0.0"),
            *(
                (dependency.component_id, dependency.version)
                for dependency in declared.dependencies
            ),
        }.issubset(executable)
        assert ("template.technology", "2.0.0") not in executable
        with pytest.raises(RegistryError, match="Receta no aprobada"):
            await store.freeze([], recipe_keys=[("typography.animated-title", "1.0.0")])
        with pytest.raises(RegistryError, match="no autorizado"):
            await store.freeze([("interface.terminal", "99.0.0")])
        with pytest.raises(DBAPIError, match="Registry snapshots are immutable"):
            async with engine.begin() as connection:
                await connection.execute(
                    text("UPDATE registry.snapshots SET snapshot = '{}' WHERE id = :id"),
                    {"id": partial.id},
                )
    finally:
        await engine.dispose()
