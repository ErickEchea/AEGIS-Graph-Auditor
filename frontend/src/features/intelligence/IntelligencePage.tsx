import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  ExternalLink,
  FileSearch,
  History,
  Loader2,
  Network,
  Plus,
  Send,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { graphragApi, projectsApi } from "@/services/endpoints";
import { useAuthStore } from "@/stores/authStore";
import { useUIStore } from "@/stores/uiStore";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Select, Textarea } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { EmptyState } from "@/components/ui/skeleton";
import { CytoscapeGraphCanvas } from "@/components/shared/CytoscapeGraphCanvas";
import { formatDateTime, formatPercent, getEntityColor } from "@/utils/format";
import type {
  GraphRAGQueryResponse,
  QueryRunSummaryOut,
  SubgraphResponse,
  VerifiedCitationOut,
  VerifiedFindingOut,
} from "@/types/api";

interface DisplayTurn {
  id: string;
  question: string;
  hasSufficientEvidence: boolean;
  directAnswer: string;
  findings: VerifiedFindingOut[];
  entitiesInvolved: { entity_id: string; canonical_name: string; entity_type: string }[];
  relationshipsFound: {
    claim_id: string;
    subject_name: string;
    predicate: string;
    object_name: string;
    confidence: number;
    clause_ref?: string | null;
    supporting_citations: string[];
  }[];
  citations: VerifiedCitationOut[];
  confidence: number;
  limitations: string;
  llmModel: string;
  embeddingModel: string;
  vectorHits: number;
  fulltextHits: number;
  graphNodes: number;
  latencyMs: number;
  subgraph: SubgraphResponse;
  createdAt: string;
}

function mapResponseToTurn(r: GraphRAGQueryResponse): DisplayTurn {
  return {
    id: r.query_run_id,
    question: r.question,
    hasSufficientEvidence: r.has_sufficient_evidence,
    directAnswer: r.direct_answer,
    findings: r.findings,
    entitiesInvolved: r.entities_involved,
    relationshipsFound: r.relationships_found,
    citations: r.citations,
    confidence: r.confidence,
    limitations: r.limitations,
    llmModel: r.llm_model,
    embeddingModel: r.embedding_model,
    vectorHits: r.retrieval_metrics.vector_hits,
    fulltextHits: r.retrieval_metrics.fulltext_hits,
    graphNodes: r.subgraph.total_nodes,
    latencyMs: r.retrieval_metrics.latency_ms,
    subgraph: r.subgraph,
    createdAt: r.created_at,
  };
}

function mapSummaryToTurn(r: QueryRunSummaryOut): DisplayTurn {
  return {
    id: r.id,
    question: r.question_text,
    hasSufficientEvidence: r.has_sufficient_evidence,
    directAnswer: r.answer_markdown,
    findings: r.structured_findings_json?.findings ?? [],
    entitiesInvolved: r.structured_findings_json?.entities_involved ?? [],
    relationshipsFound: r.structured_findings_json?.relationships_found ?? [],
    citations: r.citations ?? [],
    confidence: r.confidence_score,
    limitations: r.limitations_text || "",
    llmModel: r.llm_model,
    embeddingModel: r.embedding_model,
    vectorHits: r.vector_hits_count,
    fulltextHits: r.fulltext_hits_count,
    graphNodes: r.graph_nodes_count,
    latencyMs: r.latency_ms,
    subgraph: r.subgraph_snapshot_json || {
      workspace_id: "",
      nodes: [],
      edges: [],
      truncated: false,
      total_nodes: 0,
      total_edges: 0,
    },
    createdAt: r.created_at,
  };
}

export function IntelligencePage() {
  const workspaceId = useAuthStore((s) => s.activeWorkspaceId);
  const { openDocumentViewer, pushToast } = useUIStore();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();

  const [question, setQuestion] = useState("");
  const [projectId, setProjectId] = useState("");
  const [maxHops, setMaxHops] = useState(2);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [turns, setTurns] = useState<DisplayTurn[]>([]);
  const [selectedTurnId, setSelectedTurnId] = useState<string | null>(null);
  const [activeCitationLabel, setActiveCitationLabel] = useState<string | null>(null);
  const autoQueryHandledRef = useRef(false);

  const projectsQuery = useQuery({
    queryKey: ["projects-select", workspaceId],
    enabled: Boolean(workspaceId),
    queryFn: () => projectsApi.list(workspaceId!, { page: 1, page_size: 100 }),
  });

  const suggestionsQuery = useQuery({
    queryKey: ["graphrag-suggestions", workspaceId],
    enabled: Boolean(workspaceId),
    queryFn: () => graphragApi.suggestions(workspaceId!),
  });

  const sessionsQuery = useQuery({
    queryKey: ["query-sessions", workspaceId],
    enabled: Boolean(workspaceId),
    queryFn: () => graphragApi.listSessions(workspaceId!),
  });

  const sessionRunsQuery = useQuery({
    queryKey: ["query-session-runs", activeSessionId],
    enabled: Boolean(activeSessionId),
    queryFn: () => graphragApi.sessionRuns(activeSessionId!),
  });

  useEffect(() => {
    if (sessionRunsQuery.data && activeSessionId) {
      const mapped = sessionRunsQuery.data.map(mapSummaryToTurn);
      setTurns(mapped);
      if (mapped.length > 0) {
        setSelectedTurnId(mapped[mapped.length - 1].id);
      }
    }
  }, [sessionRunsQuery.data, activeSessionId]);

  const queryMut = useMutation({
    mutationFn: (qText: string) =>
      graphragApi.query({
        workspace_id: workspaceId!,
        project_id: projectId || null,
        session_id: activeSessionId,
        question: qText,
        top_k: 8,
        max_hops: maxHops,
      }),
    onSuccess: (res) => {
      const newTurn = mapResponseToTurn(res);
      setActiveSessionId(res.session_id);
      setTurns((prev) => [...prev.filter((t) => t.id !== newTurn.id), newTurn]);
      setSelectedTurnId(newTurn.id);
      setActiveCitationLabel(null);
      setQuestion("");
      queryClient.invalidateQueries({ queryKey: ["query-sessions", workspaceId] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-metrics", workspaceId] });
    },
    onError: (err) => {
      pushToast({
        variant: "error",
        title: "Error al ejecutar consulta GraphRAG",
        description: (err as Error).message,
      });
    },
  });

  // Handle direct query launch from URL (?q=...)
  useEffect(() => {
    const initialQ = searchParams.get("q");
    if (initialQ && workspaceId && !autoQueryHandledRef.current) {
      autoQueryHandledRef.current = true;
      setQuestion(initialQ);
      setSearchParams({}, { replace: true });
      queryMut.mutate(initialQ);
    }
  }, [searchParams, workspaceId, setSearchParams, queryMut]);

  const activeTurn = useMemo(
    () => turns.find((t) => t.id === selectedTurnId) ?? turns[turns.length - 1] ?? null,
    [turns, selectedTurnId]
  );

  const handleSubmit = (e?: React.FormEvent) => {
    e?.preventDefault();
    const trimmed = question.trim();
    if (!trimmed || !workspaceId || queryMut.isPending) return;
    queryMut.mutate(trimmed);
  };

  const startNewSession = () => {
    setActiveSessionId(null);
    setTurns([]);
    setSelectedTurnId(null);
    setActiveCitationLabel(null);
  };

  const openCitation = (cit: VerifiedCitationOut) => {
    setActiveCitationLabel(cit.citation_label);
    openDocumentViewer({
      documentId: cit.document_id,
      versionId: cit.document_version_id,
      filename: `${cit.filename} (v${cit.version_number})`,
      initialPage: cit.page_start,
      highlightQuote: cit.quote_excerpt,
    });
  };

  const renderAnswerWithClickableCitations = (text: string, citations: VerifiedCitationOut[]) => {
    const citMap = new Map(citations.map((c) => [c.citation_label.toUpperCase(), c]));
    const parts = text.split(/(\[E\d+\])/gi);
    return parts.map((part, idx) => {
      const m = part.match(/^\[(E\d+)\]$/i);
      if (m) {
        const key = m[1].toUpperCase();
        const cit = citMap.get(key);
        if (cit) {
          return (
            <button
              key={idx}
              type="button"
              onClick={() => openCitation(cit)}
              title={`Abrir ${cit.filename} — Pág. ${cit.page_start}`}
              className="mx-0.5 inline-flex items-center rounded bg-indigo-100 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-indigo-700 transition-colors hover:bg-indigo-600 hover:text-white dark:bg-indigo-500/25 dark:text-indigo-300 dark:hover:bg-indigo-500 dark:hover:text-white cursor-pointer"
            >
              [{key}]
            </button>
          );
        }
      }
      return <span key={idx}>{part}</span>;
    });
  };

  return (
    <div className="space-y-4">
      {/* Header & Controls */}
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-slate-50">
              Asistente Inteligente GraphRAG
            </h1>
            <Badge variant="cyan">Híbrido Vector + Léxico + Grafo</Badge>
          </div>
          <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
            Respuestas fundamentadas exclusivamente en evidencias verificadas con subgrafo interactivo y salto exacto a página.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Select
            aria-label="Historial de sesiones"
            className="h-8 w-52 text-xs"
            value={activeSessionId ?? ""}
            onChange={(e) => {
              const val = e.target.value;
              if (!val) startNewSession();
              else setActiveSessionId(val);
            }}
          >
            <option value="">Nueva conversación...</option>
            {(sessionsQuery.data ?? []).map((s) => (
              <option key={s.id} value={s.id}>
                {s.title.slice(0, 38)} ({s.runs_count})
              </option>
            ))}
          </Select>

          <Select
            aria-label="Ámbito de proyecto"
            className="h-8 w-44 text-xs"
            value={projectId}
            onChange={(e) => setProjectId(e.target.value)}
          >
            <option value="">Todo el workspace</option>
            {(projectsQuery.data?.items ?? []).map((p) => (
              <option key={p.id} value={p.id}>
                {p.code} — {p.name}
              </option>
            ))}
          </Select>

          <Select
            aria-label="Saltos del grafo"
            className="h-8 w-28 text-xs"
            value={maxHops}
            onChange={(e) => setMaxHops(Number(e.target.value))}
          >
            <option value={1}>1 salto</option>
            <option value={2}>2 saltos</option>
            <option value={3}>3 saltos</option>
          </Select>

          <Button size="sm" variant="outline" onClick={startNewSession}>
            <Plus className="h-3.5 w-3.5" />
            Nueva
          </Button>
        </div>
      </div>

      {/* 3-Panel Responsive Workspace */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        {/* PANEL 1: Conversation & Grounded Answer (5 cols on xl) */}
        <Card className="flex flex-col xl:col-span-5 xl:h-[calc(100vh-195px)]">
          <CardHeader className="flex-row items-center justify-between py-3">
            <CardTitle className="flex items-center gap-2">
              <Bot className="h-4 w-4 text-indigo-500" />
              Conversación fundamentada
            </CardTitle>
            {sessionsQuery.data && sessionsQuery.data.length > 0 && (
              <span className="inline-flex items-center gap-1 text-[11px] text-slate-400">
                <History className="h-3 w-3" />
                {sessionsQuery.data.length} sesiones
              </span>
            )}
          </CardHeader>

          <div className="flex-1 space-y-4 overflow-y-auto p-4">
            {turns.length === 0 && !queryMut.isPending ? (
              <div className="space-y-4 py-4">
                <div className="rounded-xl border border-indigo-200/70 bg-indigo-50/50 p-4 dark:border-indigo-500/20 dark:bg-indigo-950/20">
                  <div className="flex items-center gap-2 text-xs font-semibold text-indigo-800 dark:text-indigo-300">
                    <Sparkles className="h-4 w-4" />
                    Consultas sugeridas sobre tu grafo actual
                  </div>
                  <p className="mt-1 text-[11px] text-slate-600 dark:text-slate-400">
                    Haz clic en cualquier consulta para ejecutarla con recuperación híbrida RRF:
                  </p>
                  <div className="mt-3 flex flex-col gap-2">
                    {(suggestionsQuery.data ?? []).map((sugg) => (
                      <button
                        key={sugg}
                        type="button"
                        onClick={() => queryMut.mutate(sugg)}
                        className="rounded-lg border border-slate-200/90 bg-white px-3 py-2 text-left text-xs text-slate-700 transition-all hover:border-indigo-400 hover:bg-indigo-50/40 dark:border-slate-700/80 dark:bg-slate-900 dark:text-slate-200 dark:hover:border-indigo-500/60 cursor-pointer"
                      >
                        {sugg}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            ) : (
              turns.map((turn) => {
                const isSelected = activeTurn?.id === turn.id;
                return (
                  <div
                    key={turn.id}
                    onClick={() => setSelectedTurnId(turn.id)}
                    className={`space-y-3 rounded-xl border p-4 transition-all cursor-pointer ${
                      isSelected
                        ? "border-indigo-400/80 bg-white shadow-xs dark:border-indigo-500/60 dark:bg-slate-900"
                        : "border-slate-200/80 bg-slate-50/50 hover:border-slate-300 dark:border-slate-800 dark:bg-slate-900/50"
                    }`}
                  >
                    {/* User Question */}
                    <div className="rounded-lg bg-slate-100 px-3 py-2 text-xs font-medium text-slate-800 dark:bg-slate-800 dark:text-slate-100">
                      {turn.question}
                    </div>

                    {/* Evidence Status + Metrics */}
                    <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                      {turn.hasSufficientEvidence ? (
                        <Badge variant="success">
                          <ShieldCheck className="h-3 w-3" />
                          Verificado ({formatPercent(turn.confidence)})
                        </Badge>
                      ) : (
                        <Badge variant="warning">
                          <AlertTriangle className="h-3 w-3" />
                          Sin evidencia suficiente
                        </Badge>
                      )}
                      <Badge variant="neutral">
                        Vec: {turn.vectorHits} • Léx: {turn.fulltextHits} • Nodos: {turn.graphNodes}
                      </Badge>
                      <span className="ml-auto text-[10px] text-slate-400">
                        {(turn.latencyMs / 1000).toFixed(1)}s • {turn.llmModel}
                      </span>
                    </div>

                    {/* Direct Answer */}
                    <div className="text-sm leading-relaxed text-slate-800 dark:text-slate-100">
                      {renderAnswerWithClickableCitations(turn.directAnswer, turn.citations)}
                    </div>

                    {/* Verified Findings */}
                    {turn.findings.length > 0 && (
                      <div className="space-y-1.5 border-t border-slate-100 pt-2.5 dark:border-slate-800">
                        <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                          Hallazgos respaldados ({turn.findings.length})
                        </p>
                        <ul className="space-y-1.5">
                          {turn.findings.map((f, idx) => (
                            <li
                              key={idx}
                              className="flex items-start gap-2 rounded-lg bg-slate-50 px-2.5 py-2 text-xs dark:bg-slate-950/60"
                            >
                              <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-500" />
                              <div className="min-w-0 flex-1">
                                <p className="text-slate-700 dark:text-slate-200">{f.statement}</p>
                                <div className="mt-1 flex flex-wrap items-center gap-1">
                                  {f.citations.map((lbl) => {
                                    const cit = turn.citations.find(
                                      (c) => c.citation_label.toUpperCase() === lbl.toUpperCase()
                                    );
                                    return (
                                      <button
                                        key={lbl}
                                        type="button"
                                        onClick={(ev) => {
                                          ev.stopPropagation();
                                          if (cit) openCitation(cit);
                                        }}
                                        className="rounded bg-indigo-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-indigo-700 hover:bg-indigo-600 hover:text-white dark:bg-indigo-500/20 dark:text-indigo-300 cursor-pointer"
                                      >
                                        [{lbl}]
                                      </button>
                                    );
                                  })}
                                  <span className="text-[10px] text-slate-400">
                                    Confianza {formatPercent(f.confidence)}
                                  </span>
                                </div>
                              </div>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {/* Involved Entities Chips */}
                    {turn.entitiesInvolved.length > 0 && (
                      <div className="flex flex-wrap gap-1.5 pt-1">
                        {turn.entitiesInvolved.slice(0, 8).map((e) => (
                          <Link
                            key={e.entity_id}
                            to={`/graph?centerEntityId=${encodeURIComponent(e.entity_id)}`}
                            onClick={(ev) => ev.stopPropagation()}
                            className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-white px-2 py-0.5 text-[10px] font-medium text-slate-700 hover:border-indigo-400 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-300"
                          >
                            <span
                              className="h-2 w-2 rounded-full"
                              style={{ backgroundColor: getEntityColor(e.entity_type).bg }}
                            />
                            {e.canonical_name}
                          </Link>
                        ))}
                      </div>
                    )}

                    {/* Limitations & Date */}
                    {turn.limitations && (
                      <p className="border-t border-slate-100 pt-2 text-[11px] italic text-slate-500 dark:border-slate-800 dark:text-slate-400">
                        {turn.limitations}
                      </p>
                    )}
                    <p className="text-[10px] text-slate-400">{formatDateTime(turn.createdAt)}</p>
                  </div>
                );
              })
            )}

            {queryMut.isPending && (
              <div className="flex items-center gap-3 rounded-xl border border-indigo-200 bg-indigo-50/70 p-4 text-xs text-indigo-900 dark:border-indigo-500/30 dark:bg-indigo-950/30 dark:text-indigo-200">
                <Loader2 className="h-4 w-4 animate-spin shrink-0" />
                <div>
                  <p className="font-semibold">Ejecutando pipeline GraphRAG híbrido...</p>
                  <p className="mt-0.5 text-[11px] opacity-80">
                    Vectorizando consulta → búsqueda léxica + Neo4j multi-salto → fusión RRF → verificación de citas...
                  </p>
                </div>
              </div>
            )}
          </div>

          {/* Query Composer */}
          <form
            onSubmit={handleSubmit}
            className="border-t border-slate-100 bg-slate-50/70 p-3 dark:border-slate-800 dark:bg-slate-950/60"
          >
            <div className="flex gap-2">
              <Textarea
                rows={2}
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    handleSubmit();
                  }
                }}
                placeholder="Ej: ¿Qué proveedores comparten cláusulas de penalización similares con el Proyecto X y en qué documentos aparecen?"
                className="min-h-[58px] resize-none text-xs"
              />
              <Button
                type="submit"
                size="icon"
                className="h-auto w-11 shrink-0"
                disabled={!question.trim() || queryMut.isPending}
                aria-label="Enviar consulta"
              >
                {queryMut.isPending ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Send className="h-4 w-4" />
                )}
              </Button>
            </div>
          </form>
        </Card>

        {/* PANEL 2 + 3: Live Subgraph + Verified Evidence Panel (7 cols on xl) */}
        <div className="grid grid-cols-1 gap-4 xl:col-span-7 xl:h-[calc(100vh-195px)] xl:grid-cols-12">
          {/* Subgraph Panel (7 of 12) */}
          <Card className="flex flex-col overflow-hidden xl:col-span-7">
            <CardHeader className="flex-row items-center justify-between py-3">
              <CardTitle className="flex items-center gap-2">
                <Network className="h-4 w-4 text-cyan-500" />
                Subgrafo de la consulta
              </CardTitle>
              <Button size="sm" variant="ghost" asChild>
                <Link to="/graph" className="text-xs">
                  Abrir explorador
                  <ExternalLink className="h-3 w-3" />
                </Link>
              </Button>
            </CardHeader>
            <CardContent className="flex-1 p-3">
              <CytoscapeGraphCanvas
                subgraph={activeTurn?.subgraph}
                compact
                heightClass="h-[380px] xl:h-[calc(100vh-330px)]"
              />
            </CardContent>
          </Card>

          {/* Verified Citations & Discovered Relations Panel (5 of 12) */}
          <Card className="flex flex-col overflow-hidden xl:col-span-5">
            <Tabs defaultValue="citations" className="flex h-full flex-col">
              <div className="border-b border-slate-100 px-3 py-2.5 dark:border-slate-800">
                <TabsList className="w-full">
                  <TabsTrigger value="citations" className="flex-1">
                    Evidencias ({activeTurn?.citations.length ?? 0})
                  </TabsTrigger>
                  <TabsTrigger value="relations" className="flex-1">
                    Relaciones ({activeTurn?.relationshipsFound.length ?? 0})
                  </TabsTrigger>
                </TabsList>
              </div>

              <TabsContent value="citations" className="flex-1 space-y-2.5 overflow-y-auto p-3">
                {!activeTurn || activeTurn.citations.length === 0 ? (
                  <EmptyState
                    className="py-10"
                    icon={<FileSearch className="h-5 w-5" />}
                    title="Sin citas seleccionadas"
                    description="Ejecuta una consulta para inspeccionar las evidencias verificadas con página exacta."
                  />
                ) : (
                  activeTurn.citations.map((cit) => (
                    <div
                      key={`${cit.citation_label}-${cit.chunk_id}`}
                      className={`rounded-xl border p-3 text-xs transition-all ${
                        activeCitationLabel === cit.citation_label
                          ? "border-indigo-400 bg-indigo-50/40 dark:border-indigo-500/60 dark:bg-indigo-950/30"
                          : "border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5 min-w-0">
                          <Badge variant="indigo" className="font-mono">
                            {cit.citation_label}
                          </Badge>
                          <span className="truncate font-semibold text-slate-900 dark:text-slate-100">
                            {cit.filename}
                          </span>
                        </div>
                        <Badge variant="neutral" className="shrink-0">
                          Pág. {cit.page_start}
                          {cit.page_end !== cit.page_start ? `–${cit.page_end}` : ""}
                        </Badge>
                      </div>

                      {cit.section_title && (
                        <p className="mt-1 text-[11px] font-medium text-slate-500 dark:text-slate-400">
                          {cit.section_title}
                        </p>
                      )}

                      <blockquote className="mt-2 rounded-lg border-l-2 border-amber-400 bg-amber-50/50 px-2.5 py-1.5 text-[11px] italic leading-relaxed text-slate-700 dark:bg-amber-950/20 dark:text-slate-300">
                        “{cit.quote_excerpt}”
                      </blockquote>

                      {cit.supported_relationship && (
                        <p className="mt-2 font-mono text-[10px] text-cyan-700 dark:text-cyan-400">
                          {cit.supported_relationship}
                        </p>
                      )}

                      <div className="mt-2.5 flex items-center justify-between gap-2">
                        <div className="flex flex-wrap gap-1">
                          {cit.retrieval_channels.map((ch) => (
                            <span
                              key={ch}
                              className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-500 dark:bg-slate-800 dark:text-slate-400"
                            >
                              {ch}
                            </span>
                          ))}
                        </div>
                        <Button size="sm" variant="outline" className="h-7 px-2.5 text-[11px]" onClick={() => openCitation(cit)}>
                          <ExternalLink className="h-3 w-3" />
                          Abrir pág. {cit.page_start}
                        </Button>
                      </div>
                    </div>
                  ))
                )}
              </TabsContent>

              <TabsContent value="relations" className="flex-1 space-y-2.5 overflow-y-auto p-3">
                {!activeTurn || activeTurn.relationshipsFound.length === 0 ? (
                  <EmptyState
                    className="py-10"
                    icon={<Network className="h-5 w-5" />}
                    title="Sin relaciones en esta consulta"
                    description="Las afirmaciones (:Claim) descubiertas durante el recorrido aparecerán aquí."
                  />
                ) : (
                  activeTurn.relationshipsFound.map((rel) => (
                    <div
                      key={rel.claim_id}
                      className="rounded-xl border border-slate-200 bg-white p-3 text-xs dark:border-slate-800 dark:bg-slate-900"
                    >
                      <div className="flex flex-wrap items-center gap-1.5 font-medium text-slate-900 dark:text-slate-100">
                        <span>{rel.subject_name}</span>
                        <Badge variant="cyan" className="font-mono text-[10px]">
                          {rel.predicate}
                        </Badge>
                        <span>{rel.object_name}</span>
                      </div>
                      <div className="mt-1.5 flex items-center justify-between text-[11px] text-slate-500">
                        <span>{rel.clause_ref || "Evidencia directa"}</span>
                        <span>Confianza {formatPercent(rel.confidence)}</span>
                      </div>
                    </div>
                  ))
                )}
              </TabsContent>
            </Tabs>
          </Card>
        </div>
      </div>
    </div>
  );
}
