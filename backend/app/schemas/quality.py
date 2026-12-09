"""Pydantic schemas for quality rules, validation runs, and rule results."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import QualityDimension, RuleType, Severity, ValidationTrigger


class QualityRuleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    rule_type: RuleType
    column_name: str | None = Field(default=None, max_length=255)
    params: dict[str, Any] = Field(default_factory=dict)
    dimension: QualityDimension
    severity: Severity = Severity.MEDIUM
    is_enabled: bool = True


class QualityRuleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    column_name: str | None = Field(default=None, max_length=255)
    params: dict[str, Any] | None = None
    dimension: QualityDimension | None = None
    severity: Severity | None = None
    is_enabled: bool | None = None


class QualityRuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    dataset_id: int
    name: str
    rule_type: str
    column_name: str | None
    params: dict[str, Any]
    dimension: str
    severity: str
    is_enabled: bool
    created_at: datetime
    updated_at: datetime


class QualityRuleResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    run_id: int
    rule_id: int
    status: str
    checked_rows: int | None
    failed_rows: int | None
    failed_percent: Decimal | None
    details: dict[str, Any]
    created_at: datetime


class QualityValidationRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    dataset_id: int
    trigger_type: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    rules_total: int
    rules_passed: int
    rules_failed: int
    quality_score: Decimal | None
    completeness_score: Decimal | None
    uniqueness_score: Decimal | None
    validity_score: Decimal | None
    consistency_score: Decimal | None
    scoring_weights: dict[str, Any] | None
    error_message: str | None


class QualityValidationRunDetailOut(QualityValidationRunOut):
    results: list[QualityRuleResultOut] = Field(default_factory=list)


class ValidationTriggerRequest(BaseModel):
    trigger_type: ValidationTrigger = ValidationTrigger.MANUAL
    weights: dict[str, float] | None = None
