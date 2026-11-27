"""AEGIS GRAPH AUDITOR — Infrastructure Verification Script (Phase 2).

Verifies live connectivity, schema integrity, and persistence across:
- PostgreSQL 16 (extensions, write/read/delete probe)
- Neo4j 5.26 Community Edition (constraints, range/fulltext/vector indexes, write/read/delete probe)
- Redis 7 (AUTH, PING, SET/GET/DEL, AOF status)
- Ollama (API reachability, installed models inventory)

Uses only Python stdlib + HTTP/TCP or Docker exec helpers when local drivers are not yet installed.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path


def load_dotenv(env_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not env_path.exists():
        return values
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        values[key.strip()] = val.strip().strip('"').strip("'")
    return values


def run_cmd(args: list[str]) -> tuple[int, str, str]:
    proc = subprocess.run(args, capture_output=True, text=True, check=False)
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def check_tcp(host: str, port: int, timeout: float = 3.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def verify_postgres(env: dict[str, str]) -> dict[str, object]:
    port = int(env.get("POSTGRES_HOST_PORT", "5432"))
    db = env.get("POSTGRES_DB", "aegis_auditor")
    user = env.get("POSTGRES_USER", "aegis_user")
    tcp_ok = check_tcp("127.0.0.1", port)
    sql = (
        "SELECT current_database(), current_setting('TimeZone'), "
        "(SELECT count(*) FROM pg_extension WHERE extname IN ('pgcrypto','pg_trgm'));"
    )
    rc, out, err = run_cmd(
        ["docker", "exec", "aegis-postgres", "psql", "-U", user, "-d", db, "-t", "-A", "-c", sql]
    )
    write_sql = (
        "CREATE TEMP TABLE _aegis_probe(id int); INSERT INTO _aegis_probe VALUES (42); "
        "SELECT id FROM _aegis_probe;"
    )
    rc_w, out_w, err_w = run_cmd(
        ["docker", "exec", "aegis-postgres", "psql", "-U", user, "-d", db, "-t", "-A", "-c", write_sql]
    )
    return {
        "tcp_reachable": tcp_ok,
        "query_ok": rc == 0,
        "info": out,
        "write_probe_ok": rc_w == 0 and "42" in out_w,
        "error": err or err_w,
    }


def verify_neo4j(env: dict[str, str]) -> dict[str, object]:
    bolt_port = int(env.get("NEO4J_BOLT_PORT", "7687"))
    user = env.get("NEO4J_USER", "neo4j")
    password = env.get("NEO4J_PASSWORD", "")
    tcp_ok = check_tcp("127.0.0.1", bolt_port)

    rc_c, out_c, err_c = run_cmd(
        [
            "docker",
            "exec",
            "aegis-neo4j",
            "cypher-shell",
            "-a",
            "bolt://localhost:7687",
            "-u",
            user,
            "-p",
            password,
            "SHOW CONSTRAINTS YIELD name RETURN count(name) AS constraints;",
        ]
    )
    rc_i, out_i, err_i = run_cmd(
        [
            "docker",
            "exec",
            "aegis-neo4j",
            "cypher-shell",
            "-a",
            "bolt://localhost:7687",
            "-u",
            user,
            "-p",
            password,
            "SHOW INDEXES YIELD name, type, state WHERE type IN ['VECTOR','FULLTEXT','RANGE'] RETURN type, count(name) AS cnt, collect(state) AS states;",
        ]
    )
    rc_w, out_w, err_w = run_cmd(
        [
            "docker",
            "exec",
            "aegis-neo4j",
            "cypher-shell",
            "-a",
            "bolt://localhost:7687",
            "-u",
            user,
            "-p",
            password,
            "MERGE (p:_AegisProbe {id: 'phase2'}) SET p.ts = datetime() WITH p MATCH (q:_AegisProbe {id: 'phase2'}) DETACH DELETE q RETURN count(q) AS cleaned;",
        ]
    )
    return {
        "tcp_reachable": tcp_ok,
        "constraints_ok": rc_c == 0,
        "constraints_output": out_c,
        "indexes_ok": rc_i == 0,
        "indexes_output": out_i,
        "write_probe_ok": rc_w == 0 and "1" in out_w,
        "error": err_c or err_i or err_w,
    }


def verify_redis(env: dict[str, str]) -> dict[str, object]:
    port = int(env.get("REDIS_HOST_PORT", "6379"))
    password = env.get("REDIS_PASSWORD", "")
    tcp_ok = check_tcp("127.0.0.1", port)
    rc_p, out_p, err_p = run_cmd(
        ["docker", "exec", "-e", f"REDISCLI_AUTH={password}", "aegis-redis", "redis-cli", "PING"]
    )
    rc_w, out_w, err_w = run_cmd(
        [
            "docker",
            "exec",
            "-e",
            f"REDISCLI_AUTH={password}",
            "aegis-redis",
            "sh",
            "-c",
            "redis-cli SET aegis:probe ok EX 30 && redis-cli GET aegis:probe && redis-cli DEL aegis:probe && redis-cli CONFIG GET appendonly",
        ]
    )
    return {
        "tcp_reachable": tcp_ok,
        "ping_ok": rc_p == 0 and out_p == "PONG",
        "write_and_aof_ok": rc_w == 0 and "ok" in out_w and "yes" in out_w,
        "output": out_w,
        "error": err_p or err_w,
    }


def verify_ollama(env: dict[str, str]) -> dict[str, object]:
    port = int(env.get("OLLAMA_HOST_PORT", "11434"))
    url = f"http://127.0.0.1:{port}/api/tags"
    try:
        with urllib.request.urlopen(url, timeout=4) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            models = [m.get("name") for m in payload.get("models", [])]
            return {"reachable": True, "models": models}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"reachable": False, "models": [], "note": str(exc)}


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    env = load_dotenv(root / ".env")
    env.update({k: v for k, v in os.environ.items() if k in env})

    report = {
        "postgres": verify_postgres(env),
        "neo4j": verify_neo4j(env),
        "redis": verify_redis(env),
        "ollama": verify_ollama(env),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))

    core_ok = (
        report["postgres"]["query_ok"]
        and report["postgres"]["write_probe_ok"]
        and report["neo4j"]["constraints_ok"]
        and report["neo4j"]["indexes_ok"]
        and report["neo4j"]["write_probe_ok"]
        and report["redis"]["ping_ok"]
        and report["redis"]["write_and_aof_ok"]
    )
    return 0 if core_ok else 1


if __name__ == "__main__":
    sys.exit(main())
