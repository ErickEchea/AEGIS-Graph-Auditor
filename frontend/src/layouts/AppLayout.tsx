import { useEffect } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  BarChart3,
  Bot,
  ChevronLeft,
  ChevronRight,
  FileBarChart2,
  FileSearch,
  FileText,
  FolderKanban,
  GitCompareArrows,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  Network,
  Settings,
  Shield,
  ShieldAlert,
  Sun,
  Users,
  Waypoints,
  X,
} from "lucide-react";
import { authApi, healthApi, workspacesApi } from "@/services/endpoints";
import { useAuthStore } from "@/stores/authStore";
import { useUIStore } from "@/stores/uiStore";
import { Badge } from "@/components/ui/badge";
import { DocumentViewerModal } from "@/components/shared/DocumentViewerModal";
import { ToastViewport } from "@/components/shared/ToastViewport";
import { cn } from "@/utils/cn";
import { ROLE_LABELS } from "@/utils/format";
import type { UserRole } from "@/types/api";

interface NavItem {
  label: string;
  to: string;
  icon: React.ComponentType<{ className?: string }>;
  minRole?: UserRole;
  adminOnly?: boolean;
}

const NAV_SECTIONS: { title: string; items: NavItem[] }[] = [
  {
    title: "GENERAL",
    items: [
      { label: "Dashboard", to: "/dashboard", icon: LayoutDashboard },
      { label: "Proyectos", to: "/projects", icon: FolderKanban },
      { label: "Documentos", to: "/documents", icon: FileText },
    ],
  },
  {
    title: "INTELIGENCIA",
    items: [
      { label: "Asistente GraphRAG", to: "/intelligence", icon: Bot },
      { label: "Explorador de grafos", to: "/graph", icon: Network },
      { label: "Entidades y relaciones", to: "/entities", icon: Waypoints },
      { label: "Hallazgos", to: "/findings", icon: ShieldAlert },
      { label: "Comparador documental", to: "/comparator", icon: GitCompareArrows },
    ],
  },
  {
    title: "ANÁLISIS",
    items: [
      { label: "Analítica", to: "/analytics", icon: BarChart3 },
      { label: "Informes", to: "/reports", icon: FileBarChart2 },
    ],
  },
  {
    title: "ADMINISTRACIÓN",
    items: [
      { label: "Usuarios", to: "/admin/users", icon: Users, adminOnly: true },
      { label: "Actividad", to: "/admin/activity", icon: Activity, adminOnly: true },
      { label: "Configuración", to: "/admin/settings", icon: Settings, minRole: "analyst" },
    ],
  },
];

export function AppLayout() {
  const navigate = useNavigate();
  const location = useLocation();
  const queryClient = useQueryClient();

  const {
    user,
    workspaces,
    activeWorkspaceId,
    setWorkspaces,
    setActiveWorkspaceId,
    clearSession,
    theme,
    toggleTheme,
    getEffectiveRole,
    hasMinRole,
  } = useAuthStore();

  const { mobileSidebarOpen, setMobileSidebarOpen, sidebarCollapsed, toggleSidebarCollapsed, pushToast } =
    useUIStore();

  // Keep workspace list fresh
  const workspacesQuery = useQuery({
    queryKey: ["workspaces"],
    queryFn: workspacesApi.list,
    staleTime: 60_000,
  });

  useEffect(() => {
    if (workspacesQuery.data) {
      setWorkspaces(workspacesQuery.data);
    }
  }, [workspacesQuery.data, setWorkspaces]);

  // Live service health status (Neo4j / Ollama / PostgreSQL)
  const healthQuery = useQuery({
    queryKey: ["system-health"],
    queryFn: healthApi.ready,
    refetchInterval: 45_000,
    retry: false,
  });

  // Close mobile sidebar on route change
  useEffect(() => {
    setMobileSidebarOpen(false);
  }, [location.pathname, setMobileSidebarOpen]);

  const handleWorkspaceChange = (wsId: string) => {
    setActiveWorkspaceId(wsId);
    queryClient.invalidateQueries();
    pushToast({ variant: "default", title: "Espacio de trabajo actualizado" });
  };

  const handleLogout = async () => {
    try {
      await authApi.logout();
    } catch {
      // Clear local session regardless
    } finally {
      clearSession();
      queryClient.clear();
      navigate("/login", { replace: true });
    }
  };

  const neo4jUp =
    typeof healthQuery.data?.checks?.neo4j === "object" &&
    healthQuery.data?.checks?.neo4j?.status === "up";
  const ollamaUp =
    typeof healthQuery.data?.checks?.ollama === "object" &&
    healthQuery.data?.checks?.ollama?.status === "up";

  const effectiveRole = getEffectiveRole();

  const renderNav = (collapsed: boolean) => (
    <div className="flex h-full flex-col bg-[#0b1220] text-slate-200">
      {/* Brand Header */}
      <div className="flex h-16 items-center justify-between border-b border-slate-800/80 px-4">
        <div className="flex items-center gap-2.5 overflow-hidden">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-500 to-cyan-500 text-white shadow-sm">
            <Shield className="h-4 w-4" />
          </div>
          {!collapsed && (
            <div className="min-w-0">
              <p className="truncate text-sm font-bold tracking-tight text-white">AEGIS</p>
              <p className="truncate text-[10px] font-medium uppercase tracking-widest text-cyan-400">
                Graph Auditor
              </p>
            </div>
          )}
        </div>
        <button
          type="button"
          onClick={toggleSidebarCollapsed}
          aria-label="Colapsar barra lateral"
          className="hidden rounded-md p-1 text-slate-400 hover:bg-slate-800 hover:text-white lg:inline-flex cursor-pointer"
        >
          {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
        </button>
        <button
          type="button"
          onClick={() => setMobileSidebarOpen(false)}
          aria-label="Cerrar menú"
          className="rounded-md p-1 text-slate-400 hover:bg-slate-800 hover:text-white lg:hidden cursor-pointer"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* Navigation Sections */}
      <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-4">
        {NAV_SECTIONS.map((section) => {
          const visibleItems = section.items.filter((item) => {
            if (item.adminOnly && user?.role !== "admin") return false;
            if (item.minRole && !hasMinRole(item.minRole)) return false;
            return true;
          });
          if (visibleItems.length === 0) return null;

          return (
            <div key={section.title}>
              {!collapsed && (
                <p className="mb-1.5 px-2.5 text-[10px] font-semibold uppercase tracking-widest text-slate-500">
                  {section.title}
                </p>
              )}
              <ul className="space-y-0.5">
                {visibleItems.map((item) => {
                  const Icon = item.icon;
                  return (
                    <li key={item.to}>
                      <NavLink
                        to={item.to}
                        title={collapsed ? item.label : undefined}
                        className={({ isActive }) =>
                          cn(
                            "flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-xs font-medium transition-colors",
                            isActive
                              ? "bg-indigo-600/20 text-white ring-1 ring-inset ring-indigo-500/40"
                              : "text-slate-400 hover:bg-slate-800/70 hover:text-slate-100",
                            collapsed && "justify-center px-2"
                          )
                        }
                      >
                        <Icon className="h-4 w-4 shrink-0" />
                        {!collapsed && <span className="truncate">{item.label}</span>}
                      </NavLink>
                    </li>
                  );
                })}
              </ul>
            </div>
          );
        })}
      </nav>

      {/* Bottom Infrastructure Indicators + User */}
      <div className="border-t border-slate-800/80 p-3">
        {!collapsed && (
          <div className="mb-3 flex items-center justify-between rounded-lg bg-slate-900/90 px-2.5 py-2 text-[11px]">
            <span className="inline-flex items-center gap-1.5 text-slate-300">
              <span
                className={cn(
                  "h-2 w-2 rounded-full",
                  neo4jUp ? "bg-emerald-400" : "bg-rose-400"
                )}
              />
              Neo4j
            </span>
            <span className="inline-flex items-center gap-1.5 text-slate-300">
              <span
                className={cn(
                  "h-2 w-2 rounded-full",
                  ollamaUp ? "bg-cyan-400" : "bg-amber-400"
                )}
              />
              Ollama
            </span>
          </div>
        )}

        <div className={cn("flex items-center gap-2.5", collapsed && "justify-center")}>
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-indigo-600/30 text-xs font-semibold text-indigo-200 ring-1 ring-indigo-500/40">
            {(user?.full_name || "A").slice(0, 2).toUpperCase()}
          </div>
          {!collapsed && (
            <div className="min-w-0 flex-1">
              <p className="truncate text-xs font-semibold text-slate-100">{user?.full_name}</p>
              <p className="truncate text-[10px] text-slate-400">
                {ROLE_LABELS[effectiveRole]}
              </p>
            </div>
          )}
          {!collapsed && (
            <button
              type="button"
              onClick={handleLogout}
              title="Cerrar sesión"
              aria-label="Cerrar sesión"
              className="rounded-md p-1.5 text-slate-400 hover:bg-slate-800 hover:text-rose-400 cursor-pointer"
            >
              <LogOut className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex h-screen overflow-hidden bg-[var(--bg-app)]">
      {/* Desktop Sidebar */}
      <aside
        className={cn(
          "hidden shrink-0 border-r border-slate-800 transition-all duration-200 lg:block",
          sidebarCollapsed ? "w-[70px]" : "w-[248px]"
        )}
      >
        {renderNav(sidebarCollapsed)}
      </aside>

      {/* Mobile Drawer Sidebar */}
      {mobileSidebarOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-slate-950/60 backdrop-blur-xs"
            onClick={() => setMobileSidebarOpen(false)}
          />
          <aside className="relative z-10 w-[264px] max-w-[85vw] shadow-2xl">
            {renderNav(false)}
          </aside>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        {/* Enterprise Top Header */}
        <header className="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-slate-200/80 bg-white/90 px-4 backdrop-blur-xs sm:px-6 dark:border-slate-800 dark:bg-slate-900/90">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileSidebarOpen(true)}
              aria-label="Abrir navegación"
              className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 lg:hidden dark:text-slate-300 dark:hover:bg-slate-800 cursor-pointer"
            >
              <Menu className="h-5 w-5" />
            </button>

            {/* Workspace Switcher */}
            <div className="flex items-center gap-2 min-w-0">
              <span className="hidden text-[11px] font-medium uppercase tracking-wider text-slate-400 sm:inline">
                Espacio:
              </span>
              <select
                aria-label="Seleccionar espacio de trabajo"
                value={activeWorkspaceId ?? ""}
                onChange={(e) => handleWorkspaceChange(e.target.value)}
                className="h-8 max-w-[230px] truncate rounded-lg border border-slate-200 bg-slate-50 px-2.5 text-xs font-medium text-slate-800 focus:border-indigo-500 focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
              >
                {workspaces.length === 0 ? (
                  <option value="">Cargando workspace...</option>
                ) : (
                  workspaces.map((ws) => (
                    <option key={ws.id} value={ws.id}>
                      {ws.name}
                    </option>
                  ))
                )}
              </select>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <NavLink
              to="/intelligence"
              className="hidden items-center gap-1.5 rounded-lg border border-indigo-200/80 bg-indigo-50/70 px-3 py-1.5 text-xs font-medium text-indigo-700 transition-colors hover:bg-indigo-100 sm:inline-flex dark:border-indigo-500/30 dark:bg-indigo-500/15 dark:text-indigo-300 dark:hover:bg-indigo-500/25"
            >
              <FileSearch className="h-3.5 w-3.5" />
              Consulta GraphRAG
            </NavLink>

            <Badge variant="outline" className="hidden md:inline-flex">
              {ROLE_LABELS[effectiveRole]}
            </Badge>

            <button
              type="button"
              onClick={toggleTheme}
              aria-label="Cambiar tema claro/oscuro"
              title={theme === "dark" ? "Cambiar a modo claro" : "Cambiar a modo oscuro"}
              className="flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-600 transition-colors hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-300 dark:hover:bg-slate-800 cursor-pointer"
            >
              {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
          </div>
        </header>

        {/* Scrollable Route Content */}
        <main className="flex-1 overflow-y-auto px-4 py-5 sm:px-6 lg:px-8">
          <div className="mx-auto max-w-[1520px]">
            <Outlet />
          </div>
        </main>
      </div>

      {/* Global Document Viewer & Notifications */}
      <DocumentViewerModal />
      <ToastViewport />
    </div>
  );
}
