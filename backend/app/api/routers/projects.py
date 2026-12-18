"""Project CRUD endpoints (owner-only, soft delete).

Project list responses are built with batched queries: latest description,
latest run, run count, completed stage count and the current stage for every
project on the page are fetched in five queries total, not per project.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Query, Response, status
from sqlalchemy import and_, func, select

from backend.workflow_definitions import STAGES

from ...core.errors import ApiError
from ...db.models import (
    Project,
    ProjectDescription,
    WorkflowRun,
    WorkflowStageExecution,
)
from ...db.repositories import projects as projects_repo
from ...db.repositories import runs as runs_repo
from ..dependencies import CurrentUser, DbSession, OwnedProject
from ..schemas.projects import (
    LatestRunInfo,
    ProjectCreate,
    ProjectResponse,
    ProjectUpdate,
)

router = APIRouter(prefix="/projects", tags=["projects"])

TOTAL_STAGES = len(STAGES)


def _latest_descriptions(
    session, project_ids: list[uuid.UUID]
) -> dict[uuid.UUID, ProjectDescription]:
    if not project_ids:
        return {}
    latest = (
        select(
            ProjectDescription.project_id,
            func.max(ProjectDescription.version).label("version"),
        )
        .where(ProjectDescription.project_id.in_(project_ids))
        .group_by(ProjectDescription.project_id)
        .subquery()
    )
    rows = session.scalars(
        select(ProjectDescription).join(
            latest,
            and_(
                ProjectDescription.project_id == latest.c.project_id,
                ProjectDescription.version == latest.c.version,
            ),
        )
    )
    return {row.project_id: row for row in rows}


def _latest_runs(
    session, project_ids: list[uuid.UUID]
) -> dict[uuid.UUID, WorkflowRun]:
    if not project_ids:
        return {}
    latest = (
        select(
            WorkflowRun.project_id,
            func.max(WorkflowRun.created_at).label("created_at"),
        )
        .where(WorkflowRun.project_id.in_(project_ids))
        .group_by(WorkflowRun.project_id)
        .subquery()
    )
    rows = session.scalars(
        select(WorkflowRun).join(
            latest,
            and_(
                WorkflowRun.project_id == latest.c.project_id,
                WorkflowRun.created_at == latest.c.created_at,
            ),
        )
    )
    return {row.project_id: row for row in rows}


def _runs_counts(
    session, project_ids: list[uuid.UUID]
) -> dict[uuid.UUID, int]:
    if not project_ids:
        return {}
    rows = session.execute(
        select(WorkflowRun.project_id, func.count(WorkflowRun.id))
        .where(WorkflowRun.project_id.in_(project_ids))
        .group_by(WorkflowRun.project_id)
    ).all()
    return {project_id: int(count) for project_id, count in rows}


def _completed_stage_counts(
    session, run_ids: list[uuid.UUID]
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
    session, run_ids: list[uuid.UUID]
) -> dict[uuid.UUID, WorkflowStageExecution]:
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
    current: dict[uuid.UUID, WorkflowStageExecution] = {}
    for row in rows:
        current.setdefault(row.workflow_run_id, row)
    return current


def _serialize_projects(
    session, projects: list[Project]
) -> list[ProjectResponse]:
    project_ids = [project.id for project in projects]
    descriptions = _latest_descriptions(session, project_ids)
    runs = _latest_runs(session, project_ids)
    run_counts = _runs_counts(session, project_ids)
    run_ids = [run.id for run in runs.values()]
    completed_counts = _completed_stage_counts(session, run_ids)
    current_stages = _current_stages(session, run_ids)

    responses: list[ProjectResponse] = []
    for project in projects:
        description = descriptions.get(project.id)
        run = runs.get(project.id)
        completed = completed_counts.get(run.id, 0) if run is not None else 0
        current_stage = current_stages.get(run.id) if run is not None else None
        progress = (
            round(completed / TOTAL_STAGES * 100, 1) if run is not None else 0.0
        )
        responses.append(
            ProjectResponse(
                id=project.id,
                name=project.name,
                status=project.status,
                settings=project.settings or {},
                created_at=project.created_at,
                updated_at=project.updated_at,
                deleted_at=project.deleted_at,
                description_version=description.version if description else None,
                description=description.content if description else None,
                runs_count=run_counts.get(project.id, 0),
                latest_run=(
                    LatestRunInfo(
                        run_id=run.id,
                        status=run.status,
                        approval_mode=run.approval_mode,
                        pause_reason=run.pause_reason,
                        created_at=run.created_at,
                        completed_at=run.completed_at,
                        completed_stages=completed,
                        total_stages=TOTAL_STAGES,
                        current_stage=(
                            current_stage.stage_key if current_stage else None
                        ),
                        progress_percent=progress,
                    )
                    if run is not None
                    else None
                ),
            )
        )
    return responses


@router.post("", status_code=status.HTTP_201_CREATED, response_model=ProjectResponse)
def create_project(
    payload: ProjectCreate,
    user: CurrentUser,
    session: DbSession,
) -> ProjectResponse:
    project = projects_repo.create_project(
        session,
        owner_id=user.id,
        name=payload.name,
        settings=payload.settings,
    )
    projects_repo.add_description(
        session,
        project_id=project.id,
        content=payload.description,
        created_by=user.id,
    )
    session.commit()
    return _serialize_projects(session, [project])[0]


@router.get("", response_model=list[ProjectResponse])
def list_projects(
    user: CurrentUser,
    session: DbSession,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    project_status: str | None = Query(default=None, alias="status"),
) -> list[ProjectResponse]:
    query = (
        select(Project)
        .where(Project.owner_id == user.id, Project.deleted_at.is_(None))
        .order_by(Project.updated_at.desc(), Project.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    if project_status:
        query = query.where(Project.status == project_status)
    return _serialize_projects(session, list(session.scalars(query)))


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(project: OwnedProject, session: DbSession) -> ProjectResponse:
    return _serialize_projects(session, [project])[0]


@router.patch("/{project_id}", response_model=ProjectResponse)
def update_project(
    payload: ProjectUpdate,
    project: OwnedProject,
    session: DbSession,
    user: CurrentUser,
) -> ProjectResponse:
    if payload.name is not None:
        project.name = payload.name
    if payload.status is not None:
        project.status = payload.status
    if payload.settings is not None:
        project.settings = payload.settings
    project.updated_at = datetime.now(timezone.utc)
    if payload.description is not None:
        projects_repo.add_description(
            session,
            project_id=project.id,
            content=payload.description,
            created_by=user.id,
        )
    session.commit()
    return _serialize_projects(session, [project])[0]


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project: OwnedProject,
    session: DbSession,
) -> Response:
    active = runs_repo.get_active_run(session, project.id)
    if active is not None:
        raise ApiError(
            409,
            "active_run_exists",
            "The project has an active run; cancel it before deleting the project.",
            {"run_id": str(active.id)},
        )
    project.deleted_at = datetime.now(timezone.utc)
    project.status = "ARCHIVED"
    project.updated_at = project.deleted_at
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
