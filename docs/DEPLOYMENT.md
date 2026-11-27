# Guía de Despliegue y Operación — AEGIS GRAPH AUDITOR

---

## 1. Requisitos de Hardware y Software

- **Docker Engine** `24+` y **Docker Compose v2** (`docker compose`).
- **RAM recomendada**: mínimo `12 GB` (recomendado `16 GB+` para ejecutar Neo4j + PostgreSQL + Ollama simultáneamente).
- **GPU (opcional pero recomendada)**: NVIDIA con `>= 8 GB VRAM` para inferencia rápida en Ollama local; funciona también en CPU reduciendo el tamaño de modelo (ej. `llama3.2:3b` o `qwen2.5:3b`).
- **Puertos locales por defecto** (todos enlazados a `127.0.0.1` y configurables en `.env`):
  - `8080`: Frontend SaaS + Proxy inverso Nginx (`/api/v1` y SSE)
  - `8000`: Backend FastAPI (directo)
  - `5433` (o `5432`): PostgreSQL 16
  - `7474` / `7687`: Neo4j 5.26 Community Edition (HTTP / Bolt)
  - `6379`: Redis 7.4
  - `11434`: Ollama local

---

## 2. Configuración Inicial (`.env`)

1. Copia la plantilla:
   ```bash
   cp .env.example .env
   ```
2. En producción, reemplaza obligatoriamente:
   - `JWT_SECRET_KEY` y `CSRF_SECRET_KEY` (mín. 32 bytes aleatorios criptográficos).
   - `POSTGRES_PASSWORD`, `NEO4J_PASSWORD` y `REDIS_PASSWORD`.
   - `APP_ENV=production`, `APP_DEBUG=false`, `COOKIE_SECURE=true` (detrás de TLS/HTTPS).
   - `CORS_ORIGINS` ajustado únicamente al dominio oficial del frontend.

---

## 3. Modos de Ejecución con Ollama Local

### Modo A — Ollama en el Host (Recomendado en Windows/macOS con GPU nativa)
Para GPUs de `8 GB VRAM` (como RTX 4060 / 5060 Laptop), inicia Ollama con 1 modelo residente y contexto de 4096 tokens para evitar contención de VRAM entre `bge-m3` y `llama3.1:8b` (ADR-013):
```powershell
$env:OLLAMA_HOST="0.0.0.0:11434"
$env:OLLAMA_CONTEXT_LENGTH="4096"
$env:OLLAMA_MAX_LOADED_MODELS="1"
ollama serve
```
Descarga los modelos configurados:
```bash
ollama pull llama3.1:8b
ollama pull bge-m3
```
Mantén en `.env`:
```env
OLLAMA_BASE_URL=http://host.docker.internal:11434
CELERY_CONCURRENCY=1
```

### Modo B — Ollama 100% Contenerizado (`--profile ollama`)
En servidores Linux sin Ollama en el host, cambia en `.env`:
```env
OLLAMA_BASE_URL=http://ollama:11434
```
Y levanta el perfil completo:
```bash
docker compose --profile ollama up -d --build --wait
docker exec aegis-ollama ollama pull llama3.1:8b
docker exec aegis-ollama ollama pull bge-m3
```

---

## 4. Despliegue Completo y Bootstrap de Bases de Datos

```bash
# 1. Construir y levantar todos los servicios esperando healthchecks
docker compose up -d --build --wait

# 2. Aplicar migraciones SQLAlchemy / Alembic en PostgreSQL
docker exec aegis-backend alembic upgrade head

# 3. Inicializar constraints e índices vectoriales/full-text en Neo4j 5.26 CE
docker exec aegis-neo4j sh -c 'cypher-shell -u "$NEO4J_USER" -p "$NEO4J_PASSWORD" -f /opt/aegis/neo4j/init_schema.cypher'

# 4. Verificar disponibilidad integral
curl http://127.0.0.1:8080/api/v1/health/ready
```

---

## 5. Escalado, Respaldos y Solución de Problemas

### Escalado de Colas Celery
El worker escucha 4 colas dedicadas (`ingestion`, `auditing`, `reports`, `default`). En entornos con múltiples nodos o GPU dedicada, pueden separarse en réplicas independientes (`-Q ingestion` vs `-Q auditing,reports`).

### Respaldos Recomendados
- **PostgreSQL**: `docker exec aegis-postgres pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" > backup.sql`
- **Neo4j**: respaldo periódico del volumen `neo4j_data` (deteniendo brevemente el servicio en Community Edition).
- **Documentos e Informes**: copia cifrada de `./storage/documents` y `./storage/reports`.

### Solución de Problemas Comunes
| Síntoma | Causa probable | Solución |
| :--- | :--- | :--- |
| Error `bind: forbidden` en puerto `5432` (Windows) | Servicio PostgreSQL local o Hyper-V reservando `5432`. | Configura `POSTGRES_HOST_PORT=5433` en `.env` (el puerto interno sigue siendo `5432`). |
| Ollama devuelve `down` en `/health/ready` | Ollama escucha solo en `127.0.0.1:11434` en el host. | Arranca Ollama con `OLLAMA_HOST=0.0.0.0:11434` o usa `--profile ollama`. |
| Ingesta lenta o timeout de Ollama en GPU 8 GB | `bge-m3` y `llama3.1:8b` compitiendo por VRAM simultáneamente. | Define `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_CONTEXT_LENGTH=4096` y `CELERY_CONCURRENCY=1`. |
| Error de dimensión vectorial al cambiar modelo de embeddings | El modelo nuevo produce otra dimensión (ej. 768 vs 1024). | Actualiza `default_embedding_model` y `default_embedding_dim` en Configuración del Workspace y reprocesa los documentos. |
