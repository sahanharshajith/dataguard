"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, Play, Settings } from "lucide-react";
import {
  Area,
  AreaChart,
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
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ApiError, api, isAbortError } from "@/lib/api";
import type {
  DatasetOut,
  DatasetSchemaOut,
  FreshnessCheckOut,
  QualityRuleOut,
  QualityValidationRunOut,
  SchemaChangeOut,
  VolumeCheckOut,
} from "@/lib/types";

function DatasetDetailContent() {
  const params = useParams<{ id: string }>();
  const datasetId = Number(params.id);

  const [dataset, setDataset] = React.useState<DatasetOut | null>(null);
  const [rules, setRules] = React.useState<QualityRuleOut[]>([]);
  const [runs, setRuns] = React.useState<QualityValidationRunOut[]>([]);
  const [freshness, setFreshness] = React.useState<FreshnessCheckOut[]>([]);
  const [volume, setVolume] = React.useState<VolumeCheckOut[]>([]);
  const [schema, setSchema] = React.useState<DatasetSchemaOut | null>(null);
  const [changes, setChanges] = React.useState<SchemaChangeOut[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [running, setRunning] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  const [refreshKey, setRefreshKey] = React.useState(0);

  const reload = React.useCallback(() => {
    setLoading(true);
    setError(null);
    setRefreshKey((k) => k + 1);
  }, []);

  React.useEffect(() => {
    if (Number.isNaN(datasetId)) return;
    const controller = new AbortController();
    Promise.all([
      api.getDataset(datasetId, controller.signal),
      api.listRules(datasetId, controller.signal),
      api.listValidationRuns(datasetId, 20, controller.signal),
      api.listFreshnessChecks(datasetId, 20, controller.signal),
      api.listVolumeChecks(datasetId, 20, controller.signal),
      api.getLatestSchema(datasetId, controller.signal),
      api.listSchemaChanges(datasetId, 50, controller.signal),
    ])
      .then(([ds, r, vr, fr, vol, sch, ch]) => {
        setDataset(ds);
        setRules(r);
        setRuns(vr);
        setFreshness(fr);
        setVolume(vol);
        setSchema(sch);
        setChanges(ch);
        setError(null);
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        setError(err instanceof ApiError ? err.message : "Failed to load dataset");
      })
      .finally(() => setLoading(false));
    return () => controller.abort();
  }, [datasetId, refreshKey]);

  async function handleRunChecks() {
    setRunning(true);
    setError(null);
    try {
      await api.triggerDatasetChecks(datasetId);
      reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to run checks");
    } finally {
      setRunning(false);
    }
  }

  const scoreChartData = React.useMemo(() => {
    return [...runs]
      .reverse()
      .map((r) => ({
        run: `#${r.id}`,
        score: r.quality_score != null ? Number(r.quality_score) : 0,
      }));
  }, [runs]);

  const volumeChartData = React.useMemo(() => {
    return [...volume]
      .reverse()
      .map((v) => ({
        check: `#${v.id}`,
        rows: v.row_count,
      }));
  }, [volume]);

  const latestRun = runs[0] ?? null;

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <Link href="/datasets">
            <Button variant="outline" size="icon" aria-label="Back to datasets">
              <ArrowLeft className="h-4 w-4" />
            </Button>
          </Link>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-2xl font-semibold tracking-tight">
                {dataset ? dataset.name : `Dataset #${datasetId}`}
              </h2>
              {dataset && <StatusBadge value={dataset.layer} />}
            </div>
            <p className="text-sm text-muted-foreground">
              {dataset?.location ?? "Loading..."}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Link href={`/config?datasetId=${datasetId}`}>
            <Button variant="outline" size="sm">
              <Settings className="mr-2 h-4 w-4" />
              Configure
            </Button>
          </Link>
          <Button size="sm" onClick={handleRunChecks} disabled={running}>
            <Play className="mr-2 h-4 w-4" />
            {running ? "Running Checks..." : "Run All Checks"}
          </Button>
        </div>
      </div>

      {error && (
        <Card className="border-destructive/50 bg-destructive/10">
          <CardContent className="py-3 text-sm text-destructive">{error}</CardContent>
        </Card>
      )}

      {loading ? (
        <Skeleton className="h-64 w-full" />
      ) : (
        <Tabs defaultValue="quality" className="w-full">
          <TabsList>
            <TabsTrigger value="quality">Quality</TabsTrigger>
            <TabsTrigger value="freshness">Freshness</TabsTrigger>
            <TabsTrigger value="volume">Volume</TabsTrigger>
            <TabsTrigger value="schema">Schema</TabsTrigger>
          </TabsList>

          {/* QUALITY TAB */}
          <TabsContent value="quality" className="mt-4 space-y-6">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
              {[
                { label: "Overall Score", val: latestRun?.quality_score },
                { label: "Completeness", val: latestRun?.completeness_score },
                { label: "Uniqueness", val: latestRun?.uniqueness_score },
                { label: "Validity", val: latestRun?.validity_score },
                { label: "Consistency", val: latestRun?.consistency_score },
              ].map((item) => (
                <Card key={item.label}>
                  <CardHeader className="pb-2">
                    <CardTitle className="text-xs font-medium text-muted-foreground">
                      {item.label}
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <div className="text-2xl font-bold">
                      {item.val != null ? `${Number(item.val).toFixed(1)}%` : "N/A"}
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>

            <Card>
              <CardHeader>
                <CardTitle className="text-base">Quality Score History</CardTitle>
                <CardDescription>Recent validation runs</CardDescription>
              </CardHeader>
              <CardContent className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={scoreChartData}>
                    <CartesianGrid strokeDasharray="3 3" className="stroke-border" />
                    <XAxis dataKey="run" tickLine={false} axisLine={false} />
                    <YAxis domain={[0, 100]} tickLine={false} axisLine={false} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "var(--popover)",
                        color: "var(--popover-foreground)",
                        borderColor: "var(--border)",
                        borderRadius: "0.5rem",
                      }}
                    />
                    <Area
                      type="monotone"
                      dataKey="score"
                      stroke="var(--chart-1)"
                      fill="var(--chart-1)"
                      fillOpacity={0.2}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="text-base">Configured Rules ({rules.length})</CardTitle>
              </CardHeader>
              <CardContent>
                {rules.length === 0 ? (
                  <p className="text-sm text-muted-foreground">No rules configured yet.</p>
                ) : (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Name</TableHead>
                        <TableHead>Type</TableHead>
                        <TableHead>Column</TableHead>
                        <TableHead>Dimension</TableHead>
                        <TableHead>Severity</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {rules.map((r) => (
                        <TableRow key={r.id}>
                          <TableCell className="font-medium">{r.name}</TableCell>
                          <TableCell className="font-mono text-xs">{r.rule_type}</TableCell>
                          <TableCell className="font-mono text-xs">
                            {r.column_name ?? "—"}
                          </TableCell>
                          <TableCell>{r.dimension}</TableCell>
                          <TableCell>
                            <StatusBadge value={r.severity} />
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
              </CardContent>
            </Card>
          </TabsContent>

          {/* FRESHNESS TAB */}
          <TabsContent value="freshness" className="mt-4">
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Freshness Check History</CardTitle>
              </CardHeader>
              <CardContent>
                {freshness.length === 0 ? (
                  <p className="text-sm text-muted-foreground">No freshness checks yet.</p>
                ) : (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Checked At</TableHead>
                        <TableHead>Last Data At</TableHead>
                        <TableHead>Age (min)</TableHead>
                        <TableHead>Threshold (min)</TableHead>
                        <TableHead>Status</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {freshness.map((f) => (
                        <TableRow key={f.id}>
                          <TableCell>{new Date(f.checked_at).toLocaleString()}</TableCell>
                          <TableCell>
                            {f.last_data_at
                              ? new Date(f.last_data_at).toLocaleString()
                              : "—"}
                          </TableCell>
                          <TableCell>{f.age_minutes ?? "—"}</TableCell>
                          <TableCell>{f.threshold_minutes}</TableCell>
                          <TableCell>
                            <StatusBadge value={f.status} />
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
              </CardContent>
            </Card>
          </TabsContent>

          {/* VOLUME TAB */}
          <TabsContent value="volume" className="mt-4 space-y-6">
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Row Count Trend</CardTitle>
              </CardHeader>
              <CardContent className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={volumeChartData}>
                    <CartesianGrid strokeDasharray="3 3" className="stroke-border" />
                    <XAxis dataKey="check" tickLine={false} axisLine={false} />
                    <YAxis tickLine={false} axisLine={false} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "var(--popover)",
                        color: "var(--popover-foreground)",
                        borderColor: "var(--border)",
                        borderRadius: "0.5rem",
                      }}
                    />
                    <Area
                      type="monotone"
                      dataKey="rows"
                      stroke="var(--chart-2)"
                      fill="var(--chart-2)"
                      fillOpacity={0.2}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="text-base">Volume Checks</CardTitle>
              </CardHeader>
              <CardContent>
                {volume.length === 0 ? (
                  <p className="text-sm text-muted-foreground">No volume checks yet.</p>
                ) : (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Checked At</TableHead>
                        <TableHead>Row Count</TableHead>
                        <TableHead>Baseline</TableHead>
                        <TableHead>Change %</TableHead>
                        <TableHead>Status</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {volume.map((v) => (
                        <TableRow key={v.id}>
                          <TableCell>{new Date(v.checked_at).toLocaleString()}</TableCell>
                          <TableCell className="font-mono">{v.row_count}</TableCell>
                          <TableCell className="font-mono">
                            {v.baseline_row_count ?? "—"}
                          </TableCell>
                          <TableCell className="font-mono">
                            {v.change_pct != null ? `${v.change_pct}%` : "—"}
                          </TableCell>
                          <TableCell>
                            <StatusBadge value={v.status} />
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
              </CardContent>
            </Card>
          </TabsContent>

          {/* SCHEMA TAB */}
          <TabsContent value="schema" className="mt-4 space-y-6">
            <Card>
              <CardHeader>
                <CardTitle className="text-base">
                  Current Schema {schema ? `(v${schema.version})` : ""}
                </CardTitle>
                <CardDescription className="font-mono text-xs">
                  {schema ? `Hash: ${schema.schema_hash.slice(0, 16)}...` : "Not captured yet"}
                </CardDescription>
              </CardHeader>
              <CardContent>
                {!schema ? (
                  <p className="text-sm text-muted-foreground">No schema snapshot yet.</p>
                ) : (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>#</TableHead>
                        <TableHead>Column</TableHead>
                        <TableHead>Data Type</TableHead>
                        <TableHead>Nullable</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {schema.columns.map((col) => (
                        <TableRow key={col.id}>
                          <TableCell>{col.position}</TableCell>
                          <TableCell className="font-mono text-xs font-medium">
                            {col.name}
                          </TableCell>
                          <TableCell className="font-mono text-xs">
                            {col.data_type}
                          </TableCell>
                          <TableCell>{col.is_nullable ? "YES" : "NO"}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="text-base">Detected Schema Changes</CardTitle>
              </CardHeader>
              <CardContent>
                {changes.length === 0 ? (
                  <p className="text-sm text-muted-foreground">No schema drift detected.</p>
                ) : (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Detected At</TableHead>
                        <TableHead>Type</TableHead>
                        <TableHead>Column</TableHead>
                        <TableHead>Old</TableHead>
                        <TableHead>New</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {changes.map((ch) => (
                        <TableRow key={ch.id}>
                          <TableCell>{new Date(ch.detected_at).toLocaleString()}</TableCell>
                          <TableCell>
                            <StatusBadge value={ch.change_type} />
                          </TableCell>
                          <TableCell className="font-mono text-xs">{ch.column_name}</TableCell>
                          <TableCell className="font-mono text-xs">{ch.old_value ?? "—"}</TableCell>
                          <TableCell className="font-mono text-xs">{ch.new_value ?? "—"}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
              </CardContent>
            </Card>
          </TabsContent>
        </Tabs>
      )}
    </div>
  );
}

export default function DatasetDetailPage() {
  return (
    <React.Suspense fallback={<Skeleton className="h-64 w-full" />}>
      <DatasetDetailContent />
    </React.Suspense>
  );
}
