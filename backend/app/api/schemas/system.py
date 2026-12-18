"""System and admin schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class StageInfo(BaseModel):
    stage_key: str
    name: str
    substages: list[str]
    dependencies: list[str]


class SystemInfoResponse(BaseModel):
    name: str = "ArchitectAI"
    version: str
    environment: str
    llm_provider: str
    llm_model: str
    approval_mode_default: str
    database_revision: str | None = None
    access_token_ttl_minutes: int
    refresh_token_ttl_days: int
    stages: list[StageInfo] = Field(default_factory=list)
    execution: dict[str, str] = Field(default_factory=dict)


class AdminProjectItem(BaseModel):
    id: uuid.UUID
    name: str
    owner_email: str | None = None
    status: str
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    runs_count: int = 0


class AdminProjectListResponse(BaseModel):
    total: int
    items: list[AdminProjectItem] = Field(default_factory=list)
