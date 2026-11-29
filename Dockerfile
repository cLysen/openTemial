# =============================================================================
# openTemial: Image für Docker Compose (Multi-Stage: uv baut die venv, das Laufzeit-Image enthält nur venv und Code)
# Basis-Images gibt es für amd64 und arm64 (Raspberry Pi).
# =============================================================================
FROM python:3.14-slim-trixie AS bauen
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY README.md LICENSE ./
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.14-slim-trixie
# Git-Commit, aus dem das Image gebaut ist (setzt der Image-Workflow); erscheint im Log und in der Web-App
ARG REVISION=""
LABEL org.opencontainers.image.title="openTemial" \
      org.opencontainers.image.description="Lokale Cloud für die Teemaschine Vorwerk Temial (inoffiziell)" \
      org.opencontainers.image.source="https://github.com/cLysen/openTemial" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.revision="${REVISION}"
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    OPENTEMIAL_DATEN=/daten \
    OPENTEMIAL_REVISION=${REVISION}
RUN useradd --uid 1000 --no-create-home --home-dir /daten opentemial \
    && mkdir /daten && chown opentemial:opentemial /daten
COPY --from=bauen /app/.venv /app/.venv
USER opentemial
VOLUME /daten
# 8765: das Gerät (BaseHost), 8080: Web-App und API
EXPOSE 8765 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=4)"]

CMD ["opentemial"]
