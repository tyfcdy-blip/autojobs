"""任务保留历史的删除入口，沿用管理员与CSRF校验。"""

from autojobs_protocol.models import DeviceId
from fastapi import APIRouter, Request, Response

from autojobs.api.routes import DatabaseSession, WriteAdmin, instant
from autojobs.services.task_deletion import delete_task

router = APIRouter(prefix="/api")


@router.delete("/tasks/{task_id}", status_code=204)
def remove_task(
    task_id: DeviceId, request: Request, db: DatabaseSession, user: WriteAdmin
) -> Response:
    delete_task(db, task_id, user, instant(request))
    return Response(status_code=204)
