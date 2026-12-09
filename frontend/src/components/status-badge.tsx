import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

const TONE_MAP: Record<string, string> = {
  // Healthy / pass
  fresh: "border-emerald-500/30 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
  normal: "border-emerald-500/30 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
  passed: "border-emerald-500/30 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
  succeeded: "border-emerald-500/30 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
  success: "border-emerald-500/30 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
  resolved: "border-emerald-500/30 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
  low: "border-emerald-500/30 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",

  // Warning / in-progress / medium
  warning: "border-amber-500/30 bg-amber-500/15 text-amber-700 dark:text-amber-300",
  acknowledged: "border-amber-500/30 bg-amber-500/15 text-amber-700 dark:text-amber-300",
  medium: "border-amber-500/30 bg-amber-500/15 text-amber-700 dark:text-amber-300",
  running: "border-sky-500/30 bg-sky-500/15 text-sky-700 dark:text-sky-300",
  queued: "border-sky-500/30 bg-sky-500/15 text-sky-700 dark:text-sky-300",
  up_for_retry: "border-amber-500/30 bg-amber-500/15 text-amber-700 dark:text-amber-300",

  // Failure / critical / anomaly
  stale: "border-red-500/30 bg-red-500/15 text-red-700 dark:text-red-300",
  empty: "border-red-500/30 bg-red-500/15 text-red-700 dark:text-red-300",
  drop: "border-red-500/30 bg-red-500/15 text-red-700 dark:text-red-300",
  spike: "border-orange-500/30 bg-orange-500/15 text-orange-700 dark:text-orange-300",
  failed: "border-red-500/30 bg-red-500/15 text-red-700 dark:text-red-300",
  error: "border-red-500/30 bg-red-500/15 text-red-700 dark:text-red-300",
  open: "border-red-500/30 bg-red-500/15 text-red-700 dark:text-red-300",
  high: "border-orange-500/30 bg-orange-500/15 text-orange-700 dark:text-orange-300",
  critical: "border-red-500/40 bg-red-500/20 text-red-800 dark:text-red-200",

  // Layers
  raw: "border-slate-500/30 bg-slate-500/15 text-slate-700 dark:text-slate-300",
  staging: "border-indigo-500/30 bg-indigo-500/15 text-indigo-700 dark:text-indigo-300",
  analytics: "border-violet-500/30 bg-violet-500/15 text-violet-700 dark:text-violet-300",
};

export function StatusBadge({
  value,
  className,
}: {
  value: string;
  className?: string;
}) {
  const key = value.toLowerCase();
  const tone =
    TONE_MAP[key] ??
    "border-border bg-secondary text-secondary-foreground";

  return (
    <Badge
      variant="outline"
      className={cn("capitalize font-medium", tone, className)}
    >
      {value.replaceAll("_", " ")}
    </Badge>
  );
}
