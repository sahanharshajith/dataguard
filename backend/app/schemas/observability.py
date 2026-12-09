"""Pydantic schemas for freshness, volume, schema tracking, and Airflow pipelines."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class FreshnessCheckOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    dataset_id: int
    checked_at: datetime
    last_data_at: datetime | None
    age_minutes: int | None
    status: str
    expected_refresh_minutes: int
    threshold_minutes: int


class VolumeCheckOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    dataset_id: int
    checked_at: datetime
    row_count: int
    baseline_row_count: Decimal | None
    change_pct: Decimal | None
    status: str
    threshold_pct: Decimal


class DatasetColumnOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    schema_id: int
    position: int
    name: str
    data_type: str
    is_nullable: bool


class DatasetSchemaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    dataset_id: int
    version: int
    schema_hash: str
    captured_at: datetime
    columns: list[DatasetColumnOut] = Field(default_factory=list)


class SchemaChangeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    dataset_id: int
    from_schema_id: int | None
    to_schema_id: int
    change_type: str
    column_name: str
    old_value: str | None
    new_value: str | None
    detected_at: datetime


class PipelineTaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    pipeline_run_id: int
    task_id: str
    status: str
    try_number: int
    max_tries: int | None
    started_at: datetime | None
    ended_at: datetime | None
    duration_seconds: int | None


class PipelineRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    pipeline_id: int
    airflow_run_id: str
    status: str
    logical_date: datetime | None
    started_at: datetime | None
    ended_at: datetime | None
    duration_seconds: int | None
    tasks: list[PipelineTaskOut] = Field(default_factory=list)


class PipelineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    dag_id: str
    description: str | None
    is_active: bool
    created_at: datetime


class AirflowSyncOut(BaseModel):
    dags: int
    runs: int
    tasks: int


class DatasetCheckSummaryOut(BaseModel):
    dataset_id: int
    validation_run_id: int
    validation_status: str
    quality_score: Decimal | None
    freshness_status: str
    volume_status: str
    schema_changes_detected: int
