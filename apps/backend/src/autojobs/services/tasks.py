"""任务表单、不可变版本和每日时点计算。"""

import hashlib
from datetime import UTC, datetime, timedelta, timezone
from pathlib import PureWindowsPath
from typing import Any

from autojobs_protocol.artifacts import PackageError, make_script_package, validate_package
from sqlalchemy import select
from sqlalchemy.orm import Session

from autojobs.api.operation_models import TaskInput
from autojobs.errors import ServiceError
from autojobs.persistence.models import Device, User
from autojobs.persistence.operations import Task, TaskVersion
from autojobs.services.auth import audit
from autojobs.services.devices import get_device

SHANGHAI = timezone(timedelta(hours=8))


def next_time(times: list[str], after: datetime) -> datetime | None:
    if not times:
        return None
    local = after.astimezone(SHANGHAI)
    for offset in (0, 1):
        day = local + timedelta(days=offset)
        for value in sorted(times):
            hour, minute = map(int, value.split(":"))
            candidate = day.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if candidate > local:
                return candidate.astimezone(UTC)
    raise ValueError("每日时间无法计算")


def get_task(db: Session, task_id: str, *, lock: bool = False) -> Task:
    query = select(Task).where(Task.id == task_id)
    task = db.scalar(query.with_for_update() if lock else query)
    if task is None:
        raise ServiceError(404, "TASK_NOT_FOUND", "任务不存在。")
    return task


def version_view(version: TaskVersion) -> dict[str, Any]:
    return {
        field: getattr(version, field)
        for field in ("id", "task_id", "filename", "sha256", "size_bytes", "manifest", "created_at")
    }


def task_view(
    db: Session,
    task: Task,
    versions: dict[str, TaskVersion] | None = None,
    device_names: dict[str, str] | None = None,
) -> dict[str, Any]:
    version = (
        (
            versions.get(task.current_version_id)
            if versions is not None
            else db.get(TaskVersion, task.current_version_id)
        )
        if task.current_version_id
        else None
    )
    device = db.get(Device, task.device_id) if device_names is None else None
    device_name = device.name if device else (device_names or {}).get(task.device_id, "")
    return {
        **task.configuration,
        "parameters": task.configuration.get("parameters", []),
        "id": task.id,
        "name": task.name,
        "device_id": task.device_id,
        "device_name": device_name,
        "current_version": version_view(version) if version else None,
        "environment": task.environment,
        "next_scheduled_at": task.next_scheduled_at,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
    }


def save_task(
    db: Session, body: TaskInput, user: User, now: datetime, task_id: str | None = None
) -> Task:
    device = get_device(db, body.device_id)
    if device.revoked_at is not None:
        raise ServiceError(409, "DEVICE_REVOKED", "电脑连接已撤销。")
    task = get_task(db, task_id, lock=True) if task_id else Task(created_at=now)
    old = task.configuration or {}
    configuration = body.model_dump()
    # 旧客户端的完整表单没有新增字段；省略时保留，显式空数组才清空默认参数。
    if task_id and "parameters" not in body.model_fields_set:
        configuration["parameters"] = old.get("parameters", [])
    if body.schedule_enabled and not body.schedule_times:
        raise ServiceError(422, "SCHEDULE_EMPTY", "启用定时前需要设置至少一个时间。")
    if body.schedule_enabled and not task.current_version_id:
        raise ServiceError(409, "VERSION_REQUIRED", "上传脚本后才能启用定时。")
    if (
        old.get("python") != body.python
        or task.device_id != body.device_id
        or old.get("parameters", []) != configuration["parameters"]
    ):
        task.environment = None
    task.name, task.device_id = body.name, body.device_id
    task.configuration = configuration
    task.updated_at = now
    if (
        old.get("schedule_times") != body.schedule_times
        or old.get("schedule_enabled") != body.schedule_enabled
    ):
        task.next_scheduled_at = (
            next_time(body.schedule_times, now) if body.schedule_enabled else None
        )
    db.add(task)
    db.flush()
    audit(db, now, "task_saved", user.id, task.id)
    db.commit()
    return task


def upload(
    db: Session, task_id: str, filename: str, payload: bytes, user: User, now: datetime
) -> TaskVersion:
    if (
        not filename
        or len(filename) > 200
        or PureWindowsPath(filename).name != filename
        or "/" in filename
    ):
        raise ServiceError(422, "INVALID_FILENAME", "上传文件名无效。")
    try:
        if filename.lower().endswith(".py"):
            payload = make_script_package(payload, filename)
        elif not filename.lower().endswith(".zip"):
            raise PackageError("只支持 .py 或 .zip 文件。")
        manifest = validate_package(payload)
    except (PackageError, ValueError):
        raise ServiceError(
            422, "INVALID_PACKAGE", "脚本包无效，请检查入口、声明及压缩包路径。"
        ) from None
    task = get_task(db, task_id, lock=True)
    version = TaskVersion(
        task_id=task.id,
        filename=filename,
        sha256=hashlib.sha256(payload).hexdigest(),
        package=payload,
        size_bytes=len(payload),
        manifest=manifest.model_dump(),
        created_at=now,
    )
    db.add(version)
    db.flush()
    task.current_version_id, task.environment = version.id, None
    task.updated_at = now
    audit(db, now, "version_uploaded", user.id, version.id)
    db.commit()
    return version
