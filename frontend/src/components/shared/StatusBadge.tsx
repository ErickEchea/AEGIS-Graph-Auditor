import { Badge } from "@/components/ui/badge";
import type { PipelineStatus } from "@/types/api";
import { isActivePipelineStatus, PIPELINE_STATUS_META } from "@/utils/format";

export function StatusBadge({
  status,
  progressPct,
}: {
  status: PipelineStatus;
  progressPct?: number;
}) {
  const meta = PIPELINE_STATUS_META[status] ?? { label: status, tone: "neutral" as const };
  const active = isActivePipelineStatus(status);

  return (
    <Badge variant={meta.tone}>
      {active && (
        <span className="relative flex h-1.5 w-1.5">
          <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-current opacity-75" />
          <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-current" />
        </span>
      )}
      <span>
        {meta.label}
        {active && typeof progressPct === "number" ? ` (${progressPct}%)` : ""}
      </span>
    </Badge>
  );
}
