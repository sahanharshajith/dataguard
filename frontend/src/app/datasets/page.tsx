"use client";

import * as React from "react";
import Link from "next/link";
import { Play, Plus, Search } from "lucide-react";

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
import type { DatasetOut, Layer, SourceType } from "@/lib/types";

export default function DatasetsPage() {
  const [datasets, setDatasets] = React.useState<DatasetOut[]>([]);
  const [layerFilter, setLayerFilter] = React.useState<string>("all");
  const [search, setSearch] = React.useState("");
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [runningId, setRunningId] = React.useState<number | null>(null);
  const [dialogOpen, setDialogOpen] = React.useState(false);

  // New dataset form state
  const [name, setName] = React.useState("");
  const [layer, setLayer] = React.useState<Layer>("staging");
  const [sourceType, setSourceType] = React.useState<SourceType>("csv");
  const [location, setLocation] = React.useState("");
  const [ownerName, setOwnerName] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [saving, setSaving] = React.useState(false);

  const [refreshKey, setRefreshKey] = React.useState(0);

  const reload = React.useCallback(() => {
    setLoading(true);
    setError(null);
    setRefreshKey((k) => k + 1);
  }, []);

  React.useEffect(() => {
    const controller = new AbortController();
    api
      .listDatasets(undefined, controller.signal)
      .then((data) => {
        setDatasets(data);
        setError(null);
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        setError(err instanceof ApiError ? err.message : "Failed to load datasets");
      })
      .finally(() => setLoading(false));
    return () => controller.abort();
  }, [refreshKey]);

  const filtered = React.useMemo(() => {
    return datasets.filter((d) => {
      if (layerFilter !== "all" && d.layer !== layerFilter) return false;
      if (
        search &&
        !d.name.toLowerCase().includes(search.toLowerCase()) &&
        !d.location.toLowerCase().includes(search.toLowerCase())
      ) {
        return false;
      }
      return true;
    });
  }, [datasets, layerFilter, search]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await api.createDataset({
        name: name.trim(),
        layer,
        source_type: sourceType,
        location: location.trim() || `${layer}.${name.trim()}`,
        owner_name: ownerName.trim() || null,
        description: description.trim() || null,
        monitoring_enabled: true,
      });
      setDialogOpen(false);
      setName("");
      setLocation("");
      setOwnerName("");
      setDescription("");
      reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to register dataset");
    } finally {
      setSaving(false);
    }
  }

  async function handleToggleMonitoring(ds: DatasetOut) {
    try {
      const updated = await api.updateDataset(ds.id, {
        monitoring_enabled: !ds.monitoring_enabled,
      });
      setDatasets((prev) => prev.map((item) => (item.id === ds.id ? updated : item)));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update dataset");
    }
  }

  async function handleRunChecks(datasetId: number) {
    setRunningId(datasetId);
    setError(null);
    try {
      await api.triggerDatasetChecks(datasetId);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to run checks");
    } finally {
      setRunningId(null);
    }
  }

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight">Datasets</h2>
          <p className="text-sm text-muted-foreground">
            Register warehouse tables and trigger quality, freshness, volume, and schema checks.
          </p>
        </div>

        <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
          <DialogTrigger className="inline-flex h-9 items-center justify-center rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground shadow-sm transition-colors hover:bg-primary/90">
            <Plus className="mr-2 h-4 w-4" />
            Register Dataset
          </DialogTrigger>
          <DialogContent>
            <form onSubmit={handleCreate}>
              <DialogHeader>
                <DialogTitle>Register Dataset</DialogTitle>
                <DialogDescription>
                  Add a DuckDB table to monitor in DataGuard.
                </DialogDescription>
              </DialogHeader>
              <div className="grid gap-4 py-4">
                <div className="grid gap-2">
                  <Label htmlFor="ds-name">Table Name</Label>
                  <Input
                    id="ds-name"
                    placeholder="orders"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    required
                  />
                </div>
                <div className="grid grid-cols-2 gap-4">
                  <div className="grid gap-2">
                    <Label>Layer</Label>
                    <Select
                      value={layer}
                      onValueChange={(val) => {
                        if (val) setLayer(val as Layer);
                      }}
                    >
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="raw">raw</SelectItem>
                        <SelectItem value="staging">staging</SelectItem>
                        <SelectItem value="analytics">analytics</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="grid gap-2">
                    <Label>Source Type</Label>
                    <Select
                      value={sourceType}
                      onValueChange={(val) => {
                        if (val) setSourceType(val as SourceType);
                      }}
                    >
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="csv">csv</SelectItem>
                        <SelectItem value="database">database</SelectItem>
                        <SelectItem value="api">api</SelectItem>
                        <SelectItem value="application">application</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                </div>
                <div className="grid gap-2">
                  <Label htmlFor="ds-location">Warehouse Location</Label>
                  <Input
                    id="ds-location"
                    placeholder={`${layer}.${name || "orders"}`}
                    value={location}
                    onChange={(e) => setLocation(e.target.value)}
                  />
                </div>
                <div className="grid gap-2">
                  <Label htmlFor="ds-owner">Owner</Label>
                  <Input
                    id="ds-owner"
                    placeholder="Data Engineering"
                    value={ownerName}
                    onChange={(e) => setOwnerName(e.target.value)}
                  />
                </div>
                <div className="grid gap-2">
                  <Label htmlFor="ds-desc">Description</Label>
                  <Input
                    id="ds-desc"
                    placeholder="Cleaned customer orders"
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                  />
                </div>
              </div>
              <DialogFooter>
                <Button type="submit" disabled={saving}>
                  {saving ? "Saving..." : "Create Dataset"}
                </Button>
              </DialogFooter>
            </form>
          </DialogContent>
        </Dialog>
      </div>

      {error && (
        <Card className="border-destructive/50 bg-destructive/10">
          <CardContent className="py-3 text-sm text-destructive">{error}</CardContent>
        </Card>
      )}

      <Card>
        <CardHeader className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <CardTitle className="text-base">Registered Datasets ({filtered.length})</CardTitle>
          <div className="flex flex-wrap items-center gap-3">
            <div className="relative w-56">
              <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
              <Input
                placeholder="Search name or location..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="pl-8"
              />
            </div>
            <Select
              value={layerFilter}
              onValueChange={(val) => {
                if (val) setLayerFilter(val);
              }}
            >
              <SelectTrigger className="w-36">
                <SelectValue placeholder="All layers" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All layers</SelectItem>
                <SelectItem value="raw">raw</SelectItem>
                <SelectItem value="staging">staging</SelectItem>
                <SelectItem value="analytics">analytics</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </CardHeader>
        <CardContent>
          {loading ? (
            <Skeleton className="h-48 w-full" />
          ) : filtered.length === 0 ? (
            <div className="flex h-36 items-center justify-center text-sm text-muted-foreground">
              No datasets match your filters.
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Name</TableHead>
                  <TableHead>Layer</TableHead>
                  <TableHead>Location</TableHead>
                  <TableHead>Source</TableHead>
                  <TableHead>Owner</TableHead>
                  <TableHead>Monitoring</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {filtered.map((ds) => (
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
                    <TableCell className="font-mono text-xs text-muted-foreground">
                      {ds.location}
                    </TableCell>
                    <TableCell>{ds.source_type}</TableCell>
                    <TableCell className="text-muted-foreground">
                      {ds.owner_name ?? "—"}
                    </TableCell>
                    <TableCell>
                      <Switch
                        checked={ds.monitoring_enabled}
                        onCheckedChange={() => handleToggleMonitoring(ds)}
                        aria-label={`Toggle monitoring for ${ds.name}`}
                      />
                    </TableCell>
                    <TableCell className="text-right">
                      <div className="flex justify-end gap-2">
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={runningId === ds.id}
                          onClick={() => handleRunChecks(ds.id)}
                        >
                          <Play className="mr-1.5 h-3.5 w-3.5" />
                          {runningId === ds.id ? "Running..." : "Run Checks"}
                        </Button>
                        <Link href={`/datasets/${ds.id}`}>
                          <Button variant="secondary" size="sm">
                            Details
                          </Button>
                        </Link>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
