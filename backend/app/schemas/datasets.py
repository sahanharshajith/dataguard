"""Pydantic schemas for datasets and monitoring configuration."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import Layer, SourceType


class MonitoringConfigOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    dataset_id: int
    expected_refresh_minutes: int
    freshness_threshold_minutes: int
    timestamp_column: str | None
    volume_change_threshold_pct: Decimal
    volume_history_window: int
    volume_min_rows: int
    updated_at: datetime


class MonitoringConfigUpdate(BaseModel):
    expected_refresh_minutes: int | None = Field(default=None, gt=0)
    freshness_threshold_minutes: int | None = Field(default=None, gt=0)
    timestamp_column: str | None = Field(default=None, max_length=255)
    volume_change_threshold_pct: Decimal | None = Field(default=None, gt=0)
    volume_history_window: int | None = Field(default=None, gt=0)
    volume_min_rows: int | None = Field(default=None, ge=0)


class DatasetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    layer: Layer
    description: str | None = None
    source_type: SourceType
    source_name: str | None = Field(default=None, max_length=255)
    owner_name: str | None = Field(default=None, max_length=255)
    owner_email: str | None = Field(default=None, max_length=255)
    location: str = Field(min_length=1, max_length=500)
    monitoring_enabled: bool = True


class DatasetUpdate(BaseModel):
    description: str | None = None
    source_name: str | None = Field(default=None, max_length=255)
    owner_name: str | None = Field(default=None, max_length=255)
    owner_email: str | None = Field(default=None, max_length=255)
    location: str | None = Field(default=None, min_length=1, max_length=500)
    monitoring_enabled: bool | None = None


class DatasetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    layer: str
    description: str | None
    source_type: str
    source_name: str | None
    owner_name: str | None
    owner_email: str | None
    location: str
    monitoring_enabled: bool
    created_at: datetime
    updated_at: datetime
    config: MonitoringConfigOut | None = None
