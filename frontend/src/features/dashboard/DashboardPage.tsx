import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  ArrowUpRight,
  Bot,
  FileCheck2,
  FolderKanban,
  GitBranch,
  MessageSquareText,
  Network,
  Sparkles,
  Upload,
  Waypoints,
} from "lucide-react";
import { adminApi } from "@/services/endpoints";
import { useAuthStore } from "@/stores/authStore";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/skeleton";
import { formatDateTime, getEntityColor } from "@/utils/format";

export function DashboardPage() {
  const workspaceId = useAuthStore((s) => s.activeWorkspaceId);
  const workspace = useAuthStore((s) => s.getActiveWorkspace());
  const canWrite = useAuthStore((s) => s.hasMinRole("analyst"));

  const metricsQuery = useQuery({
    queryKey: ["dashboard-metrics", workspaceId],
    enabled: Boolean(workspaceId),
    queryFn: () => adminApi.dashboardMetrics(workspaceId!),
    refetchInterval: 30_000,
  });

  if (!workspaceId) {
    return (
      <EmptyState
        title="Sin espacio de trabajo activo"
        description="Selecciona o crea un espacio de trabajo para visualizar métricas en vivo."
      />
    );
  }

  if (metricsQuery.isLoading) {
    return (
      <div className="space-y-6">
        <Skeleton className="h-12 w-72" />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-28 w-full" />
          ))}
        </div>
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <Skeleton className="h-72 w-full" />
          <Skeleton className="h-72 w-full" />
        </div>
      </div>
    );
  }

  if (metricsQuery.isError) {
    return (
      <ErrorState
        message={(metricsQuery.error as Error).message}
        onRetry={() => metricsQuery.refetch()}
      />
    );
  }

  const m = metricsQuery.data!;
  const entityChartData = Object.entries(m.entity_distribution)
    .map(([type, count]) => ({
      type,
      label: getEntityColor(type).label,
      color: getEntityColor(type).bg,
      count,
    }))
    .sort((a, b) => b.count - a.count)
    .slice(0, 8);

  const kpis = [
    {
      label: "Documentos procesados",
      value: m.documents_processed,
      sub: `${m.documents_total} totales • ${m.documents_pending} en proceso • ${m.documents_failed} errores`,
      icon: FileCheck2,
      accent: "text-indigo-600 bg-indigo-50 dark:bg-indigo-500/15 dark:text-indigo-400",
    },
    {
      label: "Entidades identificadas",
      value: m.entities_identified,
      sub: `${m.chunks_indexed.toLocaleString("es-ES")} fragmentos vectorizados`,
      icon: Waypoints,
      accent: "text-cyan-600 bg-cyan-50 dark:bg-cyan-500/15 dark:text-cyan-400",
    },
    {
      label: "Relaciones descubiertas",
      value: m.relationships_discovered,
      sub: "Afirmaciones verificables (:Claim) con evidencia",
      icon: GitBranch,
      accent: "text-emerald-600 bg-emerald-50 dark:bg-emerald-500/15 dark:text-emerald-400",
    },
    {
      label: "Consultas GraphRAG",
      value: m.queries_executed,
      sub: `${m.active_projects} proyecto${m.active_projects === 1 ? "" : "s"} activo${m.active_projects === 1 ? "" : "s"}`,
      icon: MessageSquareText,
      accent: "text-amber-600 bg-amber-50 dark:bg-amber-500/15 dark:text-amber-400",
    },
  ];

  return (
    <div className="space-y-6">
      {/* Header + Quick Actions */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-slate-50">
              Panel de Inteligencia Documental
            </h1>
            {workspace && (
              <Badge variant="indigo">{workspace.default_llm_model}</Badge>
            )}
          </div>
          <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
            Métricas en tiempo real del espacio{" "}
            <span className="font-medium text-slate-700 dark:text-slate-300">
              {workspace?.name}
            </span>{" "}
            • Embeddings: <span className="font-mono">{workspace?.default_embedding_model}</span>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {canWrite && (
            <Button variant="outline" size="sm" asChild>
              <Link to="/documents">
                <Upload className="h-3.5 w-3.5" />
                Subir documentos
              </Link>
            </Button>
          )}
          <Button variant="outline" size="sm" asChild>
            <Link to="/graph">
              <Network className="h-3.5 w-3.5" />
              Explorar grafo
            </Link>
          </Button>
          <Button size="sm" asChild>
            <Link to="/intelligence">
              <Bot className="h-3.5 w-3.5" />
              Asistente GraphRAG
            </Link>
          </Button>
        </div>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {kpis.map((kpi) => {
          const Icon = kpi.icon;
          return (
            <Card key={kpi.label}>
              <CardContent className="flex items-start justify-between gap-3 p-5">
                <div className="min-w-0">
                  <p className="text-xs font-medium text-slate-500 dark:text-slate-400">
                    {kpi.label}
                  </p>
                  <p className="mt-1.5 text-2xl font-bold tracking-tight text-slate-900 dark:text-slate-50">
                    {kpi.value.toLocaleString("es-ES")}
                  </p>
                  <p className="mt-1 truncate text-[11px] text-slate-500 dark:text-slate-400">
                    {kpi.sub}
                  </p>
                </div>
                <div className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${kpi.accent}`}>
                  <Icon className="h-5 w-5" />
                </div>
              </CardContent>
            </Card>
          );
        })}
      </div>

      {/* Charts Grid */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Document Growth */}
        <Card className="lg:col-span-6">
          <CardHeader>
            <CardTitle>Crecimiento documental</CardTitle>
            <CardDescription>Documentos indexados por día en el espacio de trabajo</CardDescription>
          </CardHeader>
          <CardContent className="h-64">
            {m.document_growth_series.length === 0 ? (
              <EmptyState
                className="h-full py-6"
                icon={<FolderKanban className="h-5 w-5" />}
                title="Aún no hay documentos cargados"
                description="Sube contratos o informes para iniciar el registro histórico."
              />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={m.document_growth_series}>
                  <defs>
                    <linearGradient id="aegisDocGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#6366f1" stopOpacity={0.35} />
                      <stop offset="95%" stopColor="#6366f1" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.2)" />
                  <XAxis dataKey="date" tick={{ fontSize: 11 }} stroke="#94a3b8" />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11 }} stroke="#94a3b8" />
                  <Tooltip
                    contentStyle={{
                      borderRadius: "10px",
                      border: "1px solid #334155",
                      backgroundColor: "#0f172a",
                      color: "#f8fafc",
                      fontSize: "12px",
                    }}
                  />
                  <Area
                    type="monotone"
                    dataKey="count"
                    name="Documentos"
                    stroke="#6366f1"
                    strokeWidth={2}
                    fill="url(#aegisDocGrad)"
                  />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>

        {/* Entity Distribution */}
        <Card className="lg:col-span-6">
          <CardHeader className="flex-row items-center justify-between">
            <div>
              <CardTitle>Distribución de entidades en el grafo</CardTitle>
              <CardDescription>Top tipos de entidades activas en Neo4j</CardDescription>
            </div>
            <Link
              to="/entities"
              className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:underline dark:text-indigo-400"
            >
              Ver directorio
              <ArrowUpRight className="h-3.5 w-3.5" />
            </Link>
          </CardHeader>
          <CardContent className="h-64">
            {entityChartData.length === 0 ? (
              <EmptyState
                className="h-full py-6"
                icon={<Sparkles className="h-5 w-5" />}
                title="Grafo de conocimiento vacío"
                description="Al completar la ingesta de un documento verás aquí las entidades descubiertas."
              />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={entityChartData} layout="vertical" margin={{ left: 16 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.18)" />
                  <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11 }} stroke="#94a3b8" />
                  <YAxis
                    type="category"
                    dataKey="label"
                    width={96}
                    tick={{ fontSize: 11 }}
                    stroke="#94a3b8"
                  />
                  <Tooltip
                    contentStyle={{
                      borderRadius: "10px",
                      border: "1px solid #334155",
                      backgroundColor: "#0f172a",
                      color: "#f8fafc",
                      fontSize: "12px",
                    }}
                  />
                  <Bar dataKey="count" name="Entidades" radius={[0, 6, 6, 0]}>
                    {entityChartData.map((entry) => (
                      <Cell key={entry.type} fill={entry.color} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Query Activity + Recent Audit Feed */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <Card className="lg:col-span-5">
          <CardHeader>
            <CardTitle>Actividad de consultas GraphRAG</CardTitle>
            <CardDescription>Consultas ejecutadas por fecha</CardDescription>
          </CardHeader>
          <CardContent className="h-64">
            {m.query_activity_series.length === 0 ? (
              <EmptyState
                className="h-full py-6"
                icon={<Bot className="h-5 w-5" />}
                title="Sin consultas registradas"
                description="Formula tu primera pregunta en el Asistente GraphRAG."
                action={
                  <Button size="sm" asChild>
                    <Link to="/intelligence">Abrir asistente</Link>
                  </Button>
                }
              />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={m.query_activity_series}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.2)" />
                  <XAxis dataKey="date" tick={{ fontSize: 11 }} stroke="#94a3b8" />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11 }} stroke="#94a3b8" />
                  <Tooltip
                    contentStyle={{
                      borderRadius: "10px",
                      border: "1px solid #334155",
                      backgroundColor: "#0f172a",
                      color: "#f8fafc",
                      fontSize: "12px",
                    }}
                  />
                  <Bar dataKey="count" name="Consultas" fill="#06b6d4" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>

        <Card className="lg:col-span-7">
          <CardHeader>
            <CardTitle>Actividad reciente y auditoría</CardTitle>
            <CardDescription>Últimos eventos trazables en el espacio de trabajo</CardDescription>
          </CardHeader>
          <CardContent className="p-0">
            {m.recent_activity.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-500">
                No hay eventos recientes registrados todavía.
              </div>
            ) : (
              <div className="divide-y divide-slate-100 dark:divide-slate-800/80">
                {m.recent_activity.slice(0, 8).map((ev) => (
                  <div
                    key={ev.id}
                    className="flex items-center justify-between gap-3 px-5 py-3 text-xs"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[11px] font-semibold text-slate-800 dark:text-slate-200">
                          {ev.action}
                        </span>
                        <Badge
                          variant={ev.outcome === "success" ? "success" : "danger"}
                          className="text-[10px]"
                        >
                          {ev.outcome}
                        </Badge>
                      </div>
                      <p className="mt-0.5 truncate text-[11px] text-slate-500 dark:text-slate-400">
                        {ev.resource_type ? `${ev.resource_type}` : "sistema"}
                        {ev.duration_ms ? ` • ${ev.duration_ms} ms` : ""}
                      </p>
                    </div>
                    <span className="shrink-0 text-[11px] text-slate-400">
                      {formatDateTime(ev.created_at)}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
