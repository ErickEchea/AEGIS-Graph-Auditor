import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  Download,
  Eye,
  FilePlus2,
  FileText,
  History,
  RefreshCw,
  Search,
  Trash2,
  UploadCloud,
} from "lucide-react";
import { documentsApi, projectsApi } from "@/services/endpoints";
import { subscribeIngestionStream } from "@/services/apiClient";
import { useAuthStore } from "@/stores/authStore";
import { useUIStore } from "@/stores/uiStore";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input, Label, Select } from "@/components/ui/input";
import { ConfirmDialog, Dialog, DialogContent } from "@/components/ui/dialog";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/skeleton";
import { StatusBadge } from "@/components/shared/StatusBadge";
import {
  CLASSIFICATION_LABELS,
  formatBytes,
  formatDateTime,
  isActivePipelineStatus,
} from "@/utils/format";
import type {
  DocumentClassification,
  DocumentOut,
  PipelineStatus,
  SSEProgressEvent,
} from "@/types/api";

interface LiveJobState extends SSEProgressEvent {
  filename: string;
}

export function DocumentsPage() {
  const workspaceId = useAuthStore((s) => s.activeWorkspaceId);
  const canWrite = useAuthStore((s) => s.hasMinRole("analyst"));
  const { openDocumentViewer, pushToast } = useUIStore();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();

  const [projectFilter, setProjectFilter] = useState(searchParams.get("projectId") || "");
  const [statusFilter, setStatusFilter] = useState<PipelineStatus | "">("");
  const [classFilter, setClassFilter] = useState<DocumentClassification | "">("");
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState("created_at");
  const [sortOrder, setSortOrder] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(1);

  // Upload states
  const [uploadProjectId, setUploadProjectId] = useState(searchParams.get("projectId") || "");
  const [uploadClass, setUploadClass] = useState<DocumentClassification>("contract");
  const [dragActive, setDragActive] = useState(false);
  const [uploadPct, setUploadPct] = useState<number | null>(null);
  const [liveJobs, setLiveJobs] = useState<Record<string, LiveJobState>>({});
  const unsubMapRef = useRef<Record<string, () => void>>({});
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const versionInputRef = useRef<HTMLInputElement | null>(null);

  // Detail & delete modals
  const [detailDocId, setDetailDocId] = useState<string | null>(null);
  const [deletingDoc, setDeletingDoc] = useState<DocumentOut | null>(null);

  const projectsQuery = useQuery({
    queryKey: ["projects-select", workspaceId],
    enabled: Boolean(workspaceId),
    queryFn: () => projectsApi.list(workspaceId!, { page: 1, page_size: 100 }),
  });

  useEffect(() => {
    const list = projectsQuery.data?.items ?? [];
    if (!uploadProjectId && list.length > 0) {
      setUploadProjectId(list[0].id);
    }
  }, [projectsQuery.data, uploadProjectId]);

  const docsQuery = useQuery({
    queryKey: [
      "documents",
      workspaceId,
      projectFilter,
      statusFilter,
      classFilter,
      search,
      sortBy,
      sortOrder,
      page,
    ],
    enabled: Boolean(workspaceId),
    queryFn: () =>
      documentsApi.list(workspaceId!, {
        project_id: projectFilter || undefined,
        status: statusFilter || undefined,
        classification: classFilter || undefined,
        search: search.trim() || undefined,
        sort_by: sortBy,
        sort_order: sortOrder,
        page,
        page_size: 15,
      }),
    refetchInterval: (q) => {
      const items = q.state.data?.items ?? [];
      return items.some((d) => isActivePipelineStatus(d.status)) ? 6000 : false;
    },
  });

  const detailQuery = useQuery({
    queryKey: ["document-detail", detailDocId],
    enabled: Boolean(detailDocId),
    queryFn: () => documentsApi.detail(detailDocId!),
  });

  const jobsQuery = useQuery({
    queryKey: ["document-jobs", detailDocId],
    enabled: Boolean(detailDocId),
    queryFn: () => documentsApi.listJobs(detailDocId!),
  });

  const trackJobSSE = useCallback(
    (jobId: string, filename: string) => {
      unsubMapRef.current[jobId]?.();
      setLiveJobs((prev) => ({
        ...prev,
        [jobId]: {
          job_id: jobId,
          filename,
          status: "QUEUED",
          stage: "QUEUED",
          progress_pct: 5,
          message: "En cola para procesamiento...",
        },
      }));

      const unsub = subscribeIngestionStream(
        jobId,
        (ev) => {
          setLiveJobs((prev) => ({
            ...prev,
            [jobId]: { ...ev, filename },
          }));
          if (!isActivePipelineStatus(ev.status)) {
            queryClient.invalidateQueries({ queryKey: ["documents", workspaceId] });
            queryClient.invalidateQueries({ queryKey: ["dashboard-metrics", workspaceId] });
            if (ev.status === "COMPLETED") {
              pushToast({
                variant: "success",
                title: "Documento indexado en el grafo",
                description: filename,
              });
            } else if (ev.status === "FAILED") {
              pushToast({
                variant: "error",
                title: "Error en procesamiento",
                description: `${filename}: ${ev.message}`,
              });
            }
            unsubMapRef.current[jobId]?.();
            delete unsubMapRef.current[jobId];
          }
        },
        () => {
          // Stream closed or interrupted; polling fallback will continue refreshing table
        }
      );
      unsubMapRef.current[jobId] = unsub;
    },
    [pushToast, queryClient, workspaceId]
  );

  // Cleanup SSE streams on unmount
  useEffect(() => {
    const map = unsubMapRef.current;
    return () => {
      Object.values(map).forEach((fn) => fn());
    };
  }, []);

  const handleFilesSelected = async (fileList: FileList | File[]) => {
    const files = Array.from(fileList);
    if (files.length === 0) return;
    if (!uploadProjectId) {
      pushToast({
        variant: "warning",
        title: "Selecciona un proyecto",
        description: "Crea o elige un proyecto destino antes de cargar archivos.",
      });
      return;
    }

    setUploadPct(0);
    try {
      const res = await documentsApi.uploadBatch(uploadProjectId, files, uploadClass, setUploadPct);
      for (const item of res.uploaded) {
        if (item.is_duplicate) {
          pushToast({
            variant: "warning",
            title: "Archivo duplicado detectado (SHA-256)",
            description: `${item.original_filename} ya existe en este proyecto.`,
          });
        } else if (item.job_id) {
          trackJobSSE(item.job_id, item.original_filename);
        }
      }
      queryClient.invalidateQueries({ queryKey: ["documents", workspaceId] });
      queryClient.invalidateQueries({ queryKey: ["projects-select", workspaceId] });
      pushToast({
        variant: "success",
        title: `${res.total_received} archivo(s) recibidos`,
        description: "Procesamiento asíncrono iniciado con seguimiento en tiempo real.",
      });
    } catch (err) {
      pushToast({
        variant: "error",
        title: "Error al subir documentos",
        description: (err as Error).message,
      });
    } finally {
      setUploadPct(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const reprocessMut = useMutation({
    mutationFn: (doc: DocumentOut) => documentsApi.reprocess(doc.id),
    onSuccess: (job, doc) => {
      trackJobSSE(job.id, doc.original_filename);
      queryClient.invalidateQueries({ queryKey: ["documents", workspaceId] });
      pushToast({ variant: "default", title: "Reprocesamiento iniciado", description: doc.original_filename });
    },
    onError: (err) =>
      pushToast({ variant: "error", title: "Error al reprocesar", description: (err as Error).message }),
  });

  const deleteMut = useMutation({
    mutationFn: (id: string) => documentsApi.remove(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["documents", workspaceId] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-metrics", workspaceId] });
      pushToast({ variant: "success", title: "Documento eliminado y purgado del grafo" });
      setDeletingDoc(null);
      if (detailDocId === deletingDoc?.id) setDetailDocId(null);
    },
    onError: (err) =>
      pushToast({ variant: "error", title: "Error al eliminar", description: (err as Error).message }),
  });

  const handleUploadNewVersion = async (file: File) => {
    if (!detailDocId || !detailQuery.data) return;
    try {
      const res = await documentsApi.uploadNewVersion(detailDocId, file);
      if (res.job_id) {
        trackJobSSE(res.job_id, `${detailQuery.data.original_filename} (nueva versión)`);
      }
      queryClient.invalidateQueries({ queryKey: ["document-detail", detailDocId] });
      queryClient.invalidateQueries({ queryKey: ["documents", workspaceId] });
      pushToast({ variant: "success", title: "Nueva versión cargada", description: "Reindexando grafo..." });
    } catch (err) {
      pushToast({ variant: "error", title: "Error al subir versión", description: (err as Error).message });
    }
  };

  const handleDownload = async (doc: DocumentOut) => {
    try {
      const { buffer, contentType } = await documentsApi.downloadBinary(doc.id, doc.current_version_id);
      const blob = new Blob([buffer], { type: contentType });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = doc.original_filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      pushToast({ variant: "error", title: "Error al descargar", description: (err as Error).message });
    }
  };

  const projectNames = new Map((projectsQuery.data?.items ?? []).map((p) => [p.id, `${p.code} — ${p.name}`]));
  const liveJobList = Object.values(liveJobs);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-slate-50">
          Gestión Documental e Ingesta
        </h1>
        <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
          Carga PDF, DOCX, TXT o Markdown, controla versiones y supervisa el pipeline GraphRAG de 10 fases en vivo.
        </p>
      </div>

      {/* Multi-file Drag & Drop Upload Zone */}
      {canWrite && (
        <Card>
          <CardContent className="p-5">
            <div className="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              <div className="space-y-1">
                <Label>Proyecto destino</Label>
                <Select
                  value={uploadProjectId}
                  onChange={(e) => setUploadProjectId(e.target.value)}
                >
                  {(projectsQuery.data?.items ?? []).length === 0 ? (
                    <option value="">Crea primero un proyecto en Proyectos</option>
                  ) : (
                    (projectsQuery.data?.items ?? []).map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.code} — {p.name}
                      </option>
                    ))
                  )}
                </Select>
              </div>

              <div className="space-y-1">
                <Label>Clasificación documental</Label>
                <Select
                  value={uploadClass}
                  onChange={(e) => setUploadClass(e.target.value as DocumentClassification)}
                >
                  {Object.entries(CLASSIFICATION_LABELS).map(([val, lbl]) => (
                    <option key={val} value={val}>
                      {lbl}
                    </option>
                  ))}
                </Select>
              </div>
            </div>

            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                handleFilesSelected(e.dataTransfer.files);
              }}
              className={`flex flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-7 text-center transition-colors ${
                dragActive
                  ? "border-indigo-500 bg-indigo-50/60 dark:bg-indigo-950/30"
                  : "border-slate-200 bg-slate-50/50 hover:border-indigo-400/70 dark:border-slate-800 dark:bg-slate-950/40"
              }`}
            >
              <UploadCloud className="h-8 w-8 text-indigo-500" />
              <p className="mt-2 text-sm font-medium text-slate-800 dark:text-slate-100">
                Arrastra y suelta tus documentos aquí o selecciona múltiples archivos
              </p>
              <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                Formatos verificados por firma binaria: PDF, DOCX, TXT, MD • Deduplicación SHA-256 automática
              </p>
              <input
                ref={fileInputRef}
                type="file"
                multiple
                accept=".pdf,.docx,.txt,.md"
                className="hidden"
                onChange={(e) => e.target.files && handleFilesSelected(e.target.files)}
              />
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="mt-3"
                disabled={!uploadProjectId || uploadPct !== null}
                onClick={() => fileInputRef.current?.click()}
              >
                <FilePlus2 className="h-3.5 w-3.5" />
                Seleccionar archivos
              </Button>

              {uploadPct !== null && (
                <div className="mt-4 w-full max-w-md space-y-1">
                  <div className="flex justify-between text-[11px] font-medium text-indigo-600 dark:text-indigo-400">
                    <span>Subiendo archivos al almacenamiento aislado...</span>
                    <span>{uploadPct}%</span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-slate-800">
                    <div
                      className="h-full bg-indigo-600 transition-all"
                      style={{ width: `${uploadPct}%` }}
                    />
                  </div>
                </div>
              )}
            </div>

            {/* Live SSE Progress Strip */}
            {liveJobList.length > 0 && (
              <div className="mt-4 space-y-2">
                <div className="flex items-center justify-between">
                  <p className="text-xs font-semibold text-slate-700 dark:text-slate-300">
                    Seguimiento en tiempo real (SSE)
                  </p>
                  <button
                    type="button"
                    onClick={() => setLiveJobs({})}
                    className="text-[11px] text-slate-400 hover:text-slate-600 cursor-pointer"
                  >
                    Limpiar lista
                  </button>
                </div>
                <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
                  {liveJobList.map((job) => (
                    <div
                      key={job.job_id}
                      className="rounded-lg border border-slate-200 bg-white p-3 dark:border-slate-800 dark:bg-slate-900"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate text-xs font-medium text-slate-800 dark:text-slate-100">
                          {job.filename}
                        </span>
                        <StatusBadge status={job.status} progressPct={job.progress_pct} />
                      </div>
                      <p className="mt-1 truncate text-[11px] text-slate-500">{job.message}</p>
                      <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
                        <div
                          className={`h-full transition-all duration-300 ${
                            job.status === "FAILED"
                              ? "bg-rose-500"
                              : job.status === "COMPLETED"
                                ? "bg-emerald-500"
                                : "bg-indigo-500"
                          }`}
                          style={{ width: `${Math.min(100, Math.max(4, job.progress_pct))}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* Filters & Sorting Bar */}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-12">
        <div className="relative md:col-span-4">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <Input
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Buscar documento por nombre..."
            className="pl-9"
          />
        </div>
        <Select
          aria-label="Filtrar por proyecto"
          className="md:col-span-3"
          value={projectFilter}
          onChange={(e) => {
            const val = e.target.value;
            setProjectFilter(val);
            setPage(1);
            if (val) setSearchParams({ projectId: val });
            else setSearchParams({});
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
          aria-label="Filtrar por estado"
          className="md:col-span-2"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value as PipelineStatus | "");
            setPage(1);
          }}
        >
          <option value="">Todos los estados</option>
          <option value="COMPLETED">Procesado</option>
          <option value="QUEUED">En cola</option>
          <option value="PARTIAL">Parcial</option>
          <option value="FAILED">Error</option>
        </Select>
        <Select
          aria-label="Filtrar por tipo"
          className="md:col-span-2"
          value={classFilter}
          onChange={(e) => {
            setClassFilter(e.target.value as DocumentClassification | "");
            setPage(1);
          }}
        >
          <option value="">Toda clasificación</option>
          {Object.entries(CLASSIFICATION_LABELS).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </Select>
        <Select
          aria-label="Ordenar por"
          className="md:col-span-1"
          value={`${sortBy}:${sortOrder}`}
          onChange={(e) => {
            const [col, dir] = e.target.value.split(":");
            setSortBy(col);
            setSortOrder(dir as "asc" | "desc");
          }}
        >
          <option value="created_at:desc">Recientes</option>
          <option value="created_at:asc">Antiguos</option>
          <option value="original_filename:asc">A-Z</option>
        </Select>
      </div>

      {/* Documents Table */}
      <Card>
        <CardHeader className="flex-row items-center justify-between">
          <CardTitle>Repositorio documental ({docsQuery.data?.total ?? 0})</CardTitle>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => docsQuery.refetch()}
            disabled={docsQuery.isFetching}
          >
            <RefreshCw className={`h-3.5 w-3.5 ${docsQuery.isFetching ? "animate-spin" : ""}`} />
            Actualizar
          </Button>
        </CardHeader>
        <CardContent className="p-0">
          {docsQuery.isLoading ? (
            <div className="space-y-3 p-5">
              {Array.from({ length: 5 }).map((_, i) => (
                <Skeleton key={i} className="h-12 w-full" />
              ))}
            </div>
          ) : docsQuery.isError ? (
            <div className="p-5">
              <ErrorState
                message={(docsQuery.error as Error).message}
                onRetry={() => docsQuery.refetch()}
              />
            </div>
          ) : !docsQuery.data || docsQuery.data.items.length === 0 ? (
            <div className="p-6">
              <EmptyState
                icon={<FileText className="h-6 w-6" />}
                title="No se encontraron documentos"
                description="Carga tus contratos o informes en el panel superior para iniciar la construcción del grafo."
              />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-100 bg-slate-50/70 text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:border-slate-800 dark:bg-slate-950/60 dark:text-slate-400">
                    <th className="px-5 py-3">Documento</th>
                    <th className="px-4 py-3">Proyecto</th>
                    <th className="px-4 py-3">Clasificación</th>
                    <th className="px-4 py-3">Estado</th>
                    <th className="px-4 py-3">Versión / Tamaño</th>
                    <th className="px-4 py-3">Fecha</th>
                    <th className="px-5 py-3 text-right">Acciones</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80">
                  {docsQuery.data.items.map((doc) => (
                    <tr
                      key={doc.id}
                      className="transition-colors hover:bg-slate-50/70 dark:hover:bg-slate-800/40"
                    >
                      <td className="px-5 py-3.5">
                        <button
                          type="button"
                          onClick={() =>
                            openDocumentViewer({
                              documentId: doc.id,
                              versionId: doc.current_version_id,
                              filename: doc.original_filename,
                              initialPage: 1,
                            })
                          }
                          className="flex items-center gap-2 text-left font-medium text-slate-900 hover:text-indigo-600 dark:text-slate-100 dark:hover:text-indigo-400 cursor-pointer"
                        >
                          <FileText className="h-4 w-4 shrink-0 text-indigo-500" />
                          <span className="max-w-[240px] truncate">{doc.original_filename}</span>
                        </button>
                      </td>
                      <td className="px-4 py-3.5 text-slate-600 dark:text-slate-300">
                        <span className="max-w-[160px] truncate block">
                          {projectNames.get(doc.project_id) || "Proyecto"}
                        </span>
                      </td>
                      <td className="px-4 py-3.5">
                        <Badge variant="outline">
                          {CLASSIFICATION_LABELS[doc.classification] ?? doc.classification}
                        </Badge>
                      </td>
                      <td className="px-4 py-3.5">
                        <StatusBadge status={doc.status} />
                      </td>
                      <td className="px-4 py-3.5 text-slate-600 dark:text-slate-400">
                        v{doc.version_number} • {formatBytes(doc.file_size_bytes)}
                        {doc.page_count ? ` • ${doc.page_count} pág.` : ""}
                      </td>
                      <td className="px-4 py-3.5 text-slate-500 dark:text-slate-400">
                        {formatDateTime(doc.created_at)}
                      </td>
                      <td className="px-5 py-3.5">
                        <div className="flex items-center justify-end gap-1">
                          <Button
                            size="icon"
                            variant="ghost"
                            className="h-7 w-7"
                            title="Vista previa"
                            onClick={() =>
                              openDocumentViewer({
                                documentId: doc.id,
                                versionId: doc.current_version_id,
                                filename: doc.original_filename,
                                initialPage: 1,
                              })
                            }
                          >
                            <Eye className="h-3.5 w-3.5" />
                          </Button>
                          <Button
                            size="icon"
                            variant="ghost"
                            className="h-7 w-7"
                            title="Versiones e historial"
                            onClick={() => setDetailDocId(doc.id)}
                          >
                            <History className="h-3.5 w-3.5" />
                          </Button>
                          <Button
                            size="icon"
                            variant="ghost"
                            className="h-7 w-7"
                            title="Descargar original"
                            onClick={() => handleDownload(doc)}
                          >
                            <Download className="h-3.5 w-3.5" />
                          </Button>
                          {canWrite && (
                            <>
                              <Button
                                size="icon"
                                variant="ghost"
                                className="h-7 w-7"
                                title="Reprocesar pipeline"
                                onClick={() => reprocessMut.mutate(doc)}
                              >
                                <RefreshCw className="h-3.5 w-3.5" />
                              </Button>
                              <Button
                                size="icon"
                                variant="ghost"
                                className="h-7 w-7 text-rose-500 hover:bg-rose-50 hover:text-rose-600 dark:hover:bg-rose-950/40"
                                title="Eliminar documento"
                                onClick={() => setDeletingDoc(doc)}
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </Button>
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {docsQuery.data && docsQuery.data.total_pages > 1 && (
            <div className="flex items-center justify-between border-t border-slate-100 px-5 py-3 text-xs text-slate-500 dark:border-slate-800">
              <span>
                Página {docsQuery.data.page} de {docsQuery.data.total_pages}
              </span>
              <div className="flex gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => p - 1)}
                >
                  Anterior
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={page >= docsQuery.data.total_pages}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Siguiente
                </Button>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Document Detail & Versions Modal */}
      <Dialog open={Boolean(detailDocId)} onOpenChange={(o) => !o && setDetailDocId(null)}>
        <DialogContent
          size="lg"
          title={detailQuery.data?.original_filename || "Detalle documental"}
          description="Control de versiones, trazabilidad criptográfica SHA-256 e historial de jobs"
        >
          <div className="max-h-[75vh] space-y-5 overflow-y-auto p-6 text-xs">
            {detailQuery.isLoading ? (
              <Skeleton className="h-32 w-full" />
            ) : detailQuery.data ? (
              <>
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-slate-50/70 p-3.5 dark:border-slate-800 dark:bg-slate-950/60">
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <StatusBadge status={detailQuery.data.status} />
                      <Badge variant="outline">
                        {CLASSIFICATION_LABELS[detailQuery.data.classification]}
                      </Badge>
                    </div>
                    <p className="font-mono text-[11px] text-slate-500">
                      SHA-256: {detailQuery.data.sha256_hash.slice(0, 24)}…
                    </p>
                  </div>

                  {canWrite && (
                    <div>
                      <input
                        ref={versionInputRef}
                        type="file"
                        accept=".pdf,.docx,.txt,.md"
                        className="hidden"
                        onChange={(e) => {
                          const f = e.target.files?.[0];
                          if (f) handleUploadNewVersion(f);
                          e.target.value = "";
                        }}
                      />
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => versionInputRef.current?.click()}
                      >
                        <FilePlus2 className="h-3.5 w-3.5" />
                        Subir nueva versión
                      </Button>
                    </div>
                  )}
                </div>

                {/* Versions List */}
                <div className="space-y-2">
                  <h4 className="font-semibold text-slate-800 dark:text-slate-200">
                    Versiones registradas ({detailQuery.data.versions.length})
                  </h4>
                  <div className="space-y-2">
                    {detailQuery.data.versions.map((v) => (
                      <div
                        key={v.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 p-3 dark:border-slate-800"
                      >
                        <div>
                          <div className="flex items-center gap-2">
                            <span className="font-semibold text-slate-900 dark:text-slate-100">
                              Versión v{v.version_number}
                            </span>
                            {v.id === detailQuery.data?.current_version_id && (
                              <Badge variant="indigo">Actual</Badge>
                            )}
                            <StatusBadge status={v.status} />
                          </div>
                          <p className="mt-1 text-[11px] text-slate-500">
                            {formatBytes(v.file_size_bytes)} • {v.page_count ?? 0} pág. •{" "}
                            {v.chunk_count} fragmentos • {v.entity_count} entidades •{" "}
                            {v.claim_count} relaciones
                          </p>
                          {v.embedding_model && (
                            <p className="mt-0.5 font-mono text-[10px] text-slate-400">
                              LLM: {v.extraction_model || "—"} | Embeddings: {v.embedding_model} ({v.embedding_dim}d)
                            </p>
                          )}
                        </div>
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() =>
                            openDocumentViewer({
                              documentId: detailQuery.data!.id,
                              versionId: v.id,
                              filename: `${detailQuery.data!.original_filename} (v${v.version_number})`,
                              initialPage: 1,
                            })
                          }
                        >
                          <Eye className="h-3.5 w-3.5" />
                          Abrir
                        </Button>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Jobs Audit Timeline */}
                {jobsQuery.data && jobsQuery.data.length > 0 && (
                  <div className="space-y-2">
                    <h4 className="font-semibold text-slate-800 dark:text-slate-200">
                      Historial de procesamiento
                    </h4>
                    {jobsQuery.data.slice(0, 3).map((job) => (
                      <div
                        key={job.id}
                        className="rounded-lg border border-slate-200 p-3 dark:border-slate-800"
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-mono text-[11px] text-slate-600 dark:text-slate-300">
                            Job {job.id.slice(0, 8)} • Etapa: {job.current_stage} ({job.progress_pct}%)
                          </span>
                          <StatusBadge status={job.status} />
                        </div>
                        {job.error_message && (
                          <p className="mt-1.5 text-[11px] text-rose-600 dark:text-rose-400">
                            {job.error_message}
                          </p>
                        )}
                        {job.events.length > 0 && (
                          <div className="mt-2 space-y-1 border-l-2 border-slate-200 pl-3 dark:border-slate-700">
                            {job.events.slice(-6).map((ev) => (
                              <div key={ev.id} className="flex items-center gap-2 text-[11px]">
                                <CheckCircle2 className="h-3 w-3 shrink-0 text-emerald-500" />
                                <span className="font-mono text-[10px] text-slate-500">
                                  {ev.stage}
                                </span>
                                <span className="text-slate-700 dark:text-slate-300">
                                  {ev.message}
                                </span>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </>
            ) : null}
          </div>
        </DialogContent>
      </Dialog>

      {/* Delete Confirmation */}
      <ConfirmDialog
        open={Boolean(deletingDoc)}
        onOpenChange={(o) => !o && setDeletingDoc(null)}
        title="Eliminar documento del espacio de trabajo"
        description={`Se marcará como eliminado "${deletingDoc?.original_filename}" y sus fragmentos/evidencias se purgarán de los índices activos de Neo4j.`}
        confirmLabel="Eliminar y purgar"
        loading={deleteMut.isPending}
        onConfirm={() => {
          if (deletingDoc) deleteMut.mutate(deletingDoc.id);
        }}
      />
    </div>
  );
}
