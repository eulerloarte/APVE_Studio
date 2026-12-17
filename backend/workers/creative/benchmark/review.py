"""Render the two local pilot cases for blinded review using the existing renderer and quality gate."""

import argparse
import asyncio
import hashlib
import json
import subprocess
from pathlib import Path
from time import perf_counter
from typing import Any

from apve.modules.quality.public import validate_video
from apve.shared_kernel.contracts import CompiledVideoDSL

ROOT = Path(__file__).resolve().parents[4]
WORKER = ROOT / "backend/workers/rendering"
DIMENSIONS = {
    "fidelidad-narrativa-y-factual": 20,
    "escenificacion-audiovisual": 20,
    "sincronizacion-y-duracion": 15,
    "composicion-cinematografica": 15,
    "naturalidad-de-voz": 10,
    "ritmo-y-enganche": 10,
    "consistencia-estilistica": 5,
    "legibilidad-y-calidad-tecnica": 5,
}


def write(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(matrix: Path, output: Path, scratch: Path, chrome: Path) -> None:
    rows: list[dict[str, Any]] = json.loads((matrix / "pilot.json").read_text(encoding="utf-8"))
    output.mkdir(parents=True, exist_ok=False)
    scratch.mkdir(parents=True, exist_ok=True)
    index: dict[str, object] = {}
    observations: dict[str, object] = {}
    for row in sorted(rows, key=lambda item: hashlib.sha256(item["report"].encode()).hexdigest()):
        alias = "P-" + hashlib.sha256(("cp05-v1:" + row["report"]).encode()).hexdigest()[:8].upper()
        source = matrix / row["report"]
        artifact = (
            source.parent / "artifacts" / row["fixture"] / row["architecture"] / "artifacts.json"
        )
        payload = json.loads(artifact.read_text(encoding="utf-8"))
        dsl = CompiledVideoDSL.model_validate(payload["dsl"])
        dsl_file = scratch / f"{alias}.json"
        write(dsl_file, dsl.wire())
        movie = output / f"{alias}.mp4"
        started = perf_counter()
        result = subprocess.run(
            [
                "node",
                "--import",
                "tsx",
                "src/cli.ts",
                "render",
                str(dsl_file),
                str(movie),
                "--browser",
                str(chrome),
                "--scale",
                "0.5",
                "--concurrency",
                "1",
                "--cache",
                str(scratch / alias),
            ],
            cwd=WORKER,
            capture_output=True,
            encoding="utf-8",
            timeout=240,
            check=False,
        )
        render_ms = (perf_counter() - started) * 1000
        if result.returncode != 0:
            raise RuntimeError(f"Falló la vista previa {alias}: {result.stderr[-700:]}")
        frames = [
            dsl.duration_in_frames // 6,
            dsl.duration_in_frames // 2,
            dsl.duration_in_frames * 5 // 6,
        ]
        selections = "+".join(f"eq(n,{frame})" for frame in frames)
        sheet = output / f"{alias}.png"
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-n",
                "-i",
                str(movie),
                "-vf",
                f"select='{selections}',scale=216:-1,tile=3x1",
                "-frames:v",
                "1",
                str(sheet),
            ],
            check=True,
            timeout=30,
        )
        quality_started = perf_counter()
        report = asyncio.run(validate_video(movie, alias, dsl, final=False))
        quality_ms = (perf_counter() - quality_started) * 1000
        planned_ms = (row["planningMsLocal"] or 0) + (row["compilationMsLocal"] or 0)
        observations[alias] = {
            "video": movie.name,
            "sha256": hashlib.sha256(movie.read_bytes()).hexdigest(),
            "contactSheet": sheet.name,
            "frames": frames,
            "timestampsSeconds": [frame / dsl.fps for frame in frames],
            "renderMsLocal": render_ms,
            "qualityMsLocal": quality_ms,
            "observedProductionSubtotalMs": planned_ms + render_ms + quality_ms,
            "quality": report.wire(),
            "score": None,
            "rubric": {
                key: {"weight": weight, "score": None, "observations": []}
                for key, weight in DIMENSIONS.items()
            },
        }
        index[alias] = {
            "case": row["case"],
            "architecture": row["architecture"],
            "repeat": row["repeat"],
        }
        print(f"{alias} · {report.status} · {dsl.duration_in_frames} frames", flush=True)
    write(output / "evaluation.json", observations)
    write(output.parent / "blind-key.json", index)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--matrix", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--scratch", required=True, type=Path)
    parser.add_argument("--chrome", required=True, type=Path)
    args = parser.parse_args()
    main(args.matrix.resolve(), args.out.resolve(), args.scratch.resolve(), args.chrome.resolve())
