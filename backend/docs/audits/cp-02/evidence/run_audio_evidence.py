"""Run the existing local Piper, FFmpeg and WhisperX adapters against a fixed editorial fixture."""

import argparse
import json
from pathlib import Path

from apve.infrastructure.storage.local import LocalStorage
from apve.modules.audio.public import build_audio_pipeline, measure_narration, prepare_narration
from apve.modules.production.public import (
    definitive_script,
    normalize_production_brief,
    validate_narrative,
)
from apve.shared_kernel.contracts import ProductionBrief

SCRIPT = "La automatización procesa el 30% de las alertas. La API publica datos. Datos confiables."
BASE = {
    "schemaVersion": "1.0.0",
    "topic": "Automatización",
    "objective": "Explicar el ciclo de alertas",
    "audience": "Operadores",
    "language": "es-PE",
    "targetDurationSeconds": 8.5,
    "mode": "ASSISTED",
    "executionPolicy": "REVIEW_REQUIRED",
    "script": SCRIPT,
    "narrativeProfile": {
        "typologies": ["programacion", "visualizacion-de-datos", "hibrido"],
        "pronunciation": [{"term": "API", "spoken": "a pe i"}],
        "captions": {"enabled": True, "position": "bottom", "maxCharacters": 42},
        "claims": [
            {
                "key": "procesamiento-alertas",
                "statement": "La automatización procesa el 30% de las alertas.",
                "kind": "FACT",
                "entities": ["automatización", "alertas"],
            }
        ],
    },
}


def run(output: Path, models: Path) -> None:
    storage = LocalStorage(output)
    engine = build_audio_pipeline(storage, models)
    source: dict[str, object] | None = None
    for case in ("generated", "imported", "none"):
        if case == "generated":
            settings = {"voiceProfileId": "es_MX-ald-medium"}
        elif case == "imported":
            assert source is not None
            settings = {
                "targetDurationSeconds": 4,
                "importedAudio": source,
                "narrativeProfile": BASE["narrativeProfile"] | {"captions": {"enabled": False}},
            }
        else:
            settings = {}
        brief = ProductionBrief.model_validate(BASE | {"audioMode": case} | settings)
        normalized = normalize_production_brief(brief)
        plan = definitive_script(brief)
        assert plan is not None
        narrative = validate_narrative(f"cp02-{case}", normalized, plan)
        speech = prepare_narration(f"cp02-{case}", normalized, narrative)
        timeline = measure_narration(f"audio/{case}", normalized, narrative, speech, engine)
        if case == "generated":
            assert timeline.manifest is not None
            source = timeline.manifest.source.wire()
        result = {
            "normalizedBrief": normalized.wire(),
            "narrativePlan": narrative.wire(),
            "speechAndBudget": speech.wire(),
            "timeline": timeline.wire(),
        }
        (output / f"{case}.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(case, timeline.status, timeline.duration_us, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--models", type=Path, default=Path("var/models"))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    run(args.output, args.models)
