import { useQuery } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Cpu, Database, HardDrive, Network, Server } from "lucide-react";
import { adminApi, healthApi } from "@/services/endpoints";
import { useAuthStore } from "@/stores/authStore";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/skeleton";
import { getEntityColor } from "@/utils/format";

export function AnalyticsPage() {
  const workspaceId = useAuthStore((s) => s.activeWorkspaceId);

  const metricsQuery = useQuery({
    queryKey: ["dashboard-metrics", workspaceId],
    enabled: Boolean(workspaceId),
    queryFn: () => adminApi.dashboardMetrics(workspaceId!),
  });

  const healthQuery = useQuery({
    queryKey: ["system-health"],
    queryFn: healthApi.ready,
  });

  if (metricsQuery.isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-10 w-64" />
        <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-24 w-full" />
          ))}
        </div>
        <Skeleton className="h-80 w-full" />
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
  const docsProcessed = Math.max(1, m.documents_processed);
  const entitiesPerDoc = (m.entities_identified / docsProcessed).toFixed(1);
  const claimsPerDoc = (m.relationships_discovered / docsProcessed).toFixed(1);
  const chunksPerDoc = (m.chunks_indexed / docsProcessed).toFixed(1);

  const docStatusData = [
    { name: "Procesados", value: m.documents_processed, color: "#10b981" },
    { name: "En proceso", value: m.documents_pending, color: "#06b6d4" },
    { name: "Con error", value: m.documents_failed, color: "#f43f5e" },
  ].filter((d) => d.value > 0);

  const entityData = Object.entries(m.entity_distribution)
    .map(([type, count]) => ({
      name: getEntityColor(type).label,
      count,
      color: getEntityColor(type).bg,
    }))
    .sort((a, b) => b.count - a.count);

  const checks = healthQuery.data?.checks ?? {};
  const services = [
    { key: "postgres", label: "PostgreSQL 16", icon: Database },
    { key: "neo4j", label: "Neo4j 5.26 CE", icon: Network },
    { key: "redis", label: "Redis 7", icon: HardDrive },
    { key: "ollama", label: "Ollama Local IA", icon: Cpu },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-slate-50">
          Analítica del Grafo y Telemetría
        </h1>
        <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
          Densidad de conocimiento extraído, cobertura de ingesta y estado de infraestructura local en tiempo real.
        </p>
      </div>

      {/* Density Ratios */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[
          { label: "Entidades / Documento", value: m.documents_processed > 0 ? entitiesPerDoc : "0" },
          { label: "Relaciones / Documento", value: m.documents_processed > 0 ? claimsPerDoc : "0" },
          { label: "Fragmentos / Documento", value: m.documents_processed > 0 ? chunksPerDoc : "0" },
          { label: "Consultas acumuladas", value: m.queries_executed.toLocaleString("es-ES") },
        ].map((stat) => (
          <Card key={stat.label}>
            <CardContent className="p-5">
              <p className="text-xs text-slate-500 dark:text-slate-400">{stat.label}</p>
              <p className="mt-1.5 text-2xl font-bold text-slate-900 dark:text-slate-50">
                {stat.value}
              </p>
            </CardContent>
          </Card>
        ))}
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <Card className="lg:col-span-7">
          <CardHeader>
            <CardTitle>Composición completa de entidades</CardTitle>
            <CardDescription>Todas las categorías activas extraídas en Neo4j</CardDescription>
          </CardHeader>
          <CardContent className="h-72">
            {entityData.length === 0 ? (
              <EmptyState
                className="h-full py-6"
                title="Sin entidades analizadas"
                description="Sube documentos para generar métricas de composición del grafo."
              />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={entityData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.2)" />
                  <XAxis dataKey="name" tick={{ fontSize: 10 }} stroke="#94a3b8" />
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
                  <Bar dataKey="count" name="Entidades" radius={[6, 6, 0, 0]}>
                    {entityData.map((entry) => (
                      <Cell key={entry.name} fill={entry.color} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>

        <Card className="lg:col-span-5">
          <CardHeader>
            <CardTitle>Estado del corpus documental</CardTitle>
            <CardDescription>Distribución por resultado del pipeline de ingesta</CardDescription>
          </CardHeader>
          <CardContent className="h-72">
            {docStatusData.length === 0 ? (
              <EmptyState
                className="h-full py-6"
                title="Corpus vacío"
                description="No hay documentos registrados en este workspace."
              />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={docStatusData}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={56}
                    outerRadius={88}
                    paddingAngle={4}
                  >
                    {docStatusData.map((d) => (
                      <Cell key={d.name} fill={d.color} />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={{
                      borderRadius: "10px",
                      border: "1px solid #334155",
                      backgroundColor: "#0f172a",
                      color: "#f8fafc",
                      fontSize: "12px",
                    }}
                  />
                </PieChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Live Infrastructure Health */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Server className="h-4 w-4 text-cyan-500" />
            Estado en vivo de servicios internos
          </CardTitle>
          <CardDescription>Verificación directa desde /api/v1/health/ready</CardDescription>
        </CardHeader>
        <CardContent className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {services.map((svc) => {
            const Icon = svc.icon;
            const raw = checks[svc.key];
            const status = typeof raw === "object" && raw !== null ? String(raw.status ?? "unknown") : String(raw ?? "unknown");
            const isUp = status === "up";
            return (
              <div
                key={svc.key}
                className="flex items-center justify-between rounded-xl border border-slate-200 p-3.5 dark:border-slate-800"
              >
                <div className="flex items-center gap-2.5">
                  <Icon className="h-4 w-4 text-indigo-500" />
                  <span className="text-xs font-semibold text-slate-800 dark:text-slate-100">
                    {svc.label}
                  </span>
                </div>
                <Badge variant={isUp ? "success" : "danger"}>{isUp ? "Activo" : status}</Badge>
              </div>
            );
          })}
        </CardContent>
      </Card>
    </div>
  );
}
