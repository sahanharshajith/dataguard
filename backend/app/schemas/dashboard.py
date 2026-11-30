"""Pydantic schema for the dashboard overview summary."""

from decimal import Decimal

from pydantic import BaseModel


class OverviewResponse(BaseModel):
    total_datasets: int
    monitored_datasets: int
    average_quality_score: Decimal | None
    open_alerts_total: int
    open_alerts_critical: int
    open_alerts_high: int
    stale_datasets: int
    volume_anomalies: int
    failed_pipeline_runs: int
