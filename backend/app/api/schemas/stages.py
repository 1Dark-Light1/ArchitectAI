"""Stage-level schemas: detail, approval, edit."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ApproveRequest(BaseModel):
    comment: str | None = Field(default=None, max_length=2000)


class RejectRequest(BaseModel):
    comment: str = Field(min_length=1, max_length=2000)


class EditStageRequest(BaseModel):
    payload: dict[str, Any]
    comment: str | None = Field(default=None, max_length=2000)


class StageVersionInfo(BaseModel):
    version: int
    author_type: str
    author_user_id: uuid.UUID | None = None
    change_reason: str | None = None
    created_at: datetime


class SubstageInfo(BaseModel):
    substage_key: str
    status: str
    execution_revision: int
    attempt_number: int
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error_message: str | None = None
    has_raw_response: bool = False


class StageDetailResponse(BaseModel):
    stage_key: str
    status: str
    approval_status: str
    approval_comment: str | None = None
    execution_revision: int
    version: int | None = None
    content: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    validation: dict[str, Any] | None = None
    versions: list[StageVersionInfo] = Field(default_factory=list)
    substages: list[SubstageInfo] = Field(default_factory=list)


class StageAcceptedResponse(BaseModel):
    run_id: uuid.UUID
    stage_key: str
    status: str
    operation_id: uuid.UUID | None = None
    message: str


class ApprovalResponse(BaseModel):
    run_id: uuid.UUID
    stage_key: str
    approval_status: str
    message: str
