# syntax=docker/dockerfile:1
FROM node:24-bookworm-slim AS node-base

FROM node-base AS build
WORKDIR /app
ENV CI=true \
    NEXT_TELEMETRY_DISABLED=1

COPY package.json pnpm-lock.yaml pnpm-workspace.yaml tsconfig.base.json ./
COPY backend/contracts ./backend/contracts
COPY backend/packages ./backend/packages
COPY backend/examples ./backend/examples
COPY frontend ./frontend
RUN corepack enable
RUN --mount=type=cache,id=apve-studio-pnpm,target=/pnpm/store \
    pnpm --filter . --filter '@apve/studio...' install --frozen-lockfile --store-dir /pnpm/store

ARG NEXT_PUBLIC_APVE_API_URL=http://127.0.0.1:8000
RUN mkdir -p frontend/public \
    && APVE_STUDIO_STANDALONE=1 pnpm --filter @apve/studio build

FROM node-base AS runtime
WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    HOSTNAME=0.0.0.0 \
    PORT=3001

COPY --from=build --chown=node:node /app/frontend/.next/standalone ./
COPY --from=build --chown=node:node /app/frontend/.next/static ./frontend/.next/static
COPY --from=build --chown=node:node /app/frontend/public ./frontend/public

USER node
EXPOSE 3001
CMD ["node", "frontend/server.js"]
