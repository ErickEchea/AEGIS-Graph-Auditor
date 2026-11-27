import { useEffect } from "react";
import { BrowserRouter, Navigate, Outlet, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Loader2, Shield } from "lucide-react";
import { refreshAuthSession } from "@/services/apiClient";
import { useAuthStore } from "@/stores/authStore";
import { AppLayout } from "@/layouts/AppLayout";
import { LoginPage, PasswordResetPage, RegisterPage } from "@/features/auth/AuthPages";
import { DashboardPage } from "@/features/dashboard/DashboardPage";
import { ProjectsPage } from "@/features/projects/ProjectsPage";
import { DocumentsPage } from "@/features/documents/DocumentsPage";
import { IntelligencePage } from "@/features/intelligence/IntelligencePage";
import { GraphExplorerPage } from "@/features/graph/GraphExplorerPage";
import { EntitiesPage } from "@/features/entities/EntitiesPage";
import { FindingsPage } from "@/features/findings/FindingsPage";
import { ComparatorPage } from "@/features/comparator/ComparatorPage";
import { AnalyticsPage } from "@/features/analytics/AnalyticsPage";
import { ReportsPage } from "@/features/reports/ReportsPage";
import {
  AdminActivityPage,
  AdminSettingsPage,
  AdminUsersPage,
} from "@/features/administration/AdminPages";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
      staleTime: 15_000,
    },
  },
});

function RequireAuth() {
  const { user, bootstrapped } = useAuthStore();
  if (!bootstrapped) {
    return (
      <div className="flex h-screen flex-col items-center justify-center gap-3 bg-[var(--bg-app)]">
        <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-500 to-cyan-500 text-white shadow-lg">
          <Shield className="h-6 w-6" />
        </div>
        <div className="flex items-center gap-2 text-xs text-slate-500">
          <Loader2 className="h-4 w-4 animate-spin text-indigo-500" />
          Verificando sesión segura...
        </div>
      </div>
    );
  }
  if (!user) {
    return <Navigate to="/login" replace />;
  }
  return <Outlet />;
}

function RequireAdmin() {
  const user = useAuthStore((s) => s.user);
  if (!user || user.role !== "admin") {
    return <Navigate to="/dashboard" replace />;
  }
  return <Outlet />;
}

function AuthBootstrapper({ children }: { children: React.ReactNode }) {
  const { bootstrapped, setBootstrapped } = useAuthStore();

  useEffect(() => {
    if (bootstrapped) return;
    let active = true;
    (async () => {
      try {
        await refreshAuthSession();
      } finally {
        if (active) setBootstrapped(true);
      }
    })();
    return () => {
      active = false;
    };
  }, [bootstrapped, setBootstrapped]);

  return <>{children}</>;
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AuthBootstrapper>
          <Routes>
            {/* Public Auth Routes */}
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route path="/forgot-password" element={<PasswordResetPage />} />

            {/* Protected Enterprise Application */}
            <Route element={<RequireAuth />}>
              <Route element={<AppLayout />}>
                <Route index element={<Navigate to="/dashboard" replace />} />
                <Route path="/dashboard" element={<DashboardPage />} />
                <Route path="/projects" element={<ProjectsPage />} />
                <Route path="/documents" element={<DocumentsPage />} />
                <Route path="/intelligence" element={<IntelligencePage />} />
                <Route path="/graph" element={<GraphExplorerPage />} />
                <Route path="/entities" element={<EntitiesPage />} />
                <Route path="/findings" element={<FindingsPage />} />
                <Route path="/comparator" element={<ComparatorPage />} />
                <Route path="/analytics" element={<AnalyticsPage />} />
                <Route path="/reports" element={<ReportsPage />} />
                <Route path="/admin/settings" element={<AdminSettingsPage />} />

                <Route element={<RequireAdmin />}>
                  <Route path="/admin/users" element={<AdminUsersPage />} />
                  <Route path="/admin/activity" element={<AdminActivityPage />} />
                </Route>
              </Route>
            </Route>

            <Route path="*" element={<Navigate to="/dashboard" replace />} />
          </Routes>
        </AuthBootstrapper>
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
