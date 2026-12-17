from __future__ import annotations

import hashlib
import importlib
import json
import math
import subprocess
import wave
from decimal import Decimal, InvalidOperation
from importlib.resources import as_file, files
from pathlib import Path
from typing import Protocol, cast

from apve.shared_kernel.contracts import ModelReference, VoiceProfile

from .domain import AudioError, ProviderUnavailable
from .models import ASR_MODEL, CTC_MODEL, PIPER_MODEL, PIPER_VOICES, ModelFiles, PiperVoiceFiles
from .ports import MeasuredWord, SpeechSegment

SAMPLE_RATE = 16_000
MAX_AUDIO_US = 120_000_000
_LOCAL_AUDIO = (
    "-protocol_whitelist",
    "file,pipe",
    "-format_whitelist",
    "wav,mp3,ogg,flac,mov,matroska,webm,aac",
)
_VAD_HASH = "0b5b3216d60a2d32fc086b47ea8c67589aaeb26b7e07fcbe620d6d0b83e209ea"


def _module(name: str, install: str) -> object:
    try:
        return importlib.import_module(name)
    except (ImportError, OSError) as exc:
        raise ProviderUnavailable(
            f"El motor local requiere el perfil {install} y su runtime."
        ) from exc


def _require_files(root: Path, files: tuple[str, ...], model: str) -> None:
    if any(not (root / name).is_file() for name in files):
        raise ProviderUnavailable(f"Faltan archivos en la caché local de {model}.")


def _verify_file(path: Path, expected: str) -> None:
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != expected:
            raise ProviderUnavailable(
                f"El hash del archivo local {path.name} difiere del aprobado."
            )


def _verify_model(directory: Path, model: ModelFiles) -> None:
    _require_files(directory, tuple(resource.filename for resource in model.files), model.id)
    for resource in model.files:
        _verify_file(directory / resource.filename, resource.sha256)


class _PiperVoice(Protocol):
    def synthesize_wav(
        self, text: str, wav_file: wave.Wave_write, syn_config: object
    ) -> object: ...


class _PiperLoader(Protocol):
    def load(self, model_path: str) -> _PiperVoice: ...


class _Piper(Protocol):
    PiperVoice: _PiperLoader

    def SynthesisConfig(
        self, *, length_scale: float, noise_scale: float, noise_w_scale: float, volume: float
    ) -> object: ...


class PiperTTS:
    def __init__(self, models: Path, speed: float = 1.0) -> None:
        self.models = models
        if not 0.75 <= speed <= 1.25:
            raise AudioError("El perfil Piper admite una velocidad entre 0.75 y 1.25.")
        self.speed = speed

    @staticmethod
    def _voice(voice_id: str) -> PiperVoiceFiles:
        selected = next((voice for voice in PIPER_VOICES if voice.id == voice_id), None)
        if selected is None:
            raise ProviderUnavailable("El perfil de voz solicitado no está aprobado localmente.")
        return selected

    def profile(self, voice_id: str | None = None) -> VoiceProfile:
        voice = self._voice(voice_id if voice_id is not None else PIPER_MODEL.id)
        directory = voice.location(self.models)
        compile_profile: dict[str, object] = {
            "schemaVersion": "1.0.0",
            "id": voice.id,
            "label": voice.label,
            "language": voice.language,
            "provider": "piper",
            "model": {
                "id": voice.id,
                "version": voice.revision,
                "license": "MIT",
                "sha256": voice.files[0].sha256,
            },
            "licenseRef": voice.license_ref,
            "speed": self.speed,
            "parameters": {"noiseScale": 0, "noiseWidthScale": 0},
            "available": all((directory / item.filename).is_file() for item in voice.files),
        }
        return VoiceProfile.model_validate(compile_profile)

    def synthesize(self, text: str, output: Path, profile: VoiceProfile) -> None:
        selected = self._voice(profile.id)
        directory = selected.location(self.models)
        _verify_model(directory, selected)
        model = directory / selected.files[0].filename
        piper = cast(_Piper, _module("piper", "piper"))
        voice = piper.PiperVoice.load(str(model))
        volume = (profile.parameters or {}).get("volume", 1.0)
        if not isinstance(volume, (float, int)) or not 0 < volume <= 1:
            raise AudioError("El volumen del perfil Piper debe ser mayor que cero y hasta uno.")
        settings = piper.SynthesisConfig(
            length_scale=1 / profile.speed,
            noise_scale=0,
            noise_w_scale=0,
            volume=volume,
        )
        with wave.open(str(output), "wb") as wav:
            voice.synthesize_wav(text, wav, settings)


class _SpeechModel(Protocol):
    def transcribe(self, audio: str, *, batch_size: int, language: str) -> object: ...


class _WhisperX(Protocol):
    def load_align_model(
        self, language_code: str, device: str, *, model_name: str, model_cache_only: bool
    ) -> tuple[object, object]: ...

    def align(
        self,
        segments: list[dict[str, object]],
        model: object,
        metadata: object,
        audio: str,
        device: str,
        *,
        interpolate_method: str,
    ) -> object: ...

    def load_model(
        self,
        model: str,
        device: str,
        *,
        compute_type: str,
        language: str,
        local_files_only: bool,
        threads: int,
        vad_method: str,
    ) -> _SpeechModel: ...


class _NltkData(Protocol):
    path: list[str]

    def find(self, name: str) -> object: ...


def _read_dict(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise AudioError("El motor local devolvió un objeto inválido.")
    return cast(dict[str, object], value)


def _read_items(value: object) -> list[object]:
    if not isinstance(value, list):
        raise AudioError("El motor local devolvió una secuencia inválida.")
    return cast(list[object], value)


def _finite_number(value: object) -> float | None:
    if isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    return None


class WhisperXAlignment:
    def __init__(self, models: Path) -> None:
        self.directory = CTC_MODEL.location(models)
        self.nltk_directory = models / "nltk"

    @property
    def reference(self) -> ModelReference:
        return ModelReference.model_validate(
            {
                "id": CTC_MODEL.id,
                "version": CTC_MODEL.revision,
                "license": "Apache-2.0",
                "sha256": CTC_MODEL.files[0].sha256,
            }
        )

    def align(
        self, audio: Path, language: str, segments: list[SpeechSegment]
    ) -> list[MeasuredWord]:
        _verify_model(self.directory, CTC_MODEL)
        if language.split("-")[0] != "es":
            raise ProviderUnavailable("El modelo CTC instalado admite español.")
        nltk = cast(_NltkData, _module("nltk.data", "whisperx"))
        nltk_root = str(self.nltk_directory.resolve())
        if nltk_root not in nltk.path:
            nltk.path.insert(0, nltk_root)
        try:
            nltk.find("tokenizers/punkt_tab/spanish/")
        except LookupError as exc:
            raise ProviderUnavailable(
                "Instala el tokenizador español Punkt en la caché local."
            ) from exc
        whisper = cast(_WhisperX, _module("whisperx", "whisperx"))
        model, metadata = whisper.load_align_model(
            "es",
            "cpu",
            model_name=str(self.directory.resolve()),
            model_cache_only=True,
        )
        result = _read_dict(
            whisper.align(
                [
                    {"text": segment.text, "start": segment.start, "end": segment.end}
                    for segment in segments
                ],
                model,
                metadata,
                str(audio),
                "cpu",
                interpolate_method="ignore",
            )
        )
        words: list[MeasuredWord] = []
        for entry in _read_items(result.get("word_segments")):
            item = _read_dict(entry)
            word = item.get("word")
            if not isinstance(word, str) or not word:
                continue
            start, end, score = (_finite_number(item.get(key)) for key in ("start", "end", "score"))
            words.append(
                MeasuredWord(
                    word,
                    round(start * 1_000_000) if start is not None else None,
                    round(end * 1_000_000) if end is not None else None,
                    score if score is not None and 0 <= score <= 1 else None,
                )
            )
        return words


class WhisperXTranscription:
    def __init__(self, models: Path) -> None:
        self.directory = ASR_MODEL.location(models)

    @property
    def reference(self) -> ModelReference:
        return ModelReference.model_validate(
            {
                "id": ASR_MODEL.id,
                "version": ASR_MODEL.revision,
                "license": "MIT",
                "sha256": ASR_MODEL.files[0].sha256,
            }
        )

    def transcribe(self, audio: Path, language: str) -> list[SpeechSegment]:
        _verify_model(self.directory, ASR_MODEL)
        whisper = cast(_WhisperX, _module("whisperx", "whisperx"))
        vad = files("whisperx").joinpath("assets", "pytorch_model.bin")
        if not vad.is_file():
            raise ProviderUnavailable("Falta el modelo VAD incluido con WhisperX 3.8.6.")
        with as_file(vad) as checkpoint:
            _verify_file(checkpoint, _VAD_HASH)
        code = language.split("-")[0]
        model = whisper.load_model(
            str(self.directory.resolve()),
            "cpu",
            compute_type="int8",
            language=code,
            local_files_only=True,
            threads=2,
            vad_method="pyannote",
        )
        result = _read_dict(model.transcribe(str(audio), batch_size=2, language=code))
        segments: list[SpeechSegment] = []
        for entry in _read_items(result.get("segments")):
            item = _read_dict(entry)
            text = item.get("text")
            start, end = (_finite_number(item.get(key)) for key in ("start", "end"))
            if (
                isinstance(text, str)
                and text.strip()
                and start is not None
                and end is not None
                and 0 <= start < end
            ):
                segments.append(SpeechSegment(text.strip(), start, end))
        if not segments:
            raise AudioError("WhisperX no detectó segmentos de narración.")
        return segments


def _run(command: list[str]) -> bytes:
    try:
        result = subprocess.run(command, capture_output=True, timeout=90, check=False)
    except FileNotFoundError as exc:
        raise ProviderUnavailable("FFmpeg y FFprobe son necesarios en PATH.") from exc
    except subprocess.TimeoutExpired as exc:
        raise AudioError("La preparación multimedia excedió el tiempo disponible.") from exc
    if result.returncode != 0:
        raise AudioError("FFmpeg o FFprobe rechazó el archivo de audio.")
    return result.stdout


def _source_duration(source: Path) -> int:
    if source.stat().st_size > 100 * 1024 * 1024:
        raise AudioError("La fuente de audio supera 100 MiB.")
    output = _run(
        [
            "ffprobe",
            "-v",
            "error",
            *_LOCAL_AUDIO,
            "-select_streams",
            "a:0",
            "-show_entries",
            "format=duration:stream=duration",
            "-of",
            "json",
            str(source),
        ]
    )
    probe = _read_dict(json.loads(output))
    streams = _read_items(probe.get("streams"))
    if not streams:
        raise AudioError("No se encontró una pista de audio en la fuente.")
    stream = _read_dict(streams[0])
    format_fields = _read_dict(probe.get("format"))
    for candidate in (stream.get("duration"), format_fields.get("duration")):
        if candidate not in (None, "N/A"):
            try:
                duration = int(Decimal(str(candidate)) * 1_000_000)
            except (InvalidOperation, ValueError, OverflowError) as exc:
                raise AudioError("FFprobe no pudo medir la duración de la fuente.") from exc
            if not 0 < duration <= MAX_AUDIO_US:
                raise AudioError("La pista de voz debe durar como máximo 120 segundos.")
            return duration
    raise AudioError("FFprobe no devolvió la duración de la fuente.")


def prepare_voice(source: Path, output: Path) -> tuple[int, int]:
    source_us = _source_duration(source)
    _run(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-v",
            "error",
            "-n",
            *_LOCAL_AUDIO,
            "-i",
            str(source),
            "-map",
            "0:a:0",
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(SAMPLE_RATE),
            "-c:a",
            "pcm_s16le",
            "-t",
            "120.1",
            str(output),
        ]
    )
    with wave.open(str(output)) as wav:
        duration_us = wav.getnframes() * 1_000_000 // wav.getframerate()
    if not 0 < duration_us <= MAX_AUDIO_US or abs(duration_us - source_us) > 100_000:
        raise AudioError(
            "La pista procesada supera la duración máxima o modificó el reloj de la voz."
        )
    return source_us, duration_us


def mix_voice(voice: Path, tracks: list[Path], output: Path) -> None:
    if len(tracks) > 4:
        raise AudioError("Se admiten hasta cuatro pistas de música o efectos.")
    for track in tracks:
        _source_duration(track)
    inputs = [*_LOCAL_AUDIO, "-i", str(voice)]
    for track in tracks:
        inputs.extend((*_LOCAL_AUDIO, "-i", str(track)))
    weights = " ".join(["0.80", *(["0.05"] * len(tracks))])
    blend = f"amix=inputs={len(tracks) + 1}:duration=first:dropout_transition=0:weights='{weights}':normalize=0"
    _run(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-v",
            "error",
            "-n",
            *inputs,
            "-filter_complex",
            blend,
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(output),
        ]
    )
    with wave.open(str(voice)) as source, wave.open(str(output)) as mixed:
        if (
            source.getnframes() != mixed.getnframes()
            or source.getframerate() != mixed.getframerate()
        ):
            raise AudioError("La mezcla modificó el reloj de la pista de narración.")


class FFmpegMedia:
    sample_rate = SAMPLE_RATE

    def prepare(self, source: Path, output: Path) -> tuple[int, int]:
        return prepare_voice(source, output)

    def mix(self, voice: Path, tracks: list[Path], output: Path) -> None:
        mix_voice(voice, tracks, output)
