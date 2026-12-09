"use client";

import * as React from "react";
import { Check, CheckCheck } from "lucide-react";

import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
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
import type { AlertDetailOut, AlertOut } from "@/lib/types";

export default function AlertsPage() {
  const [alerts, setAlerts] = React.useState<AlertOut[]>([]);
  const [statusFilter, setStatusFilter] = React.useState<string>("all");
  const [severityFilter, setSeverityFilter] = React.useState<string>("all");
  const [categoryFilter, setCategoryFilter] = React.useState<string>("all");
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [detail, setDetail] = React.useState<AlertDetailOut | null>(null);
  const [acting, setActing] = React.useState(false);
  const [refreshKey, setRefreshKey] = React.useState(0);

  React.useEffect(() => {
    const controller = new AbortController();
    api
      .listAlerts(
        {
          status: statusFilter !== "all" ? statusFilter : undefined,
          severity: severityFilter !== "all" ? severityFilter : undefined,
          category: categoryFilter !== "all" ? categoryFilter : undefined,
        },
        controller.signal,
      )
      .then((data) => {
        setAlerts(data);
        setError(null);
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        setError(err instanceof ApiError ? err.message : "Failed to load alerts");
      })
      .finally(() => setLoading(false));
    return () => controller.abort();
  }, [statusFilter, severityFilter, categoryFilter, refreshKey]);

  async function openDetail(alertId: number) {
    try {
      const res = await api.getAlert(alertId);
      setDetail(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load alert details");
    }
  }

  async function handleAcknowledge(alertId: number) {
    setActing(true);
    try {
      await api.acknowledgeAlert(alertId, "data_engineer", "Acknowledged in dashboard");
      setRefreshKey((k) => k + 1);
      await openDetail(alertId);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to acknowledge alert");
    } finally {
      setActing(false);
    }
  }

  async function handleResolve(alertId: number) {
    setActing(true);
    try {
      await api.resolveAlert(alertId, "data_engineer", "Resolved in dashboard");
      setRefreshKey((k) => k + 1);
      await openDetail(alertId);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to resolve alert");
    } finally {
      setActing(false);
    }
  }

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-6">
      <div>
        <h2 className="text-2xl font-semibold tracking-tight">Alert Management</h2>
        <p className="text-sm text-muted-foreground">
          Deduplicated incidents across quality, freshness, volume, schema, and Airflow pipelines.
        </p>
      </div>

      {error && (
        <Card className="border-destructive/50 bg-destructive/10">
          <CardContent className="py-3 text-sm text-destructive">{error}</CardContent>
        </Card>
      )}

      <Card>
        <CardHeader className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <CardTitle className="text-base">Alerts ({alerts.length})</CardTitle>
          <div className="flex flex-wrap items-center gap-3">
            <Select
              value={statusFilter}
              onValueChange={(v) => {
                if (v) setStatusFilter(v);
              }}
            >
              <SelectTrigger className="w-36">
                <SelectValue placeholder="Status" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All statuses</SelectItem>
                <SelectItem value="open">Open</SelectItem>
                <SelectItem value="acknowledged">Acknowledged</SelectItem>
                <SelectItem value="resolved">Resolved</SelectItem>
              </SelectContent>
            </Select>
            <Select
              value={severityFilter}
              onValueChange={(v) => {
                if (v) setSeverityFilter(v);
              }}
            >
              <SelectTrigger className="w-36">
                <SelectValue placeholder="Severity" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All severities</SelectItem>
                <SelectItem value="critical">Critical</SelectItem>
                <SelectItem value="high">High</SelectItem>
                <SelectItem value="medium">Medium</SelectItem>
                <SelectItem value="low">Low</SelectItem>
              </SelectContent>
            </Select>
            <Select
              value={categoryFilter}
              onValueChange={(v) => {
                if (v) setCategoryFilter(v);
              }}
            >
              <SelectTrigger className="w-36">
                <SelectValue placeholder="Category" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All categories</SelectItem>
                <SelectItem value="quality">Quality</SelectItem>
                <SelectItem value="freshness">Freshness</SelectItem>
                <SelectItem value="volume">Volume</SelectItem>
                <SelectItem value="schema">Schema</SelectItem>
                <SelectItem value="pipeline">Pipeline</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </CardHeader>
        <CardContent>
          {loading ? (
            <Skeleton className="h-48 w-full" />
          ) : alerts.length === 0 ? (
            <div className="flex h-36 items-center justify-center text-sm text-muted-foreground">
              No alerts match the current filters.
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Title</TableHead>
                  <TableHead>Category</TableHead>
                  <TableHead>Severity</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Occurrences</TableHead>
                  <TableHead className="text-right">Last Seen</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {alerts.map((a) => (
                  <TableRow
                    key={a.id}
                    onClick={() => openDetail(a.id)}
                    className="cursor-pointer"
                  >
                    <TableCell className="font-medium">{a.title}</TableCell>
                    <TableCell>
                      <StatusBadge value={a.category} />
                    </TableCell>
                    <TableCell>
                      <StatusBadge value={a.severity} />
                    </TableCell>
                    <TableCell>
                      <StatusBadge value={a.status} />
                    </TableCell>
                    <TableCell className="font-mono text-xs">{a.occurrence_count}</TableCell>
                    <TableCell className="text-right text-xs text-muted-foreground">
                      {new Date(a.last_detected_at).toLocaleString()}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Dialog open={detail !== null} onOpenChange={(open) => !open && setDetail(null)}>
        <DialogContent className="max-w-lg">
          {detail && (
            <>
              <DialogHeader>
                <DialogTitle className="flex items-center gap-2">
                  <span>{detail.title}</span>
                </DialogTitle>
                <DialogDescription>
                  {detail.description ?? detail.dedup_key}
                </DialogDescription>
              </DialogHeader>

              <div className="flex flex-wrap gap-2 py-1">
                <StatusBadge value={detail.category} />
                <StatusBadge value={detail.severity} />
                <StatusBadge value={detail.status} />
              </div>

              <div className="max-h-56 space-y-2 overflow-y-auto rounded-lg border p-3">
                <div className="text-xs font-semibold text-muted-foreground">
                  Event Timeline
                </div>
                {detail.events.map((ev) => (
                  <div key={ev.id} className="border-b pb-2 text-xs last:border-none last:pb-0">
                    <div className="flex justify-between font-medium">
                      <span className="capitalize">{ev.event_type} by {ev.actor}</span>
                      <span className="text-muted-foreground">
                        {new Date(ev.created_at).toLocaleString()}
                      </span>
                    </div>
                    {ev.message && (
                      <p className="mt-0.5 text-muted-foreground">{ev.message}</p>
                    )}
                  </div>
                ))}
              </div>

              <DialogFooter className="gap-2">
                {detail.status === "open" && (
                  <Button
                    variant="outline"
                    disabled={acting}
                    onClick={() => handleAcknowledge(detail.id)}
                  >
                    <Check className="mr-1.5 h-4 w-4" />
                    Acknowledge
                  </Button>
                )}
                {detail.status !== "resolved" && (
                  <Button
                    disabled={acting}
                    onClick={() => handleResolve(detail.id)}
                  >
                    <CheckCheck className="mr-1.5 h-4 w-4" />
                    Resolve
                  </Button>
                )}
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
