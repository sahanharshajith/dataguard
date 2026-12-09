"use client";

import * as React from "react";
import { Play } from "lucide-react";

import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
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
import type {
  DatasetOut,
  QualityValidationRunDetailOut,
  QualityValidationRunOut,
} from "@/lib/types";

export default function QualityIssuesPage() {
  const [datasets, setDatasets] = React.useState<DatasetOut[]>([]);
  const [selectedDatasetId, setSelectedDatasetId] = React.useState<string>("");
  const [runs, setRuns] = React.useState<QualityValidationRunOut[]>([]);
  const [selectedRun, setSelectedRun] =
    React.useState<QualityValidationRunDetailOut | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [validating, setValidating] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [refreshKey, setRefreshKey] = React.useState(0);

  React.useEffect(() => {
    const controller = new AbortController();
    api
      .listDatasets(undefined, controller.signal)
      .then((ds) => {
        setDatasets(ds);
        setSelectedDatasetId((prev) =>
          prev || (ds[0] ? String(ds[0].id) : ""),
        );
        setError(null);
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        setError(err instanceof ApiError ? err.message : "Failed to load datasets");
      })
      .finally(() => setLoading(false));
    return () => controller.abort();
  }, []);

  React.useEffect(() => {
    if (!selectedDatasetId) return;
    const id = Number(selectedDatasetId);
    const controller = new AbortController();
    api
      .listValidationRuns(id, 20, controller.signal)
      .then((data) => {
        setRuns(data);
        if (data[0]) {
          return api.getValidationRun(data[0].id, controller.signal);
        }
        return null;
      })
      .then((detail) => setSelectedRun(detail))
      .catch((err) => {
        if (isAbortError(err)) return;
        setError(err instanceof ApiError ? err.message : "Failed to load validation runs");
      });
    return () => controller.abort();
  }, [selectedDatasetId, refreshKey]);

  async function handleValidate() {
    if (!selectedDatasetId) return;
    setValidating(true);
    setError(null);
    try {
      await api.triggerValidation(Number(selectedDatasetId));
      setRefreshKey((k) => k + 1);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Validation failed");
    } finally {
      setValidating(false);
    }
  }

  async function handleSelectRun(runId: number) {
    try {
      const detail = await api.getValidationRun(runId);
      setSelectedRun(detail);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load run details");
    }
  }

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight">
            Quality Issues &amp; Runs
          </h2>
          <p className="text-sm text-muted-foreground">
            Inspect Great Expectations validation runs, dimension scores, and failing rules.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <Select
            value={selectedDatasetId}
            onValueChange={(val) => {
              if (val) setSelectedDatasetId(val);
            }}
          >
            <SelectTrigger className="w-56">
              <SelectValue placeholder="Select dataset" />
            </SelectTrigger>
            <SelectContent>
              {datasets.map((ds) => (
                <SelectItem key={ds.id} value={String(ds.id)}>
                  {ds.layer}.{ds.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Button
            size="sm"
            onClick={handleValidate}
            disabled={!selectedDatasetId || validating}
          >
            <Play className="mr-2 h-4 w-4" />
            {validating ? "Validating..." : "Run Validation"}
          </Button>
        </div>
      </div>

      {error && (
        <Card className="border-destructive/50 bg-destructive/10">
          <CardContent className="py-3 text-sm text-destructive">{error}</CardContent>
        </Card>
      )}

      {loading ? (
        <Skeleton className="h-56 w-full" />
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Validation Runs ({runs.length})</CardTitle>
              <CardDescription>Click a run to inspect per-rule results</CardDescription>
            </CardHeader>
            <CardContent>
              {runs.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No validation runs for this dataset yet.
                </p>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Run</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead>Passed / Failed</TableHead>
                      <TableHead className="text-right">Score</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {runs.map((run) => (
                      <TableRow
                        key={run.id}
                        onClick={() => handleSelectRun(run.id)}
                        className={`cursor-pointer ${
                          selectedRun?.id === run.id ? "bg-accent" : ""
                        }`}
                      >
                        <TableCell className="font-mono text-xs">
                          #{run.id} · {new Date(run.started_at).toLocaleString()}
                        </TableCell>
                        <TableCell>
                          <StatusBadge value={run.status} />
                        </TableCell>
                        <TableCell className="text-xs">
                          {run.rules_passed} / {run.rules_failed}
                        </TableCell>
                        <TableCell className="text-right font-semibold">
                          {run.quality_score != null
                            ? `${Number(run.quality_score).toFixed(1)}%`
                            : "N/A"}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">
                {selectedRun ? `Rule Results — Run #${selectedRun.id}` : "Rule Results"}
              </CardTitle>
              <CardDescription>
                {selectedRun?.error_message
                  ? selectedRun.error_message
                  : "Per-rule pass/fail row counts"}
              </CardDescription>
            </CardHeader>
            <CardContent>
              {!selectedRun || selectedRun.results.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No rule results to display.
                </p>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Rule ID</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead>Failed / Checked</TableHead>
                      <TableHead className="text-right">Fail %</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {selectedRun.results.map((res) => (
                      <TableRow key={res.id}>
                        <TableCell className="font-mono text-xs">#{res.rule_id}</TableCell>
                        <TableCell>
                          <StatusBadge value={res.status} />
                        </TableCell>
                        <TableCell className="font-mono text-xs">
                          {res.failed_rows ?? "—"} / {res.checked_rows ?? "—"}
                        </TableCell>
                        <TableCell className="text-right font-mono text-xs">
                          {res.failed_percent != null ? `${res.failed_percent}%` : "—"}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
