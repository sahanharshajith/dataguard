"use client";

import * as React from "react";
import { useSearchParams } from "next/navigation";
import { Plus, Save, Trash2 } from "lucide-react";

import { StatusBadge } from "@/components/status-badge";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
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
  QualityDimension,
  QualityRuleOut,
  RuleType,
  Severity,
} from "@/lib/types";

function ConfigContent() {
  const searchParams = useSearchParams();
  const initialId = searchParams.get("datasetId") ?? "";

  const [datasets, setDatasets] = React.useState<DatasetOut[]>([]);
  const [selectedId, setSelectedId] = React.useState<string>(initialId);
  const [rules, setRules] = React.useState<QualityRuleOut[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [savingConfig, setSavingConfig] = React.useState(false);
  const [savedNotice, setSavedNotice] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);

  // Threshold form state
  const [expectedRefresh, setExpectedRefresh] = React.useState("1440");
  const [freshnessThreshold, setFreshnessThreshold] = React.useState("2880");
  const [timestampColumn, setTimestampColumn] = React.useState("_loaded_at");
  const [volumeChangePct, setVolumeChangePct] = React.useState("50");
  const [volumeWindow, setVolumeWindow] = React.useState("7");
  const [volumeMinRows, setVolumeMinRows] = React.useState("1");

  // Add Rule dialog state
  const [ruleOpen, setRuleOpen] = React.useState(false);
  const [ruleName, setRuleName] = React.useState("");
  const [ruleType, setRuleType] = React.useState<RuleType>("not_null");
  const [columnName, setColumnName] = React.useState("");
  const [dimension, setDimension] = React.useState<QualityDimension>("completeness");
  const [severity, setSeverity] = React.useState<Severity>("high");
  const [paramsJson, setParamsJson] = React.useState("{}");
  const [refreshKey, setRefreshKey] = React.useState(0);

  React.useEffect(() => {
    const controller = new AbortController();
    api
      .listDatasets(undefined, controller.signal)
      .then((ds) => {
        setDatasets(ds);
        setSelectedId((prev) => prev || (ds[0] ? String(ds[0].id) : ""));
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
    if (!selectedId) return;
    const id = Number(selectedId);
    const controller = new AbortController();
    Promise.all([
      api.getMonitoringConfig(id, controller.signal),
      api.listRules(id, controller.signal),
    ])
      .then(([cfg, r]) => {
        setExpectedRefresh(String(cfg.expected_refresh_minutes));
        setFreshnessThreshold(String(cfg.freshness_threshold_minutes));
        setTimestampColumn(cfg.timestamp_column ?? "_loaded_at");
        setVolumeChangePct(String(cfg.volume_change_threshold_pct));
        setVolumeWindow(String(cfg.volume_history_window));
        setVolumeMinRows(String(cfg.volume_min_rows));
        setRules(r);
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        setError(err instanceof ApiError ? err.message : "Failed to load configuration");
      });
    return () => controller.abort();
  }, [selectedId, refreshKey]);

  async function handleSaveConfig(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedId) return;
    setSavingConfig(true);
    setSavedNotice(null);
    setError(null);
    try {
      await api.updateMonitoringConfig(Number(selectedId), {
        expected_refresh_minutes: Number(expectedRefresh),
        freshness_threshold_minutes: Number(freshnessThreshold),
        timestamp_column: timestampColumn.trim() || null,
        volume_change_threshold_pct: Number(volumeChangePct),
        volume_history_window: Number(volumeWindow),
        volume_min_rows: Number(volumeMinRows),
      });
      setSavedNotice("Monitoring thresholds saved.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save configuration");
    } finally {
      setSavingConfig(false);
    }
  }

  async function handleAddRule(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedId) return;
    setError(null);
    let parsedParams: Record<string, unknown> = {};
    try {
      parsedParams = JSON.parse(paramsJson || "{}") as Record<string, unknown>;
    } catch {
      setError("Rule params must be valid JSON");
      return;
    }

    try {
      await api.createRule(Number(selectedId), {
        name: ruleName.trim(),
        rule_type: ruleType,
        column_name: columnName.trim() || null,
        dimension,
        severity,
        params: parsedParams,
      });
      setRuleOpen(false);
      setRuleName("");
      setColumnName("");
      setParamsJson("{}");
      setRefreshKey((k) => k + 1);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create rule");
    }
  }

  async function handleToggleRule(rule: QualityRuleOut) {
    try {
      const updated = await api.updateRule(rule.id, { is_enabled: !rule.is_enabled });
      setRules((prev) => prev.map((r) => (r.id === rule.id ? updated : r)));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update rule");
    }
  }

  async function handleDeleteRule(ruleId: number) {
    try {
      await api.deleteRule(ruleId);
      setRules((prev) => prev.filter((r) => r.id !== ruleId));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to delete rule");
    }
  }

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight">
            Dataset Configuration
          </h2>
          <p className="text-sm text-muted-foreground">
            Tune freshness &amp; volume thresholds and manage quality rules per dataset.
          </p>
        </div>

        <Select
          value={selectedId}
          onValueChange={(v) => {
            if (v) setSelectedId(v);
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
      </div>

      {error && (
        <Card className="border-destructive/50 bg-destructive/10">
          <CardContent className="py-3 text-sm text-destructive">{error}</CardContent>
        </Card>
      )}

      {savedNotice && (
        <Card className="border-emerald-500/40 bg-emerald-500/10">
          <CardContent className="py-3 text-sm text-emerald-700 dark:text-emerald-300">
            {savedNotice}
          </CardContent>
        </Card>
      )}

      {loading ? (
        <Skeleton className="h-64 w-full" />
      ) : !selectedId ? (
        <Card>
          <CardContent className="py-8 text-center text-sm text-muted-foreground">
            Register a dataset first to configure thresholds and rules.
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-6 lg:grid-cols-3">
          <Card className="lg:col-span-1">
            <CardHeader>
              <CardTitle className="text-base">Monitoring Thresholds</CardTitle>
              <CardDescription>Freshness &amp; volume anomaly settings</CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleSaveConfig} className="space-y-4">
                <div className="grid gap-2">
                  <Label htmlFor="exp-refresh">Expected Refresh (min)</Label>
                  <Input
                    id="exp-refresh"
                    type="number"
                    min={1}
                    value={expectedRefresh}
                    onChange={(e) => setExpectedRefresh(e.target.value)}
                  />
                </div>
                <div className="grid gap-2">
                  <Label htmlFor="fresh-thresh">Freshness Threshold (min)</Label>
                  <Input
                    id="fresh-thresh"
                    type="number"
                    min={1}
                    value={freshnessThreshold}
                    onChange={(e) => setFreshnessThreshold(e.target.value)}
                  />
                </div>
                <div className="grid gap-2">
                  <Label htmlFor="ts-col">Timestamp Column</Label>
                  <Input
                    id="ts-col"
                    value={timestampColumn}
                    onChange={(e) => setTimestampColumn(e.target.value)}
                  />
                </div>
                <div className="grid gap-2">
                  <Label htmlFor="vol-pct">Volume Change Threshold (%)</Label>
                  <Input
                    id="vol-pct"
                    type="number"
                    step="0.01"
                    min={0.01}
                    value={volumeChangePct}
                    onChange={(e) => setVolumeChangePct(e.target.value)}
                  />
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div className="grid gap-2">
                    <Label htmlFor="vol-win">History Window</Label>
                    <Input
                      id="vol-win"
                      type="number"
                      min={1}
                      value={volumeWindow}
                      onChange={(e) => setVolumeWindow(e.target.value)}
                    />
                  </div>
                  <div className="grid gap-2">
                    <Label htmlFor="vol-min">Min Rows</Label>
                    <Input
                      id="vol-min"
                      type="number"
                      min={0}
                      value={volumeMinRows}
                      onChange={(e) => setVolumeMinRows(e.target.value)}
                    />
                  </div>
                </div>
                <Button type="submit" className="w-full" disabled={savingConfig}>
                  <Save className="mr-2 h-4 w-4" />
                  {savingConfig ? "Saving..." : "Save Thresholds"}
                </Button>
              </form>
            </CardContent>
          </Card>

          <Card className="lg:col-span-2">
            <CardHeader className="flex flex-row items-center justify-between">
              <div>
                <CardTitle className="text-base">Quality Rules ({rules.length})</CardTitle>
                <CardDescription>Rules evaluated by Great Expectations</CardDescription>
              </div>
              <Dialog open={ruleOpen} onOpenChange={setRuleOpen}>
                <DialogTrigger className={buttonVariants({ size: "sm" })}>
                  <Plus className="mr-2 h-4 w-4" />
                  Add Rule
                </DialogTrigger>
                <DialogContent>
                  <form onSubmit={handleAddRule}>
                    <DialogHeader>
                      <DialogTitle>Add Quality Rule</DialogTitle>
                      <DialogDescription>
                        Attach a new validation check to this dataset.
                      </DialogDescription>
                    </DialogHeader>
                    <div className="grid gap-4 py-4">
                      <div className="grid gap-2">
                        <Label htmlFor="r-name">Rule Name</Label>
                        <Input
                          id="r-name"
                          placeholder="orders_customer_id_not_null"
                          value={ruleName}
                          onChange={(e) => setRuleName(e.target.value)}
                          required
                        />
                      </div>
                      <div className="grid grid-cols-2 gap-4">
                        <div className="grid gap-2">
                          <Label>Rule Type</Label>
                          <Select
                            value={ruleType}
                            onValueChange={(v) => {
                              if (v) setRuleType(v as RuleType);
                            }}
                          >
                            <SelectTrigger>
                              <SelectValue />
                            </SelectTrigger>
                            <SelectContent>
                              <SelectItem value="not_null">not_null</SelectItem>
                              <SelectItem value="unique">unique</SelectItem>
                              <SelectItem value="data_type">data_type</SelectItem>
                              <SelectItem value="accepted_values">accepted_values</SelectItem>
                              <SelectItem value="numeric_range">numeric_range</SelectItem>
                              <SelectItem value="referential_integrity">
                                referential_integrity
                              </SelectItem>
                              <SelectItem value="custom_sql">custom_sql</SelectItem>
                              <SelectItem value="schema">schema</SelectItem>
                            </SelectContent>
                          </Select>
                        </div>
                        <div className="grid gap-2">
                          <Label htmlFor="r-col">Column Name</Label>
                          <Input
                            id="r-col"
                            placeholder="customer_id"
                            value={columnName}
                            onChange={(e) => setColumnName(e.target.value)}
                          />
                        </div>
                      </div>
                      <div className="grid grid-cols-2 gap-4">
                        <div className="grid gap-2">
                          <Label>Dimension</Label>
                          <Select
                            value={dimension}
                            onValueChange={(v) => {
                              if (v) setDimension(v as QualityDimension);
                            }}
                          >
                            <SelectTrigger>
                              <SelectValue />
                            </SelectTrigger>
                            <SelectContent>
                              <SelectItem value="completeness">completeness</SelectItem>
                              <SelectItem value="uniqueness">uniqueness</SelectItem>
                              <SelectItem value="validity">validity</SelectItem>
                              <SelectItem value="consistency">consistency</SelectItem>
                            </SelectContent>
                          </Select>
                        </div>
                        <div className="grid gap-2">
                          <Label>Severity</Label>
                          <Select
                            value={severity}
                            onValueChange={(v) => {
                              if (v) setSeverity(v as Severity);
                            }}
                          >
                            <SelectTrigger>
                              <SelectValue />
                            </SelectTrigger>
                            <SelectContent>
                              <SelectItem value="low">low</SelectItem>
                              <SelectItem value="medium">medium</SelectItem>
                              <SelectItem value="high">high</SelectItem>
                              <SelectItem value="critical">critical</SelectItem>
                            </SelectContent>
                          </Select>
                        </div>
                      </div>
                      <div className="grid gap-2">
                        <Label htmlFor="r-params">Params (JSON)</Label>
                        <Input
                          id="r-params"
                          className="font-mono text-xs"
                          value={paramsJson}
                          onChange={(e) => setParamsJson(e.target.value)}
                        />
                      </div>
                    </div>
                    <DialogFooter>
                      <Button type="submit">Create Rule</Button>
                    </DialogFooter>
                  </form>
                </DialogContent>
              </Dialog>
            </CardHeader>
            <CardContent>
              {rules.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No rules configured for this dataset.
                </p>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Name</TableHead>
                      <TableHead>Type</TableHead>
                      <TableHead>Column</TableHead>
                      <TableHead>Severity</TableHead>
                      <TableHead>Enabled</TableHead>
                      <TableHead className="text-right">Delete</TableHead>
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
                        <TableCell>
                          <StatusBadge value={r.severity} />
                        </TableCell>
                        <TableCell>
                          <Switch
                            checked={r.is_enabled}
                            onCheckedChange={() => handleToggleRule(r)}
                            aria-label={`Toggle rule ${r.name}`}
                          />
                        </TableCell>
                        <TableCell className="text-right">
                          <Button
                            variant="ghost"
                            size="icon"
                            aria-label={`Delete ${r.name}`}
                            onClick={() => handleDeleteRule(r.id)}
                          >
                            <Trash2 className="h-4 w-4 text-destructive" />
                          </Button>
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

export default function ConfigPage() {
  return (
    <React.Suspense fallback={<Skeleton className="h-64 w-full" />}>
      <ConfigContent />
    </React.Suspense>
  );
}
