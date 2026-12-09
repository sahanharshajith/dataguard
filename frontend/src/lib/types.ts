export type Layer = "raw" | "staging" | "analytics";
export type SourceType = "api" | "database" | "csv" | "application";
export type RuleType =
  | "not_null"
  | "unique"
  | "data_type"
  | "accepted_values"
  | "numeric_range"
  | "referential_integrity"
  | "custom_sql"
  | "schema";
export type QualityDimension =
  | "completeness"
  | "uniqueness"
  | "validity"
  | "consistency";
export type Severity = "low" | "medium" | "high" | "critical";
export type AlertCategory =
  | "quality"
  | "freshness"
  | "schema"
  | "volume"
  | "pipeline";
export type AlertStatus = "open" | "acknowledged" | "resolved";

export interface HealthResponse {
  status: string;
  service?: string;
  version?: string;
  database?: string;
}

export interface OverviewResponse {
  total_datasets: number;
  monitored_datasets: number;
  average_quality_score: string | number | null;
  open_alerts_total: number;
  open_alerts_critical: number;
  open_alerts_high: number;
  stale_datasets: number;
  volume_anomalies: number;
  failed_pipeline_runs: number;
}

export interface MonitoringConfigOut {
  dataset_id: number;
  expected_refresh_minutes: number;
  freshness_threshold_minutes: number;
  timestamp_column: string | null;
  volume_change_threshold_pct: string | number;
  volume_history_window: number;
  volume_min_rows: number;
  updated_at: string;
}

export interface MonitoringConfigUpdate {
  expected_refresh_minutes?: number | null;
  freshness_threshold_minutes?: number | null;
  timestamp_column?: string | null;
  volume_change_threshold_pct?: number | null;
  volume_history_window?: number | null;
  volume_min_rows?: number | null;
}

export interface DatasetOut {
  id: number;
  name: string;
  layer: Layer;
  description: string | null;
  source_type: SourceType;
  source_name: string | null;
  owner_name: string | null;
  owner_email: string | null;
  location: string;
  monitoring_enabled: boolean;
  created_at: string;
  updated_at: string;
  config: MonitoringConfigOut | null;
}

export interface DatasetCreate {
  name: string;
  layer: Layer;
  description?: string | null;
  source_type: SourceType;
  source_name?: string | null;
  owner_name?: string | null;
  owner_email?: string | null;
  location: string;
  monitoring_enabled?: boolean;
}

export interface DatasetUpdate {
  description?: string | null;
  source_name?: string | null;
  owner_name?: string | null;
  owner_email?: string | null;
  location?: string | null;
  monitoring_enabled?: boolean | null;
}

export interface QualityRuleOut {
  id: number;
  dataset_id: number;
  name: string;
  rule_type: RuleType;
  column_name: string | null;
  params: Record<string, unknown>;
  dimension: QualityDimension;
  severity: Severity;
  is_enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface QualityRuleCreate {
  name: string;
  rule_type: RuleType;
  column_name?: string | null;
  params?: Record<string, unknown>;
  dimension: QualityDimension;
  severity?: Severity;
  is_enabled?: boolean;
}

export interface QualityRuleUpdate {
  name?: string | null;
  column_name?: string | null;
  params?: Record<string, unknown> | null;
  dimension?: QualityDimension | null;
  severity?: Severity | null;
  is_enabled?: boolean | null;
}

export interface QualityRuleResultOut {
  id: number;
  run_id: number;
  rule_id: number;
  status: string;
  checked_rows: number | null;
  failed_rows: number | null;
  failed_percent: string | number | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface QualityValidationRunOut {
  id: number;
  dataset_id: number;
  trigger_type: string;
  status: string;
  started_at: string;
  finished_at: string | null;
  rules_total: number;
  rules_passed: number;
  rules_failed: number;
  quality_score: string | number | null;
  completeness_score: string | number | null;
  uniqueness_score: string | number | null;
  validity_score: string | number | null;
  consistency_score: string | number | null;
  scoring_weights: Record<string, number> | null;
  error_message: string | null;
}

export interface QualityValidationRunDetailOut extends QualityValidationRunOut {
  results: QualityRuleResultOut[];
}

export interface FreshnessCheckOut {
  id: number;
  dataset_id: number;
  checked_at: string;
  last_data_at: string | null;
  age_minutes: number | null;
  status: string;
  expected_refresh_minutes: number;
  threshold_minutes: number;
}

export interface VolumeCheckOut {
  id: number;
  dataset_id: number;
  checked_at: string;
  row_count: number;
  baseline_row_count: string | number | null;
  change_pct: string | number | null;
  status: string;
  threshold_pct: string | number;
}

export interface DatasetColumnOut {
  id: number;
  schema_id: number;
  position: number;
  name: string;
  data_type: string;
  is_nullable: boolean;
}

export interface DatasetSchemaOut {
  id: number;
  dataset_id: number;
  version: number;
  schema_hash: string;
  captured_at: string;
  columns: DatasetColumnOut[];
}

export interface SchemaChangeOut {
  id: number;
  dataset_id: number;
  from_schema_id: number | null;
  to_schema_id: number;
  change_type: string;
  column_name: string;
  old_value: string | null;
  new_value: string | null;
  detected_at: string;
}

export interface PipelineTaskOut {
  id: number;
  pipeline_run_id: number;
  task_id: string;
  status: string;
  try_number: number;
  max_tries: number | null;
  started_at: string | null;
  ended_at: string | null;
  duration_seconds: number | null;
}

export interface PipelineRunOut {
  id: number;
  pipeline_id: number;
  airflow_run_id: string;
  status: string;
  logical_date: string | null;
  started_at: string | null;
  ended_at: string | null;
  duration_seconds: number | null;
  tasks: PipelineTaskOut[];
}

export interface PipelineOut {
  id: number;
  dag_id: string;
  description: string | null;
  is_active: boolean;
  created_at: string;
}

export interface AirflowSyncOut {
  dags: number;
  runs: number;
  tasks: number;
}

export interface DatasetCheckSummaryOut {
  dataset_id: number;
  validation_run_id: number;
  validation_status: string;
  quality_score: string | number | null;
  freshness_status: string;
  volume_status: string;
  schema_changes_detected: number;
}

export interface AlertEventOut {
  id: number;
  alert_id: number;
  event_type: string;
  actor: string;
  message: string | null;
  created_at: string;
}

export interface AlertOut {
  id: number;
  category: AlertCategory;
  severity: Severity;
  status: AlertStatus;
  title: string;
  description: string | null;
  dataset_id: number | null;
  pipeline_id: number | null;
  rule_id: number | null;
  dedup_key: string;
  first_detected_at: string;
  last_detected_at: string;
  occurrence_count: number;
  acknowledged_at: string | null;
  acknowledged_by: string | null;
  resolved_at: string | null;
  created_at: string;
}

export interface AlertDetailOut extends AlertOut {
  events: AlertEventOut[];
}
