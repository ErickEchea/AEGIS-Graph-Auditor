import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Download,
  FileBarChart2,
  FilePlus2,
  Loader2,
  RefreshCw,
} from "lucide-react";
import { graphragApi, projectsApi, reportsApi } from "@/services/endpoints";
import { useAuthStore } from "@/stores/authStore";
import { useUIStore } from "@/stores/uiStore";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input, Label, Select } from "@/components/ui/input";
import { EmptyState, Skeleton } from "@/components/ui/skeleton";
import { formatBytes, formatDateTime } from "@/utils/format";
import type { ReportOut, ReportStatus } from "@/types/api";

const REPORT_STATUS_META: Record<
  ReportStatus,
  { label: string; variant: "neutral" | "info" | "success" | "danger" }
> = {
  queued: { label: "En cola", variant: "neutral" },
  generating: { label: "Generando PDF...", variant: "info" },
  completed: { label: "Listo para descarga", variant: "success" },
  failed: { label: "Error", variant: "danger" },
};

export function ReportsPage() {
  const workspaceId = useAuthStore((s) => s.activeWorkspaceId);
  const canWrite = useAuthStore((s) => s.hasMinRole("analyst"));
  const pushToast = useUIStore((s) => s.pushToast);
  const queryClient = useQueryClient();

  const [title, setTitle] = useState("Informe Ejecutivo de Auditoría Documental");
  const [reportType, setReportType] = useState<
    "executive_audit" | "project_dossier" | "inconsistencies_brief"
  >("executive_audit");
  const [projectId, setProjectId] = useState("");
  const [includeFindings, setIncludeFindings] = useState(true);
  const [includeTimeline, setIncludeTimeline] = useState(true);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);

  const projectsQuery = useQuery({
    queryKey: ["projects-select", workspaceId],
    enabled: Boolean(workspaceId),
    queryFn: () => projectsApi.list(workspaceId!, { page: 1, page_size: 100 }),
  });

  const reportsQuery = useQuery({
    queryKey: ["pdf-reports", workspaceId],
    enabled: Boolean(workspaceId),
    queryFn: () => reportsApi.list(workspaceId!),
    refetchInterval: (q) => {
      const list = q.state.data ?? [];
      return list.some((r) => r.status === "queued" || r.status === "generating") ? 2500 : false;
    },
  });

  const sessionsQuery = useQuery({
    queryKey: ["query-sessions", workspaceId],
    enabled: Boolean(workspaceId),
    queryFn: () => graphragApi.listSessions(workspaceId!),
  });

  const createMut = useMutation({
    mutationFn: () =>
      reportsApi.request({
        workspace_id: workspaceId!,
        project_id: projectId || null,
        title: title.trim() || "Informe de Auditoría",
        report_type: reportType,
        include_findings: includeFindings,
        include_timeline: includeTimeline,
      }),
    onSuccess: (rep) => {
      queryClient.invalidateQueries({ queryKey: ["pdf-reports", workspaceId] });
      pushToast({
        variant: "success",
        title: "Generación de PDF encolada",
        description: `«${rep.title}» está siendo generado por el worker de informes.`,
      });
    },
    onError: (err) =>
      pushToast({ variant: "error", title: "Error al solicitar PDF", description: (err as Error).message }),
  });

  const handleDownloadPdf = async (rep: ReportOut) => {
    setDownloadingId(rep.id);
    try {
      const { buffer } = await reportsApi.downloadPdf(rep.id);
      const blob = new Blob([buffer], { type: "application/pdf" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${rep.title.replace(/[^\w\- ]+/g, "").slice(0, 60) || "aegis_report"}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      pushToast({ variant: "error", title: "Error al descargar PDF", description: (err as Error).message });
    } finally {
      setDownloadingId(null);
    }
  };

  const exportSessionJson = async (sessionId: string, sessTitle: string) => {
    try {
      const runs = await graphragApi.sessionRuns(sessionId);
      const blob = new Blob([JSON.stringify({ session_id: sessionId, title: sessTitle, runs }, null, 2)], {
        type: "application/json",
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `aegis-auditoria-${sessionId.slice(0, 8)}.json`;
      a.click();
      URL.revokeObjectURL(url);
      pushToast({ variant: "success", title: "Evidencia de sesión exportada en JSON" });
    } catch (err) {
      pushToast({ variant: "error", title: "Error al exportar", description: (err as Error).message });
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-slate-50">
          Informes Ejecutivos PDF y Exportación
        </h1>
        <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
          Generación asíncrona de informes PDF empresariales con ReportLab: resumen ejecutivo, entidades, relaciones, inconsistencias, línea temporal, evidencias verificables y aviso de limitaciones.
        </p>
      </div>

      {/* Request New PDF Report */}
      {canWrite && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <FilePlus2 className="h-4 w-4 text-indigo-500" />
              Generar nuevo informe PDF de auditoría
            </CardTitle>
            <CardDescription>
              Procesado en segundo plano por Celery (`queue=reports`) con huella SHA-256 verificable.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
              <div className="space-y-1.5">
                <Label>Título del informe</Label>
                <Input value={title} onChange={(e) => setTitle(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label>Tipo de informe</Label>
                <Select
                  value={reportType}
                  onChange={(e) =>
                    setReportType(
                      e.target.value as "executive_audit" | "project_dossier" | "inconsistencies_brief"
                    )
                  }
                >
                  <option value="executive_audit">Auditoría ejecutiva completa</option>
                  <option value="project_dossier">Expediente de proyecto</option>
                  <option value="inconsistencies_brief">Resumen de inconsistencias</option>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label>Ámbito de proyecto</Label>
                <Select value={projectId} onChange={(e) => setProjectId(e.target.value)}>
                  <option value="">Todo el espacio de trabajo</option>
                  {(projectsQuery.data?.items ?? []).map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.code} — {p.name}
                    </option>
                  ))}
                </Select>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-5 text-xs text-slate-600 dark:text-slate-300">
                <label className="inline-flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={includeFindings}
                    onChange={(e) => setIncludeFindings(e.target.checked)}
                    className="rounded border-slate-300 text-indigo-600"
                  />
                  Incluir hallazgos e inconsistencias
                </label>
                <label className="inline-flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={includeTimeline}
                    onChange={(e) => setIncludeTimeline(e.target.checked)}
                    className="rounded border-slate-300 text-indigo-600"
                  />
                  Incluir línea temporal de vigencias
                </label>
              </div>

              <Button
                size="sm"
                disabled={!title.trim()}
                loading={createMut.isPending}
                onClick={() => createMut.mutate()}
              >
                <FileBarChart2 className="h-4 w-4" />
                Generar informe PDF
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Generated PDF Reports List */}
      <Card>
        <CardHeader className="flex-row items-center justify-between">
          <div>
            <CardTitle>Informes PDF generados ({reportsQuery.data?.length ?? 0})</CardTitle>
            <CardDescription>Almacenados en volumen aislado del servidor web</CardDescription>
          </div>
          <Button size="sm" variant="ghost" onClick={() => reportsQuery.refetch()}>
            <RefreshCw className="h-3.5 w-3.5" />
            Actualizar
          </Button>
        </CardHeader>
        <CardContent>
          {reportsQuery.isLoading ? (
            <Skeleton className="h-24 w-full" />
          ) : !reportsQuery.data || reportsQuery.data.length === 0 ? (
            <EmptyState
              icon={<FileBarChart2 className="h-6 w-6" />}
              title="Sin informes PDF todavía"
              description="Solicita tu primer informe PDF arriba para compilar el expediente verificable de tu espacio."
            />
          ) : (
            <div className="divide-y divide-slate-100 text-xs dark:divide-slate-800">
              {reportsQuery.data.map((rep) => {
                const st = REPORT_STATUS_META[rep.status];
                const isRunning = rep.status === "queued" || rep.status === "generating";
                return (
                  <div
                    key={rep.id}
                    className="flex flex-col gap-2 py-3.5 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold text-slate-900 dark:text-slate-100">
                          {rep.title}
                        </span>
                        <Badge variant={st.variant}>
                          {isRunning && <Loader2 className="h-3 w-3 animate-spin" />}
                          {st.label}
                        </Badge>
                        <Badge variant="outline">{rep.report_type}</Badge>
                      </div>
                      <p className="text-[11px] text-slate-500">
                        Solicitado {formatDateTime(rep.created_at)}
                        {rep.file_size_bytes ? ` • ${formatBytes(rep.file_size_bytes)}` : ""}
                        {rep.sha256_hash ? ` • SHA-256: ${rep.sha256_hash.slice(0, 14)}…` : ""}
                      </p>
                    </div>
                    <Button
                      size="sm"
                      variant={rep.status === "completed" ? "default" : "outline"}
                      disabled={rep.status !== "completed"}
                      loading={downloadingId === rep.id}
                      onClick={() => handleDownloadPdf(rep)}
                    >
                      <Download className="h-3.5 w-3.5" />
                      Descargar PDF
                    </Button>
                  </div>
                );
              })}
            </div>
          )}
        </CardContent>
      </Card>

      {/* GraphRAG Session JSON Snapshots */}
      {sessionsQuery.data && sessionsQuery.data.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>Exportación JSON de sesiones GraphRAG ({sessionsQuery.data.length})</CardTitle>
          </CardHeader>
          <CardContent className="divide-y divide-slate-100 text-xs dark:divide-slate-800">
            {sessionsQuery.data.map((sess) => (
              <div key={sess.id} className="flex items-center justify-between gap-2 py-3">
                <div className="min-w-0">
                  <p className="truncate font-semibold text-slate-800 dark:text-slate-100">
                    {sess.title}
                  </p>
                  <p className="text-[11px] text-slate-500">
                    {sess.runs_count} consulta(s) • {formatDateTime(sess.updated_at)}
                  </p>
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => exportSessionJson(sess.id, sess.title)}
                >
                  <Download className="h-3.5 w-3.5" />
                  Exportar JSON
                </Button>
              </div>
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
