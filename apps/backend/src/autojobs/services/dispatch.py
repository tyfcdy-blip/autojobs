"""领取、短时启动授权和证据回传；心跳永远不替代执行结果。"""

import hashlib
import json
from datetime import datetime, timedelta
from pathlib import PureWindowsPath
from typing import Any

from autojobs_protocol.parameters import parameters_supported
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from autojobs.api.operation_models import EventInput, ScriptOutcome
from autojobs.errors import ServiceError
from autojobs.persistence.models import Device
from autojobs.persistence.operations import Run, RunEvent, Task, TaskVersion
from autojobs.services.devices import authenticate_device, get_device, summary
from autojobs.services.runs import ACTIVE, PARAMETERS_UPGRADE_MESSAGE, TERMINAL, get_run
from autojobs.settings import Settings


def owned(db: Session, device: Device, run_id: str) -> Run:
    get_device(db, device.id, lock=True)
    run = get_run(db, run_id, lock=True)
    if run.device_id != device.id:
        raise ServiceError(404, "RUN_NOT_FOUND", "运行记录不存在。")
    return run


def command(db: Session, device: Device, settings: Settings, now: datetime) -> dict[str, Any]:
    device = get_device(db, device.id, lock=True)
    active = db.scalar(
        select(Run)
        .where(Run.device_id == device.id, Run.state.in_(ACTIVE))
        .order_by(func.coalesce(Run.scheduled_for, Run.requested_at), Run.order_number)
        .with_for_update()
        .limit(1)
    )
    if active is None:
        if summary(device, settings, now)["availability"] != "idle":
            return {"command": None}
        candidate = db.scalar(
            select(Run)
            .where(Run.device_id == device.id, Run.state == "queued", Run.queue_deadline_at > now)
            .order_by(func.coalesce(Run.scheduled_for, Run.requested_at), Run.order_number)
            .with_for_update()
            .limit(1)
        )
        if candidate is None:
            return {"command": None}
        active = candidate
    snapshot = active.snapshot
    parameters = snapshot.get("parameters", [])
    if parameters and not parameters_supported(device.machine.get("agent_version", "")):
        # 已授权任务可能仍在运行，不能仅凭版本变化释放占位；未授权任务明确失败。
        if active.authorized_at is None:
            active.state, active.finished_at = "failed", now
            active.error_code, active.message = "AGENT_UPGRADE_REQUIRED", PARAMETERS_UPGRADE_MESSAGE
            from autojobs.services.notifications import notify_run

            notify_run(db, active, now)
            db.commit()
        return {"command": None}
    if active.state == "queued":
        active.state, active.message = "starting", "执行端正在获取脚本并检查启动条件。"
        db.commit()
    return {
        "command": {
            "run_id": active.id,
            "task_id": active.task_id,
            "operation": active.operation,
            "version_id": active.version_id,
            "package_sha256": snapshot["package_sha256"],
            "python": snapshot["python"],
            "manifest": snapshot["manifest"],
            "queue_deadline_at": active.queue_deadline_at.isoformat(),
            "timeout_seconds": snapshot["timeout_seconds"],
            "stop_grace_seconds": snapshot["stop_grace_seconds"],
            **({"parameters": parameters} if parameters else {}),
        }
    }


def authorize(
    db: Session, device: Device, run_id: str, settings: Settings, now: datetime
) -> dict[str, Any]:
    run = owned(db, device, run_id)
    if run.state in TERMINAL or run.stop_requested:
        return {"authorized": False, "stop_requested": run.stop_requested, "expires_at": None}
    if run.authorized_at is not None:
        expiry = run.authorized_at + timedelta(seconds=30)
        return {
            "authorized": now < expiry,
            "stop_requested": False,
            "expires_at": expiry.isoformat(),
        }
    if run.state != "starting" or run.queue_deadline_at <= now:
        if run.state == "starting":
            run.state, run.finished_at, run.message = (
                "queue_expired",
                now,
                "启动授权前超过排队时限。",
            )
            db.commit()
        return {"authorized": False, "stop_requested": False, "expires_at": None}
    if not summary(device, settings, now)["worker_online"]:
        return {"authorized": False, "stop_requested": False, "expires_at": None}
    run.authorized_at = now
    db.commit()
    return {
        "authorized": True,
        "stop_requested": False,
        "expires_at": (now + timedelta(seconds=30)).isoformat(),
    }


def receive_event(
    db: Session, authorization: str | None, run_id: str, body: EventInput, now: datetime
) -> dict[str, int]:
    device = authenticate_device(db, authorization)
    target = get_run(db, run_id)
    if target.device_id != device.id:
        raise ServiceError(404, "RUN_NOT_FOUND", "运行记录不存在。")
    # 环境回填与配置保存串行化；先锁任务，再锁设备/运行，与提交及定时入队同序。
    # 不能在持有设备锁后再等任务锁：入队的设备外键检查可能形成反向等待。
    environment_task = (
        db.scalar(select(Task).where(Task.id == target.task_id).with_for_update())
        if target.operation in ("check", "prepare")
        else None
    )
    # 等待任务锁期间设备可能被撤销；按任务→设备顺序带锁重新鉴权并刷新身份。
    device = authenticate_device(db, authorization, lock=True)
    run = owned(db, device, run_id)
    fingerprint = hashlib.sha256(
        json.dumps(body.model_dump(), sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    previous = db.scalar(
        select(RunEvent).where(RunEvent.run_id == run_id, RunEvent.sequence == body.sequence)
    )
    if previous:
        if previous.fingerprint != fingerprint:
            raise ServiceError(409, "EVENT_CONFLICT", "同一事件序号的内容不同。")
        return {"accepted_sequence": body.sequence}
    if run.state == "queued" and body.state not in ("queued", "cancelled", "queue_expired"):
        raise ServiceError(409, "NOT_DISPATCHED", "未派发的运行不能接收执行事件。")
    if body.state == "running" and run.authorized_at is None:
        raise ServiceError(409, "NOT_AUTHORIZED", "未授权运行不能报告已启动。")
    if body.state in TERMINAL and body.detail.get("process_exited") is not True:
        raise ServiceError(422, "CLEANUP_REQUIRED", "终态必须有进程清理确认。")
    if body.state == "succeeded":
        if run.authorized_at is None:
            raise ServiceError(409, "NOT_AUTHORIZED", "未授权运行不能报告成功。")
        result = body.detail.get("result")
        if run.operation == "run":
            try:
                outcome = ScriptOutcome.model_validate(result)
                if (
                    outcome.status != "success"
                    or outcome.run_id != run.id
                    or body.detail.get("exit_code") != 0
                ):
                    raise ValueError
            except (ValidationError, ValueError):
                raise ServiceError(
                    422, "INVALID_SUCCESS", "成功结果缺少本轮业务成功和正常退出证据。"
                ) from None
        elif not isinstance(result, dict) or result.get("ready") is not True:
            raise ServiceError(422, "INVALID_ENVIRONMENT", "成功的环境操作必须报告环境就绪。")
        elif run.operation == "prepare":
            python = result.get("python")
            if (
                not isinstance(python, str)
                or not PureWindowsPath(python).is_absolute()
                or PureWindowsPath(python).name.lower() != "python.exe"
                or "\x00" in python
            ):
                raise ServiceError(422, "INVALID_ENVIRONMENT", "准备结果缺少合法解释器路径。")
    db.add(
        RunEvent(run_id=run_id, sequence=body.sequence, fingerprint=fingerprint, occurred_at=now)
    )
    # 迟到旧事件只确认接收；已经终止的运行绝不能回到运行中。
    if body.sequence > run.last_sequence and run.state not in TERMINAL:
        if body.state != "queued":
            if run.state in ("running", "stopping", "reconciling") and body.state == "starting":
                raise ServiceError(409, "STATE_REGRESSION", "运行状态不能回退至启动中。")
            run.state = (
                "stopping"
                if run.stop_requested and body.state in ("running", "starting")
                else body.state
            )
        run.last_sequence = body.sequence
        run.message = body.detail.get("message") or run.message
        run.error_code = body.detail.get("error_code")
        if body.logs:
            run.logs = body.logs
        if body.state in ("running", "stopping") and run.started_at is None:
            run.started_at = now
        if body.state == "reconciling":
            from autojobs.services.notifications import enqueue_notification

            enqueue_notification(
                db,
                f"reconciling:{run.id}",
                "reconciling",
                f"AutoJobs · {run.task_name} 执行情况待核实。\n运行：{run.id}",
                now,
                run.id,
            )
        if body.state in TERMINAL:
            run.finished_at, run.result = now, body.detail.get("result")
            if run.operation in ("check", "prepare"):
                task = environment_task
                if (
                    task
                    and task.current_version_id == run.version_id
                    and task.device_id == run.device_id
                    and task.configuration["python"]
                    == run.snapshot.get("base_python", run.snapshot["python"])
                    and task.configuration.get("parameters", [])
                    == run.snapshot.get("parameters", [])
                ):
                    old = task.environment or {}
                    report = run.result or {}
                    if isinstance(report.get("result"), dict):
                        report = report["result"]
                    prepared = report.get("python")
                    if isinstance(prepared, dict):
                        prepared = report.get("prepared_python")
                    task.environment = {
                        "version_id": run.version_id,
                        "run_id": run.id,
                        "state": run.state,
                        "checked_at": now.isoformat(),
                        "report": report,
                        "prepared_python": prepared
                        if run.operation == "prepare"
                        and run.state == "succeeded"
                        and isinstance(prepared, str)
                        else old.get("prepared_python"),
                    }
            from autojobs.services.notifications import notify_run

            notify_run(db, run, now)
    db.commit()
    return {"accepted_sequence": body.sequence}


def package_for(db: Session, device: Device, version_id: str) -> bytes:
    version = db.get(TaskVersion, version_id)
    if version is not None:
        task = db.get(Task, version.task_id)
        historical = db.scalar(
            select(Run.id).where(Run.device_id == device.id, Run.version_id == version_id).limit(1)
        )
        if task is not None and (task.device_id == device.id or historical):
            return version.package
    raise ServiceError(404, "PACKAGE_NOT_FOUND", "脚本包不存在或不属于当前电脑。")
