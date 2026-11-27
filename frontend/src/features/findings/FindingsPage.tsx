import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CalendarClock,
  CheckCircle2,
  ExternalLink,
  Network,
  Radar,
  ShieldAlert,
  Sparkles,
  XCircle,
} from "lucide-react";
import { findingsApi, graphApi, projectsApi } from "@/services/endpoints";
import { useAuthStore } from "@/stores/authStore";
import { useUIStore } from "@/stores/uiStore";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Select } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/skeleton";
import { formatDateTime, formatPercent, getEntityColor } from "@/utils/format";
import type { FindingSeverity, FindingStatus, FindingType } from "@/types/api";

const FINDING_TYPE_LABEL: Record<FindingType, string> = {
  clause_similarity: "Similitud de cláusulas",
  inconsistency: "Inconsistencia",
  hidden_relationship: "Relación oculta",
  temporal_conflict: "Conflicto temporal",
};

const SEVERITY_VARIANT: Record<FindingSeverity, "neutral" | "info" | "warning" | "danger"> = {
  info: "info",
  low: "neutral",
  medium: "warning",
  high: "danger",
  critical: "danger",
};

const STATUS_LABEL: Record<FindingStatus, string> = {
  open: "Abierto",
  reviewed: "Revisado",
  confirmed: "Confirmado",
  dismissed: "Descartado",
};

export function FindingsPage() {
  const workspaceId = useAuthStore((s) => s.activeWorkspaceId);
  const canWrite = useAuthStore((s) => s.hasMinRole("analyst"));
  const { openDocumentViewer, pushToast } = useUIStore();
  const queryClient = useQueryClient();

  const [projectId, setProjectId] = useState("");
  const [typeFilter, setTypeFilter] = useState<FindingType | "">("");
  const [statusFilter, setStatusFilter] = useState<FindingStatus | "">("");

  const projectsQuery = useQuery({
    queryKey: ["projects-select", workspaceId],
    enabled: Boolean(workspaceId),
    queryFn: () => projectsApi.list(workspaceId!, { page: 1, page_size: 100 }),
  });

  const findingsQuery = useQuery({
    queryKey: ["audit-findings", workspaceId, projectId, typeFilter, statusFilter],
    enabled: Boolean(workspaceId),
    queryFn: () =>
      findingsApi.list({
        workspace_id: workspaceId!,
        project_id: projectId || undefined,
        finding_type: typeFilter || undefined,
        status: statusFilter || undefined,
        page: 1,
        page_size: 40,
      }),
  });

  const timelineQuery = useQuery({
    queryKey: ["audit-timeline", workspaceId, projectId],
    enabled: Boolean(workspaceId),
    queryFn: () =>
      findingsApi.timeline({
        workspace_id: workspaceId!,
        project_id: projectId || undefined,
      }),
  });

  const entitiesQuery = useQuery({
    queryKey: ["cross-doc-entities", workspaceId],
    enabled: Boolean(workspaceId),
    queryFn: () => graphApi.listEntities({ workspace_id: workspaceId!, page: 1, page_size: 50 }),
  });

  const scanInconsistenciesMut = useMutation({
    mutationFn: () =>
      findingsApi.detectInconsistencies({
        workspace_id: workspaceId!,
        project_id: projectId || null,
        persist_findings: true,
      }),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["audit-findings", workspaceId] });
      pushToast({
        variant: res.total_detected > 0 ? "warning" : "success",
        title: `Escaneo de inconsistencias completado`,
        description:
          res.total_detected > 0
            ? `Se detectaron ${res.total_detected} discrepancia(s) respaldadas por evidencias contrapuestas.`
            : "No se detectaron contradicciones cuantitativas o de fechas entre documentos activos.",
      });
    },
    onError: (err) =>
      pushToast({ variant: "error", title: "Error en detector", description: (err as Error).message }),
  });

  const scanHiddenMut = useMutation({
    mutationFn: () =>
      findingsApi.detectHiddenRelationships({
        workspace_id: workspaceId!,
        project_id: projectId || null,
        persist_findings: true,
      }),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["audit-findings", workspaceId] });
      pushToast({
        variant: "success",
        title: "Escaneo de relaciones ocultas finalizado",
        description: `${res.total_detected} conexión(es) indirectas multi-documento identificadas en Neo4j.`,
      });
    },
    onError: (err) =>
      pushToast({ variant: "error", title: "Error en detector", description: (err as Error).message }),
  });

  const statusMut = useMutation({
    mutationFn: ({ id, status }: { id: string; status: FindingStatus }) =>
      findingsApi.updateStatus(id, status),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["audit-findings", workspaceId] });
      pushToast({ variant: "success", title: "Estado del hallazgo actualizado" });
    },
  });

  const sharedEntities = (entitiesQuery.data?.items ?? []).filter((e) => e.document_count >= 2);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-slate-50">
            Auditoría Inteligente, Hallazgos y Línea Temporal
          </h1>
          <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
            Detecta contradicciones entre documentos, relaciones ocultas en el grafo y cronologías de vigencias con evidencias verificables.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Select
            aria-label="Ámbito de proyecto"
            className="h-8 w-44 text-xs"
            value={projectId}
            onChange={(e) => setProjectId(e.target.value)}
          >
            <option value="">Todo el workspace</option>
            {(projectsQuery.data?.items ?? []).map((p) => (
              <option key={p.id} value={p.id}>
                {p.code} — {p.name}
              </option>
            ))}
          </Select>

          {canWrite && (
            <>
              <Button
                size="sm"
                variant="outline"
                loading={scanHiddenMut.isPending}
                onClick={() => scanHiddenMut.mutate()}
              >
                <Radar className="h-3.5 w-3.5 text-cyan-500" />
                Detectar relaciones ocultas
              </Button>
              <Button
                size="sm"
                loading={scanInconsistenciesMut.isPending}
                onClick={() => scanInconsistenciesMut.mutate()}
              >
                <ShieldAlert className="h-3.5 w-3.5" />
                Detectar inconsistencias
              </Button>
            </>
          )}
        </div>
      </div>

      <Tabs defaultValue="findings" className="space-y-4">
        <TabsList>
          <TabsTrigger value="findings">
            Hallazgos ({findingsQuery.data?.total ?? 0})
          </TabsTrigger>
          <TabsTrigger value="timeline">
            Línea temporal ({timelineQuery.data?.total_events ?? 0})
          </TabsTrigger>
          <TabsTrigger value="shared">
            Entidades multi-documento ({sharedEntities.length})
          </TabsTrigger>
        </TabsList>

        {/* TAB 1: Persisted Audit Findings */}
        <TabsContent value="findings" className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <Select
              aria-label="Tipo de hallazgo"
              className="h-8 w-52 text-xs"
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value as FindingType | "")}
            >
              <option value="">Todos los tipos</option>
              <option value="inconsistency">Inconsistencias</option>
              <option value="temporal_conflict">Conflictos temporales</option>
              <option value="hidden_relationship">Relaciones ocultas</option>
              <option value="clause_similarity">Similitud de cláusulas</option>
            </Select>
            <Select
              aria-label="Estado de revisión"
              className="h-8 w-44 text-xs"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as FindingStatus | "")}
            >
              <option value="">Todos los estados</option>
              <option value="open">Abiertos</option>
              <option value="reviewed">Revisados</option>
              <option value="confirmed">Confirmados</option>
              <option value="dismissed">Descartados</option>
            </Select>
          </div>

          {findingsQuery.isLoading ? (
            <div className="space-y-3">
              <Skeleton className="h-32 w-full" />
              <Skeleton className="h-32 w-full" />
            </div>
          ) : findingsQuery.isError ? (
            <ErrorState
              message={(findingsQuery.error as Error).message}
              onRetry={() => findingsQuery.refetch()}
            />
          ) : !findingsQuery.data || findingsQuery.data.items.length === 0 ? (
            <EmptyState
              icon={<Sparkles className="h-6 w-6" />}
              title="No hay hallazgos registrados"
              description="Ejecuta «Detectar inconsistencias», «Detectar relaciones ocultas» o compara cláusulas entre dos contratos para poblar el expediente de hallazgos."
            />
          ) : (
            <div className="space-y-3">
              {findingsQuery.data.items.map((f) => (
                <Card key={f.id}>
                  <CardContent className="space-y-3 p-4 text-xs">
                    <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge variant={SEVERITY_VARIANT[f.severity]}>
                            {f.severity.toUpperCase()}
                          </Badge>
                          <Badge variant="indigo">{FINDING_TYPE_LABEL[f.finding_type]}</Badge>
                          <Badge variant="outline">{STATUS_LABEL[f.status]}</Badge>
                          <span className="text-[11px] text-slate-400">
                            Confianza {formatPercent(f.confidence_score)} • {formatDateTime(f.created_at)}
                          </span>
                        </div>
                        <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100">
                          {f.title}
                        </h3>
                        <p className="leading-relaxed text-slate-600 dark:text-slate-300">
                          {f.summary}
                        </p>
                      </div>

                      {canWrite && (
                        <div className="flex shrink-0 items-center gap-1.5">
                          <Button
                            size="sm"
                            variant={f.status === "confirmed" ? "default" : "outline"}
                            className="h-7 text-[11px]"
                            onClick={() => statusMut.mutate({ id: f.id, status: "confirmed" })}
                          >
                            <CheckCircle2 className="h-3 w-3" />
                            Confirmar
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            className="h-7 text-[11px] text-slate-500"
                            onClick={() => statusMut.mutate({ id: f.id, status: "dismissed" })}
                          >
                            <XCircle className="h-3 w-3" />
                            Descartar
                          </Button>
                        </div>
                      )}
                    </div>

                    {/* Opposing / Supporting Verified Evidences */}
                    {f.evidences_json.length > 0 && (
                      <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
                        {f.evidences_json.map((ev, idx) => (
                          <div
                            key={`${f.id}-ev-${idx}`}
                            className="rounded-lg border border-slate-200 bg-slate-50/70 p-2.5 dark:border-slate-800 dark:bg-slate-950/60"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-semibold text-slate-800 dark:text-slate-200 truncate">
                                {ev.side ? `[Evidencia ${ev.side}] ` : ""}
                                {ev.filename}
                              </span>
                              <Button
                                size="sm"
                                variant="outline"
                                className="h-6 px-2 text-[10px] shrink-0"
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
                                <ExternalLink className="h-2.5 w-2.5" />
                                Pág. {ev.page_start}
                              </Button>
                            </div>
                            <p className="mt-1.5 italic text-[11px] text-slate-600 dark:text-slate-300">
                              “{ev.quote}”
                            </p>
                          </div>
                        ))}
                      </div>
                    )}
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </TabsContent>

        {/* TAB 2: Chronological Timeline */}
        <TabsContent value="timeline" className="space-y-4">
          {timelineQuery.isLoading ? (
            <Skeleton className="h-44 w-full" />
          ) : !timelineQuery.data || timelineQuery.data.events.length === 0 ? (
            <EmptyState
              icon={<CalendarClock className="h-6 w-6" />}
              title="Sin fechas cronológicas indexadas"
              description="Cuando proceses contratos o informes con fechas, hitos o vigencias aparecerán ordenados cronológicamente aquí."
            />
          ) : (
            <>
              {timelineQuery.data.temporal_anomalies.length > 0 && (
                <div className="rounded-xl border border-rose-200 bg-rose-50/70 p-4 text-xs text-rose-900 dark:border-rose-500/30 dark:bg-rose-950/30 dark:text-rose-200">
                  <div className="flex items-center gap-2 font-bold">
                    <AlertTriangle className="h-4 w-4" />
                    Anomalías temporales detectadas ({timelineQuery.data.temporal_anomalies.length})
                  </div>
                  <ul className="mt-2 list-disc space-y-1 pl-5">
                    {timelineQuery.data.temporal_anomalies.map((an, idx) => (
                      <li key={idx}>{String(an.description || an.title)}</li>
                    ))}
                  </ul>
                </div>
              )}

              <Card>
                <CardHeader>
                  <CardTitle>
                    Cronología verificada ({timelineQuery.data.earliest_date} →{" "}
                    {timelineQuery.data.latest_date})
                  </CardTitle>
                  <CardDescription>
                    Fechas de inicio, vencimientos y plazos extraídos de documentos activos
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <div className="relative space-y-4 border-l-2 border-indigo-200 pl-5 dark:border-indigo-500/40">
                    {timelineQuery.data.events.map((ev, idx) => (
                      <div
                        key={`${ev.date_iso}-${ev.document_id}-${idx}`}
                        className="relative rounded-xl border border-slate-200 bg-white p-3.5 text-xs dark:border-slate-800 dark:bg-slate-900"
                      >
                        <span className="absolute -left-[27px] top-4 h-3 w-3 rounded-full border-2 border-white bg-indigo-500 dark:border-slate-900" />
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <Badge variant="indigo" className="font-mono">
                              {ev.date_iso}
                            </Badge>
                            <Badge variant={ev.event_kind === "expiry_date" ? "warning" : "cyan"}>
                              {ev.event_kind === "expiry_date"
                                ? "Vencimiento"
                                : ev.event_kind === "effective_date"
                                  ? "Vigencia"
                                  : "Hito documental"}
                            </Badge>
                            <span className="font-semibold text-slate-900 dark:text-slate-100">
                              {ev.title}
                            </span>
                          </div>
                          <Button
                            size="sm"
                            variant="outline"
                            className="h-7 text-[11px]"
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
                            {ev.filename} (Pág. {ev.page_start})
                          </Button>
                        </div>
                        <p className="mt-2 italic text-[11px] text-slate-600 dark:text-slate-300">
                          “{ev.quote}”
                        </p>
                      </div>
                    ))}
                  </div>
                </CardContent>
              </Card>
            </>
          )}
        </TabsContent>

        {/* TAB 3: Shared Cross-Document Entities */}
        <TabsContent value="shared">
          <Card>
            <CardHeader>
              <CardTitle>Entidades presentes en múltiples documentos ({sharedEntities.length})</CardTitle>
            </CardHeader>
            <CardContent>
              {sharedEntities.length === 0 ? (
                <EmptyState
                  icon={<Network className="h-6 w-6" />}
                  title="Sin entidades compartidas todavía"
                  description="Las entidades que aparecen en 2 o más documentos aparecerán aquí."
                />
              ) : (
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
                  {sharedEntities.map((ent) => {
                    const c = getEntityColor(ent.entity_type);
                    return (
                      <div
                        key={ent.entity_id}
                        className="flex flex-col justify-between rounded-xl border border-slate-200 p-4 dark:border-slate-800"
                      >
                        <div>
                          <div className="flex items-center justify-between gap-2">
                            <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-slate-600 dark:text-slate-300">
                              <span className="h-2 w-2 rounded-full" style={{ backgroundColor: c.bg }} />
                              {c.label}
                            </span>
                            <Badge variant="cyan">{ent.document_count} documentos</Badge>
                          </div>
                          <p className="mt-2 text-sm font-bold text-slate-900 dark:text-slate-100">
                            {ent.canonical_name}
                          </p>
                        </div>
                        <div className="mt-3 flex gap-2">
                          <Button size="sm" variant="outline" className="flex-1 text-[11px]" asChild>
                            <Link to={`/graph?centerEntityId=${encodeURIComponent(ent.entity_id)}`}>
                              Ver en grafo
                            </Link>
                          </Button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  );
}
