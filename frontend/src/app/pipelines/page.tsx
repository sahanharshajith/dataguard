"use client";

import * as React from "react";
import { RefreshCw, Workflow } from "lucide-react";

import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { ApiError, api, isAbortError } from "@/lib/api";
import type { AirflowSyncOut, PipelineOut, PipelineRunOut } from "@/lib/types";

export default function PipelinesPage() {
  const [pipelines, setPipelines] = React.useState<PipelineOut[]>([]);
  const [selectedId, setSelectedId] = React.useState<number | null>(null);
  const [runs, setRuns] = React.useState<PipelineRunOut[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [runsLoading, setRunsLoading] = React.useState(false);
  const [syncing, setSyncing] = React.useState(false);
  const [syncResult, setSyncResult] = React.useState<AirflowSyncOut | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [refreshKey, setRefreshKey] = React.useState(0);

  React.useEffect(() => {
    const controller = new AbortController();
    api
      .listPipelines(controller.signal)
      .then((data) => {
        setPipelines(data);
        setSelectedId((prev) => prev ?? data[0]?.id ?? null);
        setError(null);
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        setError(err instanceof ApiError ? err.message : "Failed to load pipelines");
      })
      .finally(() => setLoading(false));
    return () => controller.abort();
  }, [refreshKey]);

  React.useEffect(() => {
    if (selectedId === null) return;
    const controller = new AbortController();
    api
      .listPipelineRuns(selectedId, 20, controller.signal)
      .then((data) => setRuns(data))
      .catch((err) => {
        if (isAbortError(err)) return;
        setError(err instanceof ApiError ? err.message : "Failed to load pipeline runs");
      })
      .finally(() => setRunsLoading(false));
    return () => controller.abort();
  }, [selectedId, refreshKey]);

  async function handleSync() {
    setSyncing(true);
    setError(null);
    try {
      const res = await api.syncPipelines();
      setSyncResult(res);
      setLoading(true);
      setRefreshKey((k) => k + 1);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Airflow sync failed");
    } finally {
      setSyncing(false);
    }
  }

  function handleSelectPipeline(id: number) {
    setRunsLoading(true);
    setSelectedId(id);
  }

  const selectedPipeline = pipelines.find((p) => p.id === selectedId) ?? null;

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight">
            Pipeline Monitoring
          </h2>
          <p className="text-sm text-muted-foreground">
            Read-only Apache Airflow DAGs, run statuses, task durations, and retries.
          </p>
        </div>
        <Button size="sm" onClick={handleSync} disabled={syncing}>
          <RefreshCw className={`mr-2 h-4 w-4 ${syncing ? "animate-spin" : ""}`} />
          {syncing ? "Syncing Airflow..." : "Sync Airflow"}
        </Button>
      </div>

      {syncResult && (
        <Card className="border-emerald-500/40 bg-emerald-500/10">
          <CardContent className="py-3 text-sm text-emerald-700 dark:text-emerald-300">
            Synced {syncResult.dags} DAGs, {syncResult.runs} runs, and {syncResult.tasks} task instances.
          </CardContent>
        </Card>
      )}

      {error && (
        <Card className="border-destructive/50 bg-destructive/10">
          <CardContent className="py-3 text-sm text-destructive">{error}</CardContent>
        </Card>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-1">
          <CardHeader>
            <CardTitle className="text-base">DAGs ({pipelines.length})</CardTitle>
            <CardDescription>Select a DAG to inspect runs</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            {loading ? (
              <Skeleton className="h-40 w-full" />
            ) : pipelines.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                No pipelines synced yet. Click &ldquo;Sync Airflow&rdquo; above.
              </p>
            ) : (
              pipelines.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => handleSelectPipeline(p.id)}
                  className={`flex w-full items-center justify-between rounded-lg border p-3 text-left transition-colors ${
                    p.id === selectedId
                      ? "border-primary bg-primary/10"
                      : "hover:bg-accent"
                  }`}
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <Workflow className="h-4 w-4 shrink-0 text-muted-foreground" />
                    <div className="truncate">
                      <div className="truncate text-sm font-medium">{p.dag_id}</div>
                      {p.description && (
                        <div className="truncate text-xs text-muted-foreground">
                          {p.description}
                        </div>
                      )}
                    </div>
                  </div>
                  <StatusBadge value={p.is_active ? "success" : "queued"} />
                </button>
              ))
            )}
          </CardContent>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle className="text-base">
              {selectedPipeline ? `Runs — ${selectedPipeline.dag_id}` : "Pipeline Runs"}
            </CardTitle>
            <CardDescription>Recent executions and task breakdown</CardDescription>
          </CardHeader>
          <CardContent>
            {runsLoading ? (
              <Skeleton className="h-48 w-full" />
            ) : runs.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                No runs recorded for this DAG yet.
              </p>
            ) : (
              <div className="space-y-4">
                {runs.map((run) => (
                  <div key={run.id} className="rounded-lg border p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2 pb-3">
                      <div>
                        <div className="font-mono text-xs font-medium">
                          {run.airflow_run_id}
                        </div>
                        <div className="text-xs text-muted-foreground">
                          {run.started_at
                            ? `Started ${new Date(run.started_at).toLocaleString()}`
                            : "Not started"}
                          {run.duration_seconds != null
                            ? ` · ${run.duration_seconds}s`
                            : ""}
                        </div>
                      </div>
                      <StatusBadge value={run.status} />
                    </div>
                    {run.tasks.length > 0 && (
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead>Task</TableHead>
                            <TableHead>Status</TableHead>
                            <TableHead>Try</TableHead>
                            <TableHead className="text-right">Duration</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {run.tasks.map((t) => (
                            <TableRow key={t.id}>
                              <TableCell className="font-mono text-xs">
                                {t.task_id}
                              </TableCell>
                              <TableCell>
                                <StatusBadge value={t.status} />
                              </TableCell>
                              <TableCell className="text-xs">
                                {t.try_number}
                                {t.max_tries != null ? ` / ${t.max_tries}` : ""}
                              </TableCell>
                              <TableCell className="text-right text-xs">
                                {t.duration_seconds != null
                                  ? `${t.duration_seconds}s`
                                  : "—"}
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    )}
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
