"""Compare CPU speech synthesis using the same normalized Spanish scripts."""

import argparse
import hashlib
import importlib
import json
import os
import wave
from collections.abc import Callable, Iterable
from pathlib import Path
from time import perf_counter
from typing import Protocol, cast

import numpy as np
from numpy.typing import NDArray

from apve.modules.audio.domain import normalize_spanish
from apve.modules.audio.models import KOKORO_CANDIDATE, PIPER_MODEL

REPO_ID = "hexgrad/Kokoro-82M"
SAMPLES = (
    (
        "automatizacion",
        "La automatización procesa el 30% de las alertas. La API publica datos. Datos confiables.",
        1.0,
    ),
    (
        "lima",
        "En Lima, el dashboard confirma 7,5%. La API ejecuta 42 tareas. Después del deploy, responde el equipo.",
        0.90,
    ),
)

type Synthesize = Callable[[str, Path, float], None]


class _Tensor(Protocol):
    def detach(self) -> "_Tensor": ...

    def cpu(self) -> "_Tensor": ...

    def numpy(self) -> NDArray[np.float32]: ...


class _Result(Protocol):
    audio: _Tensor | None


class _KokoroModel(Protocol):
    def to(self, target: str) -> "_KokoroModel": ...

    def eval(self) -> "_KokoroModel": ...


class _KokoroPipeline(Protocol):
    def __call__(self, text: str, *, voice: str, speed: float) -> Iterable[_Result]: ...


class _Kokoro(Protocol):
    def KModel(self, *, repo_id: str, config: str, model: str) -> _KokoroModel: ...

    def KPipeline(
        self, *, lang_code: str, repo_id: str, model: _KokoroModel, device: str
    ) -> _KokoroPipeline: ...


def _kokoro(cache: Path) -> Synthesize:
    root = KOKORO_CANDIDATE.location(cache).resolve()
    for asset in KOKORO_CANDIDATE.files:
        with (root / asset.filename).open("rb") as data:
            if hashlib.file_digest(data, "sha256").hexdigest() != asset.sha256:
                raise ValueError(f"Invalid Kokoro model hash for {asset.filename}")
    kokoro = cast(_Kokoro, importlib.import_module("kokoro"))
    model = (
        kokoro.KModel(
            repo_id=REPO_ID, config=str(root / "config.json"), model=str(root / "kokoro-v1_0.pth")
        )
        .to("cpu")
        .eval()
    )
    pipeline = kokoro.KPipeline(lang_code="e", repo_id=REPO_ID, model=model, device="cpu")
    voice = str(root / "voices" / "ef_dora.pt")

    def synthesize(text: str, output: Path, speed: float) -> None:
        parts = [
            audio.detach().cpu().numpy()
            for item in pipeline(text, voice=voice, speed=speed)
            if (audio := item.audio) is not None
        ]
        if not parts:
            raise RuntimeError("Kokoro produced no samples")
        samples = (np.concatenate(parts).clip(-1, 1) * 32767).astype("<i2")
        with wave.open(str(output), "wb") as file:
            file.setparams((1, 2, 24_000, int(samples.size), "NONE", "not compressed"))
            file.writeframes(samples.tobytes())

    return synthesize


def _piper(cache: Path) -> Synthesize:
    from apve.modules.audio.adapters import PiperTTS

    def synthesize(text: str, output: Path, speed: float) -> None:
        engine = PiperTTS(cache, speed)
        engine.synthesize(text, output, engine.profile())

    return synthesize


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("piper", "kokoro"))
    parser.add_argument(
        "--cache", type=Path, default=Path(os.environ.get("APVE_AUDIO_MODELS_DIR", "var/models"))
    )
    parser.add_argument("--output", type=Path, default=Path("var/media/benchmarks/audio-tts"))
    options = parser.parse_args()
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    destination: Path = options.output
    destination.mkdir(parents=True, exist_ok=True)
    init = perf_counter()
    is_piper = options.engine == "piper"
    engine = _piper(options.cache) if is_piper else _kokoro(options.cache)
    initialization = perf_counter() - init
    selected = PIPER_MODEL if is_piper else KOKORO_CANDIDATE
    measurements: list[dict[str, object]] = []
    for label, script, speed in SAMPLES:
        spoken = normalize_spanish(script).spoken
        file = destination / f"{options.engine}-{label}.wav"
        started = perf_counter()
        engine(spoken, file, speed)
        elapsed = perf_counter() - started
        with wave.open(str(file)) as wav:
            duration = wav.getnframes() / wav.getframerate()
        with file.open("rb") as audio:
            digest = hashlib.file_digest(audio, "sha256").hexdigest()
        measurements.append(
            {
                "sample": label,
                "speed": speed,
                "durationSeconds": duration,
                "synthesisSeconds": elapsed,
                "realTimeFactor": elapsed / duration,
                "sha256": digest,
            }
        )
    report = {
        "engine": options.engine,
        "model": selected.id,
        "revision": selected.revision,
        "initializationSeconds": initialization,
        "paidAudioApiCalls": 0,
        "measurements": measurements,
    }
    encoded = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    (destination / f"{options.engine}.json").write_text(encoded, encoding="utf-8")
    print(encoded)


if __name__ == "__main__":
    main()
