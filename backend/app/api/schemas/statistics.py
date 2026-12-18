"""Statistics API schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from .usage import UsageSummary

RangeKey = Literal["7d", "30d", "90d", "all"]
CostStatus = Literal["estimated", "partial", "unknown"]


class RunTotals(BaseModel):
    total: int = 0
    completed: int = 0
    failed: int = 0
    cancelled: int = 0
    active: int = 0
    success_rate: float | None = None


class RunSummaryItem(BaseModel):
    run_id: uuid.UUID
    project_id: uuid.UUID
    project_name: str
    status: str
    pause_reason: str | None = None
    created_at: datetime
    completed_stages: int = 0
    total_stages: int = 7
    current_stage: str | None = None


class ActivityItem(BaseModel):
    id: uuid.UUID
    event_type: str
    description: str | None = None
    project_id: uuid.UUID
    project_name: str
    run_id: uuid.UUID
    stage_key: str | None = None
    created_at: datetime


class StatisticsOverviewResponse(BaseModel):
    range: RangeKey
    project_id: uuid.UUID | None = None
    projects_total: int = 0
    runs: RunTotals = Field(default_factory=RunTotals)
    average_duration_seconds: float | None = None
    usage: UsageSummary = Field(default_factory=UsageSummary)
    providers: dict[str, int] = Field(default_factory=dict)
    active_runs: list[RunSummaryItem] = Field(default_factory=list)
    recent_runs: list[RunSummaryItem] = Field(default_factory=list)
    recent_events: list[ActivityItem] = Field(default_factory=list)
    generated_at: datetime


class TimeseriesPoint(BaseModel):
    date: date
    runs_total: int = 0
    runs_completed: int = 0
    runs_failed: int = 0
    requests: int = 0
    requests_without_cost: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_input_tokens: int | None = None
    estimated_cost_usd: float | None = None


class StatisticsTimeseriesResponse(BaseModel):
    range: RangeKey
    bucket: Literal["day"] = "day"
    project_id: uuid.UUID | None = None
    points: list[TimeseriesPoint] = Field(default_factory=list)


class StageStat(BaseModel):
    stage_key: str
    executions: int = 0
    completed: int = 0
    failed: int = 0
    average_duration_seconds: float | None = None


class StatisticsStagesResponse(BaseModel):
    range: RangeKey
    project_id: uuid.UUID | None = None
    stages: list[StageStat] = Field(default_factory=list)


class ModelStat(BaseModel):
    provider: str
    model_identifier: str
    display_name: str
    requests: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_input_tokens: int = 0
    estimated_cost_usd: float | None = None
    estimated_cost_status: CostStatus = "unknown"
    requests_without_cost: int = 0
    fake_provider: bool = False


class StatisticsModelsResponse(BaseModel):
    range: RangeKey
    project_id: uuid.UUID | None = None
    models: list[ModelStat] = Field(default_factory=list)
