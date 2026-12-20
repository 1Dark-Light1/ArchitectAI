"""Workflow run schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class RunCreate(BaseModel):
    description: str | None = Field(default=None, min_length=1, max_length=20_000)
    approval_mode: Literal["AUTOMATIC", "MANUAL"] | None = None
    retention_mode: Literal["STANDARD", "EXPERIMENT"] = "STANDARD"
    knowledge_mode: Literal["baseline", "retrieval", "full_catalog"] = "baseline"


class RunAcceptedResponse(BaseModel):
    run_id: uuid.UUID
    status: str
    operation_id: uuid.UUID | None = None
    message: str = (
        "The run was accepted and queued for background execution; "
        "poll the run status for progress."
    )


class UsageSummary(BaseModel):
    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0


class StageSummary(BaseModel):
    stage_key: str
    status: str
    approval_status: str
    execution_revision: int
    started_at: datetime | None = None
    completed_at: datetime | None = None
    version: int | None = None
    substages_total: int = 0
    substages_completed: int = 0
    substages_failed: int = 0


class RunDetailResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    status: str
    approval_mode: str
    retention_mode: str
    knowledge_mode: str = "baseline"
    pause_reason: str | None = None
    error_message: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    stages: list[StageSummary] = Field(default_factory=list)
    usage: UsageSummary = Field(default_factory=UsageSummary)


class RunListItem(BaseModel):
    id: uuid.UUID
    status: str
    approval_mode: str
    pause_reason: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    completed_stages: int = 0


class ValidationPayload(BaseModel):
    summary: str | None = None
    checks: list[dict[str, Any]] = Field(default_factory=list)
    findings: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    unresolved_warnings: list[str] = Field(default_factory=list)
    unresolved_assumptions: list[str] = Field(default_factory=list)


class StageResultResponse(BaseModel):
    stage_key: str
    status: str
    approval_status: str
    execution_revision: int
    version: int | None = None
    content: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    validation: ValidationPayload | None = None


class RunResultsResponse(BaseModel):
    run_id: uuid.UUID
    status: str
    stages: list[StageResultResponse] = Field(default_factory=list)


class EventResponse(BaseModel):
    id: uuid.UUID
    event_type: str
    description: str | None = None
    stage_key: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class EventListResponse(BaseModel):
    run_id: uuid.UUID
    total: int
    items: list[EventResponse] = Field(default_factory=list)


class CancelResponse(BaseModel):
    run_id: uuid.UUID
    status: str = "CANCELLED"


class RetrievalSnapshotResponse(BaseModel):
    id: uuid.UUID
    stage_key: str
    mode: str
    algorithm_version: str
    catalog_fingerprint: str
    content_sha256: str
    token_estimate: int
    created_at: datetime
    superseded_at: datetime | None = None
    snapshot: dict[str, Any]


class RunKnowledgeResponse(BaseModel):
    run_id: uuid.UUID
    knowledge_mode: str
    snapshots: list[RetrievalSnapshotResponse] = Field(default_factory=list)
