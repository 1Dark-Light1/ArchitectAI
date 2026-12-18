"""FastAPI application factory."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from .api.routers import api_router
from .config import get_settings
from .core.errors import ApiError, error_payload
from .db.session import get_engine
from .db.fencing import LeaseLost
from .services.execution_manager import ExecutionManager, recover_and_queue
from .services.operation_execution import OperationBusy
from .services.run_locks import RunBusy

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    from .llm.factory import get_provider

    manager = ExecutionManager(
        max_workers=settings.execution_max_workers,
        provider_factory=get_provider,
    )
    app.state.execution_manager = manager
    try:
        recover_and_queue(manager, provider_factory=get_provider)
        manager.start_reconciler()
    except Exception:  # noqa: BLE001 - startup must not crash the API
        logger.exception("Startup recovery failed.")
    try:
        yield
    finally:
        manager.shutdown(wait_for=True, timeout=settings.graceful_shutdown_seconds)


def _register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_request: Request, exc: ApiError) -> JSONResponse:
        headers = None
        if exc.status_code == 401:
            headers = {"WWW-Authenticate": "Bearer"}
        return JSONResponse(
            status_code=exc.status_code,
            content=error_payload(exc.code, exc.message, exc.details),
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=error_payload(
                "validation_error",
                "Request validation failed.",
                jsonable_encoder(exc.errors()),
            ),
        )

    @app.exception_handler(ValueError)
    async def _value_error(_request: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content=error_payload("bad_request", str(exc)),
        )

    @app.exception_handler(RunBusy)
    @app.exception_handler(OperationBusy)
    @app.exception_handler(LeaseLost)
    async def _ownership_busy(_request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content=error_payload("run_busy", str(exc)),
        )

    @app.exception_handler(Exception)
    async def _unhandled(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled API error: %s", exc)
        return JSONResponse(
            status_code=500,
            content=error_payload("internal_error", "Internal server error."),
        )


def create_app() -> FastAPI:
    settings = get_settings()
    # Fail fast on an unsafe cookie configuration (e.g. SameSite=None without HTTPS).
    _ = settings.cookie_samesite
    app = FastAPI(
        title="ArchitectAI API",
        version=settings.app_version,
        description=(
            "REST API for the ArchitectAI technology and architecture "
            "selection system."
        ),
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Idempotency-Key",
            "X-CSRF-Token",
        ],
    )
    _register_exception_handlers(app)
    app.include_router(api_router, prefix="/api/v1")

    @app.get("/health", tags=["system"])
    def health() -> JSONResponse:
        try:
            with get_engine().connect() as connection:
                connection.execute(text("select 1"))
        except Exception:  # noqa: BLE001 - health endpoint must not raise
            return JSONResponse(
                status_code=503,
                content={
                    "status": "error",
                    "database": "unavailable",
                    "version": settings.app_version,
                },
            )
        return JSONResponse(
            status_code=200,
            content={
                "status": "ok",
                "database": "ok",
                "version": settings.app_version,
            },
        )

    return app


app = create_app()
