import json
import subprocess
from pathlib import Path

import pytest

from apve.shared_kernel.contracts import CreativePlan, JsonObject, JsonValue, ProductionBrief
from apve.shared_kernel.narrative import creative_narrative_inputs, materialize_narrative

_SCRIPT = "  🌱 Ahora medimos.\r\nAhora comparamos.  Cerramos con el ahorro.  "
_RENDER = Path(__file__).resolve().parents[1] / "workers" / "rendering"


def brief(**updates: object) -> ProductionBrief:
    return ProductionBrief.model_validate(
        {
            "schemaVersion": "1.0.0",
            "mode": "MANUAL",
            "language": "es-PE",
            "topic": "Consumo",
            "objective": "Comparar el consumo",
            "audience": "Equipo",
            "targetDurationSeconds": 30,
            "audioMode": "none",
            **updates,
        }
    )


def plan(*intents: JsonObject) -> CreativePlan:
    return CreativePlan.model_validate(
        {
            "schemaVersion": "1.0.0",
            "title": "Consumo",
            "narrative": "Comparar el consumo",
            "scenes": [
                {
                    "id": f"scene-{index}",
                    "narrativePurpose": purpose,
                    "strategy": "composition",
                    "targetDurationSeconds": 10,
                    "intent": intent,
                    "layers": [
                        {
                            "componentId": "typography.animated-title",
                            "version": "1.0.0",
                            "props": {"text": purpose},
                        }
                    ],
                }
                for index, (purpose, intent) in enumerate(
                    zip(("Entrada", "Pausa", "Resultado"), intents, strict=False), 1
                )
            ],
        }
    )


def test_manual_distribution_is_lossless_and_keeps_an_explicit_silent_scene() -> None:
    value = materialize_narrative(
        brief(script=_SCRIPT),
        plan({"purpose": "Hook"}, {"silent": True}, {"purpose": "Conclusion"}),
    )
    layout = value.narrative_layout
    assert layout is not None
    assert "".join(scene.narration or "" for scene in value.scenes) == _SCRIPT
    assert value.scenes[0].narration and value.scenes[2].narration
    assert value.scenes[1].narration is None
    assert value.scenes[1].narrative_trace and value.scenes[1].narrative_trace.delivery == "silent"
    assert any(
        scene.narrative_trace and len(scene.narrative_trace.story_beat_ids) > 1
        for scene in value.scenes
    )
    assert [item.purpose for item in layout.story_beats if item.purpose][:1] == ["Hook"]
    assert [scene.target_duration_seconds for scene in value.scenes] == [10, 10, 10]


def test_explicit_scene_text_ignores_only_whitespace_for_assignment() -> None:
    base = plan({}, {}, {})
    edited = base.model_copy(
        update={
            "scenes": [
                base.scenes[0].model_copy(update={"narration": "🌱 Ahora medimos."}),
                base.scenes[1],
                base.scenes[2].model_copy(
                    update={"narration": "Ahora comparamos. Cerramos con el ahorro."}
                ),
            ]
        }
    )
    resolved = materialize_narrative(brief(script=_SCRIPT), edited)
    assert "".join(scene.narration or "" for scene in resolved.scenes) == _SCRIPT
    with pytest.raises(ValueError, match="coincidir con el guion global"):
        materialize_narrative(brief(script=_SCRIPT.replace("medimos.", "MEDIMOS!")), edited)
    with pytest.raises(ValueError, match="texto sin asignar"):
        materialize_narrative(brief(script=_SCRIPT + "Fin."), edited)


def test_assisted_intent_preserves_complementary_sources_datasets_and_script_order(
    tmp_path: Path,
) -> None:
    data = {
        "schemaVersion": "1.0.0",
        "id": "medidas",
        "title": "Mediciones",
        "source": {"name": "Medidor"},
        "columns": [
            {"key": "fecha", "label": "Fecha", "kind": "date"},
            {"key": "uso", "label": "Uso", "kind": "number", "unit": "kWh"},
        ],
        "rows": [{"fecha": "2026-01-01", "uso": 35}, {"fecha": "2026-02-01", "uso": 29}],
    }
    source = brief(
        mode="ASSISTED",
        script=_SCRIPT,
        creativePrompt="Explica el ahorro.",
        narrativeDescription="Primero muestra el medidor, después compara las lecturas.",
        constraints=["Conservar el orden"],
        datasets=[data],
    )
    inputs = creative_narrative_inputs(source)
    script: list[JsonValue] = [part.id for part in inputs if part.source_id == "script"]
    assert len(script) == 3
    description = next(part.id for part in inputs if part.source_id == "description")
    candidate = plan(
        {
            "purpose": "Context",
            "sourceSegmentIds": [script[0], description],
            "entities": ["medidor"],
            "lighting": ["luz diurna"],
        },
        {"silent": True, "pendingDecisions": ["Elegir el encuadre"]},
        {
            "purpose": "Comparison",
            "sourceSegmentIds": script[1:],
            "representations": ["comparación"],
        },
    )
    published = materialize_narrative(source, candidate, assisted=True)
    layout = published.narrative_layout
    assert layout is not None and published.datasets and published.datasets[0].wire() == data
    assert {part.kind: part.text for part in layout.sources}["prompt"] == source.creative_prompt
    assert {part.kind: part.text for part in layout.sources}[
        "description"
    ] == source.narrative_description
    assert layout.data_facts[0].comparisons[0].direction == "decrease"
    assert layout.scene_requirements[0].intent and layout.scene_requirements[0].intent.lighting == [
        "luz diurna"
    ]
    assert all(
        "Conservar el orden" in (item.constraints or []) for item in layout.scene_requirements
    )
    assert "".join(scene.narration or "" for scene in published.scenes) == _SCRIPT
    with pytest.raises(ValueError, match="una vez, en orden"):
        materialize_narrative(
            source, plan({"sourceSegmentIds": script[::-1]}, {}, {}), assisted=True
        )

    path, compiled = tmp_path / "plan.json", tmp_path / "compiled.json"
    document = published.wire()
    path.write_text(json.dumps(document), encoding="utf-8")
    command = ["node", "--import", "tsx", "src/cli.ts", "compile", str(path), str(compiled)]
    subprocess.run(command, cwd=_RENDER, check=True, timeout=30)
    assert compiled.is_file()
    corrupt = layout.model_copy(
        update={
            "segments": [
                layout.segments[0].model_copy(update={"text": "Texto sustituido"}),
                *layout.segments[1:],
            ]
        }
    )
    path.write_text(
        json.dumps(published.model_copy(update={"narrative_layout": corrupt}).wire()),
        encoding="utf-8",
    )
    result = subprocess.run(command, cwd=_RENDER, capture_output=True, text=True, timeout=30)
    assert result.returncode != 0 and "NARRATIVE_TRACE" in result.stderr


def test_template_segments_keep_the_text_supplied_per_scene() -> None:
    base = plan({}, {}, {})
    edited = base.model_copy(
        update={
            "scenes": [
                base.scenes[0].model_copy(update={"narration": "  Dos mediciones. "}),
                base.scenes[1],
                base.scenes[2].model_copy(update={"narration": "Una conclusión."}),
            ]
        }
    )
    value = materialize_narrative(brief(mode="TEMPLATE"), edited)
    assert [scene.narration for scene in value.scenes] == [
        "  Dos mediciones. ",
        None,
        "Una conclusión.",
    ]
    assert value.narrative_layout and [
        source.provenance
        for source in value.narrative_layout.sources
        if source.kind == "scene-narration"
    ] == ["provided", "provided"]
    reordered = materialize_narrative(
        brief(mode="TEMPLATE"), edited.model_copy(update={"scenes": edited.scenes[::-1]})
    )
    assert {
        scene.id: scene.narrative_trace.segment_ids
        for scene in value.scenes
        if scene.narrative_trace
    } == {
        scene.id: scene.narrative_trace.segment_ids
        for scene in reordered.scenes
        if scene.narrative_trace
    }


def test_imported_audio_without_text_keeps_attribution_pending() -> None:
    value = materialize_narrative(brief(audioMode="imported"), plan({}, {}, {}))
    assert all(
        scene.narrative_trace and scene.narrative_trace.delivery == "unassigned"
        for scene in value.scenes
    )
    with pytest.raises(ValueError, match="declarar escenas silenciosas"):
        materialize_narrative(brief(audioMode="imported"), plan({}, {"silent": True}, {}))
