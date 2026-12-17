import asyncio
from array import array
from contextlib import suppress
from fractions import Fraction
from math import log10, sqrt
from pathlib import Path
from sys import byteorder
from uuid import uuid4

import cv2
import numpy as np
from pydantic import BaseModel, Field, ValidationError

from apve.shared_kernel.contracts import CompiledVideoDSL, QualityReport


class ProbedStream(BaseModel):
    codec_type: str = ""
    codec_name: str = ""
    width: int | None = None
    height: int | None = None
    avg_frame_rate: str | None = None
    nb_frames: int | None = None


class Container(BaseModel):
    duration: float


class Probe(BaseModel):
    streams: list[ProbedStream] = Field(default_factory=lambda: list[ProbedStream]())
    format: Container | None = None


async def _inspect(path: Path) -> Probe:
    process = await asyncio.create_subprocess_exec(
        "ffprobe",
        "-v",
        "error",
        "-show_streams",
        "-show_format",
        "-of",
        "json",
        str(path),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, _ = await asyncio.wait_for(process.communicate(), timeout=35)
    finally:
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()
    if process.returncode != 0:
        raise ValueError("FFprobe rejected the MP4 container")
    return Probe.model_validate_json(stdout)


async def _decode(path: Path) -> bool:
    process = await asyncio.create_subprocess_exec(
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-i",
        str(path),
        "-map",
        "0:v:0",
        "-map",
        "0:a:0",
        "-f",
        "null",
        "-",
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        return await asyncio.wait_for(process.wait(), timeout=180) == 0
    finally:
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()


async def _audio_sample(path: Path, start: float, duration: float) -> float:
    process = await asyncio.create_subprocess_exec(
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-ss",
        f"{start:.6f}",
        "-i",
        str(path),
        "-t",
        f"{duration:.6f}",
        "-map",
        "0:a:0",
        "-ac",
        "1",
        "-ar",
        "8000",
        "-f",
        "s16le",
        "pipe:1",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        samples, _ = await asyncio.wait_for(process.communicate(), timeout=30)
    finally:
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()
    values = array("h")
    values.frombytes(samples)
    if process.returncode != 0 or not values:
        raise ValueError("FFmpeg could not measure the selected audio segment")
    if byteorder != "little":
        values.byteswap()
    rms = sqrt(sum(value * value for value in values) / len(values)) / 32768
    return 20 * log10(max(rms, 1e-6))


async def _measure_audio(path: Path, dsl: CompiledVideoDSL) -> list[float]:
    clips = sorted(
        (
            clip
            for track in dsl.tracks
            if track.kind == "audio"
            for clip in track.clips
            if clip.audio is not None and (clip.audio.gain_db or 0) > -55
        ),
        key=lambda clip: clip.duration_in_frames,
        reverse=True,
    )[:3]
    values: list[float] = []
    for clip in clips:
        start = clip.start_frame / dsl.fps
        duration = clip.duration_in_frames / dsl.fps
        window = min(5.0, duration)
        offsets = sorted({(duration - window) * position for position in (0.15, 0.5, 0.85)})
        for offset in offsets:
            values.append(await _audio_sample(path, start + offset, window))
    return values


def _sample_frames(path: Path, dsl: CompiledVideoDSL) -> tuple[list[int], list[int], int]:
    positions = sorted(
        {
            clip.start_frame
            + min(clip.duration_in_frames - 1, max(dsl.fps, clip.duration_in_frames // 2))
            for track in dsl.tracks
            if track.kind == "visual"
            for clip in track.clips
        }
    )
    if len(positions) > 64:
        positions = [positions[i * (len(positions) - 1) // 63] for i in range(64)]
    unreadable: list[int] = []
    black: list[int] = []
    capture = cv2.VideoCapture(str(path))
    try:
        for frame in positions:
            capture.set(cv2.CAP_PROP_POS_FRAMES, frame)
            received, pixels = capture.read()
            if not received:
                unreadable.append(frame)
                continue
            lightness = cv2.cvtColor(pixels, cv2.COLOR_BGR2GRAY)
            if np.count_nonzero(lightness > 4) / lightness.size < 0.005:
                black.append(frame)
    finally:
        capture.release()
    return unreadable, black, len(positions)


async def validate_video(
    path: Path, artifact_id: str, dsl: CompiledVideoDSL, *, final: bool
) -> QualityReport:
    findings: list[dict[str, object]] = []
    measured: dict[str, object] = {}
    frames: int | None = None

    def finding(code: str, message: str) -> None:
        findings.append(
            {
                "code": code,
                "message": message,
                "severity": "error",
                "repairable": True,
                "category": "multimedia",
            }
        )

    try:
        probe = await _inspect(path)
    except (ValueError, ValidationError, TimeoutError):
        finding("CONTAINER_INVALID", "No se pudo analizar el contenedor MP4.")
    else:
        video = next((stream for stream in probe.streams if stream.codec_type == "video"), None)
        audio = next((stream for stream in probe.streams if stream.codec_type == "audio"), None)
        if audio is None or audio.codec_name != "aac":
            finding("AUDIO_CODEC", "Se requiere una pista AAC reproducible.")
        if video is None or video.codec_name != "h264":
            finding("VIDEO_CODEC", "Se requiere una pista de video H.264.")
        else:
            expected = (dsl.width, dsl.height) if final else (dsl.width // 2, dsl.height // 2)
            if (video.width, video.height) != expected:
                finding("VIDEO_SIZE", "La resolución difiere del perfil de render solicitado.")
            try:
                speed = float(Fraction(video.avg_frame_rate or "0"))
            except (ValueError, ZeroDivisionError):
                speed = 0
            if abs(speed - dsl.fps) > 0.05:
                finding("VIDEO_FPS", "Los FPS medidos no coinciden con el contrato de video.")
            frames = video.nb_frames
            if frames != dsl.duration_in_frames:
                finding(
                    "VIDEO_FRAME_COUNT", "La cantidad de fotogramas difiere del timeline compilado."
                )
            measured.update(
                width=video.width, height=video.height, fps=speed, codec=video.codec_name
            )
        if (
            probe.format is None
            or abs(probe.format.duration - dsl.duration_in_frames / dsl.fps) > 0.12
        ):
            finding("VIDEO_DURATION", "La duración del contenedor difiere del timeline compilado.")
        else:
            measured["durationSeconds"] = probe.format.duration

        if not findings:
            try:
                decoded = await _decode(path)
            except (OSError, TimeoutError):
                decoded = False
            measured["decodedAudioAndVideo"] = decoded
            if not decoded:
                finding("DECODE_FAILED", "FFmpeg no pudo decodificar las pistas completas.")
            else:
                unreadable, black, samples = await asyncio.to_thread(_sample_frames, path, dsl)
                measured["sampledFrames"] = samples
                for code, message, positions in (
                    ("FRAME_UNREADABLE", "No se pudo leer el fotograma de muestra.", unreadable),
                    ("FRAME_BLACK", "El fotograma de muestra está prácticamente negro.", black),
                ):
                    for frame in positions:
                        findings.append(
                            {
                                "code": code,
                                "message": message,
                                "severity": "error",
                                "category": "visual",
                                "repairable": True,
                                "frame": frame,
                            }
                        )
                try:
                    loudness = await _measure_audio(path, dsl)
                except (OSError, TimeoutError, ValueError):
                    finding(
                        "AUDIO_LEVEL_UNREADABLE", "No se pudo medir el nivel de audio planificado."
                    )
                else:
                    if loudness:
                        strongest_sample = max(loudness)
                        measured["audibilitySamples"] = len(loudness)
                        measured["maximumSampleRmsDbfs"] = round(strongest_sample, 2)
                        if strongest_sample < -55:
                            finding(
                                "AUDIO_SILENCE", "La pista de audio planificada está silenciada."
                            )

    return QualityReport.model_validate(
        {
            "schemaVersion": "1.0.0",
            "id": str(uuid4()),
            "status": "failed" if findings else "passed",
            "findings": findings,
            "artifactId": artifact_id,
            "measurements": measured,
            **({"durationInFrames": frames} if frames and frames > 0 else {}),
        }
    )
