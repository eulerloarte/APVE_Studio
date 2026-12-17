"""Measure a local Spanish audio pilot and emit the narration bundle for the renderer."""

import argparse
import hashlib
import json
import math
import os
import platform
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path
from statistics import median
from time import perf_counter
from typing import TypedDict

from pydantic import TypeAdapter

from apve.infrastructure.storage.local import LocalStorage
from apve.modules.audio.public import AudioArtifacts, SegmentScript, build_audio_pipeline
from apve.shared_kernel.contracts import ArtifactReference

SYNTHETIC_SCRIPT = (
    "La automatización procesa el 30% de las alertas. La API publica datos. Datos confiables."
)
HUMAN_TRANSCRIPT = "Estados Unidos Mexicanos"


class Boundary(TypedDict):
    wordId: str
    startUs: int
    endUs: int


def _distance(target: Sequence[str], observed: Sequence[str]) -> int:
    previous = list(range(len(observed) + 1))
    for index, expected in enumerate(target, 1):
        row = [index]
        for column, got in enumerate(observed, 1):
            row.append(
                min(row[-1] + 1, previous[column] + 1, previous[column - 1] + (expected != got))
            )
        previous = row
    return previous[-1]


def _normalized(text: str) -> list[str]:
    return "".join(char.casefold() if char.isalnum() else " " for char in text).split()


def _summary(errors_ms: list[float]) -> dict[str, object] | None:
    if not errors_ms:
        return None
    ordered = sorted(errors_ms)
    return {
        "samples": len(ordered),
        "medianMs": median(ordered),
        "p95Ms": ordered[math.ceil(len(ordered) * 0.95) - 1],
    }


def _case_result(
    outputs: AudioArtifacts, elapsed: float, references: list[Boundary]
) -> dict[str, object]:
    measured = {
        word.word_id: (word.start_us, word.end_us)
        for word in outputs.alignment.words
        if word.start_us is not None and word.end_us is not None
    }
    starts: list[float] = []
    ends: list[float] = []
    for label in references:
        if not 0 <= label["startUs"] < label["endUs"] <= outputs.manifest.duration_us:
            raise ValueError("Annotation lies outside the duration of the case audio")
        match = measured.get(label["wordId"])
        if match is not None:
            starts.append(abs(match[0] - label["startUs"]) / 1000)
            ends.append(abs(match[1] - label["endUs"]) / 1000)
    errors = [
        abs(start * 30 / 1_000_000 - (start * 30 + 500_000) // 1_000_000) * 1000 / 30
        for start, _ in measured.values()
    ]
    return {
        "method": outputs.manifest.method,
        "durationUs": outputs.manifest.duration_us,
        "observedScript": outputs.manifest.normalized_script,
        "aligned": len(measured),
        "words": len(outputs.alignment.words),
        "coverage": len(measured) / len(outputs.alignment.words),
        "parameters": outputs.manifest.parameters,
        "alignmentElapsedSeconds": elapsed,
        "realTimeFactor": elapsed * 1_000_000 / outputs.manifest.duration_us,
        "quantizationAt30Fps": _summary(errors),
        "startError": _summary(starts),
        "endError": _summary(ends),
        "sourceSha256": outputs.manifest.source.sha256,
    }


def _peak_rss_bytes() -> int | None:
    if platform.system() == "Windows":
        info = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                f"(Get-Process -Id {os.getpid()}).PeakWorkingSet64",
            ],
            capture_output=True,
            timeout=10,
            check=False,
            text=True,
        )
        value = info.stdout.strip()
        return int(value) if info.returncode == 0 and value.isdecimal() else None
    status = Path("/proc/self/status")
    if status.is_file():
        for line in status.read_text(encoding="utf-8").splitlines():
            if line.startswith("VmHWM:"):
                return int(line.split()[1]) * 1024
    return None


def _document(path: Path, document: dict[str, object]) -> None:
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--storage", type=Path, default=Path("var/media"))
    parser.add_argument("--human-audio", type=Path, required=True)
    parser.add_argument("--human-transcript", default=HUMAN_TRANSCRIPT)
    parser.add_argument("--annotations", type=Path)
    options = parser.parse_args()
    storage = LocalStorage(options.storage)
    pipeline = build_audio_pipeline(storage)
    annotations = (
        TypeAdapter(dict[str, list[Boundary]]).validate_json(options.annotations.read_bytes())
        if options.annotations
        else {}
    )
    root = "benchmarks/audio"
    source_file: Path = options.human_audio.resolve()
    suffix = source_file.suffix.lower()
    allowed = {
        ".wav": "audio/wav",
        ".ogg": "audio/ogg",
        ".mp3": "audio/mpeg",
        ".flac": "audio/flac",
    }
    if suffix not in allowed:
        parser.error("human-audio must be a local WAV, OGG, MP3 or FLAC file")
    source_uri = f"{root}/reference/human{suffix}"
    source_path = storage.path(source_uri)
    source_path.parent.mkdir(parents=True, exist_ok=True)
    if source_path != source_file:
        shutil.copyfile(source_file, source_path)
    with source_path.open("rb") as source:
        source_hash = hashlib.file_digest(source, "sha256").hexdigest()
    human = ArtifactReference.model_validate(
        {
            "id": "human-pilot",
            "uri": source_uri,
            "sha256": source_hash,
            "mediaType": allowed[suffix],
            "byteSize": source_path.stat().st_size,
        }
    )
    start = perf_counter()
    synthetic = pipeline.generate(f"{root}/tts-source", SYNTHETIC_SCRIPT, None)
    synthesis_elapsed = perf_counter() - start
    cases: dict[str, object] = {}
    for label, source, text in (
        ("tts-known", synthetic, SYNTHETIC_SCRIPT),
        ("human-known", human, options.human_transcript),
        ("human-unknown", human, None),
    ):
        generated = label == "tts-known"
        start = perf_counter()
        outputs = pipeline.align(
            f"{root}/{label}",
            source,
            "es-MX",
            text,
            generated=generated,
            scene_scripts=(SegmentScript("tecnologia", SYNTHETIC_SCRIPT),) if generated else (),
        )
        elapsed = perf_counter() - start
        result = _case_result(outputs, elapsed, annotations.get(label, []))
        if label == "human-unknown":
            reference = _normalized(options.human_transcript)
            candidate = _normalized(outputs.manifest.normalized_script or "")
            if reference:
                result["wer"] = _distance(reference, candidate) / len(reference)
                source_characters = " ".join(reference)
                result["cer"] = _distance(source_characters, " ".join(candidate)) / len(
                    source_characters
                )
        cases[label] = result
        if generated:
            assert outputs.captions is not None
            _document(
                storage.path(f"{root}/{label}/narration-bundle.json"),
                {
                    "manifest": outputs.manifest.wire(),
                    "alignment": outputs.alignment.wire(),
                    "captions": outputs.captions.wire(),
                },
            )
            _document(
                storage.path(f"{root}/{label}/media-map.json"),
                {outputs.manifest.voice.id: storage.path(outputs.manifest.voice.uri).as_posix()},
            )
    report: dict[str, object] = {
        "platform": platform.platform(),
        "processor": platform.processor(),
        "logicalProcessors": os.cpu_count(),
        "python": platform.python_version(),
        "paidAudioApiCalls": 0,
        "voiceSynthesisSeconds": synthesis_elapsed,
        "peakProcessRssBytes": _peak_rss_bytes(),
        "cases": cases,
    }
    result_path = storage.path(f"{root}/report.json")
    _document(result_path, report)
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
