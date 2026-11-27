# ==============================================================================
# AEGIS GRAPH AUDITOR — Backend FastAPI Image (Python 3.12 Slim)
# ==============================================================================
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Minimal runtime system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    libpq5 \
    && rm -rf /var/lib/apt/lists/*

# Non-root security user
RUN groupadd --gid 10001 aegis \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin aegis

ARG INSTALL_DEV=false

# Install Python dependencies first for layer caching
COPY backend/pyproject.toml /app/pyproject.toml
RUN pip install --upgrade pip \
    && if [ "$INSTALL_DEV" = "true" ]; then pip install ".[dev]"; else pip install .; fi

# Copy backend source and migrations
COPY backend/app /app/app
COPY backend/migrations /app/migrations
COPY backend/alembic.ini /app/alembic.ini
COPY infrastructure/neo4j/init_schema.cypher /app/infrastructure/neo4j/init_schema.cypher

RUN mkdir -p /var/lib/aegis/storage/documents /var/lib/aegis/storage/reports /var/lib/aegis/storage/temp \
    && chown -R aegis:aegis /app /var/lib/aegis/storage

USER aegis

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
