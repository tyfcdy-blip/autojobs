"""加密机器人配置、事务内告警去重和有界投递。"""

import base64
import hashlib
import hmac
import json
import re
import time
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from autojobs.api.operation_models import ChannelInput
from autojobs.errors import ServiceError
from autojobs.persistence.models import Device, User, new_id
from autojobs.persistence.operations import Notification, NotificationChannel, Run
from autojobs.services.access import Actor, require_platform
from autojobs.services.auth import audit
from autojobs.settings import Settings


def cipher(settings: Settings) -> Fernet:
    try:
        if settings.notification_key is None:
            raise ValueError
        return Fernet(settings.notification_key.get_secret_value().encode())
    except ValueError:
        raise ServiceError(
            503, "NOTIFICATION_KEY_REQUIRED", "请先配置通知加密密钥，再维护机器人。"
        ) from None


def decode(channel: NotificationChannel, settings: Settings) -> dict[str, Any]:
    try:
        return json.loads(cipher(settings).decrypt(channel.encrypted.encode()))
    except (InvalidToken, ValueError):
        raise ServiceError(
            503, "NOTIFICATION_KEY_INVALID", "机器人配置无法解密，请核对通知密钥。"
        ) from None


def validate_webhook(value: str) -> None:
    try:
        url = urlsplit(value)
        query = parse_qs(url.query, strict_parsing=True)
        valid = (
            url.scheme == "https"
            and url.hostname == "oapi.dingtalk.com"
            and url.port in (None, 443)
            and url.path == "/robot/send"
            and not url.username
            and not url.password
            and not url.fragment
            and set(query) == {"access_token"}
            and len(query["access_token"]) == 1
            and re.fullmatch(r"[A-Za-z0-9_-]{16,256}", query["access_token"][0])
        )
    except ValueError:
        valid = False
    if not valid:
        raise ServiceError(422, "INVALID_WEBHOOK", "需要有效的钉钉自定义机器人 HTTPS Webhook。")


def notification_lock(db: Session, *, exclusive: bool = False) -> None:
    # 入队与发送共享锁可并行；删除/修改使用独占锁，防止外键竞争及删除后继续投递。
    function = "pg_advisory_xact_lock" if exclusive else "pg_advisory_xact_lock_shared"
    db.execute(text("SELECT " + function + "(204911, 201)"))


def offline_delay(channel: NotificationChannel, settings: Settings) -> int:
    value = decode(channel, settings).get("offline_delay_seconds", 300)
    if type(value) is not int or not 60 <= value <= 86400:
        raise ServiceError(503, "CHANNEL_POLICY_INVALID", "离线提醒配置无效，请重新保存机器人。")
    return value


def channel_view(channel: NotificationChannel, settings: Settings) -> dict[str, Any]:
    return {
        "id": channel.id,
        "name": channel.name,
        "enabled": channel.enabled,
        "webhook_configured": True,
        "secret_configured": channel.secret_configured,
        "created_at": channel.created_at,
        "offline_delay_seconds": offline_delay(channel, settings),
    }


def get_channel(db: Session, channel_id: str) -> NotificationChannel:
    channel = db.get(NotificationChannel, channel_id)
    if channel is None:
        raise ServiceError(404, "CHANNEL_NOT_FOUND", "机器人不存在。")
    return channel


def save_channel(
    db: Session,
    body: ChannelInput,
    settings: Settings,
    user: User | Actor,
    now: datetime,
    channel_id: str | None = None,
) -> NotificationChannel:
    require_platform(user)
    notification_lock(db, exclusive=True)
    encryption = cipher(settings)
    channel = get_channel(db, channel_id) if channel_id else NotificationChannel(created_at=now)
    previous = decode(channel, settings) if channel_id else {}
    webhook = body.webhook if body.webhook is not None else previous.get("webhook", "")
    secret = body.secret if body.secret is not None else previous.get("secret", "")
    validate_webhook(webhook)
    channel.name, channel.enabled = body.name, body.enabled
    channel.secret_configured = bool(secret)
    channel.encrypted = encryption.encrypt(
        json.dumps({**previous, "webhook": webhook, "secret": secret,
                    "offline_delay_seconds": body.offline_delay_seconds if body.offline_delay_seconds is not None
                    else previous.get("offline_delay_seconds", 300)}).encode()
    ).decode()
    db.add(channel)
    db.flush()
    audit(db, now, "robot_saved", user.id, channel.id)
    db.commit()
    return channel


def delete_channel(db: Session, channel_id: str, user: User | Actor, now: datetime) -> None:
    require_platform(user)
    notification_lock(db, exclusive=True)
    channel = get_channel(db, channel_id)
    # 先终止待发送并解除全部历史外键，再移除包含密文的渠道；历史回执仍可追溯。
    db.execute(update(Notification).where(
        Notification.channel_id == channel_id, Notification.state.in_(("pending", "sending")),
    ).values(state="suppressed", last_error="机器人已删除，未发送通知已停止投递。"))
    db.execute(update(Notification).where(Notification.channel_id == channel_id).values(channel_id=None))
    db.delete(channel)
    audit(db, now, "robot_deleted", user.id, channel_id)
    db.commit()


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: "[已隐藏]"
            if re.search(r"password|token|cookie|secret|authorization|webhook", key, re.I)
            else redact(child)
            for key, child in value.items()
        }
    if isinstance(value, list):
        return [redact(child) for child in value]
    if isinstance(value, str):
        return re.sub(
            r"(?i)(access_token|password|secret|token)\s*[=:]\s*[^\s,;&]+", r"\1=[已隐藏]", value
        )
    return value


def enqueue_notification(
    db: Session, event_key: str, kind: str, message: str, now: datetime, run_id: str | None = None
) -> None:
    notification_lock(db)
    channels = db.scalars(
        select(NotificationChannel).where(NotificationChannel.enabled.is_(True))
    ).all()
    targets: list[NotificationChannel | None] = list(channels) or [None]
    for channel in targets:
        key = event_key + ":" + (channel.id if channel else "unconfigured")
        if db.scalar(select(Notification.id).where(Notification.event_key == key)):
            continue
        db.add(
            Notification(
                event_key=key,
                channel_id=channel.id if channel else None,
                run_id=run_id,
                kind=kind,
                state="pending" if channel else "unconfigured",
                message=str(redact(message))[:12000],
                created_at=now,
                next_attempt_at=now,
            )
        )


def notify_run(db: Session, run: Run, now: datetime, *, offline_seen: datetime | None = None) -> None:
    if (
        run.operation == "check"
        or run.state in ("cancelled", "stopped")
        or (
            run.state == "succeeded"
            and (run.operation != "run" or not run.snapshot.get("notify_success"))
        )
    ):
        return
    from autojobs.persistence.models import Device
    from autojobs.services.notification_format import run_message

    device = db.get(Device, run.device_id)
    text = run_message(
        task_name=redact(run.task_name),
        device_name=redact(device.name if device else "未知电脑"),
        run_id=run.id,
        state=run.state,
        source=run.source,
        operation=run.operation,
        now=now,
        message=redact(run.message),
        result=redact(run.result),
        error_code=run.error_code,
    )
    key = (f"offline-run:{run.device_id}:{offline_seen.isoformat()}" if offline_seen is not None
           else f"run:{run.id}:{run.state}")
    enqueue_notification(db, key, run.state, text, now, run.id)


def test_channel(db: Session, channel_id: str, now: datetime) -> Notification:
    notification_lock(db)
    channel = get_channel(db, channel_id)
    if not channel.enabled:
        raise ServiceError(409, "CHANNEL_DISABLED", "请先启用机器人再测试。")
    notice = Notification(
        event_key="test:" + new_id(),
        channel_id=channel.id,
        kind="test",
        state="pending",
        message="AutoJobs 测试通知：机器人连接验证。",
        created_at=now,
        next_attempt_at=now,
    )
    db.add(notice)
    db.commit()
    return notice


def delivery_view(notice: Notification) -> dict[str, Any]:
    result = {
        key: getattr(notice, key)
        for key in (
            "id",
            "channel_id",
            "run_id",
            "kind",
            "state",
            "attempts",
            "message",
            "last_error",
            "created_at",
            "sent_at",
            "next_attempt_at",
        )
    }
    if notice.state == "suppressed":
        # 存量表的尝试时间非空；终态展示不再暴露一个不会执行的重试时间。
        result["next_attempt_at"] = None
    return result


def check_offline_notice(
    db: Session, notice: Notification, channel: NotificationChannel, settings: Settings, now: datetime,
) -> bool:
    try:
        prefix, device_id, timestamp = notice.event_key.rsplit(":", 1)[0].split(":", 2)
        seen = datetime.fromisoformat(timestamp)
        if prefix not in ("offline", "offline-run") or seen.tzinfo is None:
            raise ValueError
    except ValueError:
        notice.state, notice.last_error = "suppressed", "离线事件无法核验，已停止投递。"
        return False
    if prefix == "offline-run":
        run = db.get(Run, notice.run_id) if notice.run_id else None
        if run is None or run.state != "reconciling":
            notice.state, notice.last_error = "suppressed", "执行状态已更新，该待核实提醒已失效。"
            return False
    device = db.get(Device, device_id)
    if device is None or device.revoked_at or device.last_seen_at != seen:
        notice.state, notice.last_error = "suppressed", "电脑已恢复连接或该离线事件已失效。"
        return False
    deadline = seen + timedelta(seconds=max(offline_delay(channel, settings), settings.offline_after_seconds))
    if now < deadline:
        notice.next_attempt_at = deadline
        return False
    return True


def send_one(
    db: Session, settings: Settings, now: datetime, transport: httpx.BaseTransport | None = None
) -> bool:
    notification_lock(db)
    notice = db.scalar(
        select(Notification)
        .where(Notification.state.in_(("pending", "sending")), Notification.next_attempt_at <= now)
        .order_by(Notification.created_at)
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    if notice is None:
        return False
    # 升级前排队的检查告警也执行新策略，保留记录但不触发网络投递。
    run = db.get(Run, notice.run_id) if notice.run_id else None
    if run is not None and run.operation == "check":
        notice.state = "suppressed"
        notice.last_error = "环境检查通知已按静默规则停止投递。"
        db.commit()
        return True
    attempted = False
    try:
        channel = get_channel(db, notice.channel_id or "")
        if not channel.enabled:
            notice.state, notice.last_error = "failed", "机器人已禁用。"
            db.commit()
            return True
        if notice.kind == "device_offline" or notice.event_key.startswith("offline-run:"):
            if not check_offline_notice(db, notice, channel, settings, now):
                db.commit()
                return True
        notice.attempts += 1
        attempted = True
        credentials = decode(channel, settings)
        parameters: dict[str, str] = {}
        if credentials["secret"]:
            timestamp = str(int(now.timestamp() * 1000))
            digest = hmac.new(
                credentials["secret"].encode(),
                f"{timestamp}\n{credentials['secret']}".encode(),
                hashlib.sha256,
            ).digest()
            parameters = {"timestamp": timestamp, "sign": base64.b64encode(digest).decode()}
        # 保留原access_token参数，额外签名经客户端进行URL编码。
        url = httpx.URL(credentials["webhook"])
        for key, value in parameters.items():
            url = url.copy_add_param(key, value)
        with httpx.Client(
            timeout=8, trust_env=False, follow_redirects=False, transport=transport
        ) as client:
            from autojobs.services.notification_format import markdown_payload

            started = time.monotonic()
            with client.stream(
                "POST",
                url,
                headers={"Accept-Encoding": "identity"},
                json=markdown_payload(notice.message),
            ) as response:
                if response.headers.get("content-encoding", "identity") != "identity":
                    raise ValueError("unexpected compression")
                payload = bytearray()
                # 小块检查总时限，避免对端缓慢滴流无限占住通知事务。
                for chunk in response.iter_bytes(chunk_size=1):
                    payload.extend(chunk)
                    if len(payload) > 65536 or time.monotonic() - started > 16:
                        raise ValueError("response too large")
                receipt = json.loads(payload)
        if (
            response.status_code != 200
            or not isinstance(receipt, dict)
            or type(receipt.get("errcode")) is not int
            or receipt["errcode"] != 0
        ):
            raise ValueError("delivery rejected")
        notice.state, notice.sent_at, notice.last_error = "sent", now, None
    except (httpx.HTTPError, ValueError, ServiceError):
        if not attempted:
            notice.attempts += 1
        notice.state = "failed" if notice.attempts >= 3 else "pending"
        notice.last_error = "钉钉发送失败，请检查网络、机器人安全设置和凭据。"
        notice.next_attempt_at = now + timedelta(seconds=15 * notice.attempts)
    db.commit()
    return True
