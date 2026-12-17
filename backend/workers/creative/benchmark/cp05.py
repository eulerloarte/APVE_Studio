"""CP-05 driver for reproducible offline comparisons. Contains no live provider adapter."""

import argparse
import hashlib
import json
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from typing import Any, cast

from authorization import AuthorizationError, Ledger, supplied_manifest

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
PROTOCOL = ROOT / "backend/docs/audits/cp-05/experiment.json"
PROTOCOL_HASH = "9e0b129594990ae59fee305c208acd04922f1c413d31236ae59bb9a232d9cac0"
ARCHIVE = ROOT / "backend/docs/audits/cp-00/baseline-source.zip"
CATALOG = ROOT / "backend/src/apve/modules/registry/builtin_resources.json"


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def _protocol() -> dict[str, Any]:
    if _hash(PROTOCOL) != PROTOCOL_HASH:
        raise ValueError("El protocolo difiere del congelado antes del piloto.")
    config = _read(PROTOCOL)
    for actual, expected in (
        (ARCHIVE, "baselineSha256"),
        (CATALOG, "catalogSha256"),
        (HERE / "cases.json", "corpusSha256"),
    ):
        if _hash(actual) != config["source"][expected]:
            raise ValueError(f"Entrada congelada modificada: {actual.name}")
    return config


def _stage_archive(root: Path) -> Path:
    """Verify exact original source bytes before installing the instrumentation overlay."""
    expected = _read(root / "CP-00-SHA256.json")
    from zipfile import ZipFile

    with ZipFile(ARCHIVE) as archive:
        if expected != json.loads(archive.read("CP-00-SHA256.json")):
            raise ValueError("El índice de la restauración no corresponde al archivo preservado.")
    if root == ROOT or any(
        (root / name).is_symlink() or _hash(root / name) != value
        for name, value in expected.items()
    ):
        raise ValueError("La restauración difiere de los bytes de CP-00.")
    worker = root / "backend/workers/creative"
    overlay = worker / "benchmark"
    if overlay.resolve() != overlay:
        raise ValueError("La instrumentación requiere un directorio local a la copia congelada.")
    overlay.mkdir(exist_ok=True)
    for name in ("run.ts", "trace.ts", "handoff.py", "corpus.ts", "cases.json", "bridge.ts"):
        if (overlay / name).resolve() != overlay / name:
            raise ValueError("La instrumentación no puede sustituir un enlace.")
        shutil.copyfile(HERE / name, overlay / name)
    return worker


def _execute(worker: Path, runner: str, args: list[str], destination: Path) -> None:
    """Run a locked simulated entry point and retain failed reports as observations."""
    if destination.exists():
        raise FileExistsError(f"El resultado de esta ejecución ya existe: {destination}")
    result = subprocess.run(
        ["node", "--import", "tsx", runner, *args],
        cwd=worker,
        timeout=240,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    if not destination.is_file():
        raise RuntimeError(f"No se produjo un informe para {runner} (código {result.returncode}).")


def _run(
    root: Path, baseline: Path, phase: str, route: str, cases: list[str], repeat: int, batch: str
) -> None:
    repetition = root / phase / route / f"r{repeat}"
    folder = repetition / batch
    file = folder / "batch.json"
    selected = ",".join(cases)
    if route == "monolithic":
        _execute(
            baseline,
            "benchmark/run.ts",
            [
                "--monolithic-only",
                "--case",
                selected,
                "--max-calls",
                "6",
                "--out",
                str(file),
                "--artifact-dir",
                str(folder / "artifacts"),
            ],
            file,
        )
    else:
        _execute(
            HERE.parent,
            "benchmark/sequential.ts",
            [
                "--protocol",
                str(PROTOCOL),
                "--case",
                selected,
                "--out",
                str(file),
                "--artifacts",
                str(folder / "artifacts"),
                *(["--optimized"] if phase == "b03" else []),
            ],
            file,
        )
    report = _read(file)
    if {item["id"] for item in report["results"]} != set(cases):
        raise ValueError("El informe del lote no corresponde a los casos congelados.")
    for item in report["results"]:
        case = item["id"]
        destination = repetition / case
        _write(destination / "report.json", report | {"results": [item]})
        artifact = Path("artifacts") / case / route / "artifacts.json"
        if (folder / artifact).exists():
            (destination / artifact).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(folder / artifact, destination / artifact)


def _metrics(
    root: Path, phase: str, route: str, case: dict[str, Any], repeat: int
) -> dict[str, Any]:
    """Usage from a synthetic receipt is never a provider observation."""
    folder = root / phase / route / f"r{repeat}" / case["fixture"]
    row = _read(folder / "report.json")["results"][0]
    startup = _read(folder / "report.json").get("bridgeStartupMs")
    record = row["monolithic"] if route == "monolithic" else row
    attempted = [call for call in record.get("calls", []) if call.get("providerInvoked", True)]
    synthetic = [
        call.get("usage") if route == "monolithic" else call.get("fixtureReceipt")
        for call in attempted
    ]
    input_key, output_key, cached_key = (
        ("input_tokens", "output_tokens", "cached_input_tokens")
        if route == "monolithic"
        else ("input", "output", "cache")
    )

    def total(key: str) -> int | None:
        if not record.get("passed") or any(
            item is None or item.get(key) is None for item in synthetic
        ):
            return None
        return sum(item[key] for item in synthetic)

    receipts = {
        "input": total(input_key),
        "output": total(output_key),
        "cachedInput": total(cached_key),
        "reasoning": None,
    }
    input_tokens, output_tokens = receipts["input"], receipts["output"]
    artifact = folder / "artifacts" / case["fixture"] / route / "artifacts.json"
    payload = _read(artifact) if artifact.exists() else None
    dsl = payload["dsl"] if payload else None
    plan = payload["plan"] if payload else None
    brief = payload["brief"] if payload else None
    timeline = (
        [part for track in dsl["tracks"] if track["kind"] == "visual" for part in track["clips"]]
        if dsl
        else []
    )
    available: set[tuple[str, str]] = (
        {(item["resourceId"], item["version"]) for item in dsl["registrySnapshot"]["resources"]}
        if dsl
        else set()
    )
    missing = sum(
        (clip["component"]["componentId"], clip["component"]["version"]) not in available
        for clip in timeline
        if "component" in clip
    )
    coverage = record.get("coverage")
    mandatory: dict[str, int] | None = (
        {
            "required": int(cast(dict[str, Any], coverage)["required"]),
            "covered": int(cast(dict[str, Any], coverage)["covered"]),
        }
        if isinstance(coverage, dict)
        else {
            "required": len(coverage),
            "covered": sum(
                item["covered"] and item["bindingPreserved"] is not False for item in coverage
            ),
        }
        if coverage is not None
        else None
    )
    checks = record.get("validation", {}).get("diagnostics")
    literal = None
    if brief is not None and plan is not None and brief.get("script") is not None:
        literal = int(
            "".join(scene.get("narration", "") for scene in plan["scenes"]) != brief["script"]
        )
    stage_latency = record.get("elapsed", {}).get("stagesMs")
    if route == "monolithic":
        stage_latency = {
            stage: sum(
                call.get("elapsedMs") or 0 for call in attempted if call["operation"] == stage
            )
            for stage in {call["operation"] for call in attempted}
        }
    estimate_key = "estimatedContextTokens" if route == "monolithic" else "estimatedTokens"
    return {
        "case": case["code"],
        "fixture": case["fixture"],
        "architecture": route,
        "phase": phase,
        "repeat": repeat,
        "passed": record["passed"],
        "failure": record.get("reason", record.get("code")),
        "simulatedProviderCalls": len(attempted),
        "realProviderCalls": 0,
        "repairs": sum(call["operation"] == "repair" for call in attempted),
        "retries": record.get("retries", 0) if isinstance(record.get("calls"), list) else None,
        "estimatedContextTokens": sum(call[estimate_key] for call in attempted)
        if isinstance(record.get("calls"), list)
        else None,
        "maxEnvelopeBytes": max(
            (
                call["promptBytes"] + call["schemaBytes"]
                for call in attempted
                if "promptBytes" in call
            ),
            default=None,
        ),
        "totalEnvelopeBytes": sum(call["promptBytes"] + call["schemaBytes"] for call in attempted)
        if attempted and all("promptBytes" in call for call in attempted)
        else None,
        "simulatedReceiptTokens": receipts,
        "simulatedReceiptTotal": input_tokens + output_tokens
        if input_tokens is not None and output_tokens is not None
        else None,
        "reportedProviderTokens": None,
        "effectiveQuota": None,
        "billedCost": None,
        "planningMsLocal": record.get("elapsed", {}).get("planningMs"),
        "batchBridgeStartupMsLocal": startup,
        "compilationMsLocal": record.get("elapsed", {}).get("compilationMs"),
        "stageLatencyMsLocal": stage_latency,
        "totalProductionMs": None,
        "mandatoryCoverage": mandatory,
        "missingResources": missing if dsl else None,
        "invalidReferences": len(checks or []) if dsl else None,
        "literalChanges": literal,
        "narrativeSegments": len(plan.get("narrativeLayout", {}).get("segments", []))
        if plan
        else None,
        "durationDeltaSeconds": (
            dsl["durationInFrames"] / dsl["fps"] - brief["targetDurationSeconds"]
        )
        if dsl and brief
        else None,
        "reusedCheckpoints": record.get("reusedCheckpoints", 0) if dsl else None,
        "registrySnapshot": record.get("registrySnapshot"),
        "planSha256": record.get("planSha256"),
        "dslSha256": record.get("timelineSha256", record.get("dslSha256")),
        "assemblySha256": record.get("assemblySha256"),
        "visual": record.get("visual"),
        "qualityGate": None,
        "report": (folder / "report.json").relative_to(root).as_posix(),
    }


def _summary(rows: list[dict[str, Any]], config: dict[str, Any]) -> dict[str, Any]:
    metrics = (
        "estimatedContextTokens",
        "totalEnvelopeBytes",
        "simulatedProviderCalls",
        "planningMsLocal",
        "simulatedReceiptTotal",
    )

    def groups(values: list[float]) -> dict[str, Any]:
        return {
            "n": len(values),
            "median": median(values) if values else None,
            "min": min(values) if values else None,
            "max": max(values) if values else None,
        }

    index = {
        (item["case"], item["architecture"], item["phase"], item["repeat"]): item for item in rows
    }
    pairs: dict[str, Any] = {}
    for phase in ("b02", "b03"):
        compare = ("monolithic", "sequential") if phase == "b02" else ("sequential", "sequential")
        per_metric: dict[str, Any] = {}
        for metric in metrics:
            absolute: list[float] = []
            percentage: list[float] = []
            for case in config["cases"]:
                for repeat in range(1, config["repetitions"] + 1):
                    baseline = index.get((case["code"], compare[0], "b02", repeat))
                    candidate = index.get((case["code"], compare[1], phase, repeat))
                    if not baseline or not candidate:
                        continue
                    a, b = baseline[metric], candidate[metric]
                    if a is None or b is None:
                        continue
                    absolute.append(b - a)
                    if a != 0:
                        percentage.append(100 * (b - a) / a)
            per_metric[metric] = {"absolute": groups(absolute), "percent": groups(percentage)}
        pairs[phase] = per_metric
    aggregates = {
        name: {
            metric: groups([row[metric] for row in group if row[metric] is not None])
            for metric in metrics
        }
        for phase, route in (("b02", "monolithic"), ("b02", "sequential"), ("b03", "sequential"))
        for name, group in [
            (
                f"{phase}-{route}",
                [row for row in rows if row["phase"] == phase and row["architecture"] == route],
            )
        ]
    }
    equivalence: list[dict[str, str | int | bool]] = []
    for item in config["cases"]:
        for repeat in range(1, config["repetitions"] + 1):
            standard = index.get((item["code"], "sequential", "b02", repeat))
            optimized = index.get((item["code"], "sequential", "b03", repeat))
            if standard and optimized:
                fields = ("planSha256", "dslSha256", "assemblySha256", "mandatoryCoverage")
                same = all(
                    standard["passed"]
                    and optimized["passed"]
                    and standard[key] is not None
                    and standard[key] == optimized[key]
                    for key in fields
                )
                equivalence.append({"case": item["code"], "repeat": repeat, "sameOutputs": same})
    return {
        "mode": "simulated",
        "protocolSha256": PROTOCOL_HASH,
        "runs": rows,
        "aggregates": aggregates,
        "pairedDeltas": pairs,
        "optimizedEquivalence": equivalence,
        "liveBenchmark": "BLOCKED_NO_AUTHORIZED_PROVIDER",
        "retirement": "BLOCKED",
        "realComparisons": None,
        "cinematographicScore": None,
    }


def _matrix_rows(root: Path, config: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        _metrics(root, phase, route, item, repeat)
        for phase, route in (("b02", "monolithic"), ("b02", "sequential"), ("b03", "sequential"))
        for item in config["cases"]
        for repeat in range(1, config["repetitions"] + 1)
    ]


def _optimized(
    root: Path, config: dict[str, Any], pilot_cases: list[str], other_cases: list[str]
) -> None:
    all_cases = [item["fixture"] for item in config["cases"]]
    for repeat in range(1, config["repetitions"] + 1):
        if repeat == 1:
            _run(root, HERE.parent, "b03", "sequential", pilot_cases, repeat, "pilot")
        _run(
            root,
            HERE.parent,
            "b03",
            "sequential",
            other_cases if repeat == 1 else all_cases,
            repeat,
            "batch",
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--authorization", type=Path)
    parser.add_argument(
        "--summarize", type=Path, help="Reanaliza una matriz terminada sin repetir los turnos."
    )
    parser.add_argument("--refine", type=Path, help="Fija B02 y ejecuta otra vez B03.")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--run-id", default="cp05-simulation-v1")
    args = parser.parse_args()
    if args.live:
        if args.authorization is None:
            raise AuthorizationError(
                "Se requiere el manifiesto suministrado y aprobado por el usuario."
            )
        approval = supplied_manifest(args.authorization.read_text(encoding="utf-8"))
        # Installed adapters do not expose an enforceable total per turn, including reasoning.
        Ledger(approval, args.run_id).reserve("CODEX_SDK", None, datetime.now(UTC))
        raise AuthorizationError("El harness local carece de un adaptador de consumo verificable.")
    if args.summarize is not None:
        config = _protocol()
        _write(args.out.resolve(), _summary(_matrix_rows(args.summarize.resolve(), config), config))
        return
    if args.baseline is None and args.refine is None:
        parser.error("--baseline requiere la restauración aislada de CP-00")
    config = _protocol()
    root = args.out.resolve()
    root.mkdir(parents=True, exist_ok=False)
    pilot = {item["code"] for item in config["cases"] if item["code"] in config["pilot"]}
    pilot_cases = [item["fixture"] for item in config["cases"] if item["code"] in pilot]
    other_cases = [item["fixture"] for item in config["cases"] if item["code"] not in pilot]
    all_cases = [item["fixture"] for item in config["cases"]]
    if args.refine is not None:
        previous = args.refine.resolve()
        prior = _read(previous / "comparison.json")
        if (
            prior["protocolSha256"] != PROTOCOL_HASH
            or prior["mode"] != "simulated"
            or sum(item["phase"] == "b02" and item["passed"] for item in prior["runs"]) != 36
        ):
            raise ValueError("La optimización requiere una matriz B02 completa y comparable.")
        shutil.copytree(previous / "b02", root / "b02")
        shutil.copyfile(previous / "pilot.json", root / "pilot.json")
        _optimized(root, config, pilot_cases, other_cases)
        rows = _matrix_rows(root, config)
        _write(root / "comparison.json", _summary(rows, config))
        print(
            json.dumps(
                {
                    "baselineExecutionsReused": 36,
                    "optimizedExecutions": 18,
                    "passed": sum(item["passed"] for item in rows),
                    "remoteCalls": 0,
                }
            )
        )
        if any(not item["passed"] for item in rows):
            raise SystemExit(1)
        return
    assert args.baseline is not None
    baseline = _stage_archive(args.baseline.resolve())
    for route in ("monolithic", "sequential"):
        _run(root, baseline, "b02", route, pilot_cases, 1, "pilot")
    _write(
        root / "pilot.json",
        [
            _metrics(root, "b02", route, item, 1)
            for item in config["cases"]
            if item["code"] in pilot
            for route in ("monolithic", "sequential")
        ],
    )
    for repeat in range(1, config["repetitions"] + 1):
        for route in ("monolithic", "sequential"):
            _run(
                root,
                baseline,
                "b02",
                route,
                other_cases if repeat == 1 else all_cases,
                repeat,
                "batch",
            )
    _optimized(root, config, pilot_cases, other_cases)
    rows = _matrix_rows(root, config)
    _write(root / "comparison.json", _summary(rows, config))
    print(
        json.dumps(
            {
                "executions": len(rows),
                "passed": sum(row["passed"] for row in rows),
                "pilotExecutionsReused": len(pilot) * 2,
                "remoteCalls": 0,
            }
        )
    )
    if any(not row["passed"] for row in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except AuthorizationError as error:
        raise SystemExit(str(error)) from None
