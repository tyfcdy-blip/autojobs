"""配对、设备状态与心跳事务。服务器接收时间是在线状态的唯一时钟。"""

import json
import re
import secrets
from datetime import datetime, timedelta
from typing import Any

from autojobs_protocol.models import Heartbeat, HeartbeatReceipt, RegisterRequest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from autojobs.errors import ServiceError
from autojobs.persistence.models import Device, PairingCode, User
from autojobs.persistence.operations import Run
from autojobs.services.access import Actor, as_actor, require_platform, run_visible
from autojobs.services.auth import audit, digest
from autojobs.settings import Settings


def pairing_code(
    db: Session, user: User | Actor, name: str, settings: Settings, now: datetime
) -> dict[str, Any]:
    require_platform(user)
    code = secrets.token_urlsafe(32)
    expires = now + timedelta(seconds=settings.pairing_seconds)
    db.add(PairingCode(code_hash=digest(code), name=name, created_by=user.id, expires_at=expires))
    audit(db, now, "pairing_created", actor_id=user.id)
    db.commit()
    return {"code": code, "expires_at": expires, "device_name": name}


def register(
    db: Session, request: RegisterRequest, settings: Settings, now: datetime
) -> dict[str, Any]:
    # 消费配对码和创建设备同事务；并发请求等锁后必须重新检查 consumed_at。
    code = db.execute(
        select(PairingCode)
        .where(PairingCode.code_hash == digest(request.pairing_code))
        .with_for_update()
    ).scalar_one_or_none()
    if code is None or code.consumed_at is not None or code.expires_at <= now:
        raise ServiceError(400, "PAIRING_INVALID", "配对码无效，请在中台重新生成。")
    token = secrets.token_urlsafe(32)
    device = Device(
        name=code.name,
        token_hash=digest(token),
        created_at=now,
        machine=request.machine.model_dump(),
    )
    db.add(device)
    code.consumed_at = now
    db.flush()
    audit(db, now, "device_paired", actor_id=code.created_by, target_id=device.id)
    db.commit()
    return {
        "device_id": device.id,
        "device_token": token,
        "device_name": device.name,
        "heartbeat_interval_seconds": settings.heartbeat_interval_seconds,
        "offline_after_seconds": settings.offline_after_seconds,
    }


def authenticate_device(db: Session, authorization: str | None, *, lock: bool = False) -> Device:
    match = re.fullmatch(r"Bearer ([A-Za-z0-9_-]{43})", authorization or "")
    if match is None:
        raise ServiceError(401, "DEVICE_UNAUTHORIZED", "执行端身份无效，请重新配对。")
    statement = select(Device).where(Device.token_hash == digest(match.group(1)))
    if lock:
        # 事务中可能已做过无锁身份检查；取锁后刷新，不能沿用撤销前的identity map。
        statement = statement.with_for_update().execution_options(populate_existing=True)
    device = db.execute(statement).scalar_one_or_none()
    # 在取得锁之后判断撤销，防止心跳等待期间发生撤销后仍被接受。
    if device is None or device.revoked_at is not None:
        raise ServiceError(401, "DEVICE_UNAUTHORIZED", "执行端身份无效，请重新配对。")
    return device


def heartbeat(
    db: Session, authorization: str | None, report: Heartbeat, settings: Settings, now: datetime
) -> dict[str, Any]:
    device = authenticate_device(db, authorization, lock=True)
    fingerprint = digest(json.dumps(report.model_dump(), sort_keys=True, separators=(",", ":")))
    if report.sequence == device.last_sequence and fingerprint == device.heartbeat_hash:
        # 重放原确认而不写心跳时间，避免重试把已经离线的电脑显示成在线。
        assert device.heartbeat_receipt is not None
        return device.heartbeat_receipt
    if report.sequence <= device.last_sequence:
        raise ServiceError(409, "HEARTBEAT_CONFLICT", "心跳序号冲突，请重新同步执行端状态。")
    receipt = HeartbeatReceipt(
        accepted_sequence=report.sequence,
        received_at=now.isoformat(),
        heartbeat_interval_seconds=settings.heartbeat_interval_seconds,
    )
    device.last_sequence = report.sequence
    device.last_seen_at = now
    device.heartbeat_hash = fingerprint
    device.heartbeat_receipt = receipt.model_dump()
    device.worker_online = report.worker_online
    device.machine = report.machine.model_dump()
    if report.active_run is not None:
        device.last_active_run = report.active_run.model_dump()
    elif report.worker_online:
        device.last_active_run = None
    db.commit()
    return receipt.model_dump()


def summary(device: Device, settings: Settings, now: datetime) -> dict[str, Any]:
    online = (
        device.revoked_at is None
        and device.last_seen_at is not None
        and device.last_seen_at > now - timedelta(seconds=settings.offline_after_seconds)
    )
    worker_online = online and device.worker_online
    availability = "unknown"
    if worker_online:
        if device.last_active_run is None:
            availability = "idle"
        else:
            availability = (
                "reconciling" if device.last_active_run["state"] == "reconciling" else "busy"
            )
    return {
        "id": device.id,
        "name": device.name,
        "created_at": device.created_at,
        "last_seen_at": device.last_seen_at,
        "revoked_at": device.revoked_at,
        "online": online,
        "worker_online": worker_online,
        "availability": availability,
        "machine": device.machine,
        "last_active_run": device.last_active_run,
        "last_sequence": device.last_sequence,
    }


def get_device(db: Session, device_id: str, *, lock: bool = False) -> Device:
    statement = select(Device).where(Device.id == device_id)
    if lock:
        statement = statement.with_for_update()
    device = db.execute(statement).scalar_one_or_none()
    if device is None:
        raise ServiceError(404, "DEVICE_NOT_FOUND", "执行电脑不存在。")
    return device


def revoke(db: Session, device_id: str, user: User | Actor, now: datetime) -> Device:
    require_platform(user)
    device = get_device(db, device_id, lock=True)
    if device.revoked_at is None:
        device.revoked_at = now
        audit(db, now, "device_revoked", actor_id=user.id, target_id=device.id)
        db.commit()
    return device


def summaries_for_actor(
    db: Session, records: list[Device], settings: Settings, now: datetime, actor: User | Actor,
) -> list[dict[str, Any]]:
    summaries = [summary(device, settings, now) for device in records]
    if as_actor(actor).platform_access:
        return summaries
    active_ids = {
        device.last_active_run.get("run_id") for device in records if device.last_active_run
    }
    permitted = {
        run_id: task_id for run_id, task_id in db.execute(select(Run.id, Run.task_id).where(
            Run.id.in_(active_ids), run_visible(actor)
        )).all()
    } if active_ids else {}
    for projection in summaries:
        activity = projection["last_active_run"]
        if activity and permitted.get(activity.get("run_id")) != activity.get("task_id"):
            # 共用执行机仍展示忙碌；活动ID、任务名和诊断内容不跨账号公开。
            projection["last_active_run"] = None
    return summaries


def summary_for_actor(
    db: Session, device: Device, settings: Settings, now: datetime, actor: User | Actor,
) -> dict[str, Any]:
    return summaries_for_actor(db, [device], settings, now, actor)[0]


def overview(db: Session, settings: Settings, now: datetime) -> dict[str, int]:
    online = Device.last_seen_at > now - timedelta(seconds=settings.offline_after_seconds)
    worker_ready = online & Device.worker_online
    # JSON null 与 SQL NULL 同时视为无活动；JSONB 默认以 JSON null 保存 Python None。
    has_run = Device.last_active_run["state"].astext.is_not(None)
    reconciling = Device.last_active_run["state"].astext == "reconciling"
    row = db.execute(
        select(
            func.count(Device.id),
            func.count(Device.id).filter(online),
            func.count(Device.id).filter(worker_ready & has_run & ~reconciling),
            func.count(Device.id).filter((~func.coalesce(worker_ready, False)) | reconciling),
        ).where(Device.revoked_at.is_(None))
    ).one()
    return {
        "devices_total": row[0],
        "devices_online": row[1],
        "devices_offline": row[0] - row[1],
        "devices_busy": row[2],
        "devices_needs_attention": row[3],
    }
