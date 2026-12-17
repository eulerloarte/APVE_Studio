import hashlib
import json
import logging
import re
import time
from base64 import urlsafe_b64encode
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, MockTransport, Request, Response
from jwt.algorithms import RSAAlgorithm

from apve.bootstrap.chatgpt import CALLBACK_PATH, ISSUER, PLAN_SCOPE, RESOURCE, ChatGPTSession
from apve.bootstrap.chatgpt_http import chatgpt_router
from apve.shared_kernel.contracts import ChatGPTNarrativeSettings

ORIGIN = "http://127.0.0.1:8000"
STUDIO = {"Origin": "http://127.0.0.1:3001"}
LOGIN = "/api/v1/creative/chatgpt/login"
ISSUED = "oaiapp_test"


@pytest.mark.parametrize("rejected_before_expiry", [False, True], ids=["expiry", "early-401"])
async def test_chatgpt_oauth_browser_binding_pkce_refresh_and_disconnect(
    tmp_path: Path, rejected_before_expiry: bool
) -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    assert isinstance(jwk, dict)
    jwk.update(kid="apve-test", alg="RS256")
    authorization: dict[str, list[str]] = {}
    calls: list[str] = []
    grant = ""
    subject = "operator"
    plan_scope = ""
    reject_next_lookup = False
    renewed = "test-access-renewed"

    def upstream(request: Request) -> Response:
        nonlocal grant, reject_next_lookup
        calls.append(f"{request.method} {request.url.path}")
        if request.url.path.endswith("/oauth/token"):
            fields = parse_qs(request.content.decode())
            grant = fields["grant_type"][0]
            assert fields["client_id"] == [ISSUED] and fields["resource"] == [RESOURCE]
            if grant == "refresh_token":
                assert fields["refresh_token"] == ["refresh-first"]
            else:
                verifier = fields["code_verifier"][0]
                challenge = urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
                assert authorization["code_challenge"] == [challenge.decode().rstrip("=")]
                assert fields["redirect_uri"] == [ORIGIN + CALLBACK_PATH]
            identity = jwt.encode(
                {
                    "sub": subject,
                    "aud": ISSUED,
                    "iss": ISSUER,
                    "exp": int(time.time()) + 600,
                    "nonce": authorization["nonce"][0],
                    "email": "operador@example.test",
                },
                key,
                algorithm="RS256",
                headers={"kid": "apve-test"},
            )
            return Response(
                200,
                json={
                    "access_token": renewed if grant == "refresh_token" else "test-access",
                    "refresh_token": (
                        "refresh-rotated" if grant == "refresh_token" else "refresh-first"
                    ),
                    "token_type": "Bearer",
                    "expires_in": 3600,
                    "scope": plan_scope,
                    "id_token": identity,
                },
            )
        if request.url.path == "/.well-known/jwks.json":
            return Response(200, json={"keys": [jwk]})
        if request.url.path == "/v1/models":
            expected = renewed if grant == "refresh_token" else "test-access"
            assert request.headers["Authorization"] == f"Bearer {expected}"
            if reject_next_lookup:
                reject_next_lookup = False
                return Response(401)
            return Response(
                200,
                json={
                    "models": [
                        {"slug": "hidden", "visibility": "internal"},
                        {
                            "slug": "first-model",
                            "visibility": "list",
                            "display_name": "Primer modelo",
                        },
                        {
                            "slug": "narrator-test",
                            "visibility": "list",
                            "display_name": "Narrador",
                            "default_reasoning_level": "low",
                            "supported_reasoning_levels": [
                                {"effort": "low"},
                                {"effort": "high"},
                                {"effort": "ultra"},
                            ],
                        },
                    ]
                },
            )
        assert request.url.path == "/api/accounts/oauth/revoke"
        assert parse_qs(request.content.decode())["token"] == ["refresh-rotated"]
        return Response(200)

    app = FastAPI()
    app.include_router(chatgpt_router())
    async with (
        AsyncClient(transport=MockTransport(upstream)) as http,
        AsyncClient(transport=ASGITransport(app), base_url=ORIGIN) as client,
    ):
        session = ChatGPTSession(tmp_path / "private", ORIGIN, http)
        app.state.chatgpt = session
        assert (
            await client.post(LOGIN, headers={"Origin": "https://attacker.test"})
        ).status_code == 403
        start = await client.post(LOGIN, headers=STUDIO)
        assert start.status_code == 303
        assert (
            "HttpOnly" in start.headers["set-cookie"]
            and "SameSite=lax" in start.headers["set-cookie"]
        )
        location = urlsplit(start.headers["location"])
        assert location.hostname == "auth.openai.com"
        authorization = parse_qs(location.query)
        assert authorization["client_id"] == ["dynamic_agent_client"]
        assert PLAN_SCOPE in authorization["scope"][0].split()
        callback_data = {
            "state": authorization["state"][0],
            "code": "dummy-code",
            "client_id": ISSUED,
        }
        async with AsyncClient(transport=ASGITransport(app), base_url=ORIGIN) as other:
            invalid = await other.get(CALLBACK_PATH, params=callback_data)
        assert "CHATGPT_LOGIN_EXPIRED" in invalid.headers["location"] and not calls
        done = await client.get(CALLBACK_PATH, params=callback_data)
        assert done.headers["location"].endswith("status=consent")
        assert "dummy-code" not in done.headers["location"]
        replay = await client.get(CALLBACK_PATH, params=callback_data)
        assert "CHATGPT_LOGIN_EXPIRED" in replay.headers["location"]
        pending = await session.status()
        assert pending.authorization == "consent_required" and not pending.enabled
        assert "GET /v1/models" not in calls
        first_host = authorization["ext_agent_host_id"]
        retry = await client.post(LOGIN, headers=STUDIO)
        authorization = parse_qs(urlsplit(retry.headers["location"]).query)
        assert authorization["client_id"] == [ISSUED]
        assert authorization["prompt"] == ["consent"]
        assert authorization["ext_agent_host_id"] == first_host
        plan_scope = PLAN_SCOPE
        authorized = await client.get(
            CALLBACK_PATH,
            params={"state": authorization["state"][0], "code": "consent"},
        )
        assert authorized.headers["location"].endswith("status=connected")
        status = await session.status()
        assert status.enabled and [model.slug for model in status.models] == [
            "first-model",
            "narrator-test",
        ]
        assert status.models[1].model_dump(by_alias=True) == {
            "slug": "narrator-test",
            "displayName": "Narrador",
            "reasoningEfforts": ["low", "high"],
            "defaultReasoningEffort": "low",
        }
        missing = await session.readiness(None)
        assert missing and missing.code == "CHATGPT_MODEL_REQUIRED"
        unavailable = await session.readiness(ChatGPTNarrativeSettings(model="hidden"))
        assert unavailable and unavailable.code == "CHATGPT_MODEL_UNAVAILABLE"
        incompatible = await session.readiness(
            ChatGPTNarrativeSettings.model_validate(
                {"model": "narrator-test", "reasoningEffort": "max"}
            )
        )
        assert incompatible and incompatible.code == "CHATGPT_REASONING_UNSUPPORTED"
        assert (
            status.account == "operador@example.test"
            and "test-access" not in status.model_dump_json()
        )

        # Verify atomic rotation after API restart, by expiry or early rejection.
        path = session.root / "registration.json"
        if rejected_before_expiry:
            reject_next_lookup = True
        else:
            path.write_text(re.sub(r'"expires_at":[0-9.]+', '"expires_at":0', path.read_text()))
        restarted = ChatGPTSession(session.root, ORIGIN, http)
        app.state.chatgpt = restarted
        access = await restarted.access(
            ChatGPTNarrativeSettings.model_validate(
                {"model": "narrator-test", "reasoningEffort": "high"}
            )
        )
        assert (
            access.model == "narrator-test"
            and access.reasoning_effort == "high"
            and access.access_token == renewed
            and grant == "refresh_token"
        )
        assert "refresh-rotated" in path.read_text()

        start = await client.post(LOGIN, headers=STUDIO)
        next_authorization = parse_qs(urlsplit(start.headers["location"]).query)
        assert next_authorization["client_id"] == [ISSUED]
        assert next_authorization["ext_agent_host_id"] == authorization["ext_agent_host_id"]
        authorization = next_authorization
        subject = "another-account"
        identity_error = await client.get(
            CALLBACK_PATH,
            params={"state": authorization["state"][0], "code": "another"},
        )
        assert "CHATGPT_IDENTITY_INVALID" in identity_error.headers["location"]
        assert "refresh-rotated" in path.read_text()

        result = await client.post("/api/v1/creative/chatgpt/disconnect", headers=STUDIO)
        assert result.json() == {"revoked": True}
        assert (await restarted.status()).authorization == "reconnect"
        saved = json.loads(path.read_text())
        assert saved["client_id"] == ISSUED and saved["refresh_token"] is None
        assert all("/responses" not in call for call in calls)


def test_oauth_callback_query_is_redacted() -> None:
    logger = logging.getLogger("uvicorn.access")
    record = logger.makeRecord(
        "uvicorn.access",
        logging.INFO,
        "test",
        1,
        "%s %s %s %s %d",
        ("127.0.0.1", "GET", CALLBACK_PATH + "?code=secret", "HTTP/1.1", 303),
        None,
    )
    assert logger.filter(record)
    assert "secret" not in record.getMessage()
