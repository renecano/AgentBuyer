# AgentBuyer — imagen del BACKEND (Fase 9A). Agnóstica de proveedor: corre igual en
# Fly.io, Render, Railway o cualquier host con contenedores y un disco persistente.
#
# - Multi-stage: las herramientas de build no llegan a la imagen final.
# - Base fijada por DIGEST (cadena de suministro, 8.2): un tag se mueve, un digest no.
#   Publicada el 2026-11-24 (>= 14 días, regla de cooldown). Dependabot (ecosistema
#   docker) propone las actualizaciones.
# - Usuario sin privilegios (uid 10001); solo /data es escribible.
# - Migraciones al arrancar: la app migra la base a la última versión ANTES de servir
#   (core/db.get_engine → Alembic) y verifica el ledger completo; si algo falla, no arranca.
# - Fail-closed: sin JWT_SECRET, sin AGENT_SIGNING_KEY o con una configuración inválida
#   el proceso termina con un error claro (docs/DEPLOY.md, variables).
#
#   docker build -t agentbuyer-api .
#   docker run --rm -p 8000:8000 -v agentbuyer-data:/data \
#     -e JWT_SECRET=... -e AGENT_SIGNING_KEY=... -e SERVICE_API_KEY=... agentbuyer-api

ARG PYTHON_IMAGE=python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3

FROM ${PYTHON_IMAGE} AS build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1
WORKDIR /build
COPY requirements.txt .
# Lock exacto (directas + transitivas) en un venv aislado; pip check falla el build si
# el lock es incoherente.
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-compile -r requirements.txt \
 && /opt/venv/bin/pip check

FROM ${PYTHON_IMAGE} AS runtime
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATABASE_URL=sqlite:////data/agentbuyer.db \
    PORT=8000
RUN groupadd --system --gid 10001 agentbuyer \
 && useradd --system --uid 10001 --gid agentbuyer --home-dir /app --shell /usr/sbin/nologin agentbuyer \
 && mkdir -p /data \
 && chown agentbuyer:agentbuyer /data
COPY --from=build /opt/venv /opt/venv
WORKDIR /app
# Solo lo que el servidor ejecuta (ver .dockerignore): sin tests, docs, frontend ni .env.
COPY --chown=root:root alembic.ini ./
COPY --chown=root:root api ./api
COPY --chown=root:root audit ./audit
COPY --chown=root:root core ./core
COPY --chown=root:root engine ./engine
COPY --chown=root:root mandate ./mandate
COPY --chown=root:root migrations ./migrations
COPY --chown=root:root scripts ./scripts
COPY --chown=root:root shared ./shared
COPY --chown=root:root templates ./templates
USER agentbuyer
VOLUME ["/data"]
EXPOSE 8000
# /health no toca la base: dice si el proceso sirve. El arranque ya verificó base y ledger.
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f\"http://127.0.0.1:{os.environ.get('PORT', '8000')}/health\", timeout=4)"]
# PORT lo fija el host (Render/Railway lo inyectan). Un solo worker: SQLite con un
# escritor (docs/design/persistence.md). Las IPs de proxy confiables, por variable.
CMD ["sh", "-c", "exec uvicorn api.main:app --host 0.0.0.0 --port \"${PORT}\" --proxy-headers --forwarded-allow-ips \"${FORWARDED_ALLOW_IPS:-127.0.0.1}\""]
