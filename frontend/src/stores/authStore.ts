import { create } from "zustand";
import type { UserOut, UserRole, WorkspaceOut } from "@/types/api";
import { ROLE_WEIGHT } from "@/utils/format";

const THEME_STORAGE_KEY = "aegis_theme";
const WORKSPACE_STORAGE_KEY = "aegis_active_workspace_id";

function getInitialTheme(): "light" | "dark" {
  if (typeof window === "undefined") return "dark";
  const stored = window.localStorage.getItem(THEME_STORAGE_KEY);
  if (stored === "light" || stored === "dark") return stored;
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function applyThemeToDom(theme: "light" | "dark"): void {
  if (typeof document === "undefined") return;
  document.documentElement.classList.toggle("dark", theme === "dark");
}

interface AuthState {
  accessToken: string | null;
  csrfToken: string | null;
  user: UserOut | null;
  workspaces: WorkspaceOut[];
  activeWorkspaceId: string | null;
  bootstrapped: boolean;
  theme: "light" | "dark";

  setSession: (payload: {
    accessToken: string;
    csrfToken: string;
    user: UserOut;
    defaultWorkspaceId?: string | null;
  }) => void;
  setWorkspaces: (workspaces: WorkspaceOut[]) => void;
  setActiveWorkspaceId: (workspaceId: string) => void;
  setBootstrapped: (value: boolean) => void;
  clearSession: () => void;
  toggleTheme: () => void;
  setTheme: (theme: "light" | "dark") => void;
  getActiveWorkspace: () => WorkspaceOut | null;
  getEffectiveRole: () => UserRole;
  hasMinRole: (minRole: UserRole) => boolean;
}

const initialTheme = getInitialTheme();
applyThemeToDom(initialTheme);

export const useAuthStore = create<AuthState>((set, get) => ({
  accessToken: null,
  csrfToken: null,
  user: null,
  workspaces: [],
  activeWorkspaceId:
    typeof window !== "undefined" ? window.localStorage.getItem(WORKSPACE_STORAGE_KEY) : null,
  bootstrapped: false,
  theme: initialTheme,

  setSession: ({ accessToken, csrfToken, user, defaultWorkspaceId }) => {
    const currentWs = get().activeWorkspaceId;
    const nextWs = currentWs || defaultWorkspaceId || null;
    if (nextWs && typeof window !== "undefined") {
      window.localStorage.setItem(WORKSPACE_STORAGE_KEY, nextWs);
    }
    set({
      accessToken,
      csrfToken,
      user,
      activeWorkspaceId: nextWs,
      bootstrapped: true,
    });
  },

  setWorkspaces: (workspaces) => {
    const current = get().activeWorkspaceId;
    const validCurrent = workspaces.find((w) => w.id === current)?.id ?? null;
    const nextWs = validCurrent || workspaces[0]?.id || null;
    if (nextWs && typeof window !== "undefined") {
      window.localStorage.setItem(WORKSPACE_STORAGE_KEY, nextWs);
    }
    set({ workspaces, activeWorkspaceId: nextWs });
  },

  setActiveWorkspaceId: (workspaceId) => {
    if (typeof window !== "undefined") {
      window.localStorage.setItem(WORKSPACE_STORAGE_KEY, workspaceId);
    }
    set({ activeWorkspaceId: workspaceId });
  },

  setBootstrapped: (value) => set({ bootstrapped: value }),

  clearSession: () => {
    if (typeof window !== "undefined") {
      window.localStorage.removeItem(WORKSPACE_STORAGE_KEY);
    }
    set({
      accessToken: null,
      csrfToken: null,
      user: null,
      workspaces: [],
      activeWorkspaceId: null,
      bootstrapped: true,
    });
  },

  toggleTheme: () => {
    const next = get().theme === "dark" ? "light" : "dark";
    if (typeof window !== "undefined") {
      window.localStorage.setItem(THEME_STORAGE_KEY, next);
    }
    applyThemeToDom(next);
    set({ theme: next });
  },

  setTheme: (theme) => {
    if (typeof window !== "undefined") {
      window.localStorage.setItem(THEME_STORAGE_KEY, theme);
    }
    applyThemeToDom(theme);
    set({ theme });
  },

  getActiveWorkspace: () => {
    const { workspaces, activeWorkspaceId } = get();
    return workspaces.find((w) => w.id === activeWorkspaceId) ?? workspaces[0] ?? null;
  },

  getEffectiveRole: () => {
    const ws = get().getActiveWorkspace();
    if (ws?.my_role) return ws.my_role;
    return get().user?.role ?? "viewer";
  },

  hasMinRole: (minRole) => {
    const user = get().user;
    if (!user) return false;
    if (user.role === "admin") return true;
    const effective = get().getEffectiveRole();
    return ROLE_WEIGHT[effective] >= ROLE_WEIGHT[minRole];
  },
}));
