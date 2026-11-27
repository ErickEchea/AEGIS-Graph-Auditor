#!/usr/bin/env sh
# Applies Neo4j 5.26 CE schema idempotently inside the running aegis-neo4j container.
set -eu

NEO4J_URI="${NEO4J_URI:-bolt://localhost:7687}"
NEO4J_USER="${NEO4J_USER:-neo4j}"
NEO4J_PASSWORD="${NEO4J_PASSWORD:?NEO4J_PASSWORD must be set}"
SCHEMA_FILE="${SCHEMA_FILE:-/opt/aegis/neo4j/init_schema.cypher}"

echo "[init-neo4j] Waiting for Neo4j Bolt at ${NEO4J_URI}..."
for i in $(seq 1 30); do
  if cypher-shell -a "${NEO4J_URI}" -u "${NEO4J_USER}" -p "${NEO4J_PASSWORD}" "RETURN 1;" >/dev/null 2>&1; then
    echo "[init-neo4j] Neo4j is ready."
    break
  fi
  sleep 2
done

echo "[init-neo4j] Applying schema from ${SCHEMA_FILE}..."
cypher-shell -a "${NEO4J_URI}" -u "${NEO4J_USER}" -p "${NEO4J_PASSWORD}" -f "${SCHEMA_FILE}"
echo "[init-neo4j] Schema applied successfully."
