import asyncio
import io
import wave
from pathlib import Path
from threading import Event

import httpx
import pytest

from apve.bootstrap.api import create_app
from apve.modules.audio.adapters import PiperTTS
from apve.modules.audio.domain import MAX_SCRIPT_CHARACTERS
from apve.modules.audio.models import PIPER_MODEL, PIPER_VOICES, PiperVoiceFiles
from apve.shared_kernel.contracts import VoiceProfile

_PREVIEW = f"/api/v1/media/voices/{PIPER_MODEL.id}/preview"


def _install_fixture_models(
    monkeypatch: pytest.MonkeyPatch, cache: Path, selected: PiperVoiceFiles = PIPER_MODEL
) -> None:
    monkeypatch.setenv("APVE_AUDIO_MODELS_DIR", str(cache))
    model = selected.location(cache)
    model.mkdir(parents=True)
    for resource in selected.files:
        (model / resource.filename).touch()


def _write_audio(output: Path) -> None:
    with wave.open(str(output), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x12\x34" * 160)


@pytest.mark.parametrize("voice_model", PIPER_VOICES, ids=[voice.id for voice in PIPER_VOICES])
async def test_scene_voice_preview_normalizes_script_and_returns_wav(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, voice_model: PiperVoiceFiles
) -> None:
    _install_fixture_models(monkeypatch, tmp_path, voice_model)
    directories: list[Path] = []

    def synthesize(_: PiperTTS, text: str, output: Path, profile: VoiceProfile) -> None:
        assert text == "avance de treinta por ciento."
        assert profile.id == voice_model.id
        directories.append(output.parent)
        _write_audio(output)

    monkeypatch.setattr(PiperTTS, "synthesize", synthesize)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://127.0.0.1"
    ) as client:
        catalog = await client.get("/api/v1/media/voices")
        response = await client.post(
            f"/api/v1/media/voices/{voice_model.id}/preview",
            json={"text": " Avance de 30%. "},
            headers={"Origin": "http://127.0.0.1:3001"},
        )

    assert catalog.status_code == 200
    assert [profile["id"] for profile in catalog.json()] == [voice.id for voice in PIPER_VOICES]
    assert [profile["id"] for profile in catalog.json() if profile["available"]] == [voice_model.id]
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:3001"
    with wave.open(io.BytesIO(response.content), "rb") as wav:
        assert wav.getnframes() == 160
        assert wav.readframes(1) == b"\x12\x34"
    assert len(directories) == 1 and not directories[0].exists()


async def test_scene_voice_preview_rejects_bad_text_and_reports_unavailable_voice(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("APVE_AUDIO_MODELS_DIR", str(tmp_path))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://127.0.0.1"
    ) as client:
        for text in ("  ", "a" * (MAX_SCRIPT_CHARACTERS + 1)):
            assert (await client.post(_PREVIEW, json={"text": text})).status_code == 422
        assert (await client.post(_PREVIEW, json={"text": "Hola."})).status_code == 503
        unknown = await client.post(
            "/api/v1/media/voices/no-existe/preview", json={"text": "Hola."}
        )
        assert unknown.status_code == 404


async def test_scene_voice_preview_rejects_overlapping_synthesis(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _install_fixture_models(monkeypatch, tmp_path)
    started = Event()
    release = Event()

    def synthesize(_: PiperTTS, text: str, output: Path, profile: VoiceProfile) -> None:
        started.set()
        assert release.wait(3)
        _write_audio(output)

    monkeypatch.setattr(PiperTTS, "synthesize", synthesize)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://127.0.0.1"
    ) as client:
        first = asyncio.create_task(client.post(_PREVIEW, json={"text": "Primera voz."}))
        try:
            assert await asyncio.to_thread(started.wait, 2)
            assert (await client.post(_PREVIEW, json={"text": "Otra voz."})).status_code == 429
        finally:
            release.set()
            assert (await first).status_code == 200
        assert (await client.post(_PREVIEW, json={"text": "Voz siguiente."})).status_code == 200
