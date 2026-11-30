"""应用工厂；启动不建表、不迁移，不读取或创建默认用户。"""

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from autojobs.api.middleware import RequestBoundary
from autojobs.api.operation_routes import router as operation_router
from autojobs.api.routes import router
from autojobs.api.task_deletion_routes import router as task_deletion_router
from autojobs.errors import ServiceError
from autojobs.persistence.database import Database
from autojobs.settings import Settings


def utc_now() -> datetime:
    return datetime.now(UTC)


def create_app(
    settings: Settings | None = None, *, clock: Callable[[], datetime] = utc_now
) -> FastAPI:
    config = settings or Settings()  # type: ignore[call-arg]
    database = Database(config)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            database.close()

    app = FastAPI(
        title="AutoJobs M1A",
        version="1.1.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.settings = config
    app.state.database = database
    app.state.clock = clock
    app.add_middleware(RequestBoundary, allowed_origins=config.allowed_origins)

    @app.exception_handler(ServiceError)
    async def service_error(request: Request, error: ServiceError) -> JSONResponse:
        return JSONResponse(
            {"error": {"code": error.code, "message": error.message}}, status_code=error.status
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
        # Pydantic 的默认错误含 input，密码或令牌会被回显；边界统一丢弃详细输入。
        return JSONResponse(
            {"error": {"code": "VALIDATION_FAILED", "message": "请求字段、类型或范围不符合要求。"}},
            status_code=422,
        )

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, error: SQLAlchemyError) -> JSONResponse:
        logging.getLogger("autojobs.api").error(
            "database_operation_failed (%s)", type(error).__name__
        )
        return JSONResponse(
            {"error": {"code": "DATABASE_UNAVAILABLE", "message": "服务暂时不可用，请稍后重试。"}},
            status_code=503,
        )

    app.include_router(router)
    app.include_router(operation_router)
    app.include_router(task_deletion_router)
    return app
