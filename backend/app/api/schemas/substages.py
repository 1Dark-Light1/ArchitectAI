"""Substage attempt history and detail schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from .usage import UsageSummary


class SubstageAttempt(BaseModel):
    substage_key: str
    execution_revision: int
    attempt_number: int
    status: str
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: int | None = None
    error_code: str | None = None
    error_message: str | None = None
    has_raw_response: bool = False
    is_current_revision: bool = False
    usage: UsageSummary = Field(default_factory=UsageSummary)
    raw_response: str | None = None


class SubstageHistoryResponse(BaseModel):
    run_id: uuid.UUID
    stage_key: str
    include_raw: bool = False
    items: list[SubstageAttempt] = Field(default_factory=list)


class ValidationFindingItem(BaseModel):
    severity: str
    finding_type: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    is_resolved: bool = False
    created_at: datetime


class ValidationCheckItem(BaseModel):
    area: str
    status: str
    details: str | None = None


class SubstageValidation(BaseModel):
    checks: list[ValidationCheckItem] = Field(default_factory=list)
    findings: list[ValidationFindingItem] = Field(default_factory=list)


class SubstageDetailResponse(SubstageAttempt):
    validation: SubstageValidation | None = None
