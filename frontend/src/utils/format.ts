import type { DocumentClassification, PipelineStatus, UserRole } from "@/types/api";

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const idx = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  const val = bytes / Math.pow(1024, idx);
  return `${val >= 10 || idx === 0 ? val.toFixed(0) : val.toFixed(1)} ${units[idx]}`;
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  try {
    return new Intl.DateTimeFormat("es-ES", {
      dateStyle: "medium",
      timeStyle: "short",
    }).format(new Date(iso));
  } catch {
    return iso;
  }
}

export function formatShortDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  try {
    return new Intl.DateTimeFormat("es-ES", {
      day: "2-digit",
      month: "short",
      year: "numeric",
    }).format(new Date(iso));
  } catch {
    return iso;
  }
}

export function formatPercent(score: number): string {
  const pct = Math.max(0, Math.min(100, Math.round(score * 100)));
  return `${pct}%`;
}

export const ROLE_LABELS: Record<UserRole, string> = {
  admin: "Administrador",
  analyst: "Analista",
  viewer: "Visualizador",
};

export const ROLE_WEIGHT: Record<UserRole, number> = {
  viewer: 1,
  analyst: 2,
  admin: 3,
};

export const CLASSIFICATION_LABELS: Record<DocumentClassification, string> = {
  contract: "Contrato",
  addendum: "Adenda / Anexo",
  technical_report: "Informe técnico",
  policy: "Política / Normativa",
  invoice: "Factura / Financiero",
  correspondence: "Correspondencia",
  other: "Otros",
};

export const PIPELINE_STATUS_META: Record<
  PipelineStatus,
  { label: string; tone: "neutral" | "info" | "success" | "warning" | "danger" }
> = {
  QUEUED: { label: "En cola", tone: "neutral" },
  VALIDATING: { label: "Validando", tone: "info" },
  EXTRACTING: { label: "Extrayendo texto", tone: "info" },
  CHUNKING: { label: "Segmentando", tone: "info" },
  EMBEDDING: { label: "Embeddings", tone: "info" },
  ENTITY_EXTRACTION: { label: "Extrayendo entidades", tone: "info" },
  ENTITY_RESOLUTION: { label: "Resolviendo entidades", tone: "info" },
  GRAPH_BUILDING: { label: "Construyendo grafo", tone: "info" },
  INDEXING: { label: "Indexando", tone: "info" },
  COMPLETED: { label: "Procesado", tone: "success" },
  PARTIAL: { label: "Parcial", tone: "warning" },
  FAILED: { label: "Error", tone: "danger" },
  CANCELLED: { label: "Cancelado", tone: "neutral" },
};

export const ENTITY_TYPE_COLORS: Record<string, { bg: string; border: string; label: string }> = {
  COMPANY: { bg: "#4f46e5", border: "#3730a3", label: "Empresa" },
  SUPPLIER: { bg: "#0891b2", border: "#155e75", label: "Proveedor" },
  CLIENT: { bg: "#2563eb", border: "#1e40af", label: "Cliente" },
  ORGANIZATION: { bg: "#6366f1", border: "#4338ca", label: "Organización" },
  PERSON: { bg: "#7c3aed", border: "#5b21b6", label: "Persona" },
  PROJECT: { bg: "#0d9488", border: "#115e59", label: "Proyecto" },
  CONTRACT: { bg: "#d97706", border: "#92400e", label: "Contrato" },
  CLAUSE: { bg: "#ea580c", border: "#9a3412", label: "Cláusula" },
  OBLIGATION: { bg: "#dc2626", border: "#991b1b", label: "Obligación" },
  DEPENDENCY: { bg: "#e11d48", border: "#9f1239", label: "Dependencia" },
  MONEY_AMOUNT: { bg: "#059669", border: "#065f46", label: "Monto" },
  DATE: { bg: "#475569", border: "#1e293b", label: "Fecha" },
  LOCATION: { bg: "#0284c7", border: "#075985", label: "Ubicación" },
  PRODUCT: { bg: "#9333ea", border: "#6b21a8", label: "Producto" },
  REGULATION: { bg: "#b45309", border: "#78350f", label: "Normativa" },
  EVENT: { bg: "#db2777", border: "#9d174d", label: "Evento" },
  DOCUMENT: { bg: "#334155", border: "#0f172a", label: "Documento" },
};

export function getEntityColor(entityType: string | null | undefined): {
  bg: string;
  border: string;
  label: string;
} {
  const key = (entityType || "ORGANIZATION").toUpperCase();
  return ENTITY_TYPE_COLORS[key] ?? { bg: "#64748b", border: "#334155", label: key };
}

export function isActivePipelineStatus(status: PipelineStatus): boolean {
  return ![
    "COMPLETED",
    "PARTIAL",
    "FAILED",
    "CANCELLED",
  ].includes(status);
}
