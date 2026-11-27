import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import {
  Archive,
  FileText,
  FolderKanban,
  Network,
  Pencil,
  Plus,
  Search,
  Trash2,
} from "lucide-react";
import { projectsApi } from "@/services/endpoints";
import { useAuthStore } from "@/stores/authStore";
import { useUIStore } from "@/stores/uiStore";
import { Card, CardContent, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input, Label, Select, Textarea } from "@/components/ui/input";
import { ConfirmDialog, Dialog, DialogContent } from "@/components/ui/dialog";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/skeleton";
import { formatShortDate } from "@/utils/format";
import type { ProjectOut, ProjectStatus } from "@/types/api";

const projectSchema = z.object({
  name: z.string().min(2, "Mínimo 2 caracteres.").max(180),
  code: z
    .string()
    .min(2, "Mínimo 2 caracteres.")
    .max(64)
    .regex(/^[A-Za-z0-9_-]+$/, "Solo letras, números, guion y guion bajo."),
  description: z.string().max(2000).optional(),
});

export function ProjectsPage() {
  const workspaceId = useAuthStore((s) => s.activeWorkspaceId);
  const canWrite = useAuthStore((s) => s.hasMinRole("analyst"));
  const pushToast = useUIStore((s) => s.pushToast);
  const queryClient = useQueryClient();

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<ProjectStatus | "">("");
  const [page, setPage] = useState(1);
  const [createOpen, setCreateOpen] = useState(false);
  const [editing, setEditing] = useState<ProjectOut | null>(null);
  const [deleting, setDeleting] = useState<ProjectOut | null>(null);

  const projectsQuery = useQuery({
    queryKey: ["projects", workspaceId, page, search, statusFilter],
    enabled: Boolean(workspaceId),
    queryFn: () =>
      projectsApi.list(workspaceId!, {
        page,
        page_size: 12,
        search: search.trim() || undefined,
        status: statusFilter || undefined,
      }),
  });

  const createForm = useForm<z.infer<typeof projectSchema>>({
    resolver: zodResolver(projectSchema),
    defaultValues: { name: "", code: "", description: "" },
  });

  const createMut = useMutation({
    mutationFn: (values: z.infer<typeof projectSchema>) =>
      projectsApi.create(workspaceId!, values),
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["projects", workspaceId] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-metrics", workspaceId] });
      pushToast({ variant: "success", title: "Proyecto creado", description: created.name });
      createForm.reset();
      setCreateOpen(false);
    },
    onError: (err) =>
      pushToast({ variant: "error", title: "Error al crear proyecto", description: (err as Error).message }),
  });

  const updateMut = useMutation({
    mutationFn: ({ id, data }: { id: string; data: Partial<{ name: string; description: string; status: ProjectStatus }> }) =>
      projectsApi.update(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["projects", workspaceId] });
      pushToast({ variant: "success", title: "Proyecto actualizado" });
      setEditing(null);
    },
    onError: (err) =>
      pushToast({ variant: "error", title: "Error al actualizar", description: (err as Error).message }),
  });

  const deleteMut = useMutation({
    mutationFn: (id: string) => projectsApi.remove(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["projects", workspaceId] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-metrics", workspaceId] });
      pushToast({ variant: "success", title: "Proyecto eliminado" });
      setDeleting(null);
    },
    onError: (err) =>
      pushToast({ variant: "error", title: "Error al eliminar", description: (err as Error).message }),
  });

  const [editName, setEditName] = useState("");
  const [editDesc, setEditDesc] = useState("");
  const [editStatus, setEditStatus] = useState<ProjectStatus>("active");

  const openEdit = (p: ProjectOut) => {
    setEditing(p);
    setEditName(p.name);
    setEditDesc(p.description || "");
    setEditStatus(p.status);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-slate-50">
            Proyectos de Auditoría
          </h1>
          <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
            Organiza contratos, informes técnicos y colecciones documentales por expediente.
          </p>
        </div>
        {canWrite && (
          <Button size="sm" onClick={() => setCreateOpen(true)}>
            <Plus className="h-4 w-4" />
            Nuevo proyecto
          </Button>
        )}
      </div>

      {/* Filters */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <div className="relative flex-1 max-w-md">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <Input
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Buscar por nombre o código..."
            className="pl-9"
          />
        </div>
        <Select
          aria-label="Filtrar por estado"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value as ProjectStatus | "");
            setPage(1);
          }}
          className="w-full sm:w-44"
        >
          <option value="">Todos los estados</option>
          <option value="active">Activos</option>
          <option value="archived">Archivados</option>
        </Select>
      </div>

      {/* Content */}
      {projectsQuery.isLoading ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-44 w-full" />
          ))}
        </div>
      ) : projectsQuery.isError ? (
        <ErrorState
          message={(projectsQuery.error as Error).message}
          onRetry={() => projectsQuery.refetch()}
        />
      ) : !projectsQuery.data || projectsQuery.data.items.length === 0 ? (
        <EmptyState
          icon={<FolderKanban className="h-6 w-6" />}
          title="No hay proyectos en este espacio"
          description="Crea un proyecto (por ejemplo, 'Proyecto X') para cargar contratos y construir su grafo de conocimiento."
          action={
            canWrite ? (
              <Button size="sm" onClick={() => setCreateOpen(true)}>
                <Plus className="h-4 w-4" />
                Crear primer proyecto
              </Button>
            ) : undefined
          }
        />
      ) : (
        <>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
            {projectsQuery.data.items.map((proj) => (
              <Card key={proj.id} className="flex flex-col justify-between transition-shadow hover:shadow-md">
                <CardHeader className="flex-row items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="rounded bg-indigo-50 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-300">
                        {proj.code}
                      </span>
                      <Badge variant={proj.status === "active" ? "success" : "neutral"}>
                        {proj.status === "active" ? "Activo" : "Archivado"}
                      </Badge>
                    </div>
                    <CardTitle className="mt-2 truncate text-base">{proj.name}</CardTitle>
                  </div>
                  {canWrite && (
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => openEdit(proj)}
                        title="Editar proyecto"
                        className="rounded-md p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200 cursor-pointer"
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setDeleting(proj)}
                        title="Eliminar proyecto"
                        className="rounded-md p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600 dark:hover:bg-rose-950/40 cursor-pointer"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  )}
                </CardHeader>

                <CardContent className="flex-1 pt-3">
                  <p className="line-clamp-2 text-xs leading-relaxed text-slate-500 dark:text-slate-400">
                    {proj.description || "Sin descripción registrada."}
                  </p>
                  <div className="mt-4 flex items-center gap-4 text-xs text-slate-500 dark:text-slate-400">
                    <span className="inline-flex items-center gap-1.5 font-medium text-slate-700 dark:text-slate-200">
                      <FileText className="h-3.5 w-3.5 text-indigo-500" />
                      {proj.document_count} documento{proj.document_count === 1 ? "" : "s"}
                    </span>
                    <span>Creado {formatShortDate(proj.created_at)}</span>
                  </div>
                </CardContent>

                <CardFooter className="gap-2">
                  <Button variant="outline" size="sm" className="flex-1" asChild>
                    <Link to={`/documents?projectId=${proj.id}`}>
                      <FileText className="h-3.5 w-3.5" />
                      Documentos
                    </Link>
                  </Button>
                  <Button variant="secondary" size="sm" className="flex-1" asChild>
                    <Link to={`/graph?projectId=${proj.id}`}>
                      <Network className="h-3.5 w-3.5" />
                      Ver grafo
                    </Link>
                  </Button>
                </CardFooter>
              </Card>
            ))}
          </div>

          {projectsQuery.data.total_pages > 1 && (
            <div className="flex items-center justify-between text-xs text-slate-500">
              <span>
                Página {projectsQuery.data.page} de {projectsQuery.data.total_pages} (
                {projectsQuery.data.total} proyectos)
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
                  disabled={page >= projectsQuery.data.total_pages}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Siguiente
                </Button>
              </div>
            </div>
          )}
        </>
      )}

      {/* Create Project Dialog */}
      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent
          title="Crear nuevo proyecto"
          description="Agrupa contratos, anexos e informes dentro de un expediente aislado."
        >
          <form
            onSubmit={createForm.handleSubmit((v) => createMut.mutate(v))}
            className="space-y-4 p-6"
          >
            <div className="space-y-1.5">
              <Label htmlFor="proj-name">Nombre del proyecto</Label>
              <Input id="proj-name" placeholder="Proyecto X — Suministros 2026" {...createForm.register("name")} />
              {createForm.formState.errors.name && (
                <p className="text-xs text-rose-600">{createForm.formState.errors.name.message}</p>
              )}
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="proj-code">Código único</Label>
              <Input id="proj-code" placeholder="PRJ-X2026" {...createForm.register("code")} />
              {createForm.formState.errors.code && (
                <p className="text-xs text-rose-600">{createForm.formState.errors.code.message}</p>
              )}
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="proj-desc">Descripción</Label>
              <Textarea
                id="proj-desc"
                placeholder="Alcance de auditoría, entidades principales o periodo contractual..."
                {...createForm.register("description")}
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>
                Cancelar
              </Button>
              <Button type="submit" loading={createMut.isPending}>
                Crear proyecto
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      {/* Edit Project Dialog */}
      <Dialog open={Boolean(editing)} onOpenChange={(o) => !o && setEditing(null)}>
        <DialogContent title="Editar proyecto" description={editing ? `Código: ${editing.code}` : ""}>
          <div className="space-y-4 p-6">
            <div className="space-y-1.5">
              <Label>Nombre</Label>
              <Input value={editName} onChange={(e) => setEditName(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label>Descripción</Label>
              <Textarea value={editDesc} onChange={(e) => setEditDesc(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label>Estado</Label>
              <Select
                value={editStatus}
                onChange={(e) => setEditStatus(e.target.value as ProjectStatus)}
              >
                <option value="active">Activo</option>
                <option value="archived">Archivado</option>
              </Select>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <Button variant="outline" onClick={() => setEditing(null)}>
                Cancelar
              </Button>
              <Button
                loading={updateMut.isPending}
                onClick={() =>
                  editing &&
                  updateMut.mutate({
                    id: editing.id,
                    data: { name: editName, description: editDesc, status: editStatus },
                  })
                }
              >
                <Archive className="h-3.5 w-3.5" />
                Guardar cambios
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* Delete Confirmation */}
      <ConfirmDialog
        open={Boolean(deleting)}
        onOpenChange={(o) => !o && setDeleting(null)}
        title="Eliminar proyecto"
        description={`¿Confirmas eliminar el proyecto "${deleting?.name}"? Esta acción no se puede deshacer.`}
        confirmLabel="Eliminar proyecto"
        loading={deleteMut.isPending}
        onConfirm={() => {
          if (deleting) deleteMut.mutate(deleting.id);
        }}
      />
    </div>
  );
}
