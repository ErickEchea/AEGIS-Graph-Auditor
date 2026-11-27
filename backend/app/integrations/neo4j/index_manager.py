"""Neo4j 5.26 CE versioned vector index naming and lifecycle manager."""

from __future__ import annotations

import re

from neo4j import Driver

from app.core.logging import get_logger

logger = get_logger(__name__)

_SAFE_IDENT_RE = re.compile(r"[^a-z0-9]+")


def model_slug(model_name: str) -> str:
    slug = _SAFE_IDENT_RE.sub("_", model_name.lower()).strip("_")
    return slug[:40] or "default"


def chunk_vector_index_name(model_name: str, dimensions: int) -> str:
    return f"chunk_vec_{model_slug(model_name)}_{int(dimensions)}"


def entity_vector_index_name(model_name: str, dimensions: int) -> str:
    return f"entity_vec_{model_slug(model_name)}_{int(dimensions)}"


def ensure_vector_indexes_sync(
    driver: Driver, *, database: str, model_name: str, dimensions: int
) -> tuple[str, str]:
    """Ensures model-versioned HNSW vector indexes exist (strictly validated identifiers)."""
    c_idx = chunk_vector_index_name(model_name, dimensions)
    e_idx = entity_vector_index_name(model_name, dimensions)
    dim = int(dimensions)
    if dim < 64 or dim > 4096:
        raise ValueError(f"Unsupported embedding dimension: {dim}")

    c_ddl = f"""
    CREATE VECTOR INDEX `{c_idx}` IF NOT EXISTS
    FOR (c:Chunk) ON (c.embedding)
    OPTIONS {{
      indexConfig: {{
        `vector.dimensions`: {dim},
        `vector.similarity_function`: 'cosine'
      }}
    }}
    """
    e_ddl = f"""
    CREATE VECTOR INDEX `{e_idx}` IF NOT EXISTS
    FOR (e:Entity) ON (e.name_embedding)
    OPTIONS {{
      indexConfig: {{
        `vector.dimensions`: {dim},
        `vector.similarity_function`: 'cosine'
      }}
    }}
    """
    with driver.session(database=database) as session:
        session.run(c_ddl)
        session.run(e_ddl)
    logger.info("neo4j_vector_indexes_ensured", chunk_index=c_idx, entity_index=e_idx, dim=dim)
    return c_idx, e_idx
