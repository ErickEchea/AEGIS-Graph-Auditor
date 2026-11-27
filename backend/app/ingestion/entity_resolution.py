"""Deterministic + hybrid Entity Resolution engine with non-destructive merge proposals."""

from __future__ import annotations

import math
import re
import unicodedata
import uuid
from dataclasses import dataclass

from rapidfuzz import fuzz

from app.ingestion.schemas import (
    EntityType,
    MergeCandidateProposal,
    ResolvedEntity,
    VerifiedMention,
)
from app.integrations.embeddings.base import EmbeddingPort

_LEGAL_SUFFIX_RE = re.compile(
    r"(?:,?\s+(?:s\.?\s*a\.?\s*de\s*c\.?\s*v\.?|s\.?\s*de\s*r\.?\s*l\.?|s\.?\s*a\.?\s*s\.?|"
    r"s\.?\s*a\.?|s\.?\s*l\.?|s\.?\s*r\.?\s*l\.?|corporation|corp\.?|incorporated|inc\.?|"
    r"limited|ltd\.?|llc|llp|gmbh|co\.?))+\s*$",
    re.IGNORECASE,
)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
_MULTI_SPACE_RE = re.compile(r"\s{2,}")

# Entity types that often refer to the same underlying organization/company across contracts
_COMPATIBLE_ORG_TYPES = {
    EntityType.COMPANY.value,
    EntityType.ORGANIZATION.value,
    EntityType.SUPPLIER.value,
    EntityType.CLIENT.value,
}


def normalize_entity_name(raw_name: str) -> str:
    """Deterministic canonical key removing diacritics, punctuation, and legal suffixes."""
    nfkd = unicodedata.normalize("NFKD", raw_name.strip())
    ascii_only = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    lowered = ascii_only.lower().strip()
    stripped = _LEGAL_SUFFIX_RE.sub("", lowered).strip()
    candidate = stripped if len(stripped) >= 2 else lowered
    cleaned = _NON_ALNUM_RE.sub(" ", candidate)
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned).strip()
    return cleaned or lowered


def cosine_similarity(vec_a: list[float] | None, vec_b: list[float] | None) -> float:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b, strict=False))
    na = math.sqrt(sum(a * a for a in vec_a))
    nb = math.sqrt(sum(b * b for b in vec_b))
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (na * nb)))


@dataclass
class ExistingGraphEntity:
    entity_id: str
    canonical_name: str
    normalized_name: str
    entity_type: str
    aliases: list[str]
    name_embedding: list[float] | None = None


def _are_types_comparable(type_a: str, type_b: str) -> bool:
    if type_a == type_b:
        return True
    return type_a in _COMPATIBLE_ORG_TYPES and type_b in _COMPATIBLE_ORG_TYPES


def resolve_entities(
    *,
    workspace_id: str,
    mentions: list[VerifiedMention],
    existing_entities: list[ExistingGraphEntity],
    embedder: EmbeddingPort | None = None,
) -> tuple[dict[tuple[str, str], ResolvedEntity], list[MergeCandidateProposal]]:
    """Resolves entity mentions safely: exact deterministic links auto-merge; ambiguous pairs queue for review.

    Returns:
      - mapping `(surface_lower, entity_type) -> ResolvedEntity`
      - list of `MergeCandidateProposal` for human-in-the-loop approval
    """
    # Build deterministic lookup over existing active workspace entities
    exact_lookup: dict[tuple[str, str], ResolvedEntity] = {}
    alias_lookup: dict[tuple[str, str], ResolvedEntity] = {}
    pool: list[ResolvedEntity] = []

    for ex in existing_entities:
        resolved = ResolvedEntity(
            entity_id=ex.entity_id,
            workspace_id=workspace_id,
            canonical_name=ex.canonical_name,
            normalized_name=ex.normalized_name,
            entity_type=EntityType(ex.entity_type),
            aliases=list(dict.fromkeys(ex.aliases)),
            is_new=False,
            name_embedding=ex.name_embedding,
        )
        pool.append(resolved)
        exact_lookup[(ex.normalized_name, ex.entity_type)] = resolved
        for al in ex.aliases:
            alias_lookup[(normalize_entity_name(al), ex.entity_type)] = resolved

    surface_map: dict[tuple[str, str], ResolvedEntity] = {}
    newly_created: list[ResolvedEntity] = []

    for mention in mentions:
        surf = mention.surface_form.strip()
        etype = mention.entity_type.value
        s_key = (surf.lower(), etype)
        if s_key in surface_map:
            continue

        norm = normalize_entity_name(surf)
        matched = exact_lookup.get((norm, etype)) or alias_lookup.get((norm, etype))
        if matched is not None:
            if surf not in matched.aliases and surf != matched.canonical_name:
                matched.aliases.append(surf)
            for al in mention.aliases:
                if al not in matched.aliases and al != matched.canonical_name:
                    matched.aliases.append(al)
            surface_map[s_key] = matched
            continue

        # Create deterministic new entity (never auto-merge ambiguous matches!)
        ent_id = str(
            uuid.uuid5(uuid.NAMESPACE_URL, f"aegis:{workspace_id}:entity:{etype}:{norm}")
        )
        aliases = list(dict.fromkeys([surf, *mention.aliases]))
        new_ent = ResolvedEntity(
            entity_id=ent_id,
            workspace_id=workspace_id,
            canonical_name=surf,
            normalized_name=norm,
            entity_type=mention.entity_type,
            aliases=aliases,
            is_new=True,
        )
        exact_lookup[(norm, etype)] = new_ent
        for al in aliases:
            alias_lookup[(normalize_entity_name(al), etype)] = new_ent
        pool.append(new_ent)
        newly_created.append(new_ent)
        surface_map[s_key] = new_ent

    # Compute embeddings for newly created entities so semantic near-matches can be detected
    if embedder is not None and newly_created:
        texts = [f"{e.canonical_name} ({e.entity_type.value})" for e in newly_created]
        try:
            vectors = embedder.embed_documents(texts)
            for ent, vec in zip(newly_created, vectors, strict=False):
                ent.name_embedding = vec
        except Exception:
            pass

    # Detect ambiguous merge candidates (strictly proposed for UI review — NEVER auto-merged)
    proposals: list[MergeCandidateProposal] = []
    seen_pairs: set[tuple[str, str]] = set()

    for new_ent in newly_created:
        for other in pool:
            if other.entity_id == new_ent.entity_id:
                continue
            if not _are_types_comparable(new_ent.entity_type.value, other.entity_type.value):
                continue

            pair = tuple(sorted((new_ent.entity_id, other.entity_id)))
            if pair in seen_pairs:
                continue

            # Case 1: Identical normalized name across compatible types (e.g. COMPANY vs SUPPLIER)
            if new_ent.normalized_name == other.normalized_name and new_ent.entity_type != other.entity_type:
                seen_pairs.add(pair)
                proposals.append(
                    MergeCandidateProposal(
                        source_entity_id=new_ent.entity_id,
                        target_entity_id=other.entity_id,
                        source_name=new_ent.canonical_name,
                        target_name=other.canonical_name,
                        entity_type=f"{new_ent.entity_type.value}/{other.entity_type.value}",
                        similarity_score=0.95,
                        match_reason="cross_type_exact_normalized",
                    )
                )
                continue

            lex_sort = fuzz.token_sort_ratio(new_ent.normalized_name, other.normalized_name) / 100.0
            shorter = min(new_ent.normalized_name, other.normalized_name, key=len)
            lex_set = (
                (fuzz.token_set_ratio(new_ent.normalized_name, other.normalized_name) / 100.0) * 0.86
                if len(shorter) >= 6 and (" " in shorter or len(shorter) >= 8)
                else 0.0
            )
            lex_score = max(lex_sort, lex_set)
            sem_score = cosine_similarity(new_ent.name_embedding, other.name_embedding)
            hybrid = (0.55 * lex_score + 0.45 * sem_score) if sem_score > 0 else lex_score

            # Propose ambiguous equivalents (e.g., "Empresa Alfa" vs "Empresa Alfa Global")
            if (lex_score >= 0.78 and len(shorter) >= 4) or (
                sem_score >= 0.88 and lex_score >= 0.55
            ):
                seen_pairs.add(pair)
                reason = "hybrid" if sem_score >= 0.82 else "lexical"
                proposals.append(
                    MergeCandidateProposal(
                        source_entity_id=new_ent.entity_id,
                        target_entity_id=other.entity_id,
                        source_name=new_ent.canonical_name,
                        target_name=other.canonical_name,
                        entity_type=new_ent.entity_type.value,
                        similarity_score=round(max(hybrid, lex_score, sem_score), 3),
                        match_reason=reason,
                    )
                )

    return surface_map, proposals
