import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from apve.modules.production.public import provider_defaults
from apve.shared_kernel.contracts import CreativeProviderSettings

STUDIO_ORIGINS = (
    "http://localhost:3001",
    "http://127.0.0.1:3001",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
)


def workspace_path(value: str) -> Path:
    candidate = Path(value)
    if candidate.is_absolute():
        return candidate.resolve()
    working = Path.cwd()
    root = next(
        (
            parent
            for parent in (working, *working.parents)
            if (parent / "pnpm-workspace.yaml").is_file()
        ),
        working,
    )
    return (root / candidate).resolve()


def internal_token() -> str:
    token = os.environ["APVE_INTERNAL_TOKEN"]
    if len(token) < 16 or token.startswith("replace-with-"):
        raise ValueError("APVE_INTERNAL_TOKEN must be a private local worker credential")
    return token


@dataclass(frozen=True, slots=True)
class ApiConfig:
    database_url: str = field(repr=False)
    rabbitmq_url: str = field(repr=False)
    storage_root: Path
    token: str = field(repr=False)
    rabbitmq_management_url: str | None = None
    creative_defaults: CreativeProviderSettings | None = None
    chatgpt_directory: Path | None = None
    chatgpt_callback_origin: str = "http://127.0.0.1:8000"
    controlled_creative_pipeline: bool = False

    @classmethod
    def from_env(cls) -> "ApiConfig":
        chatgpt_directory = os.environ.get("APVE_CHATGPT_CREDENTIAL_DIR")
        callback_origin = os.environ.get("APVE_CHATGPT_CALLBACK_ORIGIN", "http://127.0.0.1:8000")
        callback = urlsplit(callback_origin)
        if chatgpt_directory and (
            callback.scheme != "http"
            or not callback.port
            or callback_origin != f"http://127.0.0.1:{callback.port}"
            or not Path(chatgpt_directory).is_absolute()
        ):
            raise ValueError(
                "ChatGPT requires a private absolute directory and a 127.0.0.1 callback"
            )
        return cls(
            os.environ["DATABASE_URL"],
            os.environ["RABBITMQ_URL"],
            workspace_path(os.environ.get("APVE_STORAGE_DIR", "var/media")),
            internal_token(),
            os.environ.get("APVE_RABBITMQ_MANAGEMENT_URL"),
            provider_defaults(
                narrativeProvider=os.environ.get("APVE_NARRATIVE_PROVIDER", "CODEX_SDK"),
                timeoutSeconds=int(os.environ.get("APVE_CODEX_TIMEOUT_SECONDS", "120")),
                concurrency=int(os.environ.get("APVE_CODEX_CONCURRENCY", "1")),
                **{
                    key: os.environ[name]
                    for key, name in (
                        ("model", "APVE_CODEX_MODEL"),
                        ("reasoningEffort", "APVE_CODEX_REASONING_EFFORT"),
                    )
                    if os.environ.get(name)
                },
            ),
            Path(chatgpt_directory) if chatgpt_directory else None,
            callback_origin,
        )
