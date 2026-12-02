"""账号归属与调用范围；同一账号的网页及多枚令牌共享任务归属。"""

from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select, true
from sqlalchemy.sql.elements import ColumnElement

from autojobs.errors import ServiceError
from autojobs.persistence.models import User
from autojobs.persistence.operations import Notification, Run, Task


@dataclass(frozen=True)
class Actor:
    user: User
    data_scope: Literal["personal", "platform"]
    token_id: str | None = None
    source: Literal["manual", "mcp", "api"] = "manual"

    @property
    def id(self) -> str:
        return self.user.id

    @property
    def username(self) -> str:
        return self.user.username

    @property
    def role(self) -> str:
        return self.user.role

    @property
    def platform_access(self) -> bool:
        # 管理员签发的个人令牌也必须缩小到本人，不能仅按签发账号角色放行。
        return self.role == "admin" and self.data_scope == "platform"


def as_actor(user: User | Actor) -> Actor:
    return user if isinstance(user, Actor) else Actor(
        user, "platform" if user.role == "admin" else "personal"
    )


def require_platform(user: User | Actor) -> None:
    if not as_actor(user).platform_access:
        raise ServiceError(403, "PLATFORM_ACCESS_REQUIRED", "此操作需要平台管理员权限。")


def task_visible(user: User | Actor) -> ColumnElement[bool]:
    actor = as_actor(user)
    return true() if actor.platform_access else Task.created_by == actor.id


def run_visible(user: User | Actor) -> ColumnElement[bool]:
    # 历史运行仍按原任务归属查看，删除任务不删除这条关联。
    return Run.task_id.in_(select(Task.id).where(task_visible(user)))


def notification_visible(user: User | Actor) -> ColumnElement[bool]:
    if as_actor(user).platform_access:
        return true()
    # 全局机器人测试和设备离线通知没有任务归属，不对个人范围公开。
    return Notification.run_id.in_(select(Run.id).where(run_visible(user)))


def require_task_access(task: Task, user: User | Actor) -> None:
    actor = as_actor(user)
    if not actor.platform_access and task.created_by != actor.id:
        raise ServiceError(404, "TASK_NOT_FOUND", "任务不存在。")
