// Central place for talking to the DataGuard backend.
// Components never call fetch() directly, so URL handling and error handling live here.

import type {
  AirflowSyncOut,
  AlertDetailOut,
  AlertOut,
  DatasetCheckSummaryOut,
  DatasetCreate,
  DatasetOut,
  DatasetSchemaOut,
  DatasetUpdate,
  FreshnessCheckOut,
  HealthResponse,
  MonitoringConfigOut,
  MonitoringConfigUpdate,
  OverviewResponse,
  PipelineOut,
  PipelineRunOut,
  QualityRuleCreate,
  QualityRuleOut,
  QualityRuleUpdate,
  QualityValidationRunDetailOut,
  QualityValidationRunOut,
  SchemaChangeOut,
  VolumeCheckOut,
} from "./types";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  status?: number;

  constructor(message: string, status?: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

async function requestJson<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  let response: Response;
  const headers = new Headers(init.headers);
  if (init.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers,
      cache: "no-store",
    });
  } catch (error) {
    if (isAbortError(error)) throw error;
    throw new ApiError("Cannot reach the DataGuard API");
  }

  if (!response.ok) {
    let detail = `Request failed (HTTP ${response.status})`;
    try {
      const data = (await response.json()) as { detail?: string };
      if (data?.detail) detail = data.detail;
    } catch {
      // Ignore non-JSON error bodies
    }
    throw new ApiError(detail, response.status);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export function apiGet<T>(path: string, signal?: AbortSignal): Promise<T> {
  return requestJson<T>(path, { method: "GET", signal });
}

export function apiPost<T>(path: string, body?: unknown): Promise<T> {
  return requestJson<T>(path, {
    method: "POST",
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
}

export function apiPut<T>(path: string, body: unknown): Promise<T> {
  return requestJson<T>(path, {
    method: "PUT",
    body: JSON.stringify(body),
  });
}

export function apiPatch<T>(path: string, body: unknown): Promise<T> {
  return requestJson<T>(path, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export function apiDelete(path: string): Promise<void> {
  return requestJson<void>(path, { method: "DELETE" });
}

// --- Domain API helpers ---

export const api = {
  health: (signal?: AbortSignal) => apiGet<HealthResponse>("/health", signal),
  overview: (signal?: AbortSignal) =>
    apiGet<OverviewResponse>("/api/dashboard/overview", signal),

  // Datasets
  listDatasets: (layer?: string, signal?: AbortSignal) =>
    apiGet<DatasetOut[]>(
      layer ? `/api/datasets?layer=${encodeURIComponent(layer)}` : "/api/datasets",
      signal,
    ),
  getDataset: (id: number, signal?: AbortSignal) =>
    apiGet<DatasetOut>(`/api/datasets/${id}`, signal),
  createDataset: (payload: DatasetCreate) =>
    apiPost<DatasetOut>("/api/datasets", payload),
  updateDataset: (id: number, payload: DatasetUpdate) =>
    apiPatch<DatasetOut>(`/api/datasets/${id}`, payload),
  deleteDataset: (id: number) => apiDelete(`/api/datasets/${id}`),
  getMonitoringConfig: (id: number, signal?: AbortSignal) =>
    apiGet<MonitoringConfigOut>(`/api/datasets/${id}/config`, signal),
  updateMonitoringConfig: (id: number, payload: MonitoringConfigUpdate) =>
    apiPut<MonitoringConfigOut>(`/api/datasets/${id}/config`, payload),
  triggerDatasetChecks: (id: number) =>
    apiPost<DatasetCheckSummaryOut>(`/api/datasets/${id}/check`),
  listFreshnessChecks: (id: number, limit = 20, signal?: AbortSignal) =>
    apiGet<FreshnessCheckOut[]>(`/api/datasets/${id}/freshness?limit=${limit}`, signal),
  listVolumeChecks: (id: number, limit = 20, signal?: AbortSignal) =>
    apiGet<VolumeCheckOut[]>(`/api/datasets/${id}/volume?limit=${limit}`, signal),
  getLatestSchema: (id: number, signal?: AbortSignal) =>
    apiGet<DatasetSchemaOut | null>(`/api/datasets/${id}/schema`, signal),
  listSchemaChanges: (id: number, limit = 50, signal?: AbortSignal) =>
    apiGet<SchemaChangeOut[]>(
      `/api/datasets/${id}/schema/changes?limit=${limit}`,
      signal,
    ),

  // Quality
  listRules: (datasetId: number, signal?: AbortSignal) =>
    apiGet<QualityRuleOut[]>(`/api/quality/datasets/${datasetId}/rules`, signal),
  createRule: (datasetId: number, payload: QualityRuleCreate) =>
    apiPost<QualityRuleOut>(`/api/quality/datasets/${datasetId}/rules`, payload),
  updateRule: (ruleId: number, payload: QualityRuleUpdate) =>
    apiPatch<QualityRuleOut>(`/api/quality/rules/${ruleId}`, payload),
  deleteRule: (ruleId: number) => apiDelete(`/api/quality/rules/${ruleId}`),
  triggerValidation: (datasetId: number) =>
    apiPost<QualityValidationRunOut>(`/api/quality/datasets/${datasetId}/validate`),
  listValidationRuns: (datasetId: number, limit = 20, signal?: AbortSignal) =>
    apiGet<QualityValidationRunOut[]>(
      `/api/quality/datasets/${datasetId}/runs?limit=${limit}`,
      signal,
    ),
  getValidationRun: (runId: number, signal?: AbortSignal) =>
    apiGet<QualityValidationRunDetailOut>(`/api/quality/runs/${runId}`, signal),

  // Pipelines
  syncPipelines: () => apiPost<AirflowSyncOut>("/api/pipelines/sync"),
  listPipelines: (signal?: AbortSignal) =>
    apiGet<PipelineOut[]>("/api/pipelines", signal),
  listPipelineRuns: (pipelineId: number, limit = 20, signal?: AbortSignal) =>
    apiGet<PipelineRunOut[]>(
      `/api/pipelines/${pipelineId}/runs?limit=${limit}`,
      signal,
    ),

  // Alerts
  listAlerts: (
    filters?: {
      status?: string;
      severity?: string;
      category?: string;
      dataset_id?: number;
    },
    signal?: AbortSignal,
  ) => {
    const params = new URLSearchParams();
    if (filters?.status) params.set("status", filters.status);
    if (filters?.severity) params.set("severity", filters.severity);
    if (filters?.category) params.set("category", filters.category);
    if (filters?.dataset_id !== undefined) {
      params.set("dataset_id", String(filters.dataset_id));
    }
    const qs = params.toString();
    return apiGet<AlertOut[]>(qs ? `/api/alerts?${qs}` : "/api/alerts", signal);
  },
  getAlert: (alertId: number, signal?: AbortSignal) =>
    apiGet<AlertDetailOut>(`/api/alerts/${alertId}`, signal),
  acknowledgeAlert: (alertId: number, actor: string, message?: string) =>
    apiPost<AlertOut>(`/api/alerts/${alertId}/acknowledge`, { actor, message }),
  resolveAlert: (alertId: number, actor = "user", message?: string) =>
    apiPost<AlertOut>(`/api/alerts/${alertId}/resolve`, { actor, message }),
};
