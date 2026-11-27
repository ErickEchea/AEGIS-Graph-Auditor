import { create } from "zustand";

export interface ToastMessage {
  id: string;
  title: string;
  description?: string;
  variant: "default" | "success" | "warning" | "error";
}

export interface DocumentViewerTarget {
  documentId: string;
  versionId?: string | null;
  filename?: string;
  initialPage?: number;
  highlightQuote?: string | null;
}

interface UIState {
  mobileSidebarOpen: boolean;
  sidebarCollapsed: boolean;
  toasts: ToastMessage[];
  viewerTarget: DocumentViewerTarget | null;

  setMobileSidebarOpen: (open: boolean) => void;
  toggleSidebarCollapsed: () => void;
  pushToast: (toast: Omit<ToastMessage, "id">) => void;
  dismissToast: (id: string) => void;
  openDocumentViewer: (target: DocumentViewerTarget) => void;
  closeDocumentViewer: () => void;
}

export const useUIStore = create<UIState>((set) => ({
  mobileSidebarOpen: false,
  sidebarCollapsed: false,
  toasts: [],
  viewerTarget: null,

  setMobileSidebarOpen: (open) => set({ mobileSidebarOpen: open }),
  toggleSidebarCollapsed: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),

  pushToast: (toast) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    set((s) => ({ toasts: [...s.toasts.slice(-4), { ...toast, id }] }));
    window.setTimeout(() => {
      set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) }));
    }, 5200);
  },

  dismissToast: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),

  openDocumentViewer: (target) => set({ viewerTarget: target }),
  closeDocumentViewer: () => set({ viewerTarget: null }),
}));
