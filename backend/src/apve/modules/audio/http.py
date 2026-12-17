import asyncio
from collections.abc import Callable
from threading import Lock
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import Response

from apve.shared_kernel.contracts import VoiceProfile

from .domain import MAX_SCRIPT_CHARACTERS, AudioError, ProviderUnavailable


class VoicePreviewRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    text: Annotated[str, Field(min_length=1, max_length=MAX_SCRIPT_CHARACTERS)]


class WavResponse(Response):
    media_type = "audio/wav"


class _VoicePreviewBusy(Exception):
    pass


class _VoiceNotFound(Exception):
    pass


def voice_routes(
    list_profiles: Callable[[], list[VoiceProfile]],
    preview_wav: Callable[[str, str], bytes],
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/media/voices", tags=["audio"])
    preview_slot = Lock()

    def synthesize(voice_id: str, text: str) -> bytes:
        if not preview_slot.acquire(blocking=False):
            raise _VoicePreviewBusy
        try:
            if all(voice.id != voice_id for voice in list_profiles()):
                raise _VoiceNotFound
            return preview_wav(voice_id, text)
        finally:
            preview_slot.release()

    @router.get("", response_model_exclude_unset=True)
    async def voice_profiles() -> list[VoiceProfile]:
        return await asyncio.to_thread(list_profiles)

    @router.post(
        "/{voice_id}/preview",
        response_class=WavResponse,
        responses={
            200: {"content": {"audio/wav": {"schema": {"type": "string", "format": "binary"}}}}
        },
    )
    async def voice_preview(
        voice_id: Annotated[str, Path(min_length=1, max_length=128)], body: VoicePreviewRequest
    ) -> WavResponse:
        try:
            content = await asyncio.to_thread(synthesize, voice_id, body.text)
        except _VoicePreviewBusy as error:
            raise HTTPException(
                429, "Ya se está generando una voz local. Inténtalo de nuevo."
            ) from error
        except _VoiceNotFound as error:
            raise HTTPException(404, "El perfil de voz no existe.") from error
        except ProviderUnavailable as error:
            raise HTTPException(503, str(error)) from error
        except AudioError as error:
            raise HTTPException(422, str(error)) from error
        return WavResponse(content, headers={"Cache-Control": "no-store"})

    return router
