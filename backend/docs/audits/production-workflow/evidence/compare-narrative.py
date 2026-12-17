import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from apve.shared_kernel.contracts import CompiledVideoDSL, CreativePlan, ProductionBrief
from apve.shared_kernel.narrative import creative_narrative_inputs, materialize_narrative

brief = ProductionBrief.model_validate(
    {
        "schemaVersion": "1.0.0",
        "mode": "ASSISTED",
        "executionPolicy": "REVIEW_REQUIRED",
        "topic": "Consumo del turno",
        "objective": "Comparar las lecturas del medidor",
        "audience": "Equipo de operaciones",
        "language": "es-PE",
        "targetDurationSeconds": 30,
        "creativePrompt": "Comunica el cambio de consumo.",
        "narrativeDescription": "Abre con el medidor, deja una pausa visual y luego muestra la comparación.",
        "script": "  Observamos el medidor.\r\nComparamos los dos meses. El consumo fue menor. ",
        "constraints": ["Conservar el orden de los acontecimientos"],
        "datasets": [
            {
                "schemaVersion": "1.0.0",
                "id": "consumo",
                "title": "Lecturas del turno",
                "source": {"name": "Medidor de campo"},
                "columns": [
                    {"key": "fecha", "label": "Fecha", "kind": "date"},
                    {"key": "uso", "label": "Consumo", "kind": "number", "unit": "kWh"},
                ],
                "rows": [{"fecha": "2026-01-01", "uso": 35}, {"fecha": "2026-02-01", "uso": 29}],
            }
        ],
    }
)
segments = creative_narrative_inputs(brief)
spoken = [segment.id for segment in segments if segment.source_id == "script"]
candidate = CreativePlan.model_validate(
    {
        "schemaVersion": "1.0.0",
        "title": brief.topic,
        "narrative": brief.objective,
        "scenes": [
            {
                "id": identifier,
                "narrativePurpose": title,
                "strategy": "composition",
                "targetDurationSeconds": 10,
                "layers": [layer],
                **extra,
            }
            for identifier, title, layer, extra in (
                (
                    "apertura",
                    "Presentar el medidor",
                    {
                        "componentId": "typography.animated-title",
                        "version": "1.0.0",
                        "props": {"text": "Consumo del turno"},
                    },
                    {
                        "intent": {
                            "purpose": "Hook",
                            "sourceSegmentIds": spoken[:1],
                            "entities": ["medidor"],
                            "environment": ["lugar de medición"],
                            "composition": ["medidor protagonista"],
                        }
                    },
                ),
                (
                    "pausa",
                    "Pausa visual",
                    {
                        "componentId": "typography.animated-title",
                        "version": "1.0.0",
                        "props": {"text": "Lectura del medidor"},
                    },
                    {
                        "intent": {
                            "silent": True,
                            "pendingDecisions": ["Confirmar el encuadre de detalle"],
                        }
                    },
                ),
                (
                    "cierre",
                    "Comparar las dos lecturas",
                    {
                        "componentId": "data.bar-chart",
                        "version": "1.0.0",
                        "props": {
                            "dataset": {"id": "consumo", "labelKey": "fecha", "valueKey": "uso"},
                        },
                    },
                    {
                        "datasetIds": ["consumo"],
                        "intent": {
                            "purpose": "Comparison",
                            "sourceSegmentIds": spoken[1:],
                            "representations": ["comparación de dos períodos"],
                        },
                    },
                ),
            )
        ],
    }
)
before = candidate.wire() | {
    "scenes": [
        {key: value for key, value in scene.wire().items() if key != "intent"}
        | ({"narration": brief.script} if position == 0 else {})
        for position, scene in enumerate(candidate.scenes)
    ],
    "datasets": [dataset.wire() for dataset in brief.datasets or []],
}
after = materialize_narrative(brief, candidate, assisted=True)
worker = Path(__file__).resolve().parents[4] / "workers" / "rendering"
with TemporaryDirectory(prefix="apve-narrative-comparison-") as temporary:
    plan_path, compiled_path = Path(temporary) / "plan.json", Path(temporary) / "compiled.json"
    plan_path.write_text(after.model_dump_json(by_alias=True, exclude_none=True), encoding="utf-8")
    subprocess.run(
        ["node", "--import", "tsx", "src/cli.ts", "compile", str(plan_path), str(compiled_path)],
        cwd=worker,
        check=True,
        timeout=30,
    )
    dsl = CompiledVideoDSL.model_validate_json(compiled_path.read_bytes())
    chart = next(clip for clip in dsl.tracks[0].clips if clip.id.startswith("cierre:"))
print(
    json.dumps(
        {
            "input": brief.wire(),
            "proposal": candidate.wire(),
            "historicalProjection": before,
            "materializedPlan": after.wire(),
            "compiledChart": chart.wire(),
        },
        ensure_ascii=True,
        indent=2,
    )
)
