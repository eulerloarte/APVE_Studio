"""Local operator authorization for ChatGPT plan usage."""

import asyncio
import hashlib
import os
import re
import time
from base64 import urlsafe_b64encode
from dataclasses import dataclass, field
from pathlib import Path
from secrets import compare_digest, token_urlsafe
from tempfile import NamedTemporaryFile
from typing import Literal, cast
from urllib.parse import urlencode
from uuid import uuid4

import httpx
import jwt
from pydantic import BaseModel, Field

from apve.modules.production.public import CHATGPT_DIAGNOSTIC, CHATGPT_UNAVAILABLE, ReadinessIssue
from apve.shared_kernel.contracts import ChatGPTNarrativeSettings

ISSUER = "https://auth.openai.com"
RESOURCE = "https://api.openai.com/v1"
CALLBACK_PATH = "/api/v1/creative/chatgpt/callback"
PLAN_SCOPE = "chatgpt.tokens.use.direct"
SCOPES = f"openid profile email offline_access resource.invoke {PLAN_SCOPE}"
LOGIN_SECONDS = 600
_LOGIN_CLIENT = "dynamic_agent_client"
_CLIENT_ID = re.compile(r"oaiapp_[A-Za-z0-9_-]{1,200}")
_MODEL = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
_REVOKED = {
    "invalid_grant",
    "invalid_refresh_token",
    "token_expired",
    "refresh_token_expired",
    "refresh_token_invalidated",
    "refresh_token_reused",
}

_MESSAGES = {
    CHATGPT_UNAVAILABLE: CHATGPT_DIAGNOSTIC,
    "CHATGPT_AUTH_REQUIRED": "Vuelve a conectar ChatGPT en Configuración → Proveedores creativos.",
    "CHATGPT_NOT_ELIGIBLE": "La cuenta o el espacio de trabajo no admite el uso del plan desde APVE.",
    "CHATGPT_QUOTA_EXHAUSTED": "Revisa el uso disponible en la configuración de ChatGPT.",
    "CHATGPT_NO_MODELS": "ChatGPT no reportó modelos disponibles para esta cuenta y espacio de trabajo.",
    "CHATGPT_MODEL_REQUIRED": "Selecciona un modelo narrativo de ChatGPT en Studio.",
    "CHATGPT_MODEL_UNAVAILABLE": "El modelo elegido ya no aparece en tu plan de ChatGPT. Selecciona otro en Studio.",
    "CHATGPT_REASONING_UNSUPPORTED": "El modelo elegido no admite ese nivel de razonamiento. Selecciona un nivel disponible.",
    "CHATGPT_PROVIDER_UNAVAILABLE": "ChatGPT no pudo verificar el acceso. Comprueba la conexión e inténtalo de nuevo.",
    "CHATGPT_STORAGE_UNAVAILABLE": "Comprueba los permisos del directorio privado de ChatGPT de la API.",
    "CHATGPT_CLIENT_INVALID": "El registro de APVE en ChatGPT no es válido. Revisa el acceso de la aplicación en ChatGPT.",
}


class ChatGPTError(Exception):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(_MESSAGES.get(code, "No se pudo completar la conexión de ChatGPT."))


class ChatGPTModel(BaseModel):
    slug: str
    display_name: str = Field(serialization_alias="displayName")
    reasoning_efforts: list[str] = Field(serialization_alias="reasoningEfforts")
    default_reasoning_effort: str | None = Field(
        default=None, serialization_alias="defaultReasoningEffort"
    )


class ChatGPTStatus(BaseModel):
    configured: bool
    enabled: bool = False
    authorization: Literal["unverified", "consent_required", "authorized", "reconnect"] = (
        "unverified"
    )
    code: str = CHATGPT_UNAVAILABLE
    message: str = CHATGPT_DIAGNOSTIC
    account: str | None = None
    models: list[ChatGPTModel] = Field(default_factory=list[ChatGPTModel])


class _Registration(BaseModel):
    client_id: str
    subject: str
    email: str | None
    access_token: str | None = Field(default=None, repr=False)
    refresh_token: str | None = Field(default=None, repr=False)
    id_token: str | None = Field(default=None, repr=False)
    scopes: str = ""
    expires_at: float = 0

    def forget_tokens(self) -> "_Registration":
        return _Registration(client_id=self.client_id, subject=self.subject, email=self.email)


@dataclass(frozen=True, slots=True)
class _Attempt:
    state: str = field(repr=False)
    browser: str = field(repr=False)
    verifier: str = field(repr=False)
    nonce: str = field(repr=False)
    expires_at: float
    registration: _Registration | None


@dataclass(frozen=True, slots=True)
class ChatGPTAccess:
    access_token: str = field(repr=False)
    model: str
    reasoning_effort: str | None = None


def _object(response: httpx.Response) -> dict[str, object]:
    try:
        value: object = response.json()
    except ValueError:
        return {}
    return cast(dict[str, object], value) if isinstance(value, dict) else {}


def _text(document: dict[str, object], key: str) -> str | None:
    value = document.get(key)
    return value if isinstance(value, str) and value else None


def _visible_models(response: httpx.Response) -> tuple[ChatGPTModel, ...]:
    entries = _object(response).get("models")
    if not isinstance(entries, list):
        return ()
    models: dict[str, ChatGPTModel] = {}
    for item in cast(list[object], entries):
        if not isinstance(item, dict):
            continue
        row = cast(dict[str, object], item)
        slug = _text(row, "slug")
        if (
            row.get("visibility") != "list"
            or not slug
            or not _MODEL.fullmatch(slug)
            or slug in models
        ):
            continue
        names = _text(row, "display_name")
        levels = row.get("supported_reasoning_levels")
        efforts: list[str] = []
        if isinstance(levels, list):
            for level in cast(list[object], levels):
                if not isinstance(level, dict):
                    continue
                effort = _text(cast(dict[str, object], level), "effort")
                if not effort or effort in efforts:
                    continue
                # The account also lists product-specific levels outside standard Responses.
                try:
                    ChatGPTNarrativeSettings.model_validate(
                        {"model": slug, "reasoningEffort": effort}
                    )
                except ValueError:
                    continue
                efforts.append(effort)
        default = _text(row, "default_reasoning_level")
        models[slug] = ChatGPTModel(
            slug=slug,
            display_name=(names.strip()[:200] if names else "") or slug,
            reasoning_efforts=efforts,
            default_reasoning_effort=default if default in efforts else None,
        )
    return tuple(models.values())


def _scope(document: dict[str, object], fallback: str = "") -> str:
    return (_text(document, "scope") or "") if "scope" in document else fallback


def _jwt_key(token: str, document: dict[str, object]) -> jwt.PyJWK:
    header = jwt.get_unverified_header(token)
    keys = jwt.PyJWKSet.from_dict(document).keys
    key = next((key for key in keys if key.key_id == header.get("kid")), None)
    if key is None:
        raise ChatGPTError("CHATGPT_IDENTITY_INVALID")
    return key


class ChatGPTSession:
    def __init__(self, root: Path, origin: str, client: httpx.AsyncClient) -> None:
        self.root = root
        self.origin = origin
        self.redirect_uri = origin + CALLBACK_PATH
        self.client = client
        self._lock = asyncio.Lock()
        self._pending: _Attempt | None = None
        self._models: tuple[float, tuple[ChatGPTModel, ...]] | None = None

    def _private_directory(self) -> None:
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.root.is_symlink() or (os.name == "posix" and self.root.stat().st_mode & 0o077):
            raise OSError("ChatGPT credential directory must have owner-only access")

    def _read(self, name: str) -> str | None:
        path = self.root / name
        try:
            self._private_directory()
            if path.is_symlink() or (os.name == "posix" and path.stat().st_mode & 0o077):
                raise OSError("ChatGPT credential file must have owner-only access")
            return path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except (OSError, UnicodeError) as error:
            raise ChatGPTError("CHATGPT_STORAGE_UNAVAILABLE") from error

    def _write(self, name: str, content: str) -> None:
        path: Path | None = None
        try:
            self._private_directory()
            with NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.root,
                delete=False,
            ) as handle:
                path = Path(handle.name)
                handle.write(content)
            path.replace(self.root / name)
        except OSError as error:
            raise ChatGPTError("CHATGPT_STORAGE_UNAVAILABLE") from error
        finally:
            if path is not None:
                path.unlink(missing_ok=True)

    def _registration(self) -> _Registration | None:
        saved = self._read("registration.json")
        try:
            return _Registration.model_validate_json(saved) if saved is not None else None
        except ValueError as error:
            raise ChatGPTError("CHATGPT_STORAGE_UNAVAILABLE") from error

    def _save(self, registration: _Registration) -> None:
        self._write("registration.json", registration.model_dump_json())
        self._models = None

    async def begin(self) -> tuple[str, str]:
        async with self._lock:
            host_id = self._read("host-id")
            if host_id is None:
                host_id = f"urn:uuid:{uuid4()}"
                self._write("host-id", host_id)
            registration = self._registration()
            attempt = _Attempt(
                token_urlsafe(32),
                token_urlsafe(32),
                token_urlsafe(48),
                token_urlsafe(32),
                time.monotonic() + LOGIN_SECONDS,
                registration,
            )
            self._pending = attempt
            challenge = (
                urlsafe_b64encode(hashlib.sha256(attempt.verifier.encode("ascii")).digest())
                .decode("ascii")
                .rstrip("=")
            )
            params = {
                "client_id": registration.client_id if registration else _LOGIN_CLIENT,
                "ext_agent_host_id": host_id,
                "response_type": "code",
                "redirect_uri": self.redirect_uri,
                "scope": SCOPES,
                "resource": RESOURCE,
                "state": attempt.state,
                "nonce": attempt.nonce,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            }
            if registration is None:
                params["agent_name_hint"] = "APVE Generator"
            elif PLAN_SCOPE not in registration.scopes.split() and registration.id_token:
                params["prompt"] = "consent"
            return f"{ISSUER}/api/accounts/authorize?{urlencode(params)}", attempt.browser

    async def _token(self, fields: dict[str, str]) -> dict[str, object]:
        try:
            response = await self.client.post(
                f"{ISSUER}/api/accounts/oauth/token", data={**fields, "resource": RESOURCE}
            )
        except httpx.HTTPError as error:
            raise ChatGPTError("CHATGPT_PROVIDER_UNAVAILABLE") from error
        document = _object(response)
        if response.is_success and document:
            return document
        code = _text(document, "error")
        if code in _REVOKED:
            raise ChatGPTError("CHATGPT_AUTH_REQUIRED")
        if code == "invalid_client":
            raise ChatGPTError("CHATGPT_CLIENT_INVALID")
        raise ChatGPTError("CHATGPT_PROVIDER_UNAVAILABLE")

    async def _identity(self, token: str, client_id: str, nonce: str) -> tuple[str, str | None]:
        try:
            response = await self.client.get(f"{ISSUER}/.well-known/jwks.json")
            response.raise_for_status()
            claims = jwt.decode(
                token,
                _jwt_key(token, _object(response)),
                algorithms=["RS256"],
                audience=client_id,
                issuer=ISSUER,
                options={"require": ["exp", "sub", "nonce"]},
            )
            subject = _text(claims, "sub")
            if subject is None or claims.get("nonce") != nonce:
                raise ChatGPTError("CHATGPT_IDENTITY_INVALID")
            return subject, _text(claims, "email")
        except (jwt.PyJWTError, ValueError, TypeError) as error:
            raise ChatGPTError("CHATGPT_IDENTITY_INVALID") from error
        except httpx.HTTPError as error:
            raise ChatGPTError("CHATGPT_PROVIDER_UNAVAILABLE") from error

    @staticmethod
    def _apply_tokens(
        registration: _Registration,
        tokens: dict[str, object],
        scopes: str,
    ) -> _Registration:
        access = _text(tokens, "access_token")
        expires = tokens.get("expires_in")
        refresh = _text(tokens, "refresh_token") or registration.refresh_token
        if (
            access is None
            or (_text(tokens, "token_type") or "").lower() != "bearer"
            or not isinstance(expires, (int, float))
            or not 0 < expires <= 366 * 86_400
            or (PLAN_SCOPE in scopes.split() and refresh is None)
        ):
            raise ChatGPTError("CHATGPT_PROVIDER_UNAVAILABLE")
        return registration.model_copy(
            update={
                "access_token": access,
                "scopes": scopes,
                "expires_at": time.time() + expires,
                "refresh_token": refresh,
            }
        )

    async def finish(
        self,
        state: str,
        browser: str,
        code: str,
        client_id: str,
        error: str,
    ) -> bool:
        async with self._lock:
            attempt = self._pending
            if (
                attempt is None
                or attempt.expires_at <= time.monotonic()
                or not compare_digest(attempt.state.encode(), state.encode())
                or not compare_digest(attempt.browser.encode(), browser.encode())
            ):
                raise ChatGPTError("CHATGPT_LOGIN_EXPIRED")
            self._pending = None
            if error:
                raise ChatGPTError("CHATGPT_LOGIN_DECLINED")
            previous = attempt.registration
            issued = previous.client_id if previous else client_id
            if not code or not _CLIENT_ID.fullmatch(issued) or (client_id and client_id != issued):
                raise ChatGPTError("CHATGPT_CLIENT_INVALID")
            tokens = await self._token(
                {
                    "grant_type": "authorization_code",
                    "client_id": issued,
                    "code": code,
                    "code_verifier": attempt.verifier,
                    "redirect_uri": self.redirect_uri,
                }
            )
            identity = _text(tokens, "id_token")
            if identity is None:
                raise ChatGPTError("CHATGPT_IDENTITY_INVALID")
            subject, email = await self._identity(identity, issued, attempt.nonce)
            if previous is not None and subject != previous.subject:
                raise ChatGPTError("CHATGPT_IDENTITY_INVALID")
            scopes = _scope(tokens)
            registration = _Registration(
                client_id=issued,
                subject=subject,
                email=email,
                id_token=identity,
            )
            self._save(self._apply_tokens(registration, tokens, scopes))
            return PLAN_SCOPE in scopes.split()

    async def disconnect(self) -> bool:
        async with self._lock:
            self._pending = None
            registration = self._registration()
            if registration is None:
                return True
            revoked = True
            if registration.refresh_token:
                try:
                    response = await self.client.post(
                        f"{ISSUER}/api/accounts/oauth/revoke",
                        data={
                            "token": registration.refresh_token,
                            "token_type_hint": "refresh_token",
                            "client_id": registration.client_id,
                        },
                    )
                    revoked = response.status_code == 200
                except httpx.HTTPError:
                    revoked = False
            self._save(registration.forget_tokens())
            return revoked

    async def _catalog(self, registration: _Registration) -> tuple[str, tuple[ChatGPTModel, ...]]:
        token = registration.access_token
        if token is None or registration.refresh_token is None:
            raise ChatGPTError("CHATGPT_AUTH_REQUIRED")
        if PLAN_SCOPE not in registration.scopes.split():
            raise ChatGPTError(CHATGPT_UNAVAILABLE)
        refreshed = registration.expires_at <= time.time() + 120
        if refreshed:
            try:
                tokens = await self._token(
                    {
                        "grant_type": "refresh_token",
                        "client_id": registration.client_id,
                        "refresh_token": registration.refresh_token,
                    }
                )
            except ChatGPTError as error:
                if error.code == "CHATGPT_AUTH_REQUIRED":
                    self._save(registration.forget_tokens())
                raise
            scopes = _scope(tokens, registration.scopes)
            registration = self._apply_tokens(registration, tokens, scopes)
            self._save(registration)
            token = registration.access_token
            assert token is not None
            if PLAN_SCOPE not in scopes.split():
                raise ChatGPTError(CHATGPT_UNAVAILABLE)
        cached = self._models
        if cached is not None and cached[0] > time.monotonic():
            return token, cached[1]
        try:
            response = await self.client.get(
                f"{RESOURCE}/models",
                headers={
                    "Authorization": f"Bearer {token}",
                },
            )
        except httpx.HTTPError as error:
            raise ChatGPTError("CHATGPT_PROVIDER_UNAVAILABLE") from error
        match response.status_code:
            case 401:
                registration = registration.model_copy(update={"expires_at": 0})
                self._save(registration)
                # Retry only the model lookup, once, after renewing the rejected token.
                if not refreshed:
                    return await self._catalog(registration)
                raise ChatGPTError("CHATGPT_AUTH_REQUIRED")
            case 403:
                raise ChatGPTError("CHATGPT_NOT_ELIGIBLE")
            case 429:
                raise ChatGPTError("CHATGPT_QUOTA_EXHAUSTED")
            case _:
                pass
        if not response.is_success:
            raise ChatGPTError("CHATGPT_PROVIDER_UNAVAILABLE")
        models = _visible_models(response)
        if not models:
            raise ChatGPTError("CHATGPT_NO_MODELS")
        self._models = (time.monotonic() + 45, models)
        return token, models

    async def access(self, selection: ChatGPTNarrativeSettings | None) -> ChatGPTAccess:
        async with self._lock:
            registration = self._registration()
            if registration is None:
                raise ChatGPTError(CHATGPT_UNAVAILABLE)
            if selection is None:
                raise ChatGPTError("CHATGPT_MODEL_REQUIRED")
            token, models = await self._catalog(registration)
            model = next((model for model in models if model.slug == selection.model), None)
            if model is None:
                raise ChatGPTError("CHATGPT_MODEL_UNAVAILABLE")
            if (
                selection.reasoning_effort is not None
                and selection.reasoning_effort not in model.reasoning_efforts
            ):
                raise ChatGPTError("CHATGPT_REASONING_UNSUPPORTED")
            return ChatGPTAccess(token, model.slug, selection.reasoning_effort)

    async def status(self) -> ChatGPTStatus:
        async with self._lock:
            status = ChatGPTStatus(configured=True)
            try:
                registration = self._registration()
                if registration is None:
                    return status
                status.account = registration.email
                if registration.access_token is None:
                    status.authorization = "reconnect"
                    raise ChatGPTError("CHATGPT_AUTH_REQUIRED")
                if PLAN_SCOPE not in registration.scopes.split():
                    status.authorization = "consent_required"
                    raise ChatGPTError(CHATGPT_UNAVAILABLE)
                status.authorization = "authorized"
                _, models = await self._catalog(registration)
                status.models = list(models)
            except ChatGPTError as error:
                if error.code == "CHATGPT_AUTH_REQUIRED":
                    status.authorization = "reconnect"
                elif error.code == CHATGPT_UNAVAILABLE:
                    status.authorization = "consent_required"
                status.code, status.message = error.code, str(error)
                return status
            status.enabled = True
            status.code, status.message = (
                "CHATGPT_READY",
                "El plan de ChatGPT está habilitado para la narrativa.",
            )
            return status

    async def readiness(self, selection: ChatGPTNarrativeSettings | None) -> ReadinessIssue | None:
        try:
            await self.access(selection)
        except ChatGPTError as error:
            validation = error.code in {
                "CHATGPT_MODEL_REQUIRED",
                "CHATGPT_MODEL_UNAVAILABLE",
                "CHATGPT_REASONING_UNSUPPORTED",
            }
            return ReadinessIssue(
                category="validation" if validation else "execution",
                code=error.code,
                message=str(error),
            )
        return None
