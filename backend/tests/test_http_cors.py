import httpx
import pytest

from apve.bootstrap.api import create_app


@pytest.mark.parametrize(
    ("origin", "allowed"),
    [
        ("http://localhost:3001", True),
        ("http://127.0.0.1:3001", True),
        ("http://localhost:3000", True),
        ("http://127.0.0.1:3000", True),
        ("http://studio.example.test:3001", False),
        ("http://127.0.0.1:3002", False),
    ],
)
@pytest.mark.parametrize("method", ("POST", "PUT", "DELETE"))
async def test_studio_cors_preflight(origin: str, allowed: bool, method: str) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://127.0.0.1"
    ) as client:
        response = await client.options(
            "/api/v1/projects",
            headers={"Origin": origin, "Access-Control-Request-Method": method},
        )

    assert response.status_code == (200 if allowed else 400)
    assert response.headers.get("Access-Control-Allow-Origin") == (origin if allowed else None)
