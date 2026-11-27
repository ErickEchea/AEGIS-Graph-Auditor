import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Check,
  ExternalLink,
  GitMerge,
  Network,
  Search,
  Waypoints,
  X,
} from "lucide-react";
import { entitiesApi, graphApi } from "@/services/endpoints";
import { useAuthStore } from "@/stores/authStore";
import { useUIStore } from "@/stores/uiStore";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input, Select } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/skeleton";
import { ENTITY_TYPE_COLORS, formatDateTime, formatPercent, getEntityColor } from "@/utils/format";

export function EntitiesPage() {
  const workspaceId = useAuthStore((s) => s.activeWorkspaceId);
  const canWrite = useAuthStore((s) => s.hasMinRole("analyst"));
  const { openDocumentViewer, pushToast } = useUIStore();
  const queryClient = useQueryClient();

  const [entSearch, setEntSearch] = useState("");
  const [entType, setEntType] = useState("");
  const [entPage, setEntPage] = useState(1);

  const [relSearch, setRelSearch] = useState("");
  const [relPredicate, setRelPredicate] = useState("");
  const [relPage, setRelPage] = useState(1);

  const entitiesQuery = useQuery({
    queryKey: ["entities-dir", workspaceId, entSearch, entType, entPage],
    enabled: Boolean(workspaceId),
    queryFn: () =>
      graphApi.listEntities({
        workspace_id: workspaceId!,
        entity_type: entType || undefined,
        search: entSearch.trim() || undefined,
        page: entPage,
        page_size: 20,
      }),
  });

  const relsQuery = useQuery({
    queryKey: ["relationships-dir", workspaceId, relSearch, relPredicate, relPage],
    enabled: Boolean(workspaceId),
    queryFn: () =>
      graphApi.listRelationships({
        workspace_id: workspaceId!,
        predicate: relPredicate.trim() || undefined,
        search: relSearch.trim() || undefined,
        page: relPage,
        page_size: 20,
      }),
  });

  const candidatesQuery = useQuery({
    queryKey: ["merge-candidates", workspaceId],
    enabled: Boolean(workspaceId),
    queryFn: () => entitiesApi.listMergeCandidates(workspaceId!, "pending"),
  });

  const historyQuery = useQuery({
    queryKey: ["merge-history", workspaceId],
    enabled: Boolean(workspaceId),
    queryFn: () => entitiesApi.listMergeHistory(workspaceId!),
  });

  const approveMut = useMutation({
    mutationFn: (candidateId: string) => entitiesApi.approveMerge(workspaceId!, candidateId),
    onSuccess: (hist) => {
      queryClient.invalidateQueries({ queryKey: ["merge-candidates", workspaceId] });
      queryClient.invalidateQueries({ queryKey: ["merge-history", workspaceId] });
      queryClient.invalidateQueries({ queryKey: ["entities-dir", workspaceId] });
      queryClient.invalidateQueries({ queryKey: ["graph-subgraph", workspaceId] });
      pushToast({
        variant: "success",
        title: "Entidades fusionadas con trazabilidad",
        description: `${hist.relinked_claims_count} relaciones y ${hist.relinked_mentions_count} menciones consolidadas.`,
      });
    },
    onError: (err) =>
      pushToast({ variant: "error", title: "Error al fusionar", description: (err as Error).message }),
  });

  const rejectMut = useMutation({
    mutationFn: (candidateId: string) => entitiesApi.rejectMerge(workspaceId!, candidateId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["merge-candidates", workspaceId] });
      pushToast({ variant: "default", title: "Propuesta de fusión rechazada" });
    },
    onError: (err) =>
      pushToast({ variant: "error", title: "Error al rechazar", description: (err as Error).message }),
  });

  const pendingCount = candidatesQuery.data?.length ?? 0;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-slate-50">
          Entidades, Relaciones y Resolución
        </h1>
        <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
          Directorio canónico en Neo4j, relaciones verificadas (:Claim) y revisión asistida de posibles duplicados.
        </p>
      </div>

      <Tabs defaultValue="entities" className="space-y-4">
        <TabsList>
          <TabsTrigger value="entities">
            Entidades ({entitiesQuery.data?.total ?? 0})
          </TabsTrigger>
          <TabsTrigger value="relationships">
            Relaciones ({relsQuery.data?.total ?? 0})
          </TabsTrigger>
          <TabsTrigger value="merges">
            Resolución de duplicados
            {pendingCount > 0 && (
              <Badge variant="warning" className="ml-1 px-1.5 py-0 text-[10px]">
                {pendingCount}
              </Badge>
            )}
          </TabsTrigger>
        </TabsList>

        {/* TAB 1: Entities Directory */}
        <TabsContent value="entities" className="space-y-4">
          <div className="flex flex-col gap-3 sm:flex-row">
            <div className="relative flex-1 max-w-md">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <Input
                value={entSearch}
                onChange={(e) => {
                  setEntSearch(e.target.value);
                  setEntPage(1);
                }}
                placeholder="Buscar entidad o alias..."
                className="pl-9"
              />
            </div>
            <Select
              aria-label="Tipo de entidad"
              className="w-full sm:w-52"
              value={entType}
              onChange={(e) => {
                setEntType(e.target.value);
                setEntPage(1);
              }}
            >
              <option value="">Todos los tipos</option>
              {Object.entries(ENTITY_TYPE_COLORS).map(([k, v]) => (
                <option key={k} value={k}>
                  {v.label} ({k})
                </option>
              ))}
            </Select>
          </div>

          <Card>
            <CardContent className="p-0">
              {entitiesQuery.isLoading ? (
                <div className="space-y-3 p-5">
                  {Array.from({ length: 5 }).map((_, i) => (
                    <Skeleton key={i} className="h-10 w-full" />
                  ))}
                </div>
              ) : entitiesQuery.isError ? (
                <div className="p-5">
                  <ErrorState message={(entitiesQuery.error as Error).message} onRetry={() => entitiesQuery.refetch()} />
                </div>
              ) : !entitiesQuery.data || entitiesQuery.data.items.length === 0 ? (
                <div className="p-6">
                  <EmptyState
                    icon={<Waypoints className="h-6 w-6" />}
                    title="Sin entidades indexadas"
                    description="Las empresas, proveedores, proyectos, cláusulas y montos aparecerán aquí al procesar documentos."
                  />
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-left text-xs">
                    <thead>
                      <tr className="border-b border-slate-100 bg-slate-50/70 text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:border-slate-800 dark:bg-slate-950/60 dark:text-slate-400">
                        <th className="px-5 py-3">Entidad canónica</th>
                        <th className="px-4 py-3">Tipo</th>
                        <th className="px-4 py-3">Alias</th>
                        <th className="px-4 py-3">Documentos</th>
                        <th className="px-4 py-3">Menciones</th>
                        <th className="px-5 py-3 text-right">Grafo</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80">
                      {entitiesQuery.data.items.map((ent) => {
                        const c = getEntityColor(ent.entity_type);
                        return (
                          <tr key={ent.entity_id} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/30">
                            <td className="px-5 py-3 font-semibold text-slate-900 dark:text-slate-100">
                              {ent.canonical_name}
                            </td>
                            <td className="px-4 py-3">
                              <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 px-2 py-0.5 text-[11px] dark:border-slate-700">
                                <span className="h-2 w-2 rounded-full" style={{ backgroundColor: c.bg }} />
                                {c.label}
                              </span>
                            </td>
                            <td className="px-4 py-3 text-slate-500 dark:text-slate-400">
                              {ent.aliases.length > 0 ? ent.aliases.slice(0, 3).join(", ") : "—"}
                            </td>
                            <td className="px-4 py-3">{ent.document_count}</td>
                            <td className="px-4 py-3">{ent.mention_count}</td>
                            <td className="px-5 py-3 text-right">
                              <Button size="sm" variant="outline" className="h-7 text-[11px]" asChild>
                                <Link to={`/graph?centerEntityId=${encodeURIComponent(ent.entity_id)}`}>
                                  <Network className="h-3 w-3" />
                                  Inspeccionar
                                </Link>
                              </Button>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}

              {entitiesQuery.data && entitiesQuery.data.total_pages > 1 && (
                <div className="flex items-center justify-between border-t border-slate-100 px-5 py-3 text-xs text-slate-500 dark:border-slate-800">
                  <span>
                    Página {entitiesQuery.data.page} de {entitiesQuery.data.total_pages}
                  </span>
                  <div className="flex gap-2">
                    <Button size="sm" variant="outline" disabled={entPage <= 1} onClick={() => setEntPage((p) => p - 1)}>
                      Anterior
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={entPage >= entitiesQuery.data.total_pages}
                      onClick={() => setEntPage((p) => p + 1)}
                    >
                      Siguiente
                    </Button>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* TAB 2: Verified Relationships */}
        <TabsContent value="relationships" className="space-y-4">
          <div className="flex flex-col gap-3 sm:flex-row">
            <div className="relative flex-1 max-w-md">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <Input
                value={relSearch}
                onChange={(e) => {
                  setRelSearch(e.target.value);
                  setRelPage(1);
                }}
                placeholder="Buscar por entidad, cláusula o texto..."
                className="pl-9"
              />
            </div>
            <Input
              value={relPredicate}
              onChange={(e) => {
                setRelPredicate(e.target.value);
                setRelPage(1);
              }}
              placeholder="Filtrar predicado (ej. OBLIGADO_A)"
              className="w-full sm:w-64"
            />
          </div>

          {relsQuery.isLoading ? (
            <div className="space-y-3">
              {Array.from({ length: 4 }).map((_, i) => (
                <Skeleton key={i} className="h-24 w-full" />
              ))}
            </div>
          ) : relsQuery.isError ? (
            <ErrorState message={(relsQuery.error as Error).message} onRetry={() => relsQuery.refetch()} />
          ) : !relsQuery.data || relsQuery.data.items.length === 0 ? (
            <EmptyState
              icon={<Network className="h-6 w-6" />}
              title="No se encontraron relaciones"
              description="No existen afirmaciones verificadas que coincidan con tu búsqueda."
            />
          ) : (
            <div className="space-y-3">
              {relsQuery.data.items.map((rel) => (
                <Card key={rel.claim_id}>
                  <CardContent className="space-y-2.5 p-4 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2 font-semibold text-slate-900 dark:text-slate-100">
                        <span>{rel.subject_name}</span>
                        <Badge variant="cyan" className="font-mono">
                          {rel.predicate}
                        </Badge>
                        <span>{rel.object_name}</span>
                      </div>
                      <div className="flex items-center gap-2">
                        {rel.clause_ref && <Badge variant="outline">{rel.clause_ref}</Badge>}
                        <Badge variant="success">Confianza {formatPercent(rel.confidence)}</Badge>
                      </div>
                    </div>

                    {rel.evidences.map((ev) => (
                      <div
                        key={ev.evidence_id}
                        className="flex flex-col gap-2 rounded-lg border border-slate-100 bg-slate-50/70 p-2.5 sm:flex-row sm:items-center sm:justify-between dark:border-slate-800 dark:bg-slate-950/60"
                      >
                        <p className="italic text-slate-600 dark:text-slate-300">“{ev.quote}”</p>
                        <Button
                          size="sm"
                          variant="outline"
                          className="h-7 shrink-0 text-[11px]"
                          onClick={() =>
                            openDocumentViewer({
                              documentId: ev.document_id,
                              versionId: ev.document_version_id,
                              filename: ev.filename,
                              initialPage: ev.page_start,
                              highlightQuote: ev.quote,
                            })
                          }
                        >
                          <ExternalLink className="h-3 w-3" />
                          {ev.filename} • Pág. {ev.page_start}
                        </Button>
                      </div>
                    ))}
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </TabsContent>

        {/* TAB 3: Human-in-the-loop Entity Resolution */}
        <TabsContent value="merges" className="space-y-5">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <GitMerge className="h-4 w-4 text-amber-500" />
                Propuestas pendientes de fusión ({pendingCount})
              </CardTitle>
            </CardHeader>
            <CardContent>
              {candidatesQuery.isLoading ? (
                <Skeleton className="h-24 w-full" />
              ) : pendingCount === 0 ? (
                <EmptyState
                  icon={<GitMerge className="h-5 w-5" />}
                  title="Sin duplicados ambiguos pendientes"
                  description="Cuando AEGIS detecte nombres corporativos similares (ej. filiales o abreviaturas ambiguas), aparecerán aquí para aprobación humana antes de fusionarlos en Neo4j."
                />
              ) : (
                <div className="space-y-3">
                  {candidatesQuery.data!.map((cand) => (
                    <div
                      key={cand.id}
                      className="flex flex-col gap-3 rounded-xl border border-amber-200/80 bg-amber-50/30 p-4 sm:flex-row sm:items-center sm:justify-between dark:border-amber-500/30 dark:bg-amber-950/15"
                    >
                      <div className="space-y-1 text-xs">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-bold text-slate-900 dark:text-slate-100">
                            {cand.source_name}
                          </span>
                          <span className="text-slate-400">→ fusionar en →</span>
                          <span className="font-bold text-indigo-700 dark:text-indigo-300">
                            {cand.target_name}
                          </span>
                          <Badge variant="outline">{cand.entity_type}</Badge>
                        </div>
                        <p className="text-[11px] text-slate-600 dark:text-slate-400">
                          Similitud: <strong>{formatPercent(cand.similarity_score)}</strong> •{" "}
                          {cand.match_reason}
                        </p>
                      </div>

                      {canWrite && (
                        <div className="flex items-center gap-2 shrink-0">
                          <Button
                            size="sm"
                            variant="outline"
                            loading={rejectMut.isPending}
                            onClick={() => rejectMut.mutate(cand.id)}
                          >
                            <X className="h-3.5 w-3.5" />
                            Mantener separadas
                          </Button>
                          <Button
                            size="sm"
                            loading={approveMut.isPending}
                            onClick={() => approveMut.mutate(cand.id)}
                          >
                            <Check className="h-3.5 w-3.5" />
                            Aprobar fusión
                          </Button>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Historial auditable de fusiones ({historyQuery.data?.length ?? 0})</CardTitle>
            </CardHeader>
            <CardContent>
              {!historyQuery.data || historyQuery.data.length === 0 ? (
                <p className="text-xs text-slate-500">No se han realizado fusiones todavía.</p>
              ) : (
                <div className="divide-y divide-slate-100 text-xs dark:divide-slate-800">
                  {historyQuery.data.map((h) => (
                    <div key={h.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                      <div>
                        <span className="font-semibold text-slate-800 dark:text-slate-200">
                          {String(h.source_snapshot_json?.source_name || h.source_entity_neo4j_id)}
                        </span>
                        <span className="mx-2 text-slate-400">[:MERGED_INTO]→</span>
                        <span className="font-semibold text-indigo-600 dark:text-indigo-400">
                          {String(h.source_snapshot_json?.target_name || h.target_entity_neo4j_id)}
                        </span>
                        <p className="mt-0.5 text-[11px] text-slate-500">
                          {h.relinked_claims_count} relaciones y {h.relinked_mentions_count} menciones reasignadas • Modo: {h.merge_mode}
                        </p>
                      </div>
                      <span className="text-[11px] text-slate-400">{formatDateTime(h.merged_at)}</span>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  );
}
