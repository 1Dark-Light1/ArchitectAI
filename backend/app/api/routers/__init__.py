"""API router aggregation."""

from __future__ import annotations

from fastapi import APIRouter

from . import admin, auth, knowledge, projects, runs, stages, statistics, system

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(projects.router)
api_router.include_router(runs.router)
api_router.include_router(stages.router)
api_router.include_router(statistics.router)
api_router.include_router(system.router)
api_router.include_router(admin.router)
api_router.include_router(knowledge.router)
