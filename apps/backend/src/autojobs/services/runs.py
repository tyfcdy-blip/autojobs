"""运行快照、排队与人工控制；设备锁串行化授权和取消。"""

from copy import deepcopy
from datetime import datetime, timedelta
from typing import Any

from autojobs_protocol.parameters import TaskParameter, parameters_supported
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from autojobs.errors import ServiceError
from autojobs.persistence.models import User
from autojobs.persistence.operations import Run, Task, TaskVersion
from autojobs.services.access import Actor, as_actor, run_visible
from autojobs.services.auth import audit
from autojobs.services.devices import get_device
from autojobs.services.tasks import get_task
from autojobs.settings import Settings

ACTIVE = ("starting", "running", "stopping", "reconciling")
TERMINAL = ("succeeded", "failed", "queue_expired", "cancelled", "stopped", "timed_out", "missed")
PARAMETERS_UPGRADE_MESSAGE = "该任务使用运行参数，请先将执行端升级至 0.3.0 或以上。"


def run_view(run: Run) -> dict[str, Any]:
    caller = run.snapshot.get("caller") if run.api_token_id else None
    caller = caller if isinstance(caller, dict) else {}
    return {
        **{
            field: getattr(run, field)
            for field in (
                "id",
                "task_id",
                "task_name",
                "device_id",
                "version_id",
                "operation",
                "state",
                "source",
                "api_token_id",
                "external_request_id",
                "requested_at",
                "scheduled_for",
                "queue_deadline_at",
                "started_at",
                "finished_at",
                "stop_requested",
                "message",
                "error_code",
                "result",
                "logs",
            )
        },
        "parameters": run.snapshot.get("parameters", []),
        "api_token_name": caller.get("token_name"),
        "requested_by_username": caller.get("username"),
    }


def get_run(
    db: Session, run_id: str, *, lock: bool = False, actor: User | Actor | None = None
) -> Run:
    query = select(Run).where(Run.id == run_id)
    if actor is not None:
        query = query.where(run_visible(actor))
    run = db.scalar(
        query.with_for_update().execution_options(populate_existing=True) if lock else query
    )
    if run is None:
        raise ServiceError(404, "RUN_NOT_FOUND", "运行记录不存在。")
    return run


def enqueue(
    db: Session,
    task: Task,
    request_id: str,
    operation: str,
    settings: Settings,
    now: datetime,
    scheduled_for: datetime | None = None,
    *,
    parameters: list[TaskParameter] | None = None,
    source: str = "manual",
    api_token_id: str | None = None,
    external_request_id: str | None = None,
    caller: dict[str, str] | None = None,
) -> Run:
    if source not in {"manual", "mcp", "api"}:
        raise ValueError("Unsupported run source")
    override = (
        [parameter.model_dump() for parameter in parameters] if parameters is not None else None
    )
    previous = db.scalar(select(Run).where(Run.request_id == request_id))
    if previous:
        if (
            previous.api_token_id != api_token_id
            or previous.external_request_id != external_request_id
            or previous.task_id != task.id
            or previous.operation != operation
            or previous.snapshot.get("parameters_override") != override
        ):
            raise ServiceError(409, "REQUEST_CONFLICT", "重复提交标识对应其他操作。")
        return previous
    if not task.current_version_id:
        raise ServiceError(409, "VERSION_REQUIRED", "请先上传脚本。")
    version = db.get(TaskVersion, task.current_version_id)
    assert version is not None
    snapshot = deepcopy(
        {
            **task.configuration,
            "manifest": version.manifest,
            "package_sha256": version.sha256,
            "base_python": task.configuration["python"],
            "parameters": override
            if override is not None
            else task.configuration.get("parameters", []),
            "parameters_override": override,
            **({"caller": caller} if caller else {}),
        }
    )
    device = get_device(db, task.device_id)
    incompatible = bool(snapshot["parameters"]) and not parameters_supported(
        device.machine.get("agent_version", "")
    )
    if incompatible and scheduled_for is None:
        raise ServiceError(409, "AGENT_UPGRADE_REQUIRED", PARAMETERS_UPGRADE_MESSAGE)
    environment = task.environment or {}
    from autojobs.services.task_environments import bound_python

    prepared = bound_python(environment, device.id, snapshot["base_python"])
    if operation in ("run", "check") and prepared:
        snapshot["python"] = prepared
    if operation != "run":
        snapshot["timeout_seconds"] = settings.environment_timeout_seconds
    instant = scheduled_for or now
    run = Run(
        request_id=request_id,
        task_id=task.id,
        task_name=task.name,
        device_id=task.device_id,
        version_id=version.id,
        operation=operation,
        state="queued",
        source="schedule" if scheduled_for else source,
        api_token_id=api_token_id,
        external_request_id=external_request_id,
        snapshot=snapshot,
        requested_at=now,
        scheduled_for=scheduled_for,
        queue_deadline_at=instant + timedelta(seconds=snapshot["queue_timeout_seconds"]),
    )
    # 定时任务保留本轮失败证据，不能让单个旧执行端中断其他任务的扫描。
    if incompatible and run.queue_deadline_at > now:
        run.state, run.finished_at = "failed", now
        run.error_code, run.message = "AGENT_UPGRADE_REQUIRED", PARAMETERS_UPGRADE_MESSAGE
    db.add(run)
    db.flush()
    return run


def submit(
    db: Session,
    task_id: str,
    request_id: str,
    operation: str,
    user: User | Actor,
    settings: Settings,
    now: datetime,
    *,
    parameters: list[TaskParameter] | None = None,
    api_token_id: str | None = None,
    external_request_id: str | None = None,
    caller: dict[str, str] | None = None,
) -> Run:
    # 同一任务锁防重复点击；全局request_id唯一约束还覆盖跨任务冲突。
    task = get_task(db, task_id, lock=True, actor=user)
    device = get_device(db, task.device_id)
    if device.revoked_at:
        raise ServiceError(409, "DEVICE_REVOKED", "执行电脑已撤销，请重新选择电脑。")
    try:
        run = enqueue(db, task, request_id, operation, settings, now, parameters=parameters,
                      source=as_actor(user).source, api_token_id=api_token_id,
                      external_request_id=external_request_id, caller=caller)
        audit(db, now, "run_requested", user.id, run.id)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ServiceError(409, "REQUEST_CONFLICT", "提交标识已被使用，请刷新后重试。") from None
    return run


def request_stop(
    db: Session, run_id: str, user: User | Actor, now: datetime, *, cancel: bool
) -> Run:
    target = get_run(db, run_id, actor=user)
    get_device(db, target.device_id, lock=True)
    run = get_run(db, run_id, lock=True, actor=user)
    if run.state in TERMINAL:
        return run
    if run.authorized_at is None:
        run.state, run.finished_at, run.message = "cancelled", now, "已取消，脚本尚未获准启动。"
    elif cancel:
        raise ServiceError(409, "ALREADY_AUTHORIZED", "执行已获授权，请使用停止并等待回执。")
    else:
        run.stop_requested, run.state = True, "stopping"
        run.message = "已请求停止，等待执行端确认进程结束。"
    audit(db, now, "run_cancel" if cancel else "run_stop", user.id, run.id)
    db.commit()
    return run
