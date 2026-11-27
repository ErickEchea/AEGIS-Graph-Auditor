import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import * as pdfjsLib from "pdfjs-dist";
import {
  ChevronLeft,
  ChevronRight,
  Download,
  FileText,
  Highlighter,
  Loader2,
  Maximize2,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { ErrorState, Skeleton } from "@/components/ui/skeleton";
import { documentsApi } from "@/services/endpoints";
import { useUIStore } from "@/stores/uiStore";

pdfjsLib.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs",
  import.meta.url
).toString();

function escapeRegExp(str: string): string {
  return str.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function renderHighlightedText(text: string, quote?: string | null): React.ReactNode {
  if (!quote || quote.trim().length < 4) {
    return text;
  }
  const cleanQuote = quote.trim();
  const normalizedHaystack = text;

  // Try exact match first, then first significant 48-char phrase, then key tokens
  const candidates: string[] = [cleanQuote];
  if (cleanQuote.length > 48) {
    candidates.push(cleanQuote.slice(0, 48).trim());
  }
  const words = cleanQuote
    .split(/\s+/)
    .map((w) => w.replace(/^[^\wáéíóúñÁÉÍÓÚÑ]+|[^\wáéíóúñÁÉÍÓÚÑ]+$/g, ""))
    .filter((w) => w.length >= 5);
  if (words.length >= 2) {
    candidates.push(words.slice(0, 3).join("\\s+"));
  }

  for (let i = 0; i < candidates.length; i++) {
    const pattern = i < 2 ? escapeRegExp(candidates[i]).replace(/\s+/g, "\\s+") : candidates[i];
    try {
      const regex = new RegExp(`(${pattern})`, "gi");
      const parts = normalizedHaystack.split(regex);
      if (parts.length > 1) {
        return parts.map((part, idx) =>
          idx % 2 === 1 ? (
            <mark key={idx} className="aegis-quote-hit" data-aegis-highlight="true">
              {part}
            </mark>
          ) : (
            <span key={idx}>{part}</span>
          )
        );
      }
    } catch {
      // fallback
    }
  }
  return text;
}

export function DocumentViewerModal() {
  const { viewerTarget, closeDocumentViewer, pushToast } = useUIStore();
  const [page, setPage] = useState(1);
  const [viewMode, setViewMode] = useState<"text" | "pdf">("text");
  const [zoom, setZoom] = useState(1.15);
  const [pdfRendering, setPdfRendering] = useState(false);
  const [pdfError, setPdfError] = useState<string | null>(null);
  const [pdfTotalPages, setPdfTotalPages] = useState<number | null>(null);
  const [downloading, setDownloading] = useState(false);

  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const textContainerRef = useRef<HTMLDivElement | null>(null);
  const pdfDocRef = useRef<pdfjsLib.PDFDocumentProxy | null>(null);

  useEffect(() => {
    if (viewerTarget) {
      setPage(Math.max(1, viewerTarget.initialPage || 1));
      setViewMode(viewerTarget.highlightQuote ? "text" : "text");
      setPdfError(null);
      setPdfTotalPages(null);
      if (pdfDocRef.current) {
        pdfDocRef.current.destroy().catch(() => {});
        pdfDocRef.current = null;
      }
    }
  }, [viewerTarget]);

  const previewQuery = useQuery({
    queryKey: [
      "document-preview",
      viewerTarget?.documentId,
      viewerTarget?.versionId ?? "current",
      page,
    ],
    enabled: Boolean(viewerTarget),
    queryFn: () =>
      documentsApi.preview(viewerTarget!.documentId, {
        version_id: viewerTarget!.versionId ?? undefined,
        page_from: Math.max(1, page),
        page_to: Math.max(1, page),
      }),
  });

  const isPdf = useMemo(() => {
    const mime = previewQuery.data?.verified_mime_type || "";
    const name = previewQuery.data?.original_filename || viewerTarget?.filename || "";
    return mime.includes("pdf") || name.toLowerCase().endsWith(".pdf");
  }, [previewQuery.data, viewerTarget?.filename]);

  const totalPages = Math.max(1, pdfTotalPages || previewQuery.data?.page_count || 1);

  // Scroll automatically to highlighted quote in text mode
  useEffect(() => {
    if (viewMode === "text" && previewQuery.data && viewerTarget?.highlightQuote) {
      const timer = window.setTimeout(() => {
        const hit = textContainerRef.current?.querySelector('[data-aegis-highlight="true"]');
        hit?.scrollIntoView({ behavior: "smooth", block: "center" });
      }, 120);
      return () => window.clearTimeout(timer);
    }
  }, [viewMode, previewQuery.data, viewerTarget?.highlightQuote, page]);

  // Load and render PDF via pdfjs-dist when user switches to PDF mode
  useEffect(() => {
    if (!viewerTarget || viewMode !== "pdf" || !isPdf) return;
    const controller = new AbortController();
    let cancelled = false;

    async function renderPdfPage() {
      setPdfRendering(true);
      setPdfError(null);
      try {
        if (!pdfDocRef.current) {
          const { buffer } = await documentsApi.downloadBinary(
            viewerTarget!.documentId,
            viewerTarget!.versionId,
            controller.signal
          );
          if (cancelled) return;
          const loadingTask = pdfjsLib.getDocument({ data: new Uint8Array(buffer) });
          pdfDocRef.current = await loadingTask.promise;
          setPdfTotalPages(pdfDocRef.current.numPages);
        }

        const pdf = pdfDocRef.current;
        const safePage = Math.min(Math.max(1, page), pdf.numPages);
        const pdfPage = await pdf.getPage(safePage);
        if (cancelled || !canvasRef.current) return;

        const dpr = Math.min(window.devicePixelRatio || 1, 2);
        const viewport = pdfPage.getViewport({ scale: zoom });
        const canvas = canvasRef.current;
        const ctx = canvas.getContext("2d");
        if (!ctx) return;

        canvas.width = Math.floor(viewport.width * dpr);
        canvas.height = Math.floor(viewport.height * dpr);
        canvas.style.width = `${Math.floor(viewport.width)}px`;
        canvas.style.height = `${Math.floor(viewport.height)}px`;

        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        await pdfPage.render({ canvas, canvasContext: ctx, viewport }).promise;
      } catch (err) {
        if (!cancelled) {
          setPdfError((err as Error).message || "No se pudo renderizar el archivo PDF.");
        }
      } finally {
        if (!cancelled) setPdfRendering(false);
      }
    }

    renderPdfPage();
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [viewerTarget, viewMode, isPdf, page, zoom]);

  // Cleanup PDF proxy on close
  useEffect(() => {
    if (!viewerTarget && pdfDocRef.current) {
      pdfDocRef.current.destroy().catch(() => {});
      pdfDocRef.current = null;
    }
  }, [viewerTarget]);

  const handleDownload = async () => {
    if (!viewerTarget) return;
    setDownloading(true);
    try {
      const { buffer, contentType } = await documentsApi.downloadBinary(
        viewerTarget.documentId,
        viewerTarget.versionId
      );
      const blob = new Blob([buffer], { type: contentType });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = previewQuery.data?.original_filename || viewerTarget.filename || "documento";
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      pushToast({
        variant: "error",
        title: "Error al descargar",
        description: (err as Error).message,
      });
    } finally {
      setDownloading(false);
    }
  };

  const activePageText = previewQuery.data?.pages[0]?.text ?? "";

  return (
    <Dialog open={Boolean(viewerTarget)} onOpenChange={(open) => !open && closeDocumentViewer()}>
      <DialogContent
        size="full"
        title={previewQuery.data?.original_filename || viewerTarget?.filename || "Visor documental"}
        description={
          viewerTarget?.highlightQuote
            ? `Evidencia localizada en la página ${viewerTarget.initialPage || page} — resaltado automático activo`
            : `Página ${page} de ${totalPages}`
        }
        className="flex max-h-[90vh] flex-col overflow-hidden"
      >
        {/* Top Viewer Toolbar */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 bg-slate-50/70 px-5 py-2.5 dark:border-slate-800 dark:bg-slate-950/60">
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant={viewMode === "text" ? "default" : "outline"}
              onClick={() => setViewMode("text")}
            >
              <Highlighter className="h-3.5 w-3.5" />
              Texto y evidencia
            </Button>
            {isPdf && (
              <Button
                size="sm"
                variant={viewMode === "pdf" ? "default" : "outline"}
                onClick={() => setViewMode("pdf")}
              >
                <FileText className="h-3.5 w-3.5" />
                Vista PDF original
              </Button>
            )}
            {previewQuery.data?.verified_mime_type && (
              <Badge variant="neutral" className="hidden sm:inline-flex">
                {previewQuery.data.verified_mime_type}
              </Badge>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {viewMode === "pdf" && (
              <div className="flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-1.5 py-0.5 dark:border-slate-700 dark:bg-slate-900">
                <button
                  type="button"
                  onClick={() => setZoom((z) => Math.max(0.6, +(z - 0.15).toFixed(2)))}
                  className="p-1 text-slate-600 hover:text-slate-900 dark:text-slate-300 cursor-pointer"
                  title="Alejar"
                >
                  <ZoomOut className="h-3.5 w-3.5" />
                </button>
                <span className="min-w-[44px] text-center text-xs font-medium text-slate-700 dark:text-slate-200">
                  {Math.round(zoom * 100)}%
                </span>
                <button
                  type="button"
                  onClick={() => setZoom((z) => Math.min(2.2, +(z + 0.15).toFixed(2)))}
                  className="p-1 text-slate-600 hover:text-slate-900 dark:text-slate-300 cursor-pointer"
                  title="Acercar"
                >
                  <ZoomIn className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => setZoom(1.15)}
                  className="p-1 text-slate-500 hover:text-slate-900 dark:text-slate-400 cursor-pointer"
                  title="Restablecer zoom"
                >
                  <Maximize2 className="h-3.5 w-3.5" />
                </button>
              </div>
            )}

            <div className="flex items-center gap-1.5">
              <Button
                size="icon"
                variant="outline"
                className="h-8 w-8"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                aria-label="Página anterior"
              >
                <ChevronLeft className="h-4 w-4" />
              </Button>
              <span className="min-w-[82px] text-center text-xs font-medium text-slate-700 dark:text-slate-200">
                Pág. {page} / {totalPages}
              </span>
              <Button
                size="icon"
                variant="outline"
                className="h-8 w-8"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                aria-label="Página siguiente"
              >
                <ChevronRight className="h-4 w-4" />
              </Button>
            </div>

            <Button size="sm" variant="outline" loading={downloading} onClick={handleDownload}>
              <Download className="h-3.5 w-3.5" />
              Descargar
            </Button>
          </div>
        </div>

        {/* Highlighted Evidence Banner */}
        {viewerTarget?.highlightQuote && (
          <div className="border-b border-amber-200/80 bg-amber-50/70 px-5 py-2.5 text-xs text-amber-950 dark:border-amber-500/25 dark:bg-amber-950/30 dark:text-amber-200">
            <span className="font-semibold">Cita verificada: </span>
            <span className="italic">“{viewerTarget.highlightQuote}”</span>
          </div>
        )}

        {/* Viewer Body */}
        <div
          ref={textContainerRef}
          className="flex-1 overflow-auto bg-slate-100/70 p-5 dark:bg-slate-950"
        >
          {viewMode === "text" ? (
            previewQuery.isLoading ? (
              <div className="mx-auto max-w-3xl space-y-3 rounded-xl border border-slate-200 bg-white p-8 dark:border-slate-800 dark:bg-slate-900">
                <Skeleton className="h-5 w-1/3" />
                <Skeleton className="h-4 w-full" />
                <Skeleton className="h-4 w-11/12" />
                <Skeleton className="h-4 w-4/5" />
              </div>
            ) : previewQuery.isError ? (
              <ErrorState
                message={(previewQuery.error as Error).message}
                onRetry={() => previewQuery.refetch()}
              />
            ) : (
              <div className="mx-auto max-w-3xl rounded-xl border border-slate-200 bg-white p-6 shadow-xs sm:p-8 dark:border-slate-800 dark:bg-slate-900">
                <div className="mb-4 flex items-center justify-between border-b border-slate-100 pb-2 text-xs text-slate-500 dark:border-slate-800 dark:text-slate-400">
                  <span>Contenido extraído — Página {page}</span>
                  <span>{activePageText.length.toLocaleString("es-ES")} caracteres</span>
                </div>
                {activePageText.trim() ? (
                  <div className="whitespace-pre-wrap font-sans text-sm leading-7 text-slate-800 dark:text-slate-200">
                    {renderHighlightedText(activePageText, viewerTarget?.highlightQuote)}
                  </div>
                ) : (
                  <p className="py-8 text-center text-xs text-slate-500 dark:text-slate-400">
                    Esta página no contiene texto seleccionable extraído. Si es un PDF escaneado,
                    prueba la pestaña “Vista PDF original”.
                  </p>
                )}
              </div>
            )
          ) : (
            <div className="flex min-h-[420px] flex-col items-center justify-center">
              {pdfError ? (
                <ErrorState message={pdfError} />
              ) : (
                <div className="relative rounded-lg border border-slate-300 bg-white shadow-md dark:border-slate-700">
                  {pdfRendering && (
                    <div className="absolute inset-0 z-10 flex items-center justify-center rounded-lg bg-slate-950/35 backdrop-blur-[1px]">
                      <Loader2 className="h-6 w-6 animate-spin text-white" />
                    </div>
                  )}
                  <canvas ref={canvasRef} className="block rounded-lg" />
                </div>
              )}
            </div>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
