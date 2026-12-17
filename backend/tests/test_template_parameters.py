import json
import subprocess
from pathlib import Path
from typing import cast

import pytest

from apve.modules.analytics.public import import_dataset
from apve.modules.registry.public import RegistryError, builtin_registry, create_template_plan
from apve.shared_kernel.contracts import (
    CompiledVideoDSL,
    CreativePlan,
    Dataset,
    JsonObject,
    ProductionBrief,
)

_RENDER = Path(__file__).resolve().parents[1] / "workers" / "rendering"


def _dataset(value: int = 35, source: str = "Medición de campo") -> Dataset:
    return import_dataset(
        f"Mes,Energía [kWh]\nEnero,{value}\nFebrero,29\n".encode(),
        "consumo.csv",
        "Consumo de prueba",
        source,
    )


def _brief(**options: object) -> ProductionBrief:
    return ProductionBrief.model_validate(
        {
            "schemaVersion": "1.0.0",
            "topic": "Consumo del edificio",
            "objective": "Comparar el consumo",
            "audience": "Operadores",
            "language": "es-PE",
            "targetDurationSeconds": 75,
            "mode": "TEMPLATE",
            "audioMode": "none",
            "template": {"componentId": "template.data-story", "version": "3.0.0"},
            "templateParameters": {"labelColumn": "mes", "valueColumn": "energia"},
            "datasets": [_dataset().wire()],
            **options,
        }
    )


def test_native_template_isolates_the_content_and_preserves_structure(tmp_path: Path) -> None:
    first = create_template_plan(
        _brief(
            templateParameters={
                "labelColumn": "mes",
                "valueColumn": "energia",
                "s1.l1.text": "Medición del turno",
                "s1.camera": "camera.pan",
                "s2.narration": "El consumo se midió en ambos meses.",
            }
        )
    )
    first_wire = first.wire()
    second = create_template_plan(
        _brief(topic="Consumo de otro edificio", datasets=[_dataset(82, "Otro medidor").wire()])
    )
    assert first.wire() == first_wire and first.wire() != second.wire()
    assert first.title == "Consumo del edificio" and second.title == "Consumo de otro edificio"
    assert [scene.narration for scene in first.scenes if scene.narration] == [
        "El consumo se midió en ambos meses."
    ]
    assert not any(scene.narration for scene in second.scenes)
    assert first.scenes[0].camera and first.scenes[0].camera.preset == "camera.pan"
    assert second.scenes[0].camera and second.scenes[0].camera.preset == "camera.orbit"
    assert first.scenes[0].layers[1].props == second.scenes[0].layers[1].props

    def compile_plan(plan: CreativePlan, name: str) -> CompiledVideoDSL:
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(plan.wire()), encoding="utf-8")
        target = tmp_path / f"{name}-compiled.json"
        subprocess.run(
            ["node", "--import", "tsx", "src/cli.ts", "compile", str(path), str(target)],
            cwd=_RENDER,
            check=True,
            timeout=30,
        )
        return CompiledVideoDSL.model_validate_json(target.read_bytes())

    for plan, label, expected in (
        (first, "Medición del turno", (35, "Medición de campo")),
        (second, second.title, (82, "Otro medidor")),
    ):
        clips = compile_plan(plan, str(expected[0])).tracks[0].clips
        assert clips[0].props and clips[0].props["text"] == label
        charts = [clip.props for clip in clips if clip.props and "values" in clip.props]
        assert len(charts) == 2
        for props in charts:
            assert props and props["values"] == [expected[0], 29]
            assert props["labels"] == ["Enero", "Febrero"] and props["unit"] == "kWh"
            assert props["source"] == expected[1] and "synthetic" not in props


@pytest.mark.parametrize(
    ("options", "error"),
    [
        ({"templateParameters": {}}, "obligatorio"),
        ({"templateParameters": {"labelColumn": " ", "valueColumn": "energia"}}, "vacío"),
        (
            {
                "templateParameters": {
                    "labelColumn": "mes",
                    "valueColumn": "energia",
                    "inventado": "texto",
                }
            },
            "no admitido",
        ),
        (
            {"templateParameters": {"labelColumn": "mes", "valueColumn": "mes"}},
            "columna numérica con unidad",
        ),
        ({"datasets": []}, "exactamente un dataset"),
        ({"narrativeDescription": "Inventa los hechos y escribe las escenas"}, "Asistido"),
        ({"script": "Guion que todavía necesita segmentarse"}, "Asistido"),
        ({"audioMode": "generated"}, "segmento literal"),
        ({"visualStyle": "apve-pastel"}, "incompatible"),
    ],
)
def test_invalid_template_parameters_have_specific_errors(
    options: dict[str, object], error: str
) -> None:
    with pytest.raises(RegistryError, match=error):
        create_template_plan(_brief(**options))


@pytest.mark.parametrize("template", ["template.technology", "template.business"])
def test_other_builtins_replace_every_panel_and_character_input(template: str) -> None:
    manifest = next(
        item for item in builtin_registry()[1] if (item.id, item.version) == (template, "3.0.0")
    )
    assert manifest.template_profile and manifest.dependencies
    params: JsonObject = {"labelColumn": "mes", "valueColumn": "energia"}
    schema = manifest.template_profile.parameter_schema
    fields = cast(dict[str, JsonObject], schema["properties"])
    for key in cast(list[str], schema["required"]):
        if key in params:
            continue
        if fields[key]["type"] == "array":
            params[key] = (
                ["Proceso de campo"]
                if key.endswith(".lines")
                else [{"label": "Medidor", "detail": "Revisión local"}]
            )
        else:
            params[key] = "Operadora"
    plan = create_template_plan(
        _brief(template={"componentId": template, "version": "3.0.0"}, templateParameters=params)
    )
    invalid = dict(params)
    array_key = next(key for key in invalid if key.endswith((".items", ".lines")))
    invalid[array_key] = (
        [" "] if array_key.endswith(".lines") else [{"label": " ", "detail": "Detalle"}]
    )
    with pytest.raises(RegistryError, match="pattern|match"):
        create_template_plan(
            _brief(
                template={"componentId": template, "version": "3.0.0"}, templateParameters=invalid
            )
        )
    props = [layer.props for scene in plan.scenes for layer in scene.layers]
    assert all(scene.template and scene.template.version == "3.0.0" for scene in plan.scenes)
    assert not any(scene.narration for scene in plan.scenes)
    assert all(prop.get("name", "Operadora") == "Operadora" for prop in props)
    assert all(prop.get("source", "Medición de campo") == "Medición de campo" for prop in props)


def test_published_legacy_versions_keep_their_hashes_and_behaviour() -> None:
    found = {(record.id, record.version): record.content_hash for record in builtin_registry()[1]}
    assert (
        found["template.data-story", "1.0.0"]
        == "8cfa35c34d1d9d4df400766ca33139d3f599ca6c94904180730c69f3a2e509c1"
    )
    assert (
        found["template.data-story", "2.0.0"]
        == "63e9843d15d9e551111e4d6a6c3c71e4eb14b5e81aece533e19fd930a57645d3"
    )
    legacy = create_template_plan(
        _brief(template={"componentId": "template.data-story", "version": "2.0.0"})
    )
    assert legacy.title != "Consumo del edificio" and any(
        scene.narration for scene in legacy.scenes
    )
