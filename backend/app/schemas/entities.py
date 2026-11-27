"""Pydantic schemas for Entity Resolution review queue and merge audit history."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.models.enums import MergeCandidateStatus


class EntityMergeCandidateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    source_entity_neo4j_id: str
    target_entity_neo4j_id: str
    source_name: str
    target_name: str
    entity_type: str
    similarity_score: float
    match_reason: str
    status: MergeCandidateStatus
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    created_at: datetime


class EntityMergeHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    source_entity_neo4j_id: str
    target_entity_neo4j_id: str
    source_snapshot_json: dict[str, Any]
    relinked_claims_count: int
    relinked_mentions_count: int
    merge_mode: str
    merged_by: uuid.UUID | None
    merged_at: datetime
    rolled_back_at: datetime | None
