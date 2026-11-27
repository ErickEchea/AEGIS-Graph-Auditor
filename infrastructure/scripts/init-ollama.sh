#!/usr/bin/env sh
# Pulls configured LLM and embedding models into Ollama (host or container).
set -eu

OLLAMA_HOST="${OLLAMA_HOST:-http://localhost:11434}"
LLM_MODEL="${OLLAMA_LLM_MODEL:-qwen2.5:7b}"
EMBED_MODEL="${OLLAMA_EMBEDDING_MODEL:-bge-m3}"

echo "[init-ollama] Target Ollama: ${OLLAMA_HOST}"
echo "[init-ollama] Pulling LLM model: ${LLM_MODEL}"
OLLAMA_HOST="${OLLAMA_HOST}" ollama pull "${LLM_MODEL}"

echo "[init-ollama] Pulling Embedding model: ${EMBED_MODEL}"
OLLAMA_HOST="${OLLAMA_HOST}" ollama pull "${EMBED_MODEL}"

echo "[init-ollama] Available models:"
OLLAMA_HOST="${OLLAMA_HOST}" ollama list
