"use client";

import * as React from "react";
import Link from "next/link";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Clock,
  Database,
  RefreshCw,
  ShieldCheck,
  TrendingDown,
  Workflow,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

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
import type { AlertOut, DatasetOut, OverviewResponse } from "@/lib/types";

export default function OverviewPage() {
  const [overview, setOverview] = React.useState<OverviewResponse | null>(null);
  const [datasets, setDatasets] = React.useState<DatasetOut[]>([]);
  const [alerts, setAlerts] = React.useState<AlertOut[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const [refreshKey, setRefreshKey] = React.useState(0);

  const reload = React.useCallback(() => {
    setLoading(true);
    setError(null);
    setRefreshKey((k) => k + 1);
  }, []);

  React.useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      api.overview(controller.signal),
      api.listDatasets(undefined, controller.signal),
      api.listAlerts({ status: "open" }, controller.signal),
    ])
      .then(([ov, ds, al]) => {
        setOverview(ov);
        setDatasets(ds);
        setAlerts(al);
        setError(null);
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        setError(
          err instanceof ApiError ? err.message : "Failed to load dashboard overview",
        );
      })
      .finally(() => setLoading(false));
    return () => controller.abort();
  }, [refreshKey]);

  const alertChartData = React.useMemo(() => {
    const categories = ["quality", "freshness", "volume", "schema", "pipeline"];
    return categories.map((cat) => ({
      category: cat,
      count: alerts.filter((a) => a.category === cat).length,
    }));
  }, [alerts]);

  const layerChartData = React.useMemo(() => {
    const layers = ["raw", "staging", "analytics"];
    return layers.map((layer) => ({
      layer,
      datasets: datasets.filter((d) => d.layer === layer).length,
    }));
  }, [datasets]);

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight">
            Platform Overview
          </h2>
          <p className="text-sm text-muted-foreground">
            Live health across datasets, quality checks, freshness, volume, and Airflow pipelines.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" onClick={reload} disabled={loading}>
            <RefreshCw className="mr-2 h-4 w-4" />
            Refresh
          </Button>
          <Link href="/datasets">
            <Button size="sm">
              Manage Datasets
              <ArrowRight className="ml-2 h-4 w-4" />
            </Button>
          </Link>
        </div>
      </div>

      {error && (
        <Card className="border-destructive/50 bg-destructive/10">
          <CardContent className="flex items-center justify-between py-4 text-sm text-destructive">
            <span>{error} — start the backend API to view live metrics.</span>
            <Button variant="outline" size="sm" onClick={reload}>
              Retry
            </Button>
          </CardContent>
        </Card>
      )}

      {/* KPI Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
        <KpiCard
          title="Monitored Datasets"
          value={overview ? `${overview.monitored_datasets} / ${overview.total_datasets}` : "—"}
          subtitle="Active tables"
          icon={Database}
          loading={loading}
        />
        <KpiCard
          title="Avg Quality Score"
          value={
            overview?.average_quality_score != null
              ? `${Number(overview.average_quality_score).toFixed(1)}%`
              : "N/A"
          }
          subtitle="Across validated tables"
          icon={ShieldCheck}
          loading={loading}
        />
        <KpiCard
          title="Open Alerts"
          value={overview ? String(overview.open_alerts_total) : "—"}
          subtitle={
            overview
              ? `${overview.open_alerts_critical} critical · ${overview.open_alerts_high} high`
              : "Active incidents"
          }
          icon={AlertTriangle}
          loading={loading}
        />
        <KpiCard
          title="Stale Datasets"
          value={overview ? String(overview.stale_datasets) : "—"}
          subtitle="Past freshness threshold"
          icon={Clock}
          loading={loading}
        />
        <KpiCard
          title="Volume Anomalies"
          value={overview ? String(overview.volume_anomalies) : "—"}
          subtitle="Drop, spike, or empty"
          icon={TrendingDown}
          loading={loading}
        />
        <KpiCard
          title="Failed Pipelines"
          value={overview ? String(overview.failed_pipeline_runs) : "—"}
          subtitle="Latest Airflow run"
          icon={Workflow}
          loading={loading}
        />
      </div>

      {/* Charts */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Open Alerts by Category</CardTitle>
            <CardDescription>
              Deduplicated active incidents across detectors
            </CardDescription>
          </CardHeader>
          <CardContent className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={alertChartData}>
                <CartesianGrid strokeDasharray="3 3" className="stroke-border" />
                <XAxis
                  dataKey="category"
                  className="text-xs fill-muted-foreground"
                  tickLine={false}
                  axisLine={false}
                />
                <YAxis
                  allowDecimals={false}
                  className="text-xs fill-muted-foreground"
                  tickLine={false}
                  axisLine={false}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "var(--popover)",
                    color: "var(--popover-foreground)",
                    borderColor: "var(--border)",
                    borderRadius: "0.5rem",
                  }}
                />
                <Bar dataKey="count" fill="var(--chart-1)" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Datasets by Warehouse Layer</CardTitle>
            <CardDescription>
              Distribution across RAW, STAGING, and ANALYTICS
            </CardDescription>
          </CardHeader>
          <CardContent className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={layerChartData}>
                <CartesianGrid strokeDasharray="3 3" className="stroke-border" />
                <XAxis
                  dataKey="layer"
                  className="text-xs fill-muted-foreground"
                  tickLine={false}
                  axisLine={false}
                />
                <YAxis
                  allowDecimals={false}
                  className="text-xs fill-muted-foreground"
                  tickLine={false}
                  axisLine={false}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "var(--popover)",
                    color: "var(--popover-foreground)",
                    borderColor: "var(--border)",
                    borderRadius: "0.5rem",
                  }}
                />
                <Bar dataKey="datasets" fill="var(--chart-2)" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
      </div>

      {/* Recent Open Alerts & Datasets */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <div>
              <CardTitle className="text-base">Active Alerts</CardTitle>
              <CardDescription>Latest unresolved incidents</CardDescription>
            </div>
            <Link href="/alerts">
              <Button variant="ghost" size="sm">
                View all
              </Button>
            </Link>
          </CardHeader>
          <CardContent>
            {loading ? (
              <Skeleton className="h-32 w-full" />
            ) : alerts.length === 0 ? (
              <div className="flex h-32 items-center justify-center text-sm text-muted-foreground">
                No open alerts. Everything looks healthy.
              </div>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Title</TableHead>
                    <TableHead>Category</TableHead>
                    <TableHead>Severity</TableHead>
                    <TableHead className="text-right">Count</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {alerts.slice(0, 5).map((alert) => (
                    <TableRow key={alert.id}>
                      <TableCell className="font-medium">{alert.title}</TableCell>
                      <TableCell>
                        <StatusBadge value={alert.category} />
                      </TableCell>
                      <TableCell>
                        <StatusBadge value={alert.severity} />
                      </TableCell>
                      <TableCell className="text-right">
                        {alert.occurrence_count}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <div>
              <CardTitle className="text-base">Monitored Datasets</CardTitle>
              <CardDescription>Click a dataset to inspect quality &amp; drift</CardDescription>
            </div>
            <Link href="/datasets">
              <Button variant="ghost" size="sm">
                View all
              </Button>
            </Link>
          </CardHeader>
          <CardContent>
            {loading ? (
              <Skeleton className="h-32 w-full" />
            ) : datasets.length === 0 ? (
              <div className="flex h-32 items-center justify-center text-sm text-muted-foreground">
                No datasets registered yet.
              </div>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Dataset</TableHead>
                    <TableHead>Layer</TableHead>
                    <TableHead>Source</TableHead>
                    <TableHead className="text-right">Status</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {datasets.slice(0, 5).map((ds) => (
                    <TableRow key={ds.id}>
                      <TableCell className="font-medium">
                        <Link
                          href={`/datasets/${ds.id}`}
                          className="hover:underline"
                        >
                          {ds.name}
                        </Link>
                      </TableCell>
                      <TableCell>
                        <StatusBadge value={ds.layer} />
                      </TableCell>
                      <TableCell className="text-muted-foreground">
                        {ds.source_type}
                      </TableCell>
                      <TableCell className="text-right">
                        <StatusBadge
                          value={ds.monitoring_enabled ? "passed" : "queued"}
                        />
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function KpiCard({
  title,
  value,
  subtitle,
  icon: Icon = Activity,
  loading,
}: {
  title: string;
  value: string;
  subtitle: string;
  icon?: React.ComponentType<{ className?: string }>;
  loading: boolean;
}) {
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between pb-2">
        <CardTitle className="text-xs font-medium text-muted-foreground">
          {title}
        </CardTitle>
        <Icon className="h-4 w-4 text-muted-foreground" />
      </CardHeader>
      <CardContent>
        {loading ? (
          <Skeleton className="h-7 w-20" />
        ) : (
          <div className="text-2xl font-bold tracking-tight">{value}</div>
        )}
        <p className="mt-1 text-xs text-muted-foreground">{subtitle}</p>
      </CardContent>
    </Card>
  );
}
