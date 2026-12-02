"""外部调用只复用既有运行裁决；令牌范围和请求幂等均在数据库事务中确认。"""

from datetime import datetime
from typing import Any
from uuid import UUID, uuid5

from autojobs_protocol.parameters import TaskParameter
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from autojobs.errors import ServiceError
from autojobs.persistence.api_tokens import ApiToken
from autojobs.persistence.models import User
from autojobs.persistence.operations import Run
from autojobs.services import runs
from autojobs.services.access import Actor
from autojobs.services.notifications import redact
from autojobs.services.tasks import get_task
from autojobs.settings import Settings


def view(run: Run, *, include_result: bool = False) -> dict[str, Any]:
    result = {
        "run_id": run.id, "request_id": run.external_request_id, "task_id": run.task_id,
        "version_id": run.version_id, "device_id": run.device_id, "source": run.source,
        "state": run.state, "finished": run.state in runs.TERMINAL,
        "requested_at": run.requested_at, "started_at": run.started_at,
        "finished_at": run.finished_at, "queue_deadline_at": run.queue_deadline_at,
        "status_url": f"runs/{run.id}",
        "result_url": f"runs/{run.id}/result",
        "message": redact(run.message), "error_code": redact(run.error_code),
    }
    if include_result:
        result["result"] = redact(run.result) if run.state in runs.TERMINAL else None
    return result


def get_run(db: Session, token: ApiToken, identifier: str) -> Run:
    # 不重查当前任务白名单：移除授权不应使调用方失去本令牌历史运行结果。
    run = db.scalar(select(Run).where(Run.id == identifier, Run.api_token_id == token.id))
    if run is None:
        raise ServiceError(404, "RUN_NOT_FOUND", "运行记录不存在。")
    return run


def submit(
    db: Session, token: ApiToken, user: User, task_id: str, request_id: str,
    parameters: list[TaskParameter] | None, settings: Settings, now: datetime,
) -> Run:
    override = [entry.model_dump() for entry in parameters] if parameters is not None else None
    previous = db.scalar(select(Run).where(
        Run.api_token_id == token.id, Run.external_request_id == request_id,
    ))
    if previous:
        if previous.task_id != task_id or previous.snapshot.get("parameters_override") != override:
            raise ServiceError(409, "REQUEST_CONFLICT", "请求编号已用于不同任务或参数。")
        db.commit()
        return previous
    if task_id not in token.allowed_task_ids:
        raise ServiceError(403, "TASK_NOT_ALLOWED", "令牌未获准执行该任务。")
    actor = Actor(user, "platform" if token.data_scope == "platform" else "personal", token.id, source="api")
    get_task(db, task_id, actor=actor)
    pending = db.scalar(select(func.count(Run.id)).where(
        Run.api_token_id == token.id, Run.state.not_in(runs.TERMINAL),
    )) or 0
    if pending >= settings.api_max_pending_runs:
        raise ServiceError(429, "API_QUEUE_LIMIT", "该令牌未完成运行过多，请等待已有任务结束。")
    # 内部命名空间保留原全局request_id唯一约束，外部编号仅在本令牌内去重。
    internal_id = str(uuid5(UUID(token.id), request_id))
    return runs.submit(
        db, task_id, internal_id, "run", actor, settings, now, parameters=parameters,
        api_token_id=token.id, external_request_id=request_id,
        caller={"token_name": token.name, "username": user.username, "user_id": user.id},
    )
