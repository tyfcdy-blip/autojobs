"""任务表单、不可变版本和每日时点计算。"""

import hashlib
from datetime import datetime
from pathlib import PureWindowsPath
from typing import Any

from autojobs_protocol.artifacts import PackageError, make_script_package, validate_package
from sqlalchemy import select
from sqlalchemy.orm import Session

from autojobs.api.operation_models import TaskInput
from autojobs.errors import ServiceError
from autojobs.persistence.models import Device, User
from autojobs.persistence.operations import Task, TaskVersion
from autojobs.services.access import Actor, require_task_access
from autojobs.services.auth import audit
from autojobs.services.devices import get_device
from autojobs.services.schedules import next_schedule, validate_schedule
from autojobs.services.schedules import next_time as next_time
from autojobs.services.task_environments import invalidate_report


def get_task(
    db: Session, task_id: str, *, lock: bool = False, actor: User | Actor | None = None
) -> Task:
    query = select(Task).where(Task.id == task_id)
    task = db.scalar(query.with_for_update() if lock else query)
    if task is None or task.configuration.get("_deleted_at"):
        raise ServiceError(404, "TASK_NOT_FOUND", "任务不存在。")
    if actor is not None:
        require_task_access(task, actor)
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
    creator_names: dict[str, str] | None = None,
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
    creator = db.get(User, task.created_by) if task.created_by and creator_names is None else None
    creator_name = creator.username if creator else (creator_names or {}).get(task.created_by or "")
    return {
        **task.configuration,
        "parameters": task.configuration.get("parameters", []),
        "schedule_mode": task.configuration.get("schedule_mode", "daily"),
        "schedule_cron": task.configuration.get("schedule_cron", ""),
        "id": task.id,
        "name": task.name,
        "created_by": task.created_by,
        "created_by_username": creator_name,
        "device_id": task.device_id,
        "device_name": device_name,
        "current_version": version_view(version) if version else None,
        "environment": task.environment,
        "next_scheduled_at": task.next_scheduled_at,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
    }


def save_task(
    db: Session, body: TaskInput, user: User | Actor, now: datetime, task_id: str | None = None
) -> Task:
    task = get_task(db, task_id, lock=True, actor=user) if task_id else Task(
        created_at=now, created_by=user.id
    )
    device = get_device(db, body.device_id)
    if device.revoked_at is not None:
        raise ServiceError(409, "DEVICE_REVOKED", "电脑连接已撤销。")
    old = task.configuration or {}
    configuration = body.model_dump()
    # 旧客户端的完整表单没有新增字段；省略时保留，显式空数组才清空默认参数。
    if task_id and "parameters" not in body.model_fields_set:
        configuration["parameters"] = old.get("parameters", [])
    for field, default in (("schedule_mode", "daily"), ("schedule_cron", "")):
        if task_id and field not in body.model_fields_set:
            configuration[field] = old.get(field, default)
    try:
        validate_schedule(configuration)
        upcoming = next_schedule(configuration, now) if configuration["schedule_enabled"] else None
    except ValueError as error:
        raise ServiceError(422, "INVALID_SCHEDULE", str(error)) from None
    if body.schedule_enabled and not task.current_version_id:
        raise ServiceError(409, "VERSION_REQUIRED", "上传脚本后才能启用定时。")
    if old.get("python") != body.python or task.device_id != body.device_id:
        task.environment = None
    elif old.get("parameters", []) != configuration["parameters"]:
        task.environment = invalidate_report(task.environment)
    task.name, task.device_id = body.name, body.device_id
    task.configuration = configuration
    task.updated_at = now
    if (
        old.get("schedule_times") != body.schedule_times
        or old.get("schedule_enabled") != body.schedule_enabled
        or old.get("schedule_mode", "daily") != configuration["schedule_mode"]
        or old.get("schedule_cron", "") != configuration["schedule_cron"]
    ):
        task.next_scheduled_at = upcoming
    db.add(task)
    db.flush()
    audit(db, now, "task_saved", user.id, task.id)
    db.commit()
    return task


def upload(
    db: Session, task_id: str, filename: str, payload: bytes, user: User | Actor, now: datetime
) -> TaskVersion:
    task = get_task(db, task_id, lock=True, actor=user)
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
    task.current_version_id = version.id
    task.environment = invalidate_report(task.environment)
    task.updated_at = now
    audit(db, now, "version_uploaded", user.id, version.id)
    db.commit()
    return version
