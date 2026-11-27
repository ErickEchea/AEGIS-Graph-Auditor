import { AlertCircle, CheckCircle2, Info, TriangleAlert, X } from "lucide-react";
import { useUIStore } from "@/stores/uiStore";
import { cn } from "@/utils/cn";

export function ToastViewport() {
  const { toasts, dismissToast } = useUIStore();
  if (toasts.length === 0) return null;

  return (
    <div className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-full max-w-sm flex-col gap-2">
      {toasts.map((t) => {
        const icon =
          t.variant === "success" ? (
            <CheckCircle2 className="h-4 w-4 text-emerald-500 shrink-0" />
          ) : t.variant === "error" ? (
            <AlertCircle className="h-4 w-4 text-rose-500 shrink-0" />
          ) : t.variant === "warning" ? (
            <TriangleAlert className="h-4 w-4 text-amber-500 shrink-0" />
          ) : (
            <Info className="h-4 w-4 text-indigo-500 shrink-0" />
          );

        return (
          <div
            key={t.id}
            className={cn(
              "pointer-events-auto flex items-start gap-3 rounded-xl border bg-white p-3.5 shadow-lg dark:bg-slate-900",
              t.variant === "error"
                ? "border-rose-200 dark:border-rose-500/40"
                : t.variant === "success"
                  ? "border-emerald-200 dark:border-emerald-500/40"
                  : "border-slate-200 dark:border-slate-700"
            )}
          >
            <div className="mt-0.5">{icon}</div>
            <div className="min-w-0 flex-1">
              <p className="text-xs font-semibold text-slate-900 dark:text-slate-100">{t.title}</p>
              {t.description && (
                <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">{t.description}</p>
              )}
            </div>
            <button
              type="button"
              onClick={() => dismissToast(t.id)}
              aria-label="Cerrar notificación"
              className="rounded p-0.5 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 cursor-pointer"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        );
      })}
    </div>
  );
}
