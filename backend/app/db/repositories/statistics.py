"""Aggregated statistics over runs, stages and LLM usage.

All queries are scoped to projects owned by the current user. Cost is reported
as an estimate derived from the local pricing table; billed cost is never
available and is returned as unknown.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.workflow_definitions import STAGES

from ..mapping import stage_key as stage_key_for
from ..models import (
    LlmModel,
    LlmUsageRecord,
    Project,
    WorkflowEvent,
    WorkflowRun,
    WorkflowStageExecution,
)
from .usage_summary import UsageRow, summarize_usage

ACTIVE_RUN_STATUSES = ("PENDING", "RUNNING", "PAUSED", "NEEDS_REVIEW")
RANGE_DAYS = {"7d": 7, "30d": 30, "90d": 90}
TOTAL_STAGES = len(STAGES)


def range_start(range_key: str, *, now: datetime | None = None) -> datetime | None:
    days = RANGE_DAYS.get(range_key)
    if days is None:
        return None
    current = now or datetime.now(timezone.utc)
    return current - timedelta(days=days)


def _run_conditions(
    user_id: uuid.UUID,
    since: datetime | None,
    project_id: uuid.UUID | None,
) -> list:
    conditions = [Project.owner_id == user_id, Project.deleted_at.is_(None)]
    if since is not None:
        conditions.append(WorkflowRun.created_at >= since)
    if project_id is not None:
        conditions.append(WorkflowRun.project_id == project_id)
    return conditions


def _usage_conditions(
    user_id: uuid.UUID,
    since: datetime | None,
    project_id: uuid.UUID | None,
) -> list:
    conditions = [Project.owner_id == user_id, Project.deleted_at.is_(None)]
    if since is not None:
        conditions.append(LlmUsageRecord.created_at >= since)
    if project_id is not None:
        conditions.append(WorkflowRun.project_id == project_id)
    return conditions


def _completed_counts(
    session: Session, run_ids: list[uuid.UUID]
) -> dict[uuid.UUID, int]:
    if not run_ids:
        return {}
    rows = session.execute(
        select(
            WorkflowStageExecution.workflow_run_id,
            func.count(WorkflowStageExecution.id),
        )
        .where(
            WorkflowStageExecution.workflow_run_id.in_(run_ids),
            WorkflowStageExecution.status == "COMPLETED",
        )
        .group_by(WorkflowStageExecution.workflow_run_id)
    ).all()
    return {run_id: int(count) for run_id, count in rows}


def _current_stages(
    session: Session, run_ids: list[uuid.UUID]
) -> dict[uuid.UUID, str]:
    if not run_ids:
        return {}
    rows = session.scalars(
        select(WorkflowStageExecution)
        .where(
            WorkflowStageExecution.workflow_run_id.in_(run_ids),
            WorkflowStageExecution.status != "COMPLETED",
        )
        .order_by(
            WorkflowStageExecution.workflow_run_id,
            WorkflowStageExecution.execution_order,
        )
    )
    current: dict[uuid.UUID, str] = {}
    for row in rows:
        current.setdefault(row.workflow_run_id, row.stage_key)
    return current


def _run_items(
    session: Session, rows: list[tuple[WorkflowRun, str]]
) -> list[dict]:
    run_ids = [run.id for run, _name in rows]
    completed = _completed_counts(session, run_ids)
    current = _current_stages(session, run_ids)
    return [
        {
            "run_id": run.id,
            "project_id": run.project_id,
            "project_name": project_name,
            "status": run.status,
            "pause_reason": run.pause_reason,
            "created_at": run.created_at,
            "completed_stages": completed.get(run.id, 0),
            "total_stages": TOTAL_STAGES,
            "current_stage": current.get(run.id),
        }
        for run, project_name in rows
    ]


def overview(
    session: Session,
    *,
    user_id: uuid.UUID,
    since: datetime | None,
    project_id: uuid.UUID | None,
) -> dict:
    conditions = _run_conditions(user_id, since, project_id)

    projects_total = session.scalar(
        select(func.count())
        .select_from(Project)
        .where(Project.owner_id == user_id, Project.deleted_at.is_(None))
    )

    status_rows = session.execute(
        select(WorkflowRun.status, func.count())
        .select_from(WorkflowRun)
        .join(Project, Project.id == WorkflowRun.project_id)
        .where(*conditions)
        .group_by(WorkflowRun.status)
    ).all()
    by_status = {status: int(count) for status, count in status_rows}
    total_runs = sum(by_status.values())
    completed = by_status.get("COMPLETED", 0)
    failed = by_status.get("FAILED", 0)
    terminal = completed + failed
    success_rate = round(completed / terminal * 100, 1) if terminal else None

    average_duration = session.scalar(
        select(
            func.avg(
                func.extract(
                    "epoch",
                    WorkflowRun.completed_at - WorkflowRun.started_at,
                )
            )
        )
        .select_from(WorkflowRun)
        .join(Project, Project.id == WorkflowRun.project_id)
        .where(
            *conditions,
            WorkflowRun.started_at.is_not(None),
            WorkflowRun.completed_at.is_not(None),
        )
    )

    usage_rows = session.execute(
        select(
            LlmUsageRecord,
            LlmModel.provider,
            LlmModel.model_identifier,
        )
        .select_from(LlmUsageRecord)
        .join(WorkflowRun, WorkflowRun.id == LlmUsageRecord.workflow_run_id)
        .join(Project, Project.id == WorkflowRun.project_id)
        .join(LlmModel, LlmModel.id == LlmUsageRecord.model_id)
        .where(*_usage_conditions(user_id, since, project_id))
    ).all()
    usage = summarize_usage(
        [
            UsageRow(record=record, provider=provider, model=model)
            for record, provider, model in usage_rows
        ]
    )
    providers: dict[str, int] = defaultdict(int)
    for _record, provider, _model in usage_rows:
        providers[provider or "unknown"] += 1

    active_conditions = [
        Project.owner_id == user_id,
        Project.deleted_at.is_(None),
        WorkflowRun.status.in_(ACTIVE_RUN_STATUSES),
    ]
    if project_id is not None:
        active_conditions.append(WorkflowRun.project_id == project_id)
    active_rows = session.execute(
        select(WorkflowRun, Project.name)
        .select_from(WorkflowRun)
        .join(Project, Project.id == WorkflowRun.project_id)
        .where(*active_conditions)
        .order_by(WorkflowRun.created_at.desc())
        .limit(10)
    ).all()

    recent_rows = session.execute(
        select(WorkflowRun, Project.name)
        .select_from(WorkflowRun)
        .join(Project, Project.id == WorkflowRun.project_id)
        .where(*conditions)
        .order_by(WorkflowRun.created_at.desc())
        .limit(5)
    ).all()

    event_conditions = [Project.owner_id == user_id, Project.deleted_at.is_(None)]
    if since is not None:
        event_conditions.append(WorkflowEvent.created_at >= since)
    if project_id is not None:
        event_conditions.append(WorkflowRun.project_id == project_id)
    event_rows = session.execute(
        select(
            WorkflowEvent,
            WorkflowRun.project_id,
            Project.name,
            WorkflowStageExecution.stage_key,
        )
        .select_from(WorkflowEvent)
        .join(WorkflowRun, WorkflowRun.id == WorkflowEvent.workflow_run_id)
        .join(Project, Project.id == WorkflowRun.project_id)
        .outerjoin(
            WorkflowStageExecution,
            WorkflowStageExecution.id == WorkflowEvent.stage_execution_id,
        )
        .where(*event_conditions)
        .order_by(WorkflowEvent.created_at.desc())
        .limit(10)
    ).all()

    return {
        "projects_total": int(projects_total or 0),
        "runs": {
            "total": total_runs,
            "completed": completed,
            "failed": failed,
            "cancelled": by_status.get("CANCELLED", 0),
            "active": sum(
                by_status.get(status, 0) for status in ACTIVE_RUN_STATUSES
            ),
            "success_rate": success_rate,
        },
        "average_duration_seconds": (
            round(float(average_duration), 2)
            if average_duration is not None
            else None
        ),
        "usage": usage,
        "providers": dict(providers),
        "active_runs": _run_items(session, active_rows),
        "recent_runs": _run_items(session, recent_rows),
        "recent_events": [
            {
                "id": event.id,
                "event_type": event.event_type,
                "description": event.description,
                "project_id": event_project_id,
                "project_name": project_name,
                "run_id": event.workflow_run_id,
                "stage_key": stage_key,
                "created_at": event.created_at,
            }
            for event, event_project_id, project_name, stage_key in event_rows
        ],
    }


def _date_range(
    session: Session,
    *,
    user_id: uuid.UUID,
    since: datetime | None,
    project_id: uuid.UUID | None,
) -> tuple[date, date] | None:
    if since is not None:
        start = since.date()
    else:
        earliest = session.scalar(
            select(func.min(WorkflowRun.created_at))
            .select_from(WorkflowRun)
            .join(Project, Project.id == WorkflowRun.project_id)
            .where(*_run_conditions(user_id, None, project_id))
        )
        if earliest is None:
            return None
        start = earliest.date()
    end = datetime.now(timezone.utc).date()
    if start > end:
        start = end
    return start, end


def timeseries(
    session: Session,
    *,
    user_id: uuid.UUID,
    since: datetime | None,
    project_id: uuid.UUID | None,
) -> list[dict]:
    bounds = _date_range(
        session, user_id=user_id, since=since, project_id=project_id
    )
    if bounds is None:
        return []
    start_date, end_date = bounds

    runs_day = func.date_trunc("day", WorkflowRun.created_at)
    runs_rows = session.execute(
        select(
            runs_day.label("day"),
            WorkflowRun.status,
            func.count(),
        )
        .select_from(WorkflowRun)
        .join(Project, Project.id == WorkflowRun.project_id)
        .where(*_run_conditions(user_id, since, project_id))
        .group_by(runs_day, WorkflowRun.status)
    ).all()

    usage_day = func.date_trunc("day", LlmUsageRecord.created_at)
    usage_rows = session.execute(
        select(
            usage_day.label("day"),
            func.count(LlmUsageRecord.id),
            func.count().filter(LlmUsageRecord.estimated_cost.is_(None)),
            func.sum(LlmUsageRecord.input_tokens),
            func.sum(LlmUsageRecord.output_tokens),
            func.sum(LlmUsageRecord.estimated_input_tokens),
            func.sum(LlmUsageRecord.estimated_cost),
        )
        .select_from(LlmUsageRecord)
        .join(WorkflowRun, WorkflowRun.id == LlmUsageRecord.workflow_run_id)
        .join(Project, Project.id == WorkflowRun.project_id)
        .where(*_usage_conditions(user_id, since, project_id))
        .group_by(usage_day)
    ).all()

    runs_by_day: dict[date, dict[str, int]] = defaultdict(
        lambda: {"total": 0, "completed": 0, "failed": 0}
    )
    for day, status, count in runs_rows:
        key = day.date()
        runs_by_day[key]["total"] += int(count)
        if status == "COMPLETED":
            runs_by_day[key]["completed"] += int(count)
        elif status == "FAILED":
            runs_by_day[key]["failed"] += int(count)

    usage_by_day = {
        day.date(): {
            "requests": int(requests or 0),
            "without_cost": int(without_cost or 0),
            "input": int(input_tokens) if input_tokens is not None else None,
            "output": int(output_tokens) if output_tokens is not None else None,
            "estimated_input": int(estimated_input or 0),
            "cost": float(cost) if cost is not None else None,
        }
        for (
            day,
            requests,
            without_cost,
            input_tokens,
            output_tokens,
            estimated_input,
            cost,
        ) in usage_rows
    }

    points: list[dict] = []
    cursor = start_date
    while cursor <= end_date:
        runs = runs_by_day.get(cursor, {"total": 0, "completed": 0, "failed": 0})
        usage = usage_by_day.get(cursor)
        points.append(
            {
                "date": cursor,
                "runs_total": runs["total"],
                "runs_completed": runs["completed"],
                "runs_failed": runs["failed"],
                "requests": usage["requests"] if usage else 0,
                "requests_without_cost": (
                    usage["without_cost"] if usage else 0
                ),
                "input_tokens": usage["input"] if usage else None,
                "output_tokens": usage["output"] if usage else None,
                "estimated_input_tokens": (
                    usage["estimated_input"] if usage else 0
                ),
                "estimated_cost_usd": usage["cost"] if usage else None,
            }
        )
        cursor += timedelta(days=1)
    return points


def stage_statistics(
    session: Session,
    *,
    user_id: uuid.UUID,
    since: datetime | None,
    project_id: uuid.UUID | None,
) -> list[dict]:
    rows = session.execute(
        select(
            WorkflowStageExecution.stage_key,
            func.count(WorkflowStageExecution.id),
            func.count().filter(
                WorkflowStageExecution.status == "COMPLETED"
            ),
            func.count().filter(WorkflowStageExecution.status == "FAILED"),
            func.avg(
                func.extract(
                    "epoch",
                    WorkflowStageExecution.completed_at
                    - WorkflowStageExecution.started_at,
                )
            ),
        )
        .select_from(WorkflowStageExecution)
        .join(
            WorkflowRun,
            WorkflowRun.id == WorkflowStageExecution.workflow_run_id,
        )
        .join(Project, Project.id == WorkflowRun.project_id)
        .where(*_run_conditions(user_id, since, project_id))
        .group_by(WorkflowStageExecution.stage_key)
    ).all()
    by_key = {
        stage_key: {
            "executions": int(executions),
            "completed": int(completed),
            "failed": int(failed),
            "average_duration_seconds": (
                round(float(duration), 2) if duration is not None else None
            ),
        }
        for stage_key, executions, completed, failed, duration in rows
    }
    return [
        {
            "stage_key": stage_key_for(stage.id),
            "executions": by_key.get(stage_key_for(stage.id), {}).get(
                "executions", 0
            ),
            "completed": by_key.get(stage_key_for(stage.id), {}).get(
                "completed", 0
            ),
            "failed": by_key.get(stage_key_for(stage.id), {}).get("failed", 0),
            "average_duration_seconds": by_key.get(
                stage_key_for(stage.id), {}
            ).get("average_duration_seconds"),
        }
        for stage in STAGES
    ]


def model_statistics(
    session: Session,
    *,
    user_id: uuid.UUID,
    since: datetime | None,
    project_id: uuid.UUID | None,
) -> list[dict]:
    rows = session.execute(
        select(
            LlmModel.provider,
            LlmModel.model_identifier,
            LlmModel.display_name,
            func.count(LlmUsageRecord.id),
            func.sum(LlmUsageRecord.input_tokens),
            func.sum(LlmUsageRecord.output_tokens),
            func.sum(LlmUsageRecord.estimated_input_tokens),
            func.sum(LlmUsageRecord.estimated_cost),
            func.count().filter(LlmUsageRecord.estimated_cost.is_(None)),
        )
        .select_from(LlmUsageRecord)
        .join(LlmModel, LlmModel.id == LlmUsageRecord.model_id)
        .join(WorkflowRun, WorkflowRun.id == LlmUsageRecord.workflow_run_id)
        .join(Project, Project.id == WorkflowRun.project_id)
        .where(*_usage_conditions(user_id, since, project_id))
        .group_by(
            LlmModel.provider,
            LlmModel.model_identifier,
            LlmModel.display_name,
        )
        .order_by(func.count(LlmUsageRecord.id).desc())
    ).all()

    items: list[dict] = []
    for (
        provider,
        identifier,
        display_name,
        requests,
        input_tokens,
        output_tokens,
        estimated_input,
        cost,
        without_cost,
    ) in rows:
        requests = int(requests)
        missing = int(without_cost or 0)
        if requests == 0 or missing == requests:
            cost_status = "unknown"
            cost_value = None
        else:
            cost_status = "estimated" if missing == 0 else "partial"
            cost_value = round(float(cost), 10) if cost is not None else None
        items.append(
            {
                "provider": provider,
                "model_identifier": identifier,
                "display_name": display_name,
                "requests": requests,
                "input_tokens": (
                    int(input_tokens) if input_tokens is not None else None
                ),
                "output_tokens": (
                    int(output_tokens) if output_tokens is not None else None
                ),
                "estimated_input_tokens": int(estimated_input or 0),
                "estimated_cost_usd": cost_value,
                "estimated_cost_status": cost_status,
                "requests_without_cost": missing,
                "fake_provider": (provider or "").lower() == "fake",
            }
        )
    return items
