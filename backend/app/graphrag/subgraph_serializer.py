"""Serializes retrieved GraphRAG entities, claims, and document links into Cytoscape SubgraphResponse."""

from __future__ import annotations

from typing import Any

from app.schemas.graph import SubgraphEdge, SubgraphNode, SubgraphResponse


def build_query_subgraph(
    *,
    workspace_id: str,
    seed_entity_ids: set[str],
    matched_entities: list[dict[str, Any]],
    graph_claims: list[dict[str, Any]],
    chunk_citation_labels: dict[str, str],
) -> SubgraphResponse:
    nodes: dict[str, SubgraphNode] = {}
    edges: dict[str, SubgraphEdge] = {}

    for ent in matched_entities:
        eid = str(ent["entity_id"])
        nodes[eid] = SubgraphNode(
            id=eid,
            label=str(ent["canonical_name"]),
            node_type="Entity",
            entity_type=str(ent["entity_type"]),
            mention_count=int(ent.get("mention_count") or 0),
            document_count=int(ent.get("document_count") or 0),
            is_seed=(eid in seed_entity_ids),
        )

    for cl in graph_claims:
        for side in ("subject", "object"):
            eid = str(cl[f"{side}_id"])
            if eid not in nodes:
                nodes[eid] = SubgraphNode(
                    id=eid,
                    label=str(cl[f"{side}_name"]),
                    node_type="Entity",
                    entity_type=str(cl[f"{side}_type"]),
                    is_seed=(eid in seed_entity_ids),
                )

        cid = str(cl["claim_id"])
        fname = str(cl["filename"])
        cit_lbl = chunk_citation_labels.get(str(cl["chunk_id"]))
        if cid not in edges:
            edges[cid] = SubgraphEdge(
                id=cid,
                source=str(cl["subject_id"]),
                target=str(cl["object_id"]),
                label=str(cl["predicate"]),
                claim_id=cid,
                confidence=float(cl.get("confidence") or 0.0),
                evidence_count=1,
                supporting_documents=[fname],
                properties={
                    "summary_text": cl.get("summary_text") or "",
                    "clause_ref": cl.get("clause_ref"),
                    "amount_value": cl.get("amount_value"),
                    "amount_currency": cl.get("amount_currency"),
                    "effective_date": cl.get("effective_date"),
                    "citations": [cit_lbl] if cit_lbl else [],
                },
            )
        else:
            edges[cid].evidence_count += 1
            if fname not in edges[cid].supporting_documents:
                edges[cid].supporting_documents.append(fname)
            if cit_lbl and cit_lbl not in edges[cid].properties["citations"]:
                edges[cid].properties["citations"].append(cit_lbl)

    return SubgraphResponse(
        workspace_id=workspace_id,
        nodes=list(nodes.values()),
        edges=list(edges.values()),
        truncated=False,
        total_nodes=len(nodes),
        total_edges=len(edges),
    )
