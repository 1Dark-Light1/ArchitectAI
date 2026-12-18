"""Statistics endpoints: overview, timeseries, stages and models."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Query

from ...core.errors import ApiError
from ...db.models import Project
from ...db.repositories import statistics as statistics_repo
from ..dependencies import CurrentUser, DbSession
from ..schemas.statistics import (
    RangeKey,
    StatisticsModelsResponse,
    StatisticsOverviewResponse,
    StatisticsStagesResponse,
    StatisticsTimeseriesResponse,
)

router = APIRouter(prefix="/statistics", tags=["statistics"])


def _verify_project(session, user, project_id: uuid.UUID | None) -> None:
    if project_id is None:
        return
    project = session.get(Project, project_id)
    if (
        project is None
        or project.deleted_at is not None
        or project.owner_id != user.id
    ):
        raise ApiError(404, "not_found", "Project not found.")


@router.get("/overview", response_model=StatisticsOverviewResponse)
def overview(
    user: CurrentUser,
    session: DbSession,
    range_key: RangeKey = Query(default="30d", alias="range"),
    project_id: uuid.UUID | None = Query(default=None),
) -> StatisticsOverviewResponse:
    _verify_project(session, user, project_id)
    since = statistics_repo.range_start(range_key)
    data = statistics_repo.overview(
        session,
        user_id=user.id,
        since=since,
        project_id=project_id,
    )
    return StatisticsOverviewResponse(
        range=range_key,
        project_id=project_id,
        generated_at=datetime.now(timezone.utc),
        **data,
    )


@router.get("/timeseries", response_model=StatisticsTimeseriesResponse)
def timeseries(
    user: CurrentUser,
    session: DbSession,
    range_key: RangeKey = Query(default="30d", alias="range"),
    project_id: uuid.UUID | None = Query(default=None),
) -> StatisticsTimeseriesResponse:
    _verify_project(session, user, project_id)
    points = statistics_repo.timeseries(
        session,
        user_id=user.id,
        since=statistics_repo.range_start(range_key),
        project_id=project_id,
    )
    return StatisticsTimeseriesResponse(
        range=range_key,
        project_id=project_id,
        points=points,
    )


@router.get("/stages", response_model=StatisticsStagesResponse)
def stages(
    user: CurrentUser,
    session: DbSession,
    range_key: RangeKey = Query(default="30d", alias="range"),
    project_id: uuid.UUID | None = Query(default=None),
) -> StatisticsStagesResponse:
    _verify_project(session, user, project_id)
    return StatisticsStagesResponse(
        range=range_key,
        project_id=project_id,
        stages=statistics_repo.stage_statistics(
            session,
            user_id=user.id,
            since=statistics_repo.range_start(range_key),
            project_id=project_id,
        ),
    )


@router.get("/models", response_model=StatisticsModelsResponse)
def models(
    user: CurrentUser,
    session: DbSession,
    range_key: RangeKey = Query(default="30d", alias="range"),
    project_id: uuid.UUID | None = Query(default=None),
) -> StatisticsModelsResponse:
    _verify_project(session, user, project_id)
    return StatisticsModelsResponse(
        range=range_key,
        project_id=project_id,
        models=statistics_repo.model_statistics(
            session,
            user_id=user.id,
            since=statistics_repo.range_start(range_key),
            project_id=project_id,
        ),
    )
