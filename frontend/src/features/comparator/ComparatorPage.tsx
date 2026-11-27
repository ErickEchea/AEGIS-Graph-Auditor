import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  Bot,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  FileText,
  GitCompareArrows,
  Scale,
} from "lucide-react";
import { documentsApi, findingsApi } from "@/services/endpoints";
import { useAuthStore } from "@/stores/authStore";
import { useUIStore } from "@/stores/uiStore";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Select } from "@/components/ui/input";
import { EmptyState, Skeleton } from "@/components/ui/skeleton";
import { formatPercent } from "@/utils/format";
import type { ClauseComparisonResponse } from "@/types/api";

function DocumentPane({
  title,
  docId,
  page,
  onPageChange,
}: {
  title: string;
  docId: string;
  page: number;
  onPageChange: (next: number) => void;
}) {
  const previewQuery = useQuery({
    queryKey: ["compare-preview", docId, page],
    enabled: Boolean(docId),
    queryFn: () => documentsApi.preview(docId, { page_from: page, page_to: page }),
  });

  const total = Math.max(1, previewQuery.data?.page_count ?? 1);
  const text = previewQuery.data?.pages[0]?.text ?? "";

  return (
    <Card className="flex flex-col">
      <CardHeader className="flex-row items-center justify-between py-3">
        <CardTitle className="truncate">{previewQuery.data?.original_filename || title}</CardTitle>
        {docId && (
          <div className="flex items-center gap-1">
            <Button
              size="icon"
              variant="outline"
              className="h-7 w-7"
              disabled={page <= 1}
              onClick={() => onPageChange(Math.max(1, page - 1))}
            >
              <ChevronLeft className="h-3.5 w-3.5" />
            </Button>
            <span className="px-2 text-[11px] font-medium text-slate-600 dark:text-slate-300">
              Pág. {page} / {total}
            </span>
            <Button
              size="icon"
              variant="outline"
              className="h-7 w-7"
              disabled={page >= total}
              onClick={() => onPageChange(Math.min(total, page + 1))}
            >
              <ChevronRight className="h-3.5 w-3.5" />
            </Button>
          </div>
        )}
      </CardHeader>
      <CardContent className="h-[420px] overflow-y-auto p-5">
        {!docId ? (
          <EmptyState
            className="h-full"
            icon={<FileText className="h-5 w-5" />}
            title="Selecciona un documento"
            description="Elige un documento arriba para inspeccionar su texto página por página."
          />
        ) : previewQuery.isLoading ? (
          <div className="space-y-3">
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-5/6" />
          </div>
        ) : (
          <div className="whitespace-pre-wrap text-xs leading-6 text-slate-800 dark:text-slate-200">
            {text || "Sin texto extraído en esta página."}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

export function ComparatorPage() {
  const workspaceId = useAuthStore((s) => s.activeWorkspaceId);
  const { openDocumentViewer, pushToast } = useUIStore();
  const queryClient = useQueryClient();

  const [docA, setDocA] = useState("");
  const [docB, setDocB] = useState("");
  const [pageA, setPageA] = useState(1);
  const [pageB, setPageB] = useState(1);
  const [comparison, setComparison] = useState<ClauseComparisonResponse | null>(null);

  const docsQuery = useQuery({
    queryKey: ["comparator-docs", workspaceId],
    enabled: Boolean(workspaceId),
    queryFn: () => documentsApi.list(workspaceId!, { page: 1, page_size: 100 }),
  });

  const compareMut = useMutation({
    mutationFn: () =>
      findingsApi.compareClauses({
        workspace_id: workspaceId!,
        document_a_id: docA,
        document_b_id: docB,
        min_similarity: 0.45,
        persist_findings: true,
      }),
    onSuccess: (res) => {
      setComparison(res);
      queryClient.invalidateQueries({ queryKey: ["audit-findings", workspaceId] });
      pushToast({
        variant: "success",
        title: "Comparación de cláusulas completada",
        description: `${res.matches.length} par(es) de cláusulas analíticamente comparables identificados.`,
      });
    },
    onError: (err) =>
      pushToast({ variant: "error", title: "Error al comparar", description: (err as Error).message }),
  });

  const docs = docsQuery.data?.items ?? [];
  const docAObj = docs.find((d) => d.id === docA);
  const docBObj = docs.find((d) => d.id === docB);

  const compareQuestion =
    docAObj && docBObj
      ? `Compara las cláusulas, penalizaciones, obligaciones, fechas y montos entre "${docAObj.original_filename}" y "${docBObj.original_filename}", señalando coincidencias y diferencias con sus citas exactas.`
      : "";

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-slate-50">
            Comparador Documental y de Cláusulas
          </h1>
          <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
            Compara cláusulas mediante similitud semántica + léxica con diferencias textuales explícitas (señales analíticas, nunca equivalencia jurídica).
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            disabled={!docA || !docB || docA === docB}
            loading={compareMut.isPending}
            onClick={() => compareMut.mutate()}
          >
            <Scale className="h-4 w-4" />
            Comparar cláusulas
          </Button>
          {docAObj && docBObj && (
            <Button size="sm" variant="outline" asChild>
              <Link to={`/intelligence?q=${encodeURIComponent(compareQuestion)}`}>
                <Bot className="h-4 w-4" />
                Consultar GraphRAG
              </Link>
            </Button>
          )}
        </div>
      </div>

      {/* Document Selectors */}
      <Card>
        <CardContent className="grid grid-cols-1 gap-4 p-4 md:grid-cols-11 md:items-center">
          <div className="md:col-span-5">
            <Select
              aria-label="Documento A"
              value={docA}
              onChange={(e) => {
                setDocA(e.target.value);
                setPageA(1);
                setComparison(null);
              }}
            >
              <option value="">Seleccionar Documento A...</option>
              {docs.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.original_filename} (v{d.version_number})
                </option>
              ))}
            </Select>
          </div>
          <div className="flex justify-center md:col-span-1">
            <GitCompareArrows className="h-5 w-5 text-indigo-500" />
          </div>
          <div className="md:col-span-5">
            <Select
              aria-label="Documento B"
              value={docB}
              onChange={(e) => {
                setDocB(e.target.value);
                setPageB(1);
                setComparison(null);
              }}
            >
              <option value="">Seleccionar Documento B...</option>
              {docs.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.original_filename} (v{d.version_number})
                </option>
              ))}
            </Select>
          </div>
        </CardContent>
      </Card>

      {/* Automated Clause Comparison Results */}
      {comparison && (
        <Card>
          <CardHeader>
            <CardTitle>
              Cláusulas comparables detectadas ({comparison.matches.length})
            </CardTitle>
            <CardDescription>{comparison.disclaimer}</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {comparison.matches.length === 0 ? (
              <EmptyState
                icon={<AlertCircle className="h-5 w-5" />}
                title="Sin coincidencias por encima del umbral analítico"
                description="Los documentos seleccionados no presentan cláusulas semántica o léxicamente comparables."
              />
            ) : (
              comparison.matches.map((m, idx) => (
                <div
                  key={`${m.chunk_a_id}-${m.chunk_b_id}-${idx}`}
                  className="space-y-3 rounded-xl border border-slate-200 p-4 text-xs dark:border-slate-800"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="indigo">
                        Similitud combinada {formatPercent(m.combined_score)}
                      </Badge>
                      <Badge variant="cyan">Semántica {formatPercent(m.semantic_similarity)}</Badge>
                      <Badge variant="neutral">Léxica {formatPercent(m.lexical_similarity)}</Badge>
                    </div>
                    <div className="flex flex-wrap gap-1">
                      {m.shared_signals.map((sig) => (
                        <Badge key={sig} variant="outline">
                          {sig}
                        </Badge>
                      ))}
                    </div>
                  </div>

                  {/* Side-by-side clause excerpts */}
                  <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                    <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3 dark:border-slate-800 dark:bg-slate-950/60">
                      <div className="mb-1.5 flex items-center justify-between">
                        <span className="font-semibold text-slate-900 dark:text-slate-100">
                          A: {m.clause_a_title}
                        </span>
                        <Button
                          size="sm"
                          variant="outline"
                          className="h-6 px-2 text-[10px]"
                          onClick={() =>
                            openDocumentViewer({
                              documentId: comparison.document_a_id,
                              filename: comparison.document_a_filename,
                              initialPage: m.clause_a_page,
                              highlightQuote: m.clause_a_excerpt,
                            })
                          }
                        >
                          <ExternalLink className="h-2.5 w-2.5" />
                          Pág. {m.clause_a_page}
                        </Button>
                      </div>
                      <p className="leading-relaxed text-slate-600 dark:text-slate-300">
                        {m.clause_a_excerpt}
                      </p>
                    </div>

                    <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3 dark:border-slate-800 dark:bg-slate-950/60">
                      <div className="mb-1.5 flex items-center justify-between">
                        <span className="font-semibold text-slate-900 dark:text-slate-100">
                          B: {m.clause_b_title}
                        </span>
                        <Button
                          size="sm"
                          variant="outline"
                          className="h-6 px-2 text-[10px]"
                          onClick={() =>
                            openDocumentViewer({
                              documentId: comparison.document_b_id,
                              filename: comparison.document_b_filename,
                              initialPage: m.clause_b_page,
                              highlightQuote: m.clause_b_excerpt,
                            })
                          }
                        >
                          <ExternalLink className="h-2.5 w-2.5" />
                          Pág. {m.clause_b_page}
                        </Button>
                      </div>
                      <p className="leading-relaxed text-slate-600 dark:text-slate-300">
                        {m.clause_b_excerpt}
                      </p>
                    </div>
                  </div>

                  {/* Deterministic Textual Differences */}
                  <div className="rounded-lg border border-amber-200/80 bg-amber-50/50 p-3 dark:border-amber-500/25 dark:bg-amber-950/20">
                    <p className="font-semibold text-amber-900 dark:text-amber-200">
                      Diferencias textuales y cuantitativas señaladas:
                    </p>
                    <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11px] text-amber-900/90 dark:text-amber-200/90">
                      {m.textual_differences.map((d, i) => (
                        <li key={i}>{d}</li>
                      ))}
                    </ul>
                  </div>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      )}

      {/* Side-by-Side Full Document Reader */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <DocumentPane title="Documento A" docId={docA} page={pageA} onPageChange={setPageA} />
        <DocumentPane title="Documento B" docId={docB} page={pageB} onPageChange={setPageB} />
      </div>
    </div>
  );
}
