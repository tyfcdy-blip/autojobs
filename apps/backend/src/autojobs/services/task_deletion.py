"""删除仅停用并隐藏任务，保留版本和运行证据；与提交/调度使用同一任务锁。"""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from autojobs.errors import ServiceError
from autojobs.persistence.models import User
from autojobs.persistence.operations import Run, Task
from autojobs.services.access import Actor, require_task_access
from autojobs.services.auth import audit
from autojobs.services.runs import ACTIVE


def delete_task(db: Session, task_id: str, user: User | Actor, now: datetime) -> None:
    task = db.scalar(select(Task).where(Task.id == task_id).with_for_update())
    if task is None:
        raise ServiceError(404, "TASK_NOT_FOUND", "任务不存在。")
    require_task_access(task, user)
    if task.configuration.get("_deleted_at"):
        db.commit()
        return
    pending = db.scalar(
        select(Run.id).where(Run.task_id == task_id, Run.state.in_(("queued", *ACTIVE))).limit(1)
    )
    if pending:
        raise ServiceError(
            409, "TASK_HAS_ACTIVE_RUNS", "请先取消排队，并等待运行或待核实轮次结束，再删除任务。"
        )
    task.configuration = {
        **task.configuration,
        "_deleted_at": now.isoformat(),
        "schedule_enabled": False,
    }
    task.next_scheduled_at = None
    task.updated_at = now
    audit(db, now, "task_deleted", user.id, task.id)
    db.commit()
