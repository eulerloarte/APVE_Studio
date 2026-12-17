# syntax=docker/dockerfile:1
FROM python:3.12.16-slim-bookworm AS python-base
WORKDIR /app/backend
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/app/backend/.venv/bin:$PATH

FROM python-base AS dependencies
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY backend/pyproject.toml backend/uv.lock ./
COPY backend/src ./src
COPY backend/examples/narrated-templates ./examples/narrated-templates

FROM dependencies AS audio-dependencies
# Use the locked PyTorch versions and replace their Linux CUDA builds with official CPU wheels.
RUN --mount=type=cache,id=apve-worker-uv,target=/root/.cache/uv <<'SH'
set -eu
python - <<'PY'
import subprocess
import tomllib

with open("uv.lock", "rb") as lock:
    packages = {item["name"]: item["version"] for item in tomllib.load(lock)["package"]}

cpu_wheels = ("torch", "torchaudio", "torchvision")
skip = sorted(
    name for name in packages if name in cpu_wheels or name.startswith("nvidia-")
)
subprocess.run(
    ["uv", "sync", "--locked", "--no-dev", "--no-editable", "--extra", "piper", "--extra",
     "whisperx", *(arg for name in skip for arg in ("--no-install-package", name))],
    check=True,
)
subprocess.run(
    ["uv", "pip", "install", "--no-deps", "--index-url", "https://download.pytorch.org/whl/cpu",
     *(f"{name}=={packages[name]}+cpu" for name in cpu_wheels)],
    check=True,
)
PY
uv pip check
SH

FROM python-base AS media
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 apve \
    && useradd --uid 10001 --gid apve --create-home apve \
    && install --directory --owner apve --group apve /var/lib/apve/media

FROM media AS audio
COPY --from=audio-dependencies /app/backend/.venv ./.venv
COPY backend/workers/audio/main.py ./workers/audio/main.py
COPY backend/infrastructure/docker/audio-entrypoint.sh /usr/local/bin/apve-audio-entrypoint
RUN install --directory --owner apve --group apve --mode 0755 /var/lib/apve/models \
    && ln -s /var/lib/apve/model-source/piper /var/lib/apve/models/piper \
    && ln -s /var/lib/apve/model-source/whisperx /var/lib/apve/models/whisperx
ENV HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 APVE_AUDIO_MODELS_DIR=/var/lib/apve/models
USER apve
ENTRYPOINT ["sh", "/usr/local/bin/apve-audio-entrypoint"]
CMD ["python", "workers/audio/main.py"]

FROM dependencies AS quality-dependencies
RUN --mount=type=cache,id=apve-worker-uv,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable

FROM media AS quality
COPY --from=quality-dependencies /app/backend/.venv ./.venv
COPY backend/workers/quality/run.py ./workers/quality/run.py
USER apve
CMD ["python", "workers/quality/run.py"]
