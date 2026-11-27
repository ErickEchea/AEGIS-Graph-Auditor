import { useEffect, useMemo, useRef, useState } from "react";
import cytoscape, { type Core, type ElementDefinition } from "cytoscape";
import fcose from "cytoscape-fcose";
import {
  Download,
  FileJson,
  Focus,
  Maximize,
  RefreshCcw,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/utils/cn";
import { useAuthStore } from "@/stores/authStore";
import type { SubgraphEdge, SubgraphNode, SubgraphResponse } from "@/types/api";
import { getEntityColor } from "@/utils/format";

let fcoseRegistered = false;
if (!fcoseRegistered) {
  cytoscape.use(fcose);
  fcoseRegistered = true;
}

type LayoutMode = "fcose" | "cose" | "concentric" | "breadthfirst";

interface CytoscapeGraphCanvasProps {
  subgraph: SubgraphResponse | null | undefined;
  heightClass?: string;
  selectedNodeId?: string | null;
  highlightedNodeIds?: string[];
  onSelectNode?: (node: SubgraphNode | null) => void;
  onSelectEdge?: (edge: SubgraphEdge | null) => void;
  onExpandNode?: (node: SubgraphNode) => void;
  compact?: boolean;
  className?: string;
}

function shapeForType(node: SubgraphNode): string {
  if (node.node_type === "Document") return "round-rectangle";
  switch ((node.entity_type || "").toUpperCase()) {
    case "PROJECT":
    case "CONTRACT":
      return "round-rectangle";
    case "CLAUSE":
    case "OBLIGATION":
    case "REGULATION":
      return "diamond";
    case "MONEY_AMOUNT":
    case "DATE":
      return "round-hexagon";
    default:
      return "ellipse";
  }
}

export function CytoscapeGraphCanvas({
  subgraph,
  heightClass = "h-[520px]",
  selectedNodeId,
  highlightedNodeIds,
  onSelectNode,
  onSelectEdge,
  onExpandNode,
  compact = false,
  className,
}: CytoscapeGraphCanvasProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const cyRef = useRef<Core | null>(null);
  const theme = useAuthStore((s) => s.theme);
  const [layoutMode, setLayoutMode] = useState<LayoutMode>("fcose");

  const nodeMap = useMemo(() => {
    const map = new Map<string, SubgraphNode>();
    for (const n of subgraph?.nodes ?? []) map.set(n.id, n);
    return map;
  }, [subgraph]);

  const edgeMap = useMemo(() => {
    const map = new Map<string, SubgraphEdge>();
    for (const e of subgraph?.edges ?? []) map.set(e.id, e);
    return map;
  }, [subgraph]);

  const elements = useMemo<ElementDefinition[]>(() => {
    if (!subgraph) return [];
    const nodes: ElementDefinition[] = subgraph.nodes.map((n) => {
      const palette = getEntityColor(n.node_type === "Document" ? "DOCUMENT" : n.entity_type);
      const size = Math.min(62, Math.max(30, 30 + Math.sqrt(Math.max(1, n.mention_count)) * 7));
      return {
        data: {
          id: n.id,
          label: n.label.length > 26 ? `${n.label.slice(0, 24)}…` : n.label,
          fullLabel: n.label,
          nodeType: n.node_type,
          entityType: n.entity_type || n.node_type,
          bg: palette.bg,
          border: palette.border,
          shape: shapeForType(n),
          size,
          isSeed: n.is_seed ? 1 : 0,
        },
      };
    });

    const edges: ElementDefinition[] = subgraph.edges.map((e) => ({
      data: {
        id: e.id,
        source: e.source,
        target: e.target,
        label: e.label,
        confidence: e.confidence,
        width: Math.max(1.5, Math.min(4.2, 1.5 + e.confidence * 2)),
      },
    }));

    return [...nodes, ...edges];
  }, [subgraph]);

  const runLayout = (cy: Core, mode: LayoutMode) => {
    if (cy.elements().length === 0) return;
    const opts =
      mode === "fcose"
        ? ({
            name: "fcose",
            animate: true,
            animationDuration: 420,
            randomize: true,
            fit: true,
            padding: 36,
            idealEdgeLength: 120,
            nodeRepulsion: 6500,
          } as cytoscape.LayoutOptions)
        : mode === "concentric"
          ? {
              name: "concentric",
              animate: true,
              fit: true,
              padding: 36,
              minNodeSpacing: 44,
            }
          : mode === "breadthfirst"
            ? {
                name: "breadthfirst",
                directed: true,
                animate: true,
                fit: true,
                padding: 36,
                spacingFactor: 1.25,
              }
            : {
                name: "cose",
                animate: true,
                fit: true,
                padding: 36,
                idealEdgeLength: () => 110,
              };
    cy.layout(opts).run();
  };

  useEffect(() => {
    if (!containerRef.current) return;

    const isDark = theme === "dark";
    const textColor = isDark ? "#e2e8f0" : "#0f172a";
    const edgeColor = isDark ? "#475569" : "#94a3b8";
    const edgeLabelBg = isDark ? "#0f172a" : "#ffffff";

    const cy = cytoscape({
      container: containerRef.current,
      elements,
      minZoom: 0.25,
      maxZoom: 3.0,
      wheelSensitivity: 0.25,
      style: [
        {
          selector: "node",
          style: {
            label: "data(label)",
            "background-color": "data(bg)",
            "border-color": "data(border)",
            "border-width": 2,
            shape: "data(shape)" as unknown as cytoscape.Css.NodeShape,
            width: "data(size)",
            height: "data(size)",
            color: textColor,
            "font-size": 10.5,
            "font-weight": 600,
            "font-family": "Inter, system-ui, sans-serif",
            "text-valign": "bottom",
            "text-halign": "center",
            "text-margin-y": 6,
            "text-wrap": "wrap",
            "text-max-width": "120px",
            "text-background-color": edgeLabelBg,
            "text-background-opacity": 0.78,
            "text-background-padding": "2px",
            "text-background-shape": "roundrectangle",
            "overlay-padding": 4,
          },
        },
        {
          selector: "node[isSeed = 1]",
          style: {
            "border-color": "#22d3ee",
            "border-width": 4,
          },
        },
        {
          selector: "edge",
          style: {
            width: "data(width)",
            "line-color": edgeColor,
            "target-arrow-color": edgeColor,
            "target-arrow-shape": "triangle",
            "curve-style": "bezier",
            label: "data(label)",
            "font-size": 9,
            "font-weight": 500,
            color: isDark ? "#94a3b8" : "#475569",
            "text-rotation": "autorotate",
            "text-background-color": edgeLabelBg,
            "text-background-opacity": 0.88,
            "text-background-padding": "2px",
            "text-background-shape": "roundrectangle",
          },
        },
        {
          selector: "node:selected, node.aegis-selected",
          style: {
            "border-color": "#f59e0b",
            "border-width": 4,
            "z-index": 20,
          },
        },
        {
          selector: "edge:selected",
          style: {
            "line-color": "#6366f1",
            "target-arrow-color": "#6366f1",
            width: 3.5,
            color: "#6366f1",
            "z-index": 20,
          },
        },
        {
          selector: ".aegis-dimmed",
          style: {
            opacity: 0.18,
          },
        },
        {
          selector: ".aegis-highlighted",
          style: {
            opacity: 1,
            "border-color": "#22d3ee",
            "border-width": 4,
            "line-color": "#22d3ee",
            "target-arrow-color": "#22d3ee",
            "z-index": 30,
          },
        },
      ],
    });

    cyRef.current = cy;

    cy.on("tap", "node", (ev) => {
      const id = ev.target.id();
      onSelectEdge?.(null);
      onSelectNode?.(nodeMap.get(id) ?? null);
    });

    cy.on("dbltap", "node", (ev) => {
      const id = ev.target.id();
      const targetNode = nodeMap.get(id);
      if (targetNode && targetNode.node_type === "Entity") {
        onExpandNode?.(targetNode);
      }
    });

    cy.on("tap", "edge", (ev) => {
      const id = ev.target.id();
      onSelectNode?.(null);
      onSelectEdge?.(edgeMap.get(id) ?? null);
    });

    cy.on("tap", (ev) => {
      if (ev.target === cy) {
        onSelectNode?.(null);
        onSelectEdge?.(null);
      }
    });

    runLayout(cy, layoutMode);

    return () => {
      cy.destroy();
      cyRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [elements, theme]);

  // Re-run layout when user toggles layout mode
  useEffect(() => {
    if (cyRef.current) {
      runLayout(cyRef.current, layoutMode);
    }
  }, [layoutMode]);

  // Apply selection & path highlight styling cleanly without rebuilding graph
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.elements().removeClass("aegis-dimmed aegis-highlighted aegis-selected");

    if (selectedNodeId) {
      const node = cy.getElementById(selectedNodeId);
      if (node.nonempty()) {
        node.addClass("aegis-selected");
      }
    }

    if (highlightedNodeIds && highlightedNodeIds.length > 0) {
      const idSet = new Set(highlightedNodeIds);
      cy.elements().addClass("aegis-dimmed");
      cy.nodes().forEach((n) => {
        if (idSet.has(n.id())) {
          n.removeClass("aegis-dimmed").addClass("aegis-highlighted");
        }
      });
      cy.edges().forEach((e) => {
        if (idSet.has(e.source().id()) && idSet.has(e.target().id())) {
          e.removeClass("aegis-dimmed").addClass("aegis-highlighted");
        }
      });
    }
  }, [selectedNodeId, highlightedNodeIds]);

  const handleZoom = (factor: number) => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.zoom({
      level: cy.zoom() * factor,
      renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 },
    });
  };

  const handleFit = () => {
    cyRef.current?.fit(undefined, 36);
  };

  const handleReset = () => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.elements().removeClass("aegis-dimmed aegis-highlighted aegis-selected");
    runLayout(cy, layoutMode);
  };

  const handleExportPng = () => {
    const cy = cyRef.current;
    if (!cy) return;
    const pngDataUrl = cy.png({
      full: true,
      scale: 2,
      bg: theme === "dark" ? "#0f172a" : "#ffffff",
    });
    const a = document.createElement("a");
    a.href = pngDataUrl;
    a.download = `aegis-grafo-${Date.now()}.png`;
    a.click();
  };

  const handleExportJson = () => {
    if (!subgraph) return;
    const blob = new Blob([JSON.stringify(subgraph, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `aegis-subgrafo-${Date.now()}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const entityTypesPresent = useMemo(() => {
    const set = new Set<string>();
    for (const n of subgraph?.nodes ?? []) {
      set.add(n.node_type === "Document" ? "DOCUMENT" : (n.entity_type || "ORGANIZATION").toUpperCase());
    }
    return Array.from(set).slice(0, 8);
  }, [subgraph]);

  return (
    <div
      className={cn(
        "relative flex flex-col overflow-hidden rounded-xl border border-slate-200 bg-slate-50/70 dark:border-slate-800 dark:bg-slate-950/90",
        className
      )}
    >
      {/* Interactive Graph Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200/80 bg-white/90 px-3 py-2 backdrop-blur-xs dark:border-slate-800 dark:bg-slate-900/90">
        <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
          <span className="font-semibold text-slate-800 dark:text-slate-200">
            {subgraph?.total_nodes ?? 0} nodos
          </span>
          <span>•</span>
          <span>{subgraph?.total_edges ?? 0} relaciones</span>
          {subgraph?.truncated && (
            <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-medium text-amber-800 dark:bg-amber-500/20 dark:text-amber-300">
              Vista acotada
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1">
          {!compact && (
            <select
              aria-label="Distribución del grafo"
              value={layoutMode}
              onChange={(e) => setLayoutMode(e.target.value as LayoutMode)}
              className="mr-1 h-7 rounded-md border border-slate-200 bg-white px-2 text-xs text-slate-700 focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200"
            >
              <option value="fcose">Layout orgánico (fCoSE)</option>
              <option value="cose">Layout fuerzas (CoSE)</option>
              <option value="concentric">Concéntrico</option>
              <option value="breadthfirst">Jerárquico</option>
            </select>
          )}
          <Button size="icon" variant="ghost" className="h-7 w-7" onClick={() => handleZoom(1.22)} title="Acercar">
            <ZoomIn className="h-3.5 w-3.5" />
          </Button>
          <Button size="icon" variant="ghost" className="h-7 w-7" onClick={() => handleZoom(0.82)} title="Alejar">
            <ZoomOut className="h-3.5 w-3.5" />
          </Button>
          <Button size="icon" variant="ghost" className="h-7 w-7" onClick={handleFit} title="Centrar y ajustar">
            <Focus className="h-3.5 w-3.5" />
          </Button>
          <Button size="icon" variant="ghost" className="h-7 w-7" onClick={handleReset} title="Restablecer layout">
            <RefreshCcw className="h-3.5 w-3.5" />
          </Button>
          <Button size="icon" variant="ghost" className="h-7 w-7" onClick={handleExportPng} title="Exportar PNG">
            <Download className="h-3.5 w-3.5" />
          </Button>
          <Button size="icon" variant="ghost" className="h-7 w-7" onClick={handleExportJson} title="Exportar JSON">
            <FileJson className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>

      {/* Canvas */}
      <div className={cn("relative w-full", heightClass)}>
        <div ref={containerRef} className="h-full w-full touch-none" />
        {(!subgraph || subgraph.nodes.length === 0) && (
          <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center p-6 text-center">
            <Maximize className="mb-2 h-8 w-8 text-slate-300 dark:text-slate-700" />
            <p className="text-xs font-medium text-slate-500 dark:text-slate-400">
              No hay nodos visibles para los filtros actuales.
            </p>
          </div>
        )}
      </div>

      {/* Semantic Entity Legend Footer */}
      {entityTypesPresent.length > 0 && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-t border-slate-200/80 bg-white/80 px-3 py-1.5 text-[11px] dark:border-slate-800 dark:bg-slate-900/80">
          {entityTypesPresent.map((etype) => {
            const p = getEntityColor(etype);
            return (
              <span key={etype} className="inline-flex items-center gap-1.5 text-slate-600 dark:text-slate-300">
                <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: p.bg }} />
                {p.label}
              </span>
            );
          })}
          {!compact && (
            <span className="ml-auto hidden text-[10px] text-slate-400 sm:inline">
              Clic para inspeccionar • Doble clic para expandir
            </span>
          )}
        </div>
      )}
    </div>
  );
}
