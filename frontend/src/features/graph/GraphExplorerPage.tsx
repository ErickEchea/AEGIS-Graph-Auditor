import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  Expand,
  ExternalLink,
  FileText,
  Filter,
  GitMerge,
  Network,
  Route,
  Search,
  X,
} from "lucide-react";
import { documentsApi, graphApi, projectsApi } from "@/services/endpoints";
import { useAuthStore } from "@/stores/authStore";
import { useUIStore } from "@/stores/uiStore";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input, Select } from "@/components/ui/input";
import { ErrorState, Skeleton } from "@/components/ui/skeleton";
import { CytoscapeGraphCanvas } from "@/components/shared/CytoscapeGraphCanvas";
import { ENTITY_TYPE_COLORS, formatPercent, getEntityColor } from "@/utils/format";
import type { SubgraphEdge, SubgraphNode, SubgraphResponse } from "@/types/api";

const FILTERABLE_ENTITY_TYPES = [
  "SUPPLIER",
  "COMPANY",
  "CLIENT",
  "PROJECT",
  "CONTRACT",
  "CLAUSE",
  "OBLIGATION",
  "MONEY_AMOUNT",
  "DATE",
  "PERSON",
  "PRODUCT",
  "REGULATION",
];

function mergeSubgraphs(base: SubgraphResponse, incoming: SubgraphResponse): SubgraphResponse {
  const nodeMap = new Map(base.nodes.map((n) => [n.id, n]));
  for (const n of incoming.nodes) {
    if (!nodeMap.has(n.id)) nodeMap.set(n.id, n);
  }
  const edgeMap = new Map(base.edges.map((e) => [e.id, e]));
  for (const e of incoming.edges) {
    if (!edgeMap.has(e.id)) edgeMap.set(e.id, e);
  }
  const nodes = Array.from(nodeMap.values());
  const edges = Array.from(edgeMap.values());
  return {
    workspace_id: base.workspace_id || incoming.workspace_id,
    nodes,
    edges,
    truncated: base.truncated || incoming.truncated,
    total_nodes: nodes.length,
    total_edges: edges.length,
  };
}

export function GraphExplorerPage() {
  const workspaceId = useAuthStore((s) => s.activeWorkspaceId);
  const { openDocumentViewer, pushToast } = useUIStore();
  const [searchParams] = useSearchParams();

  const [projectId, setProjectId] = useState(searchParams.get("projectId") || "");
  const [documentId, setDocumentId] = useState(searchParams.get("documentId") || "");
  const [centerEntityId, setCenterEntityId] = useState(searchParams.get("centerEntityId") || "");
  const [search, setSearch] = useState("");
  const [predicateFilter, setPredicateFilter] = useState("");
  const [selectedTypes, setSelectedTypes] = useState<string[]>([]);
  const [limitNodes, setLimitNodes] = useState(80);

  // Interactive graph state (supports incremental node expansion & path highlighting)
  const [liveSubgraph, setLiveSubgraph] = useState<SubgraphResponse | null>(null);
  const [selectedNode, setSelectedNode] = useState<SubgraphNode | null>(null);
  const [selectedEdge, setSelectedEdge] = useState<SubgraphEdge | null>(null);
  const [pathSourceId, setPathSourceId] = useState("");
  const [pathTargetId, setPathTargetId] = useState("");
  const [highlightedIds, setHighlightedIds] = useState<string[]>([]);

  const projectsQuery = useQuery({
    queryKey: ["projects-select", workspaceId],
    enabled: Boolean(workspaceId),
    queryFn: () => projectsApi.list(workspaceId!, { page: 1, page_size: 100 }),
  });

  const docsQuery = useQuery({
    queryKey: ["documents-select", workspaceId, projectId],
    enabled: Boolean(workspaceId),
    queryFn: () =>
      documentsApi.list(workspaceId!, {
        project_id: projectId || undefined,
        page: 1,
        page_size: 100,
      }),
  });

  const subgraphQuery = useQuery({
    queryKey: [
      "graph-subgraph",
      workspaceId,
      projectId,
      documentId,
      centerEntityId,
      search,
      predicateFilter,
      selectedTypes.join(","),
      limitNodes,
    ],
    enabled: Boolean(workspaceId),
    queryFn: () =>
      graphApi.subgraph({
        workspace_id: workspaceId!,
        project_id: projectId || undefined,
        document_id: documentId || undefined,
        center_entity_id: centerEntityId || undefined,
        search: search.trim() || undefined,
        predicates: predicateFilter.trim() ? [predicateFilter.trim()] : undefined,
        entity_types: selectedTypes.length > 0 ? selectedTypes : undefined,
        limit_nodes: limitNodes,
      }),
  });

  useEffect(() => {
    if (subgraphQuery.data) {
      setLiveSubgraph(subgraphQuery.data);
      setHighlightedIds([]);
    }
  }, [subgraphQuery.data]);

  const entityProfileQuery = useQuery({
    queryKey: ["entity-profile", workspaceId, selectedNode?.id],
    enabled: Boolean(workspaceId && selectedNode && selectedNode.node_type === "Entity"),
    queryFn: () => graphApi.entityProfile(selectedNode!.id, workspaceId!),
  });

  const expandMut = useMutation({
    mutationFn: (entityId: string) => graphApi.expandEntity(entityId, workspaceId!, 40),
    onSuccess: (expanded) => {
      setLiveSubgraph((prev) => (prev ? mergeSubgraphs(prev, expanded) : expanded));
      pushToast({
        variant: "success",
        title: "Vecindad expandida",
        description: `Se incorporaron ${expanded.total_nodes} nodos y ${expanded.total_edges} relaciones.`,
      });
    },
    onError: (err) =>
      pushToast({ variant: "error", title: "No se pudo expandir", description: (err as Error).message }),
  });

  const pathMut = useMutation({
    mutationFn: () =>
      graphApi.findPaths({
        workspace_id: workspaceId!,
        source_entity_id: pathSourceId,
        target_entity_id: pathTargetId,
        max_hops: 3,
      }),
    onSuccess: (res) => {
      if (res.nodes.length === 0) {
        pushToast({
          variant: "warning",
          title: "Sin conexión directa o indirecta",
          description: "No se encontró un camino en <= 3 saltos entre estas entidades.",
        });
        setHighlightedIds([]);
        return;
      }
      setLiveSubgraph((prev) => (prev ? mergeSubgraphs(prev, res) : res));
      setHighlightedIds(res.nodes.map((n) => n.id));
      pushToast({
        variant: "success",
        title: "Ruta descubierta y resaltada",
        description: `${res.total_nodes} nodos conectados en el camino más corto.`,
      });
    },
    onError: (err) =>
      pushToast({ variant: "error", title: "Error buscando ruta", description: (err as Error).message }),
  });

  const toggleEntityType = (t: string) => {
    setSelectedTypes((prev) => (prev.includes(t) ? prev.filter((x) => x !== t) : [...prev, t]));
  };

  const entityNodes = (liveSubgraph?.nodes ?? []).filter((n) => n.node_type === "Entity");

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-slate-50">
            Explorador de Grafos de Conocimiento
          </h1>
          <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
            Inspecciona entidades, expande vecindades en Neo4j, descubre rutas entre proveedores y abre cada evidencia en su página exacta.
          </p>
        </div>
        {(centerEntityId || selectedTypes.length > 0 || highlightedIds.length > 0) && (
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              setCenterEntityId("");
              setSelectedTypes([]);
              setSearch("");
              setPredicateFilter("");
              setHighlightedIds([]);
            }}
          >
            <X className="h-3.5 w-3.5" />
            Limpiar filtros
          </Button>
        )}
      </div>

      {/* Filters + Path Finder Panel */}
      <Card>
        <CardContent className="space-y-3 p-4">
          <div className="grid grid-cols-1 gap-2.5 md:grid-cols-12">
            <div className="relative md:col-span-3">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Buscar entidad..."
                className="h-8 pl-8 text-xs"
              />
            </div>

            <Select
              aria-label="Filtrar por proyecto"
              className="h-8 text-xs md:col-span-2"
              value={projectId}
              onChange={(e) => {
                setProjectId(e.target.value);
                setDocumentId("");
              }}
            >
              <option value="">Todos los proyectos</option>
              {(projectsQuery.data?.items ?? []).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.code} — {p.name}
                </option>
              ))}
            </Select>

            <Select
              aria-label="Filtrar por documento"
              className="h-8 text-xs md:col-span-3"
              value={documentId}
              onChange={(e) => setDocumentId(e.target.value)}
            >
              <option value="">Todos los documentos</option>
              {(docsQuery.data?.items ?? []).map((d) => (
                <option key={d.id} value={d.id}>
                  {d.original_filename}
                </option>
              ))}
            </Select>

            <Input
              value={predicateFilter}
              onChange={(e) => setPredicateFilter(e.target.value)}
              placeholder="Predicado (ej. PROVEEDOR_DE)"
              className="h-8 text-xs md:col-span-2"
            />

            <Select
              aria-label="Límite de nodos"
              className="h-8 text-xs md:col-span-2"
              value={limitNodes}
              onChange={(e) => setLimitNodes(Number(e.target.value))}
            >
              <option value={40}>Hasta 40 nodos</option>
              <option value={80}>Hasta 80 nodos</option>
              <option value={150}>Hasta 150 nodos</option>
            </Select>
          </div>

          {/* Entity Type Filter Chips */}
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="mr-1 inline-flex items-center gap-1 text-[11px] font-medium text-slate-500">
              <Filter className="h-3 w-3" />
              Tipos:
            </span>
            {FILTERABLE_ENTITY_TYPES.map((t) => {
              const active = selectedTypes.includes(t);
              const meta = ENTITY_TYPE_COLORS[t];
              return (
                <button
                  key={t}
                  type="button"
                  onClick={() => toggleEntityType(t)}
                  className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium transition-all cursor-pointer ${
                    active
                      ? "border-indigo-500 bg-indigo-600 text-white"
                      : "border-slate-200 bg-white text-slate-600 hover:border-slate-300 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300"
                  }`}
                >
                  <span
                    className="h-2 w-2 rounded-full"
                    style={{ backgroundColor: active ? "#ffffff" : meta?.bg }}
                  />
                  {meta?.label ?? t}
                </button>
              );
            })}
          </div>

          {/* Path Discovery Controls */}
          {entityNodes.length >= 2 && (
            <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-2.5 dark:border-slate-800">
              <span className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-500">
                <Route className="h-3.5 w-3.5 text-cyan-500" />
                Resaltar ruta:
              </span>
              <Select
                aria-label="Entidad origen"
                className="h-7 w-44 text-xs"
                value={pathSourceId}
                onChange={(e) => setPathSourceId(e.target.value)}
              >
                <option value="">Entidad origen...</option>
                {entityNodes.map((n) => (
                  <option key={n.id} value={n.id}>
                    {n.label}
                  </option>
                ))}
              </Select>
              <span className="text-xs text-slate-400">→</span>
              <Select
                aria-label="Entidad destino"
                className="h-7 w-44 text-xs"
                value={pathTargetId}
                onChange={(e) => setPathTargetId(e.target.value)}
              >
                <option value="">Entidad destino...</option>
                {entityNodes.map((n) => (
                  <option key={n.id} value={n.id}>
                    {n.label}
                  </option>
                ))}
              </Select>
              <Button
                size="sm"
                variant="cyan"
                className="h-7 text-xs"
                disabled={!pathSourceId || !pathTargetId || pathSourceId === pathTargetId}
                loading={pathMut.isPending}
                onClick={() => pathMut.mutate()}
              >
                Buscar conexión
              </Button>
              {highlightedIds.length > 0 && (
                <Button
                  size="sm"
                  variant="ghost"
                  className="h-7 text-xs"
                  onClick={() => setHighlightedIds([])}
                >
                  Quitar resaltado
                </Button>
              )}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Canvas + Side Inspector */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <div className={selectedNode || selectedEdge ? "xl:col-span-8" : "xl:col-span-12"}>
          {subgraphQuery.isLoading && !liveSubgraph ? (
            <Skeleton className="h-[580px] w-full" />
          ) : subgraphQuery.isError ? (
            <ErrorState
              message={(subgraphQuery.error as Error).message}
              onRetry={() => subgraphQuery.refetch()}
            />
          ) : (
            <CytoscapeGraphCanvas
              subgraph={liveSubgraph}
              heightClass="h-[540px] xl:h-[600px]"
              selectedNodeId={selectedNode?.id}
              highlightedNodeIds={highlightedIds}
              onSelectNode={(n) => setSelectedNode(n)}
              onSelectEdge={(e) => setSelectedEdge(e)}
              onExpandNode={(n) => expandMut.mutate(n.id)}
            />
          )}
        </div>

        {/* Lateral Inspector Panel */}
        {(selectedNode || selectedEdge) && (
          <Card className="flex max-h-[650px] flex-col overflow-hidden xl:col-span-4">
            <CardHeader className="flex-row items-center justify-between py-3">
              <CardTitle className="flex items-center gap-2 truncate">
                <Network className="h-4 w-4 text-indigo-500 shrink-0" />
                {selectedNode ? "Inspector de entidad" : "Inspector de relación"}
              </CardTitle>
              <button
                type="button"
                onClick={() => {
                  setSelectedNode(null);
                  setSelectedEdge(null);
                }}
                aria-label="Cerrar inspector"
                className="rounded p-1 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
              >
                <X className="h-4 w-4" />
              </button>
            </CardHeader>

            <div className="flex-1 space-y-4 overflow-y-auto p-4 text-xs">
              {selectedNode && (
                <>
                  <div className="space-y-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="indigo">
                        {getEntityColor(selectedNode.entity_type || selectedNode.node_type).label}
                      </Badge>
                      <span className="text-[11px] text-slate-500">
                        {selectedNode.mention_count} menciones • {selectedNode.document_count} doc(s)
                      </span>
                    </div>
                    <h3 className="text-base font-bold text-slate-900 dark:text-slate-50">
                      {selectedNode.label}
                    </h3>

                    {selectedNode.node_type === "Entity" && (
                      <Button
                        size="sm"
                        variant="outline"
                        className="w-full"
                        loading={expandMut.isPending}
                        onClick={() => expandMut.mutate(selectedNode.id)}
                      >
                        <Expand className="h-3.5 w-3.5" />
                        Expandir relaciones vecinas (+1 salto)
                      </Button>
                    )}
                  </div>

                  {entityProfileQuery.isLoading ? (
                    <div className="space-y-2">
                      <Skeleton className="h-14 w-full" />
                      <Skeleton className="h-20 w-full" />
                    </div>
                  ) : entityProfileQuery.data ? (
                    <>
                      {/* Aliases */}
                      {entityProfileQuery.data.aliases.length > 0 && (
                        <div>
                          <p className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                            Alias detectados
                          </p>
                          <div className="flex flex-wrap gap-1">
                            {entityProfileQuery.data.aliases.map((al) => (
                              <Badge key={al} variant="neutral">
                                {al}
                              </Badge>
                            ))}
                          </div>
                        </div>
                      )}

                      {/* Documents where entity appears */}
                      <div>
                        <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                          Documentos vinculados ({entityProfileQuery.data.documents.length})
                        </p>
                        <div className="space-y-1.5">
                          {entityProfileQuery.data.documents.map((doc) => (
                            <button
                              key={doc.document_id}
                              type="button"
                              onClick={() =>
                                openDocumentViewer({
                                  documentId: doc.document_id,
                                  filename: doc.filename,
                                  initialPage: 1,
                                  highlightQuote: entityProfileQuery.data!.canonical_name,
                                })
                              }
                              className="flex w-full items-center justify-between gap-2 rounded-lg border border-slate-200 px-2.5 py-2 text-left hover:border-indigo-400 dark:border-slate-800 cursor-pointer"
                            >
                              <span className="flex items-center gap-1.5 truncate font-medium text-slate-800 dark:text-slate-200">
                                <FileText className="h-3.5 w-3.5 text-indigo-500 shrink-0" />
                                <span className="truncate">{doc.filename}</span>
                              </span>
                              <span className="shrink-0 text-[10px] text-slate-400">
                                {doc.mention_count}x
                              </span>
                            </button>
                          ))}
                        </div>
                      </div>

                      {/* Outgoing & Incoming Claims with verifiable quotes */}
                      {[
                        {
                          title: "Relaciones salientes",
                          list: entityProfileQuery.data.outgoing_relationships,
                        },
                        {
                          title: "Relaciones entrantes",
                          list: entityProfileQuery.data.incoming_relationships,
                        },
                      ].map(
                        (group) =>
                          group.list.length > 0 && (
                            <div key={group.title} className="space-y-2">
                              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                                {group.title} ({group.list.length})
                              </p>
                              {group.list.map((rel) => (
                                <div
                                  key={rel.claim_id}
                                  className="rounded-lg border border-slate-200 p-2.5 dark:border-slate-800"
                                >
                                  <div className="flex flex-wrap items-center gap-1 font-medium text-slate-900 dark:text-slate-100">
                                    <span>{rel.subject_name}</span>
                                    <Badge variant="cyan" className="font-mono text-[10px]">
                                      {rel.predicate}
                                    </Badge>
                                    <span>{rel.object_name}</span>
                                  </div>
                                  <p className="mt-1 text-[10px] text-slate-400">
                                    Confianza {formatPercent(rel.confidence)}
                                    {rel.clause_ref ? ` • ${rel.clause_ref}` : ""}
                                  </p>
                                  {rel.evidences.slice(0, 2).map((ev) => (
                                    <div
                                      key={ev.evidence_id}
                                      className="mt-2 rounded bg-slate-50 p-2 dark:bg-slate-950/70"
                                    >
                                      <p className="italic text-[11px] text-slate-600 dark:text-slate-300">
                                        “{ev.quote}”
                                      </p>
                                      <button
                                        type="button"
                                        onClick={() =>
                                          openDocumentViewer({
                                            documentId: ev.document_id,
                                            versionId: ev.document_version_id,
                                            filename: ev.filename,
                                            initialPage: ev.page_start,
                                            highlightQuote: ev.quote,
                                          })
                                        }
                                        className="mt-1 inline-flex items-center gap-1 text-[10px] font-semibold text-indigo-600 hover:underline dark:text-indigo-400 cursor-pointer"
                                      >
                                        <ExternalLink className="h-3 w-3" />
                                        {ev.filename} (Pág. {ev.page_start})
                                      </button>
                                    </div>
                                  ))}
                                </div>
                              ))}
                            </div>
                          )
                      )}

                      {/* Merge History */}
                      {entityProfileQuery.data.merge_history.length > 0 && (
                        <div>
                          <p className="mb-1.5 flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                            <GitMerge className="h-3 w-3" />
                            Historial de fusiones
                          </p>
                          <div className="space-y-1">
                            {entityProfileQuery.data.merge_history.map((mh, i) => (
                              <div
                                key={i}
                                className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-[11px] dark:border-slate-800"
                              >
                                Fusionado desde <strong>{String(mh.merged_from_name || mh.source_entity_id)}</strong>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}
                    </>
                  ) : null}
                </>
              )}

              {selectedEdge && (
                <div className="space-y-3">
                  <Badge variant="cyan" className="font-mono">
                    {selectedEdge.label}
                  </Badge>
                  <p className="text-xs text-slate-600 dark:text-slate-300">
                    Confianza registrada: <strong>{formatPercent(selectedEdge.confidence)}</strong> •{" "}
                    {selectedEdge.evidence_count} evidencia(s)
                  </p>
                  {selectedEdge.supporting_documents.length > 0 && (
                    <div>
                      <p className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                        Documentos de respaldo
                      </p>
                      <ul className="space-y-1">
                        {selectedEdge.supporting_documents.map((fn) => (
                          <li key={fn} className="rounded border border-slate-200 px-2.5 py-1.5 dark:border-slate-800">
                            {fn}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}
            </div>
          </Card>
        )}
      </div>
    </div>
  );
}
