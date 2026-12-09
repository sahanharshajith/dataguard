"""Pydantic schemas for alerts and alert event timelines."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class AlertEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    alert_id: int
    event_type: str
    actor: str
    message: str | None
    created_at: datetime


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category: str
    severity: str
    status: str
    title: str
    description: str | None
    dataset_id: int | None
    pipeline_id: int | None
    rule_id: int | None
    dedup_key: str
    first_detected_at: datetime
    last_detected_at: datetime
    occurrence_count: int
    acknowledged_at: datetime | None
    acknowledged_by: str | None
    resolved_at: datetime | None
    created_at: datetime


class AlertDetailOut(AlertOut):
    events: list[AlertEventOut] = Field(default_factory=list)


class AlertAcknowledgeRequest(BaseModel):
    actor: str = Field(min_length=1, max_length=255)
    message: str | None = None


class AlertResolveRequest(BaseModel):
    actor: str = Field(default="user", min_length=1, max_length=255)
    message: str | None = None
