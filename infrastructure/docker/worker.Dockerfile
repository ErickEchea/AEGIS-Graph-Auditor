# ==============================================================================
# AEGIS GRAPH AUDITOR — Celery Worker Image (Python 3.12 Slim + Tesseract OCR)
# ==============================================================================
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Runtime libs + local Tesseract OCR (Spanish + English)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    tesseract-ocr \
    tesseract-ocr-eng \
    tesseract-ocr-spa \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --gid 10001 aegis \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin aegis

COPY backend/pyproject.toml /app/pyproject.toml
RUN pip install --upgrade pip \
    && pip install .

COPY backend/app /app/app
COPY backend/migrations /app/migrations
COPY backend/alembic.ini /app/alembic.ini
COPY infrastructure/neo4j/init_schema.cypher /app/infrastructure/neo4j/init_schema.cypher

RUN mkdir -p /var/lib/aegis/storage/documents /var/lib/aegis/storage/reports /var/lib/aegis/storage/temp \
    && chown -R aegis:aegis /app /var/lib/aegis/storage

USER aegis

CMD ["sh", "-c", "celery -A app.workers.celery_app worker --loglevel=info --concurrency=${CELERY_CONCURRENCY:-2} -Q ingestion,auditing,reports,default"]
