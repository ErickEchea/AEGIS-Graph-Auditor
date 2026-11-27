"""Human-in-the-loop Entity Resolution review and non-destructive Neo4j merge service."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import ConflictError, NotFoundError
from app.integrations.neo4j.client import get_neo4j_driver
from app.models.enums import MergeCandidateStatus, UserRole
from app.models.identity import User
from app.models.knowledge import EntityMergeCandidate, EntityMergeHistory
from app.services.audit_service import AuditService
from app.services.workspace_service import WorkspaceService


class EntityResolutionService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.ws_service = WorkspaceService(db)
        self.audit = AuditService(db)
        self.settings = get_settings()

    async def list_candidates(
        self,
        *,
        workspace_id: uuid.UUID,
        user: User,
        status: MergeCandidateStatus | None = MergeCandidateStatus.PENDING,
    ) -> list[EntityMergeCandidate]:
        await self.ws_service.assert_access(
            workspace_id=workspace_id, user=user, min_role=UserRole.VIEWER
        )
        stmt = select(EntityMergeCandidate).where(
            EntityMergeCandidate.workspace_id == workspace_id
        )
        if status is not None:
            stmt = stmt.where(EntityMergeCandidate.status == status)
        res = await self.db.execute(
            stmt.order_by(EntityMergeCandidate.similarity_score.desc()).limit(100)
        )
        return list(res.scalars().all())

    async def list_history(
        self, *, workspace_id: uuid.UUID, user: User
    ) -> list[EntityMergeHistory]:
        await self.ws_service.assert_access(
            workspace_id=workspace_id, user=user, min_role=UserRole.VIEWER
        )
        res = await self.db.execute(
            select(EntityMergeHistory)
            .where(EntityMergeHistory.workspace_id == workspace_id)
            .order_by(EntityMergeHistory.merged_at.desc())
            .limit(100)
        )
        return list(res.scalars().all())

    async def approve_merge(
        self, *, workspace_id: uuid.UUID, candidate_id: uuid.UUID, user: User
    ) -> EntityMergeHistory:
        await self.ws_service.assert_access(
            workspace_id=workspace_id, user=user, min_role=UserRole.ANALYST
        )
        cand = await self.db.get(EntityMergeCandidate, candidate_id)
        if cand is None or cand.workspace_id != workspace_id:
            raise NotFoundError("Entity merge candidate not found.")
        if cand.status != MergeCandidateStatus.PENDING:
            raise ConflictError(f"Merge candidate is already '{cand.status.value}'.")

        merge_id = uuid.uuid4()
        driver = get_neo4j_driver()
        async with driver.session(database=self.settings.neo4j_database) as neo_session:
            # Snapshot source entity before merging
            snap_res = await neo_session.run(
                """
                MATCH (src:Entity {entity_id: $src_id, workspace_id: $ws_id})
                MATCH (tgt:Entity {entity_id: $tgt_id, workspace_id: $ws_id})
                RETURN src.canonical_name AS src_name,
                       src.entity_type AS src_type,
                       coalesce(src.aliases, []) AS src_aliases,
                       tgt.canonical_name AS tgt_name,
                       coalesce(tgt.aliases, []) AS tgt_aliases
                """,
                src_id=cand.source_entity_neo4j_id,
                tgt_id=cand.target_entity_neo4j_id,
                ws_id=str(workspace_id),
            )
            snap = await snap_res.single()
            if snap is None:
                raise NotFoundError("Source or target entity no longer exists in Neo4j.")

            merged_aliases = list(
                dict.fromkeys(
                    [
                        *(snap["tgt_aliases"] or []),
                        snap["src_name"],
                        *(snap["src_aliases"] or []),
                    ]
                )
            )

            # Non-destructive merge: re-point MENTIONS, SUBJECT, OBJECT and create [:MERGED_INTO]
            merge_res = await neo_session.run(
                """
                MATCH (src:Entity {entity_id: $src_id, workspace_id: $ws_id})
                MATCH (tgt:Entity {entity_id: $tgt_id, workspace_id: $ws_id})
                SET tgt.aliases = $aliases,
                    tgt.aliases_text = $aliases_text,
                    tgt.updated_at = datetime(),
                    src.status = 'merged',
                    src.updated_at = datetime()
                MERGE (src)-[m:MERGED_INTO {merge_id: $merge_id}]->(tgt)
                SET m.merged_by = $user_id, m.merged_at = datetime()
                WITH src, tgt
                OPTIONAL MATCH (c:Chunk)-[r:MENTIONS]->(src)
                FOREACH (_ IN CASE WHEN c IS NOT NULL THEN [1] ELSE [] END |
                    MERGE (c)-[nr:MENTIONS {surface_form: r.surface_form, char_start: r.char_start}]->(tgt)
                    SET nr.char_end = r.char_end,
                        nr.confidence = r.confidence,
                        nr.document_id = r.document_id,
                        nr.version_id = r.version_id,
                        nr.original_entity_id = $src_id
                    DELETE r
                )
                WITH src, tgt, count(r) AS relinked_mentions
                OPTIONAL MATCH (cl_s:Claim)-[rs:SUBJECT]->(src)
                FOREACH (_ IN CASE WHEN cl_s IS NOT NULL THEN [1] ELSE [] END |
                    MERGE (cl_s)-[:SUBJECT]->(tgt)
                    DELETE rs
                )
                WITH src, tgt, relinked_mentions, count(rs) AS relinked_subj
                OPTIONAL MATCH (cl_o:Claim)-[ro:OBJECT]->(src)
                FOREACH (_ IN CASE WHEN cl_o IS NOT NULL THEN [1] ELSE [] END |
                    MERGE (cl_o)-[:OBJECT]->(tgt)
                    DELETE ro
                )
                WITH tgt, relinked_mentions, relinked_subj, count(ro) AS relinked_obj
                WITH tgt, relinked_mentions, (relinked_subj + relinked_obj) AS relinked_claims
                OPTIONAL MATCH (ac:Chunk {workspace_id: $ws_id, is_current: true})-[:MENTIONS]->(tgt)
                WITH tgt, relinked_mentions, relinked_claims, count(ac) AS m_cnt, count(DISTINCT ac.document_id) AS d_cnt
                SET tgt.mention_count = m_cnt, tgt.document_count = d_cnt
                RETURN relinked_mentions, relinked_claims
                """,
                src_id=cand.source_entity_neo4j_id,
                tgt_id=cand.target_entity_neo4j_id,
                ws_id=str(workspace_id),
                aliases=merged_aliases,
                aliases_text=" | ".join(merged_aliases),
                merge_id=str(merge_id),
                user_id=str(user.id),
            )
            stats_rec = await merge_res.single()
            relinked_mentions = int(stats_rec["relinked_mentions"]) if stats_rec else 0
            relinked_claims = int(stats_rec["relinked_claims"]) if stats_rec else 0

        now = datetime.now(UTC)
        cand.status = MergeCandidateStatus.APPROVED
        cand.reviewed_by = user.id
        cand.reviewed_at = now

        history = EntityMergeHistory(
            id=merge_id,
            workspace_id=workspace_id,
            source_entity_neo4j_id=cand.source_entity_neo4j_id,
            target_entity_neo4j_id=cand.target_entity_neo4j_id,
            source_snapshot_json={
                "source_name": snap["src_name"],
                "source_type": snap["src_type"],
                "source_aliases": snap["src_aliases"],
                "target_name": snap["tgt_name"],
            },
            relinked_claims_count=relinked_claims,
            relinked_mentions_count=relinked_mentions,
            merge_mode="manual_approved",
            merged_by=user.id,
            merged_at=now,
        )
        self.db.add(history)
        await self.db.flush()

        await self.audit.record(
            action="entity.merge_approved",
            organization_id=user.organization_id,
            workspace_id=workspace_id,
            user_id=user.id,
            resource_type="entity_merge",
            resource_id=merge_id,
            metadata={
                "source": cand.source_name,
                "target": cand.target_name,
                "relinked_claims": relinked_claims,
                "relinked_mentions": relinked_mentions,
            },
        )
        return history

    async def reject_merge(
        self, *, workspace_id: uuid.UUID, candidate_id: uuid.UUID, user: User
    ) -> EntityMergeCandidate:
        await self.ws_service.assert_access(
            workspace_id=workspace_id, user=user, min_role=UserRole.ANALYST
        )
        cand = await self.db.get(EntityMergeCandidate, candidate_id)
        if cand is None or cand.workspace_id != workspace_id:
            raise NotFoundError("Entity merge candidate not found.")
        if cand.status != MergeCandidateStatus.PENDING:
            raise ConflictError(f"Merge candidate is already '{cand.status.value}'.")

        cand.status = MergeCandidateStatus.REJECTED
        cand.reviewed_by = user.id
        cand.reviewed_at = datetime.now(UTC)
        await self.db.flush()
        await self.audit.record(
            action="entity.merge_rejected",
            organization_id=user.organization_id,
            workspace_id=workspace_id,
            user_id=user.id,
            resource_type="entity_merge_candidate",
            resource_id=cand.id,
        )
        return cand
