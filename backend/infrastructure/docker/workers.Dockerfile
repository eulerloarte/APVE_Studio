# syntax=docker/dockerfile:1
FROM node:24-bookworm-slim AS base
WORKDIR /app
ENV NODE_ENV=production
RUN groupadd --gid 10001 apve && useradd --uid 10001 --gid apve --create-home apve

FROM base AS workspace
ENV CI=true
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml tsconfig.base.json ./
COPY backend/contracts ./backend/contracts
COPY backend/packages ./backend/packages
RUN corepack enable

FROM workspace AS creative-build
COPY backend/workers/creative ./backend/workers/creative
RUN --mount=type=cache,id=apve-studio-pnpm,target=/pnpm/store \
    pnpm --filter '@apve/creative-worker...' install --prod --frozen-lockfile --store-dir /pnpm/store

FROM base AS creative
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates bubblewrap \
    && rm -rf /var/lib/apt/lists/*
COPY --from=creative-build /app/ /app/
COPY backend/skills ./backend/skills
ENV APVE_CODEX_HOME=/var/lib/apve/codex
WORKDIR /app/backend/workers/creative
USER apve
CMD ["node", "--import", "tsx", "src/worker.ts"]

FROM workspace AS rendering-build
COPY backend/workers/rendering/package.json backend/workers/rendering/tsconfig.json ./backend/workers/rendering/
RUN --mount=type=cache,id=apve-studio-pnpm,target=/pnpm/store \
    pnpm --filter '@apve/render-worker...' install --prod --frozen-lockfile --store-dir /pnpm/store

FROM base AS rendering
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates chromium-headless-shell ffmpeg fonts-dejavu-core fonts-liberation libgl1-mesa-dri \
    && rm -rf /var/lib/apt/lists/*
COPY --from=rendering-build /app/ /app/
COPY backend/workers/rendering/src ./backend/workers/rendering/src
RUN install --directory --owner apve --group apve /app/backend/packages/video-compositions/node_modules/.cache
ENV APVE_BROWSER_EXECUTABLE=/usr/bin/chromium-headless-shell APVE_RENDER_GL=swangle
WORKDIR /app/backend/workers/rendering
USER apve
CMD ["node", "--import", "tsx", "src/worker.ts"]
