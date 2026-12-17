FROM python:3.12.16-slim-bookworm AS python-base

FROM python-base AS build

COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /usr/local/bin/uv
WORKDIR /app/backend

ENV UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --extra piper --no-install-project
COPY backend/src ./src
COPY backend/examples/narrated-templates ./examples/narrated-templates
RUN uv sync --locked --no-dev --extra piper

FROM python-base AS runtime
WORKDIR /app/backend

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/app/backend/.venv/bin:$PATH

# Keep the source layout used by the installed package and the skills registry.
COPY --from=build /app/backend/.venv ./.venv
COPY --from=build /app/backend/src ./src
COPY --from=build /app/backend/examples/narrated-templates ./examples/narrated-templates
COPY backend/skills ./skills
COPY backend/alembic.ini ./alembic.ini
COPY backend/migrations ./migrations

RUN groupadd --gid 10001 apve \
    && useradd --uid 10001 --gid apve --no-create-home apve \
    && install --directory --owner apve --group apve /var/lib/apve/media \
    && install --directory --mode 0700 --owner apve --group apve /var/lib/apve/chatgpt

USER apve
EXPOSE 8000
CMD ["uvicorn", "apve.bootstrap.api:app", "--host", "0.0.0.0", "--port", "8000"]
