import hashlib
import json
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from apve.shared_kernel.contracts import ArtifactReference, VoiceProfile

from .domain import AudioError, normalize_spanish
from .ports import SpeechSegment, TTSProvider

_MAX_INDEX_BYTES = 96_000
_FRAME_BYTES = 2
_READ_FRAMES = 16_384


@dataclass(frozen=True, slots=True)
class SegmentScript:
    id: str
    text: str
    spoken: str | None = None
    pause_after_us: int = 0


def scene_script(scenes: tuple[SegmentScript, ...]) -> str:
    return "\n".join(scene.text for scene in scenes)


def _digest(scenes: tuple[SegmentScript, ...]) -> str:
    entries = [
        (scene.id, scene.text)
        if scene.spoken is None and not scene.pause_after_us
        else (scene.id, scene.text, scene.spoken, scene.pause_after_us)
        for scene in scenes
    ]
    text = json.dumps(entries, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


class _Window(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    scene_id: str = Field(min_length=1, max_length=128)
    start_frame: int = Field(ge=0)
    end_frame: int = Field(ge=1)


class SceneVoiceIndex(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    version: Literal[1]
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    script_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    sample_rate: int = Field(ge=8_000, le=192_000)
    windows: list[_Window] = Field(min_length=1, max_length=500)

    def speech_segments(
        self,
        source: ArtifactReference,
        source_path: Path,
        scenes: tuple[SegmentScript, ...],
        duration_us: int,
    ) -> list[SpeechSegment]:
        if (
            self.source_sha256 != source.sha256
            or self.script_sha256 != _digest(scenes)
            or len(self.windows) != len(scenes)
        ):
            raise AudioError(
                "Las ventanas de narración no coinciden con la voz y el plan guardados."
            )
        try:
            with wave.open(str(source_path), "rb") as voice:
                if (
                    voice.getframerate() != self.sample_rate
                    or voice.getnframes() != self.windows[-1].end_frame
                ):
                    raise AudioError(
                        "El índice de ventanas no coincide con el reloj PCM de la voz."
                    )
        except (EOFError, wave.Error) as error:
            raise AudioError("La voz no contiene un reloj PCM válido.") from error

        cursor = 0
        result: list[SpeechSegment] = []
        duration = duration_us / 1_000_000
        for window, scene in zip(self.windows, scenes, strict=True):
            if (
                window.scene_id != scene.id
                or window.start_frame != cursor
                or window.end_frame <= cursor
            ):
                raise AudioError("Las ventanas de narración no son consecutivas por escena.")
            start = cursor / self.sample_rate
            end = min(window.end_frame / self.sample_rate, duration)
            if start >= end:
                raise AudioError("Una ventana de narración queda fuera de la voz preparada.")
            text = (
                scene.spoken if scene.spoken is not None else normalize_spanish(scene.text).spoken
            )
            result.append(SpeechSegment(text, start, end))
            cursor = window.end_frame
        if abs(round(cursor * 1_000_000 / self.sample_rate) - duration_us) > 1_000:
            raise AudioError("La duración preparada no coincide con las ventanas de narración.")
        return result


def voice_index_path(voice: Path) -> Path:
    return voice.with_name(f"{voice.stem}.windows.json")


def read_voice_index(voice: Path) -> SceneVoiceIndex | None:
    try:
        with voice_index_path(voice).open("rb") as handle:
            raw = handle.read(_MAX_INDEX_BYTES + 1)
    except FileNotFoundError:
        return None
    if len(raw) > _MAX_INDEX_BYTES:
        raise AudioError("El índice de ventanas de narración supera el tamaño permitido.")
    try:
        return SceneVoiceIndex.model_validate_json(raw)
    except ValidationError as error:
        raise AudioError("El índice de ventanas de narración no es válido.") from error


def _copy_pcm(source: wave.Wave_read, output: wave.Wave_write) -> int:
    frames = source.getnframes()
    copied = 0
    while chunk := source.readframes(_READ_FRAMES):
        copied += len(chunk)
        output.writeframesraw(chunk)
    if frames < 1 or copied != frames * _FRAME_BYTES:
        raise AudioError("La síntesis devolvió una escena vacía o truncada.")
    return frames


def synthesize_scenes(
    scenes: tuple[SegmentScript, ...],
    output: Path,
    tts: TTSProvider,
    voice_id: str | None,
    *,
    profile: VoiceProfile | None = None,
) -> tuple[int, list[_Window]]:
    if not scenes or len({scene.id for scene in scenes}) != len(scenes):
        raise AudioError("La narración requiere escenas con identificadores únicos.")
    if any(scene.spoken is None for scene in scenes):
        normalize_spanish(scene_script(scenes))
    profile = profile or tts.profile(voice_id)
    windows: list[_Window] = []
    sample_rate = 0
    total_frames = 0
    try:
        with wave.open(str(output), "wb") as voice:
            for index, scene in enumerate(scenes):
                chunk_path = output.with_name(f"scene-{index}.wav")
                text = (
                    scene.spoken
                    if scene.spoken is not None
                    else normalize_spanish(scene.text).spoken
                )
                tts.synthesize(text, chunk_path, profile)
                with wave.open(str(chunk_path), "rb") as chunk:
                    rate = chunk.getframerate()
                    if (
                        chunk.getnchannels() != 1
                        or chunk.getsampwidth() != _FRAME_BYTES
                        or chunk.getcomptype() != "NONE"
                        or not 8_000 <= rate <= 192_000
                        or sample_rate not in (0, rate)
                    ):
                        raise AudioError("Las escenas requieren una fuente PCM mono uniforme.")
                    if sample_rate == 0:
                        voice.setparams((1, _FRAME_BYTES, rate, 0, "NONE", "not compressed"))
                        sample_rate = rate
                    end = total_frames + _copy_pcm(chunk, voice)
                    pause_frames = round(scene.pause_after_us * rate / 1_000_000)
                    if pause_frames:
                        voice.writeframesraw(bytes(pause_frames * _FRAME_BYTES))
                        end += pause_frames
                windows.append(_Window(scene_id=scene.id, start_frame=total_frames, end_frame=end))
                total_frames = end
    except (EOFError, wave.Error) as error:
        raise AudioError("La síntesis de voz no produjo una pista PCM válida.") from error
    return sample_rate, windows


def create_voice_index(
    reference: ArtifactReference,
    scenes: tuple[SegmentScript, ...],
    sample_rate: int,
    windows: list[_Window],
) -> SceneVoiceIndex:
    return SceneVoiceIndex(
        version=1,
        source_sha256=reference.sha256,
        script_sha256=_digest(scenes),
        sample_rate=sample_rate,
        windows=windows,
    )
