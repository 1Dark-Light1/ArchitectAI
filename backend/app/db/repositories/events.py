"""Workflow event log (progress timeline for the UI)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from ..models import WorkflowEvent

RUN_CREATED = "RUN_CREATED"
RUN_QUEUED = "RUN_QUEUED"
RUN_STARTING = "RUN_STARTING"
RUN_STARTED = "RUN_STARTED"
RUN_COMPLETED = "RUN_COMPLETED"
RUN_FAILED = "RUN_FAILED"
RUN_QUEUE_RETRY = "RUN_QUEUE_RETRY"
RUN_QUEUE_BLOCKED = "RUN_QUEUE_BLOCKED"
RUN_QUEUE_FAILED = "RUN_QUEUE_FAILED"
RUN_RECOVERY_REQUIRED = "RUN_RECOVERY_REQUIRED"
PROVIDER_CALL_STARTED = "PROVIDER_CALL_STARTED"
PROVIDER_RESPONSE_RECEIVED = "PROVIDER_RESPONSE_RECEIVED"
RESULT_PERSISTED = "RESULT_PERSISTED"
STAGE_STARTED = "STAGE_STARTED"
STAGE_COMPLETED = "STAGE_COMPLETED"
STAGE_FAILED = "STAGE_FAILED"


def log_event(
    session: Session,
    *,
    run_id: uuid.UUID,
    event_type: str,
    description: str | None = None,
    metadata: dict[str, Any] | None = None,
    stage_execution_id: uuid.UUID | None = None,
) -> WorkflowEvent:
    event = WorkflowEvent(
        workflow_run_id=run_id,
        stage_execution_id=stage_execution_id,
        event_type=event_type,
        description=description,
        metadata_=metadata or {},
    )
    session.add(event)
    return event
