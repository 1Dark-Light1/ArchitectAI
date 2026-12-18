"""FastAPI dependencies: DB session, current user, ownership guards."""

from __future__ import annotations

import uuid
from typing import Annotated, Iterator

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import ApiError
from ..core.security import decode_access_token
from ..db.models import Project, User, WorkflowRun, WorkflowStageExecution
from ..db.repositories import auth as auth_repo
from ..db.session import get_db
from ..llm.factory import get_provider as _provider_factory
from ...workflow_engine import LLMProvider

bearer_scheme = HTTPBearer(auto_error=False)

DbSession = Annotated[Session, Depends(get_db)]


def _unauthorized(message: str = "Authentication required.") -> ApiError:
    return ApiError(
        401,
        "unauthorized",
        message,
        {"www_authenticate": "Bearer"},
    )


def get_current_user(
    session: DbSession,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(bearer_scheme)
    ],
) -> User:
    if credentials is None or not credentials.credentials:
        raise _unauthorized()
    try:
        payload = decode_access_token(credentials.credentials)
    except ValueError as error:
        raise _unauthorized("Invalid or expired access token.") from error

    try:
        user_id = uuid.UUID(str(payload["sub"]))
    except (ValueError, KeyError) as error:
        raise _unauthorized("Invalid token subject.") from error

    user = auth_repo.get_user(session, user_id)
    if user is None or not user.is_active:
        raise _unauthorized("The account is not available.")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_admin(
    user: CurrentUser,
    session: DbSession,
) -> User:
    roles = auth_repo.get_role_names(session, user.id)
    if auth_repo.highest_role(roles) != "ADMIN":
        raise ApiError(403, "forbidden", "Administrator access required.")
    return user


AdminUser = Annotated[User, Depends(require_admin)]


def get_llm_provider() -> LLMProvider:
    """Provider factory; tests override this dependency."""
    return _provider_factory()


LLMProviderDep = Annotated[LLMProvider, Depends(get_llm_provider)]


def get_owned_project(
    project_id: uuid.UUID,
    user: CurrentUser,
    session: DbSession,
) -> Project:
    project = session.get(Project, project_id)
    if (
        project is None
        or project.deleted_at is not None
        or project.owner_id != user.id
    ):
        # Same answer for "missing" and "someone else's" to avoid leaking existence.
        raise ApiError(404, "not_found", "Project not found.")
    return project


OwnedProject = Annotated[Project, Depends(get_owned_project)]


def get_owned_run(
    run_id: uuid.UUID,
    user: CurrentUser,
    session: DbSession,
) -> WorkflowRun:
    run = session.get(WorkflowRun, run_id)
    if run is None:
        raise ApiError(404, "not_found", "Run not found.")
    project = session.get(Project, run.project_id)
    if (
        project is None
        or project.deleted_at is not None
        or project.owner_id != user.id
    ):
        raise ApiError(404, "not_found", "Run not found.")
    return run


OwnedRun = Annotated[WorkflowRun, Depends(get_owned_run)]


def get_owned_stage(
    run_id: uuid.UUID,
    stage_key: str,
    run: OwnedRun,
    session: DbSession,
) -> WorkflowStageExecution:
    stage = session.scalar(
        select(WorkflowStageExecution).where(
            WorkflowStageExecution.workflow_run_id == run.id,
            WorkflowStageExecution.stage_key == stage_key,
        )
    )
    if stage is None:
        raise ApiError(404, "not_found", "Stage not found.")
    return stage


OwnedStage = Annotated[WorkflowStageExecution, Depends(get_owned_stage)]
