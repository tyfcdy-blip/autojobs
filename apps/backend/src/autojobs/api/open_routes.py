"""供外部业务系统调用的Bearer专用入口，不接受网页Cookie或MCP身份。"""

from typing import Any

from autojobs_protocol.models import DeviceId
from fastapi import APIRouter, Request, Response

from autojobs.api.operation_models import RunInput
from autojobs.api.routes import DatabaseSession, instant, settings
from autojobs.errors import ServiceError
from autojobs.persistence.api_tokens import ApiToken
from autojobs.persistence.models import User
from autojobs.services import api_tokens, open_api

router = APIRouter(prefix="/api/open/v1")


def authenticate(request: Request, db: DatabaseSession, scope: str) -> tuple[ApiToken, User]:
    values = request.headers.getlist("authorization")
    if len(values) != 1:
        raise ServiceError(401, "API_TOKEN_INVALID", "需要有效的API令牌。")
    parts = values[0].split(" ")
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1]:
        raise ServiceError(401, "API_TOKEN_INVALID", "需要有效的API令牌。")
    return api_tokens.authenticate(
        db, parts[1], instant(request), scope,
        rate_limit=settings(request).api_rate_limit_per_minute,
    )


@router.post("/tasks/{task_id}/runs", status_code=202)
def submit_run(task_id: DeviceId, body: RunInput, request: Request, db: DatabaseSession) -> dict[str, Any]:
    token, user = authenticate(request, db, "runs:execute")
    try:
        return open_api.view(open_api.submit(
            db, token, user, task_id, body.request_id, body.parameters, settings(request), instant(request),
        ))
    except ServiceError:
        # 已鉴权的业务拒绝也计入速率；服务层在创建运行前完成全部业务校验。
        db.commit()
        raise


@router.get("/runs/{run_id}")
def run_detail(run_id: DeviceId, request: Request, db: DatabaseSession) -> dict[str, Any]:
    token, _ = authenticate(request, db, "runs:read")
    try:
        return open_api.view(open_api.get_run(db, token, run_id))
    finally:
        db.commit()


@router.get("/runs/{run_id}/result")
def run_result(run_id: DeviceId, request: Request, response: Response, db: DatabaseSession) -> dict[str, Any]:
    token, _ = authenticate(request, db, "runs:read")
    try:
        run = open_api.get_run(db, token, run_id)
        if run.state not in open_api.runs.TERMINAL:
            response.status_code = 202
        return open_api.view(run, include_result=True)
    finally:
        db.commit()
