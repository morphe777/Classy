# syntax=docker/dockerfile:1
# Classy — image (web UI + scheduler). Build from the repository root:
#   docker build -f install/Dockerfile -t classy:dev .
# Bases pinned by digest (multi-arch index: arm64 for the Docker host, amd64 for dev).
# Node: front build only, not in the final image.
ARG PYTHON_IMAGE=python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ARG NODE_IMAGE=node:24-bookworm-slim@sha256:115c0283a4266dd3efe6c0cd3841738842d8fd66fb8b4fd2eebbaee2ff7d27b8

# Front (D-31): React built to static files, served by the Python process.
FROM ${NODE_IMAGE} AS web
RUN npm install -g pnpm@12.15.0
WORKDIR /web
COPY web/package.json web/pnpm-lock.yaml web/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY web/index.html web/vite.config.ts web/tsconfig.json ./
COPY web/src ./src
COPY web/public ./public
RUN pnpm build

FROM ${PYTHON_IMAGE} AS build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1 \
    UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv
RUN pip install uv==0.13.7
WORKDIR /src
COPY pyproject.toml uv.lock README.md CHANGELOG.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY images ./images
COPY --from=web /web/dist ./web/dist
RUN uv sync --frozen --no-dev --no-editable

FROM ${PYTHON_IMAGE} AS runtime
ARG VERSION=dev
ARG BUILD_DATE=unknown
ARG REVISION=dev
LABEL org.opencontainers.image.title="classy" \
      org.opencontainers.image.description="Classy — local classifier that sets Kura note categories with a local LLM" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.revision="${REVISION}" \
      org.opencontainers.image.licenses="MIT"
# tini (signals), tzdata (cron in local time), ca-certificates. Nothing else.
RUN apt-get update \
 && apt-get install -y --no-install-recommends tini ca-certificates tzdata \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --gid 1000 classy \
 && useradd --uid 1000 --gid 1000 --no-create-home --home-dir /data --shell /usr/sbin/nologin classy \
 && mkdir -p /data && chown 1000:1000 /data && chmod 0700 /data
COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CLASSY_DATA_DIR=/data \
    CLASSY_PORT=8080 \
    CLASSY_REVISION=${REVISION}
# All persistent data in /data, mounted from a host folder owned by 1000:1000 (checked at startup).
USER 1000:1000
WORKDIR /data
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request as u;u.urlopen('http://127.0.0.1:8080/healthz',timeout=4).read()"]
ENTRYPOINT ["tini", "--"]
CMD ["classy", "serve"]
