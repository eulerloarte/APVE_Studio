import argparse
import json
import subprocess
from pathlib import Path

from apve.modules.analytics.public import import_dataset
from apve.modules.registry.public import create_template_plan
from apve.shared_kernel.contracts import CompiledVideoDSL, ProductionBrief

_WORKER = Path(__file__).resolve().parents[4] / "workers" / "rendering"


def evidence(workdir: Path, summary: Path, frame: Path | None, browser: Path | None) -> None:
    table = import_dataset(
        b"Mes,Energia [kWh]\nEnero,35\nFebrero,29\n",
        "consumo.csv",
        "Consumo del turno",
        "Medidor de campo",
    )
    base: dict[str, object] = {
        "schemaVersion": "1.0.0",
        "topic": "Consumo del turno",
        "objective": "Comparar dos lecturas de consumo",
        "audience": "Equipo de operaciones",
        "language": "es-PE",
        "targetDurationSeconds": 75,
        "mode": "TEMPLATE",
        "audioMode": "none",
        "datasets": [table.wire()],
    }
    summary_rows: dict[str, object] = {}
    workdir.mkdir(parents=True, exist_ok=True)
    for version in ("2.0.0", "3.0.0"):
        directory = workdir / version
        directory.mkdir(exist_ok=True)
        payload = base | {"template": {"componentId": "template.data-story", "version": version}}
        if version == "3.0.0":
            payload["templateParameters"] = {
                "labelColumn": "mes",
                "valueColumn": "energia",
                "s1.l1.text": "Lecturas del medidor",
                "s3.l1.text": "Consumo por mes",
                "s3.narration": "Enero registró treinta y cinco y febrero veintinueve kilovatios hora.",
            }
        plan = create_template_plan(ProductionBrief.model_validate(payload))
        plan_path = directory / "plan.json"
        plan_path.write_text(
            plan.model_dump_json(by_alias=True, exclude_none=True, indent=2), encoding="utf-8"
        )
        compiled_path = directory / "compiled.json"
        subprocess.run(
            [
                "node",
                "--import",
                "tsx",
                "src/cli.ts",
                "compile",
                str(plan_path),
                str(compiled_path),
            ],
            cwd=_WORKER,
            check=True,
            timeout=45,
        )
        dsl = CompiledVideoDSL.model_validate_json(compiled_path.read_bytes())
        chart = next(clip for clip in dsl.tracks[0].clips if clip.id == "produccion:graph")
        scene = next(item for item in plan.scenes if item.id == "produccion")
        summary_rows[version] = {
            "request": {"projectId": "<proyecto-aislado>", "brief": payload},
            "plan": {
                "title": plan.title,
                "opening": plan.scenes[0].layers[0].props,
                "datasetIds": [item.id for item in plan.datasets or []],
                "chartScene": scene.wire(),
            },
            "compiledChart": chart.wire(),
        }
        if version == "3.0.0" and frame:
            subprocess.run(
                [
                    "node",
                    "--import",
                    "tsx",
                    "src/cli.ts",
                    "render",
                    str(compiled_path),
                    str(frame),
                    "--frame",
                    str(chart.start_frame + chart.duration_in_frames // 2),
                    "--scale",
                    "0.5",
                    *(["--browser", str(browser)] if browser else []),
                ],
                cwd=_WORKER,
                check=True,
                timeout=90,
            )
    summary.write_text(
        json.dumps(summary_rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Compara el mismo brief en dos versiones de una plantilla."
    )
    parser.add_argument("--workdir", required=True, type=Path)
    parser.add_argument("--summary", required=True, type=Path)
    parser.add_argument("--frame", type=Path)
    parser.add_argument("--browser", type=Path)
    args = parser.parse_args()
    evidence(
        args.workdir.resolve(),
        args.summary.resolve(),
        args.frame.resolve() if args.frame else None,
        args.browser.resolve() if args.browser else None,
    )


if __name__ == "__main__":
    main()
