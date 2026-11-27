import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  CheckCircle2,
  Cpu,
  KeyRound,
  Plus,
  RefreshCw,
  Save,
  Search,
  Settings,
  Shield,
  UserPlus,
  Users,
} from "lucide-react";
import { adminApi, authApi, healthApi, workspacesApi } from "@/services/endpoints";
import { useAuthStore } from "@/stores/authStore";
import { useUIStore } from "@/stores/uiStore";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input, Label, Select, Textarea } from "@/components/ui/input";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/skeleton";
import { formatDateTime, ROLE_LABELS } from "@/utils/format";
import type { UserRole } from "@/types/api";

/* ============================================================================
 * 1. USERS & WORKSPACE MEMBERS (ADMIN)
 * ============================================================================ */
export function AdminUsersPage() {
  const workspaceId = useAuthStore((s) => s.activeWorkspaceId);
  const pushToast = useUIStore((s) => s.pushToast);
  const queryClient = useQueryClient();

  const [search, setSearch] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [newEmail, setNewEmail] = useState("");
  const [newName, setNewName] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newRole, setNewRole] = useState<UserRole>("analyst");

  const [memberEmail, setMemberEmail] = useState("");
  const [memberRole, setMemberRole] = useState<UserRole>("analyst");

  const usersQuery = useQuery({
    queryKey: ["admin-users", search],
    queryFn: () => adminApi.listUsers({ page: 1, page_size: 50, search: search.trim() || undefined }),
  });

  const membersQuery = useQuery({
    queryKey: ["workspace-members", workspaceId],
    enabled: Boolean(workspaceId),
    queryFn: () => workspacesApi.listMembers(workspaceId!),
  });

  const createUserMut = useMutation({
    mutationFn: () =>
      adminApi.createUser({
        email: newEmail,
        full_name: newName,
        password: newPassword,
        role: newRole,
      }),
    onSuccess: (u) => {
      queryClient.invalidateQueries({ queryKey: ["admin-users"] });
      pushToast({ variant: "success", title: "Usuario creado", description: u.email });
      setCreateOpen(false);
      setNewEmail("");
      setNewName("");
      setNewPassword("");
    },
    onError: (err) =>
      pushToast({ variant: "error", title: "Error al crear usuario", description: (err as Error).message }),
  });

  const updateUserMut = useMutation({
    mutationFn: ({ id, data }: { id: string; data: Partial<{ role: UserRole; is_active: boolean }> }) =>
      adminApi.updateUser(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["admin-users"] });
      pushToast({ variant: "success", title: "Usuario actualizado" });
    },
    onError: (err) =>
      pushToast({ variant: "error", title: "Error al actualizar", description: (err as Error).message }),
  });

  const addMemberMut = useMutation({
    mutationFn: () =>
      workspacesApi.addMember(workspaceId!, { email: memberEmail, role: memberRole }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["workspace-members", workspaceId] });
      pushToast({ variant: "success", title: "Miembro asignado al workspace" });
      setMemberEmail("");
    },
    onError: (err) =>
      pushToast({ variant: "error", title: "Error al asignar miembro", description: (err as Error).message }),
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-slate-50">
            Gestión de Usuarios y Roles (RBAC)
          </h1>
          <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
            Administra cuentas de tu organización y permisos por espacio de trabajo.
          </p>
        </div>
        <Button size="sm" onClick={() => setCreateOpen(true)}>
          <UserPlus className="h-4 w-4" />
          Nuevo usuario
        </Button>
      </div>

      {/* Organization Users Table */}
      <Card>
        <CardHeader className="flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <CardTitle className="flex items-center gap-2">
              <Users className="h-4 w-4 text-indigo-500" />
              Usuarios de la organización ({usersQuery.data?.total ?? 0})
            </CardTitle>
          </div>
          <div className="relative w-full sm:w-64">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Buscar por nombre o correo..."
              className="h-8 pl-8 text-xs"
            />
          </div>
        </CardHeader>
        <CardContent className="p-0">
          {usersQuery.isLoading ? (
            <div className="p-5 space-y-2">
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
            </div>
          ) : usersQuery.isError ? (
            <div className="p-5">
              <ErrorState message={(usersQuery.error as Error).message} onRetry={() => usersQuery.refetch()} />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-100 bg-slate-50/70 text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:border-slate-800 dark:bg-slate-950/60 dark:text-slate-400">
                    <th className="px-5 py-3">Usuario</th>
                    <th className="px-4 py-3">Rol global</th>
                    <th className="px-4 py-3">Estado</th>
                    <th className="px-4 py-3">Último acceso</th>
                    <th className="px-5 py-3 text-right">Control</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {(usersQuery.data?.items ?? []).map((u) => (
                    <tr key={u.id}>
                      <td className="px-5 py-3">
                        <p className="font-semibold text-slate-900 dark:text-slate-100">{u.full_name}</p>
                        <p className="text-[11px] text-slate-500">{u.email}</p>
                      </td>
                      <td className="px-4 py-3">
                        <Select
                          aria-label={`Rol de ${u.email}`}
                          className="h-7 w-36 text-xs"
                          value={u.role}
                          onChange={(e) =>
                            updateUserMut.mutate({ id: u.id, data: { role: e.target.value as UserRole } })
                          }
                        >
                          <option value="admin">Administrador</option>
                          <option value="analyst">Analista</option>
                          <option value="viewer">Visualizador</option>
                        </Select>
                      </td>
                      <td className="px-4 py-3">
                        <Badge variant={u.is_active ? "success" : "danger"}>
                          {u.is_active ? "Activo" : "Suspendido"}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-slate-500">{formatDateTime(u.last_login_at)}</td>
                      <td className="px-5 py-3 text-right">
                        <Button
                          size="sm"
                          variant="outline"
                          className="h-7 text-[11px]"
                          onClick={() =>
                            updateUserMut.mutate({ id: u.id, data: { is_active: !u.is_active } })
                          }
                        >
                          {u.is_active ? "Desactivar" : "Reactivar"}
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Workspace Members Assignment */}
      {workspaceId && (
        <Card>
          <CardHeader>
            <CardTitle>Miembros del espacio de trabajo activo</CardTitle>
            <CardDescription>
              Asigna usuarios de la organización al espacio seleccionado con control granular de permisos.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex flex-col gap-2 sm:flex-row">
              <Input
                value={memberEmail}
                onChange={(e) => setMemberEmail(e.target.value)}
                placeholder="correo@organizacion.com"
                className="sm:max-w-xs"
              />
              <Select
                value={memberRole}
                onChange={(e) => setMemberRole(e.target.value as UserRole)}
                className="sm:w-40"
              >
                <option value="admin">Administrador</option>
                <option value="analyst">Analista</option>
                <option value="viewer">Visualizador</option>
              </Select>
              <Button
                size="sm"
                disabled={!memberEmail.trim()}
                loading={addMemberMut.isPending}
                onClick={() => addMemberMut.mutate()}
              >
                <Plus className="h-3.5 w-3.5" />
                Añadir al espacio
              </Button>
            </div>

            <div className="divide-y divide-slate-100 text-xs dark:divide-slate-800">
              {(membersQuery.data ?? []).map((m) => (
                <div key={m.user_id} className="flex items-center justify-between py-2.5">
                  <div>
                    <p className="font-semibold text-slate-800 dark:text-slate-100">{m.full_name}</p>
                    <p className="text-[11px] text-slate-500">{m.email}</p>
                  </div>
                  <Badge variant="indigo">{ROLE_LABELS[m.role]}</Badge>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Create User Modal */}
      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent title="Crear usuario corporativo" description="La contraseña se almacena cifrada con Argon2id.">
          <div className="space-y-4 p-6">
            <div className="space-y-1">
              <Label>Nombre completo</Label>
              <Input value={newName} onChange={(e) => setNewName(e.target.value)} />
            </div>
            <div className="space-y-1">
              <Label>Correo electrónico</Label>
              <Input type="email" value={newEmail} onChange={(e) => setNewEmail(e.target.value)} />
            </div>
            <div className="space-y-1">
              <Label>Contraseña inicial (mín. 10 caracteres, mayúscula, número y símbolo)</Label>
              <Input type="password" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} />
            </div>
            <div className="space-y-1">
              <Label>Rol</Label>
              <Select value={newRole} onChange={(e) => setNewRole(e.target.value as UserRole)}>
                <option value="analyst">Analista</option>
                <option value="viewer">Visualizador</option>
                <option value="admin">Administrador</option>
              </Select>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <Button variant="outline" onClick={() => setCreateOpen(false)}>
                Cancelar
              </Button>
              <Button loading={createUserMut.isPending} onClick={() => createUserMut.mutate()}>
                Crear usuario
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}

/* ============================================================================
 * 2. AUDIT ACTIVITY LOGS (ADMIN)
 * ============================================================================ */
export function AdminActivityPage() {
  const workspaceId = useAuthStore((s) => s.activeWorkspaceId);
  const [actionFilter, setActionFilter] = useState("");
  const [page, setPage] = useState(1);

  const logsQuery = useQuery({
    queryKey: ["audit-logs", workspaceId, actionFilter, page],
    queryFn: () =>
      adminApi.listAuditLogs({
        workspace_id: workspaceId || undefined,
        action: actionFilter.trim() || undefined,
        page,
        page_size: 25,
      }),
  });

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-slate-50">
            Registro de Auditoría y Seguridad
          </h1>
          <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
            Trazabilidad inmutable de autenticaciones, cargas, fusiones y consultas GraphRAG.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Input
            value={actionFilter}
            onChange={(e) => {
              setActionFilter(e.target.value);
              setPage(1);
            }}
            placeholder="Filtrar acción (ej. graphrag.query)"
            className="h-8 w-56 text-xs"
          />
          <Button size="sm" variant="outline" onClick={() => logsQuery.refetch()}>
            <RefreshCw className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>

      <Card>
        <CardContent className="p-0">
          {logsQuery.isLoading ? (
            <div className="p-5 space-y-2">
              {Array.from({ length: 6 }).map((_, i) => (
                <Skeleton key={i} className="h-10 w-full" />
              ))}
            </div>
          ) : logsQuery.isError ? (
            <div className="p-5">
              <ErrorState message={(logsQuery.error as Error).message} onRetry={() => logsQuery.refetch()} />
            </div>
          ) : !logsQuery.data || logsQuery.data.items.length === 0 ? (
            <div className="p-6">
              <EmptyState
                icon={<Activity className="h-6 w-6" />}
                title="Sin eventos registrados"
                description="No hay registros de auditoría que coincidan con el filtro."
              />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-100 bg-slate-50/70 text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:border-slate-800 dark:bg-slate-950/60 dark:text-slate-400">
                    <th className="px-5 py-3">Fecha</th>
                    <th className="px-4 py-3">Acción</th>
                    <th className="px-4 py-3">Recurso</th>
                    <th className="px-4 py-3">Resultado</th>
                    <th className="px-4 py-3">Latencia / IP</th>
                    <th className="px-5 py-3">Correlation ID</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {logsQuery.data.items.map((row) => (
                    <tr key={row.id} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/30">
                      <td className="px-5 py-3 whitespace-nowrap text-slate-500">
                        {formatDateTime(row.created_at)}
                      </td>
                      <td className="px-4 py-3 font-mono font-semibold text-slate-800 dark:text-slate-200">
                        {row.action}
                      </td>
                      <td className="px-4 py-3 text-slate-600 dark:text-slate-400">
                        {row.resource_type || "—"}
                      </td>
                      <td className="px-4 py-3">
                        <Badge variant={row.outcome === "success" ? "success" : "danger"}>
                          {row.outcome}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-slate-500">
                        {row.duration_ms ? `${row.duration_ms} ms` : "—"}
                        {row.ip_address ? ` • ${row.ip_address}` : ""}
                      </td>
                      <td className="px-5 py-3 font-mono text-[10px] text-slate-400">
                        {row.correlation_id.slice(0, 14)}…
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {logsQuery.data && logsQuery.data.total_pages > 1 && (
            <div className="flex items-center justify-between border-t border-slate-100 px-5 py-3 text-xs text-slate-500 dark:border-slate-800">
              <span>
                Página {logsQuery.data.page} de {logsQuery.data.total_pages}
              </span>
              <div className="flex gap-2">
                <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
                  Anterior
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={page >= logsQuery.data.total_pages}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Siguiente
                </Button>
              </div>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

/* ============================================================================
 * 3. WORKSPACE AI CONFIGURATION, INFRASTRUCTURE STATUS & SECURITY SESSIONS
 * ============================================================================ */
export function AdminSettingsPage() {
  const workspace = useAuthStore((s) => s.getActiveWorkspace());
  const isAdmin = useAuthStore((s) => s.user?.role === "admin");
  const pushToast = useUIStore((s) => s.pushToast);
  const queryClient = useQueryClient();

  const [wsName, setWsName] = useState("");
  const [wsDesc, setWsDesc] = useState("");
  const [llmModel, setLlmModel] = useState("");
  const [embModel, setEmbModel] = useState("");
  const [embDim, setEmbDim] = useState(1024);
  const [chunkSize, setChunkSize] = useState(900);
  const [chunkOverlap, setChunkOverlap] = useState(150);

  const [newWsOpen, setNewWsOpen] = useState(false);
  const [newWsName, setNewWsName] = useState("");
  const [newWsDesc, setNewWsDesc] = useState("");

  const [curPw, setCurPw] = useState("");
  const [newPw, setNewPw] = useState("");

  useEffect(() => {
    if (workspace) {
      setWsName(workspace.name);
      setWsDesc(workspace.description || "");
      setLlmModel(workspace.default_llm_model);
      setEmbModel(workspace.default_embedding_model);
      setEmbDim(workspace.default_embedding_dim);
      setChunkSize(workspace.chunk_size);
      setChunkOverlap(workspace.chunk_overlap);
    }
  }, [workspace]);

  const healthQuery = useQuery({
    queryKey: ["system-health"],
    queryFn: healthApi.ready,
  });

  const sessionsQuery = useQuery({
    queryKey: ["my-sessions"],
    queryFn: authApi.listSessions,
  });

  const saveWsMut = useMutation({
    mutationFn: () =>
      workspacesApi.update(workspace!.id, {
        name: wsName,
        description: wsDesc,
        default_llm_model: llmModel,
        default_embedding_model: embModel,
        default_embedding_dim: Number(embDim),
        chunk_size: Number(chunkSize),
        chunk_overlap: Number(chunkOverlap),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["workspaces"] });
      pushToast({ variant: "success", title: "Configuración del espacio guardada" });
    },
    onError: (err) =>
      pushToast({ variant: "error", title: "Error al guardar", description: (err as Error).message }),
  });

  const createWsMut = useMutation({
    mutationFn: () => workspacesApi.create({ name: newWsName, description: newWsDesc }),
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["workspaces"] });
      useAuthStore.getState().setActiveWorkspaceId(created.id);
      pushToast({ variant: "success", title: "Espacio de trabajo creado", description: created.name });
      setNewWsOpen(false);
      setNewWsName("");
      setNewWsDesc("");
    },
    onError: (err) =>
      pushToast({ variant: "error", title: "Error al crear espacio", description: (err as Error).message }),
  });

  const revokeSessMut = useMutation({
    mutationFn: (id: string) => authApi.revokeSession(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["my-sessions"] });
      pushToast({ variant: "success", title: "Sesión revocada" });
    },
  });

  const changePwMut = useMutation({
    mutationFn: () => authApi.changePassword({ current_password: curPw, new_password: newPw }),
    onSuccess: () => {
      pushToast({
        variant: "success",
        title: "Contraseña actualizada",
        description: "Inicia sesión nuevamente con tu nueva contraseña.",
      });
      useAuthStore.getState().clearSession();
    },
    onError: (err) =>
      pushToast({ variant: "error", title: "Error al cambiar contraseña", description: (err as Error).message }),
  });

  const ollamaCheck = healthQuery.data?.checks?.ollama;
  const neo4jCheck = healthQuery.data?.checks?.neo4j;
  const availableModels: string[] =
    typeof ollamaCheck === "object" && ollamaCheck !== null && Array.isArray(ollamaCheck.models)
      ? (ollamaCheck.models as string[])
      : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-slate-50">
            Configuración de Modelos, Espacio y Seguridad
          </h1>
          <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
            Configura modelos locales de Ollama (LLM y embeddings por separado), parámetros de chunking y sesiones activas.
          </p>
        </div>
        {isAdmin && (
          <Button size="sm" variant="outline" onClick={() => setNewWsOpen(true)}>
            <Plus className="h-4 w-4" />
            Nuevo espacio de trabajo
          </Button>
        )}
      </div>

      {/* Live Infrastructure Indicators */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Card>
          <CardHeader className="py-3.5">
            <CardTitle className="flex items-center justify-between">
              <span className="flex items-center gap-2">
                <Cpu className="h-4 w-4 text-cyan-500" />
                Conexión Ollama Local
              </span>
              <Badge
                variant={
                  typeof ollamaCheck === "object" && ollamaCheck?.status === "up"
                    ? "success"
                    : "warning"
                }
              >
                {typeof ollamaCheck === "object" && ollamaCheck?.status === "up"
                  ? "Conectado"
                  : "No disponible"}
              </Badge>
            </CardTitle>
          </CardHeader>
          <CardContent className="pt-3 text-xs">
            <p className="text-slate-500 dark:text-slate-400">
              Modelos detectados en el servidor Ollama local:
            </p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {availableModels.length > 0 ? (
                availableModels.map((m) => (
                  <Badge key={m} variant="outline" className="font-mono text-[11px]">
                    {m}
                  </Badge>
                ))
              ) : (
                <span className="text-slate-400">Sin modelos reportados por el endpoint de salud.</span>
              )}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="py-3.5">
            <CardTitle className="flex items-center justify-between">
              <span className="flex items-center gap-2">
                <Shield className="h-4 w-4 text-indigo-500" />
                Conexión Neo4j Community Edition
              </span>
              <Badge
                variant={
                  typeof neo4jCheck === "object" && neo4jCheck?.status === "up"
                    ? "success"
                    : "danger"
                }
              >
                {typeof neo4jCheck === "object" && neo4jCheck?.status === "up"
                  ? "Conectado"
                  : "Desconectado"}
              </Badge>
            </CardTitle>
          </CardHeader>
          <CardContent className="pt-3 text-xs text-slate-500 dark:text-slate-400">
            <p className="flex items-center gap-1.5">
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" />
              Índices vectoriales versionados por modelo + índices full-text Lucene activos.
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Workspace AI Settings Form */}
      {workspace && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Settings className="h-4 w-4 text-indigo-500" />
              Configuración del espacio: {workspace.name}
            </CardTitle>
            <CardDescription>
              El modelo de generación y el modelo de embeddings se registran de forma independiente para evitar mezclar vectores incompatibles.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <div className="space-y-1.5">
                <Label>Nombre del espacio</Label>
                <Input value={wsName} onChange={(e) => setWsName(e.target.value)} disabled={!isAdmin} />
              </div>
              <div className="space-y-1.5">
                <Label>Descripción</Label>
                <Input value={wsDesc} onChange={(e) => setWsDesc(e.target.value)} disabled={!isAdmin} />
              </div>
              <div className="space-y-1.5">
                <Label>Modelo LLM (Ollama)</Label>
                <Input
                  value={llmModel}
                  onChange={(e) => setLlmModel(e.target.value)}
                  placeholder="llama3.1:8b"
                  disabled={!isAdmin}
                />
              </div>
              <div className="space-y-1.5">
                <Label>Modelo de Embeddings (Ollama)</Label>
                <Input
                  value={embModel}
                  onChange={(e) => setEmbModel(e.target.value)}
                  placeholder="bge-m3"
                  disabled={!isAdmin}
                />
              </div>
              <div className="space-y-1.5">
                <Label>Dimensión del vector de embeddings</Label>
                <Input
                  type="number"
                  value={embDim}
                  onChange={(e) => setEmbDim(Number(e.target.value))}
                  disabled={!isAdmin}
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <Label>Chunk size (chars)</Label>
                  <Input
                    type="number"
                    value={chunkSize}
                    onChange={(e) => setChunkSize(Number(e.target.value))}
                    disabled={!isAdmin}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label>Overlap (chars)</Label>
                  <Input
                    type="number"
                    value={chunkOverlap}
                    onChange={(e) => setChunkOverlap(Number(e.target.value))}
                    disabled={!isAdmin}
                  />
                </div>
              </div>
            </div>

            {isAdmin && (
              <div className="flex justify-end">
                <Button size="sm" loading={saveWsMut.isPending} onClick={() => saveWsMut.mutate()}>
                  <Save className="h-3.5 w-3.5" />
                  Guardar configuración
                </Button>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* Active Sessions & Password Security */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Mis sesiones activas</CardTitle>
            <CardDescription>Control de refresh tokens activos con rotación automática</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            {(sessionsQuery.data ?? []).map((s) => (
              <div
                key={s.id}
                className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 p-3 dark:border-slate-800"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="truncate font-medium text-slate-800 dark:text-slate-100">
                      {s.ip_address || "IP local"}
                    </span>
                    {s.is_current && <Badge variant="success">Sesión actual</Badge>}
                  </div>
                  <p className="mt-0.5 truncate text-[11px] text-slate-500">
                    {s.user_agent || "Navegador web"} • Creada {formatDateTime(s.created_at)}
                  </p>
                </div>
                {!s.is_current && !s.revoked_at && (
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-7 text-[11px]"
                    onClick={() => revokeSessMut.mutate(s.id)}
                  >
                    Revocar
                  </Button>
                )}
              </div>
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <KeyRound className="h-4 w-4 text-indigo-500" />
              Cambiar contraseña
            </CardTitle>
            <CardDescription>Al actualizarla se revocan todas las sesiones activas.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="space-y-1">
              <Label>Contraseña actual</Label>
              <Input type="password" value={curPw} onChange={(e) => setCurPw(e.target.value)} />
            </div>
            <div className="space-y-1">
              <Label>Nueva contraseña</Label>
              <Input type="password" value={newPw} onChange={(e) => setNewPw(e.target.value)} />
            </div>
            <Button
              size="sm"
              disabled={!curPw || newPw.length < 10}
              loading={changePwMut.isPending}
              onClick={() => changePwMut.mutate()}
            >
              Actualizar contraseña
            </Button>
          </CardContent>
        </Card>
      </div>

      {/* New Workspace Modal */}
      <Dialog open={newWsOpen} onOpenChange={setNewWsOpen}>
        <DialogContent title="Crear nuevo espacio de trabajo" description="Aislamiento independiente de documentos y subgrafos.">
          <div className="space-y-4 p-6">
            <div className="space-y-1">
              <Label>Nombre del espacio</Label>
              <Input value={newWsName} onChange={(e) => setNewWsName(e.target.value)} placeholder="Auditoría Legal EMEA" />
            </div>
            <div className="space-y-1">
              <Label>Descripción</Label>
              <Textarea value={newWsDesc} onChange={(e) => setNewWsDesc(e.target.value)} />
            </div>
            <div className="flex justify-end gap-2">
              <Button variant="outline" onClick={() => setNewWsOpen(false)}>
                Cancelar
              </Button>
              <Button loading={createWsMut.isPending} onClick={() => createWsMut.mutate()}>
                Crear espacio
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
