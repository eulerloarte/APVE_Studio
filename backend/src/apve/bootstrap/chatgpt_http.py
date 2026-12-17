import logging
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel

from .chatgpt import CALLBACK_PATH, LOGIN_SECONDS, ChatGPTError, ChatGPTSession
from .config import STUDIO_ORIGINS

_PATH = "/api/v1/creative/chatgpt"
_COOKIE = "apve_chatgpt_login"
_PRIVATE = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
_RESULTS = {
    "connected": "Cuenta conectada. Vuelve a Studio para elegir ChatGPT como proveedor narrativo.",
    "consent": "Cuenta conectada. Vuelve a Studio y autoriza a APVE a usar tu plan de ChatGPT.",
    "CHATGPT_LOGIN_DECLINED": "No se concedió la autorización. Puedes volver a iniciar el proceso en Studio.",
    "CHATGPT_LOGIN_EXPIRED": "La solicitud de conexión venció o ya se usó. Vuelve a iniciarla desde Studio.",
    "CHATGPT_IDENTITY_INVALID": "No se pudo verificar la identidad de la cuenta de ChatGPT registrada en APVE.",
}


class _CallbackLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if (
            isinstance(args, tuple)
            and len(args) == 5
            and isinstance(args[2], str)
            and args[2].partition("?")[0] == CALLBACK_PATH
        ):
            record.args = (*args[:2], CALLBACK_PATH, *args[3:])
        return True


logger = logging.getLogger("uvicorn.access")
logger.addFilter(_CallbackLogFilter())


class ChatGPTDisconnect(BaseModel):
    revoked: bool


def _session(request: Request) -> ChatGPTSession:
    session: ChatGPTSession | None = request.app.state.chatgpt
    if session is None:
        raise HTTPException(404, "ChatGPT no está configurado en esta instalación local de APVE.")
    if str(request.base_url).rstrip("/") != session.origin:
        raise HTTPException(
            403, "Usa la dirección 127.0.0.1 configurada para la API local de APVE."
        )
    return session


def _from_studio(request: Request) -> None:
    if request.headers.get("origin") not in STUDIO_ORIGINS:
        raise HTTPException(403, "Abre esta acción desde APVE Studio local.")


def chatgpt_router() -> APIRouter:
    router = APIRouter(prefix=_PATH)

    @router.post("/login", response_class=RedirectResponse, status_code=303)
    async def login(request: Request) -> RedirectResponse:
        _from_studio(request)
        session = _session(request)
        try:
            url, browser = await session.begin()
        except ChatGPTError as error:
            raise HTTPException(503, str(error), headers=_PRIVATE) from error
        response = RedirectResponse(url, status_code=303, headers=_PRIVATE)
        response.set_cookie(
            _COOKIE,
            browser,
            max_age=LOGIN_SECONDS,
            path=CALLBACK_PATH,
            httponly=True,
            samesite="lax",
        )
        return response

    @router.get("/callback", include_in_schema=False)
    async def callback(
        request: Request,
        state: Annotated[str, Query(max_length=200)] = "",
        code: Annotated[str, Query(max_length=8192)] = "",
        client_id: Annotated[str, Query(max_length=256)] = "",
        error: Annotated[str, Query(max_length=200)] = "",
    ) -> RedirectResponse:
        session = _session(request)
        try:
            granted = await session.finish(
                state,
                request.cookies.get(_COOKIE, ""),
                code,
                client_id,
                error,
            )
            result = "connected" if granted else "consent"
        except ChatGPTError as failure:
            result = failure.code if failure.code in _RESULTS else "failed"
        response = RedirectResponse(
            f"{_PATH}/result?status={result}", status_code=303, headers=_PRIVATE
        )
        if result != "CHATGPT_LOGIN_EXPIRED":
            response.delete_cookie(_COOKIE, path=CALLBACK_PATH, httponly=True, samesite="lax")
        return response

    @router.get("/result", response_class=HTMLResponse, include_in_schema=False)
    async def result(status: str = "failed") -> HTMLResponse:
        message = _RESULTS.get(
            status, "Comprueba el estado del proveedor en Studio y vuelve a intentarlo."
        )
        return HTMLResponse(
            '<!doctype html><html lang="es"><meta charset="utf-8"><title>APVE y ChatGPT</title>'
            f"<main><h1>APVE y ChatGPT</h1><p>{message}</p></main></html>",
            headers={
                **_PRIVATE,
                "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
            },
        )

    @router.post("/disconnect")
    async def disconnect(request: Request) -> ChatGPTDisconnect:
        _from_studio(request)
        try:
            return ChatGPTDisconnect(revoked=await _session(request).disconnect())
        except ChatGPTError as error:
            raise HTTPException(503, str(error), headers=_PRIVATE) from error

    return router
