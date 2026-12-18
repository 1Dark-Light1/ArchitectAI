"""Administrator endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from ...db.models import Project, User, WorkflowRun
from ..dependencies import AdminUser, DbSession
from ..schemas.system import AdminProjectItem, AdminProjectListResponse

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/projects", response_model=AdminProjectListResponse)
def list_all_projects(
    _admin: AdminUser,
    session: DbSession,
    include_deleted: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> AdminProjectListResponse:
    query = select(Project).order_by(Project.created_at.desc())
    count_query = select(func.count()).select_from(Project)
    if not include_deleted:
        query = query.where(Project.deleted_at.is_(None))
        count_query = count_query.where(Project.deleted_at.is_(None))

    total = session.scalar(count_query) or 0
    projects = list(session.scalars(query.limit(limit).offset(offset)))
    owner_ids = {project.owner_id for project in projects}
    owners = {
        user.id: user.email
        for user in session.scalars(select(User).where(User.id.in_(owner_ids)))
    } if owner_ids else {}

    items: list[AdminProjectItem] = []
    for project in projects:
        runs_count = session.scalar(
            select(func.count())
            .select_from(WorkflowRun)
            .where(WorkflowRun.project_id == project.id)
        )
        items.append(
            AdminProjectItem(
                id=project.id,
                name=project.name,
                owner_email=owners.get(project.owner_id),
                status=project.status,
                deleted_at=project.deleted_at,
                created_at=project.created_at,
                updated_at=project.updated_at,
                runs_count=int(runs_count or 0),
            )
        )
    return AdminProjectListResponse(total=int(total), items=items)
