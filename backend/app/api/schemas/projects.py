"""Project schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str = Field(min_length=1, max_length=20_000)
    settings: dict[str, Any] = Field(default_factory=dict)


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    status: Literal["ACTIVE", "ARCHIVED", "COMPLETED"] | None = None
    settings: dict[str, Any] | None = None
    description: str | None = Field(default=None, min_length=1, max_length=20_000)


class LatestRunInfo(BaseModel):
    run_id: uuid.UUID
    status: str
    approval_mode: str
    pause_reason: str | None = None
    created_at: datetime
    completed_at: datetime | None = None
    completed_stages: int = 0
    total_stages: int = 7
    current_stage: str | None = None
    progress_percent: float = 0.0


class ProjectResponse(BaseModel):
    id: uuid.UUID
    name: str
    status: str
    settings: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None = None
    description_version: int | None = None
    description: str | None = None
    runs_count: int = 0
    latest_run: LatestRunInfo | None = None
