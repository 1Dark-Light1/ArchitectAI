"""System information endpoint (no secrets)."""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import text

from backend.workflow_definitions import STAGES

from ...config import get_settings
from ...db import mapping
from ...db.session import get_engine
from ..dependencies import CurrentUser
from ..schemas.system import StageInfo, SystemInfoResponse

router = APIRouter(prefix="/system", tags=["system"])


def _database_revision() -> str | None:
    try:
        with get_engine().connect() as connection:
            return connection.execute(
                text("select version_num from public.alembic_version")
            ).scalar()
    except Exception:  # noqa: BLE001 - info endpoint must not fail
        return None


@router.get("/info", response_model=SystemInfoResponse)
def system_info(_user: CurrentUser) -> SystemInfoResponse:
    settings = get_settings()
    return SystemInfoResponse(
        version=settings.app_version,
        environment=settings.env,
        llm_provider=settings.llm_provider,
        llm_model=settings.llm_model,
        approval_mode_default=mapping.approval_mode(settings.approval_mode),
        database_revision=_database_revision(),
        access_token_ttl_minutes=settings.access_token_ttl_minutes,
        refresh_token_ttl_days=settings.refresh_token_ttl_days,
        stages=[
            StageInfo(
                stage_key=mapping.stage_key(stage.id),
                name=stage.name,
                substages=[substage.name for substage in stage.substages],
                dependencies=[
                    mapping.stage_key(dependency)
                    for dependency in stage.dependencies
                ],
            )
            for stage in STAGES
        ],
        execution={
            "mode": "in-process thread pool",
            "recovery": "startup + advisory lock",
            "polling": "GET /api/v1/runs/{run_id}",
        },
    )
