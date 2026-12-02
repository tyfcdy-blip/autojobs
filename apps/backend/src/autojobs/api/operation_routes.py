"""任务和执行证据协议边界；状态裁决放在服务层。"""

from typing import Annotated, Any, Literal

from autojobs_protocol.models import DeviceId
from fastapi import APIRouter, Query, Request, Response
from sqlalchemy import func, or_, select

from autojobs.api.models import EmptyRequest
from autojobs.api.operation_models import (
    ChannelInput,
    EventInput,
    OperationInput,
    RunInput,
    TaskInput,
)
from autojobs.api.routes import (
    Admin,
    DatabaseSession,
    WriteAdmin,
    WritePlatformAdmin,
    instant,
    settings,
)
from autojobs.persistence.models import Device, User
from autojobs.persistence.operations import (
    Notification,
    NotificationChannel,
    Run,
    Task,
    TaskVersion,
)
from autojobs.services import devices, dispatch, notifications, runs, tasks
from autojobs.services.access import as_actor, notification_visible, run_visible, task_visible

router = APIRouter(prefix="/api")
Page = Annotated[int, Query(ge=1, le=2147483647)]
PageSize = Annotated[int, Query(ge=1, le=100)]


@router.get("/tasks")
def list_tasks(
    db: DatabaseSession,
    user: Admin,
    page: Page = 1,
    page_size: PageSize = 20,
    schedule: Literal["all", "configured", "enabled", "paused"] = "all",
) -> dict[str, Any]:
    visible = Task.configuration["_deleted_at"].as_string().is_(None) & task_visible(user)
    # 名称随原分页查询带出，为鉴权锁后重验保留查询预算；LEFT JOIN不丢历史未知关联。
    query = (select(Task, User.username, Device.name)
             .outerjoin(User, Task.created_by == User.id)
             .outerjoin(Device, Task.device_id == Device.id).where(visible))
    count = select(func.count(Task.id)).where(visible)
    if schedule != "all":
        configured = or_(
            func.jsonb_array_length(Task.configuration["schedule_times"]) > 0,
            Task.configuration["schedule_cron"].as_string() != "",
        )
        query, count = query.where(configured), count.where(configured)
        if schedule in ("enabled", "paused"):
            enabled = Task.configuration["schedule_enabled"].as_boolean().is_(schedule == "enabled")
            query, count = query.where(enabled), count.where(enabled)
    task_rows = db.execute(
        query.order_by(Task.created_at, Task.id).offset((page - 1) * page_size).limit(page_size)
    ).all()
    records = [task for task, _, _ in task_rows]
    version_ids = [task.current_version_id for task in records if task.current_version_id]
    versions = (
        {
            version.id: version
            for version in db.scalars(
                select(TaskVersion).where(TaskVersion.id.in_(version_ids))
            ).all()
        }
        if version_ids
        else {}
    )
    device_names = {
        task.device_id: device_name for task, _, device_name in task_rows
        if device_name is not None
    }
    creator_names = {
        task.created_by: username for task, username, _ in task_rows
        if task.created_by and username is not None
    }
    return {
        "items": [tasks.task_view(db, task, versions, device_names, creator_names) for task in records],
        "total": db.scalar(count),
        "page": page,
        "page_size": page_size,
    }


@router.post("/tasks", status_code=201)
def create_task(
    body: TaskInput, request: Request, db: DatabaseSession, user: WriteAdmin
) -> dict[str, Any]:
    return tasks.task_view(db, tasks.save_task(db, body, user, instant(request)))


@router.get("/tasks/{task_id}")
def task_detail(task_id: DeviceId, db: DatabaseSession, user: Admin) -> dict[str, Any]:
    return tasks.task_view(db, tasks.get_task(db, task_id, actor=user))


@router.put("/tasks/{task_id}")
def update_task(
    task_id: DeviceId, body: TaskInput, request: Request, db: DatabaseSession, user: WriteAdmin
) -> dict[str, Any]:
    return tasks.task_view(db, tasks.save_task(db, body, user, instant(request), task_id))


@router.post("/tasks/{task_id}/versions", status_code=201)
async def upload_version(
    task_id: DeviceId,
    request: Request,
    db: DatabaseSession,
    user: WriteAdmin,
    filename: Annotated[str, Query(max_length=200)],
) -> dict[str, Any]:
    from starlette.concurrency import run_in_threadpool

    payload = await request.body()
    # ZIP校验/数据库I/O不能阻塞异步HTTP事件循环。
    version = await run_in_threadpool(
        tasks.upload, db, task_id, filename, payload, user, instant(request)
    )
    return tasks.version_view(version)


@router.get("/tasks/{task_id}/versions")
def list_versions(
    task_id: DeviceId, db: DatabaseSession, user: Admin, page: Page = 1, page_size: PageSize = 20
) -> dict[str, Any]:
    tasks.get_task(db, task_id, actor=user)
    query = select(TaskVersion).where(TaskVersion.task_id == task_id)
    records = db.scalars(
        query.order_by(TaskVersion.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    total = db.scalar(select(func.count(TaskVersion.id)).where(TaskVersion.task_id == task_id))
    return {
        "items": [tasks.version_view(version) for version in records],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("/tasks/{task_id}/runs", status_code=201)
def submit_run(
    task_id: DeviceId, body: RunInput, request: Request, db: DatabaseSession, user: WriteAdmin
) -> dict[str, Any]:
    return runs.run_view(
        runs.submit(
            db,
            task_id,
            body.request_id,
            "run",
            user,
            settings(request),
            instant(request),
            parameters=body.parameters,
        )
    )


@router.post("/tasks/{task_id}/environment/{operation}", status_code=201)
def environment(
    task_id: DeviceId,
    operation: str,
    body: OperationInput,
    request: Request,
    db: DatabaseSession,
    user: WriteAdmin,
) -> dict[str, Any]:
    from autojobs.errors import ServiceError

    if operation not in ("check", "prepare"):
        raise ServiceError(404, "OPERATION_NOT_FOUND", "环境操作不存在。")
    return runs.run_view(
        runs.submit(
            db, task_id, body.request_id, operation, user, settings(request), instant(request)
        )
    )


@router.get("/runs")
def list_runs(
    db: DatabaseSession,
    user: Admin,
    page: Page = 1,
    page_size: PageSize = 20,
    task_id: DeviceId | None = None,
    state: str | None = None,
    operation: str | None = None,
    source: Literal["manual", "schedule", "mcp", "api"] | None = None,
) -> dict[str, Any]:
    visible = run_visible(user)
    query, count = select(Run).where(visible), select(func.count(Run.id)).where(visible)
    for column, value in ((Run.task_id, task_id), (Run.state, state), (Run.operation, operation), (Run.source, source)):
        if value is not None:
            query, count = query.where(column == value), count.where(column == value)
    records = db.scalars(
        query.order_by(Run.requested_at.desc(), Run.order_number.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [runs.run_view(run) for run in records],
        "total": db.scalar(count),
        "page": page,
        "page_size": page_size,
    }


@router.get("/runs/{run_id}")
def run_detail(run_id: DeviceId, db: DatabaseSession, user: Admin) -> dict[str, Any]:
    return runs.run_view(runs.get_run(db, run_id, actor=user))


@router.post("/runs/{run_id}/cancel")
def cancel_run(
    run_id: DeviceId, body: EmptyRequest, request: Request, db: DatabaseSession, user: WriteAdmin
) -> dict[str, Any]:
    return runs.run_view(runs.request_stop(db, run_id, user, instant(request), cancel=True))


@router.post("/runs/{run_id}/stop")
def stop_run(
    run_id: DeviceId, body: EmptyRequest, request: Request, db: DatabaseSession, user: WriteAdmin
) -> dict[str, Any]:
    return runs.run_view(runs.request_stop(db, run_id, user, instant(request), cancel=False))


@router.get("/task-overview")
def task_overview(db: DatabaseSession, user: Admin) -> dict[str, int]:
    groups = {
        state: count
        for state, count in db.execute(
            select(Run.state, func.count(Run.id)).where(run_visible(user)).group_by(Run.state)
        ).all()
    }
    return {
        "tasks_total": db.scalar(
            select(func.count(Task.id)).where(
                Task.configuration["_deleted_at"].as_string().is_(None)
                & task_visible(user)
            )
        )
        or 0,
        "schedules_enabled": db.scalar(
            select(func.count(Task.id)).where(
                Task.next_scheduled_at.is_not(None),
                Task.configuration["_deleted_at"].as_string().is_(None),
                task_visible(user),
            )
        )
        or 0,
        "runs_queued": groups.get("queued", 0),
        "runs_active": sum(groups.get(s, 0) for s in runs.ACTIVE),
        "runs_succeeded": groups.get("succeeded", 0),
        "runs_failed": sum(
            groups.get(s, 0) for s in ("failed", "queue_expired", "timed_out", "missed")
        ),
    }


@router.get("/notifications/channels")
def channels(request: Request, db: DatabaseSession, user: Admin) -> dict[str, Any]:
    if not as_actor(user).platform_access:
        return {"items": []}
    return {
        "items": [
            notifications.channel_view(channel, settings(request))
            for channel in db.scalars(
                select(NotificationChannel).order_by(NotificationChannel.created_at)
            ).all()
        ]
    }


@router.post("/notifications/channels", status_code=201)
def create_channel(
    body: ChannelInput, request: Request, db: DatabaseSession, user: WritePlatformAdmin
) -> dict[str, Any]:
    return notifications.channel_view(
        notifications.save_channel(db, body, settings(request), user, instant(request)), settings(request)
    )


@router.put("/notifications/channels/{channel_id}")
def update_channel(
    channel_id: DeviceId,
    body: ChannelInput,
    request: Request,
    db: DatabaseSession,
    user: WritePlatformAdmin,
) -> dict[str, Any]:
    return notifications.channel_view(
        notifications.save_channel(db, body, settings(request), user, instant(request), channel_id), settings(request)
    )


@router.delete("/notifications/channels/{channel_id}")
def delete_robot(channel_id: DeviceId, request: Request, db: DatabaseSession, user: WritePlatformAdmin) -> dict[str, Any]:
    notifications.delete_channel(db, channel_id, user, instant(request))
    return {"id": channel_id, "deleted": True}


@router.post("/notifications/channels/{channel_id}/test", status_code=201)
def test_robot(
    channel_id: DeviceId,
    body: EmptyRequest,
    request: Request,
    db: DatabaseSession,
    user: WritePlatformAdmin,
) -> dict[str, Any]:
    notice = notifications.test_channel(db, channel_id, instant(request))
    return {"id": notice.id, "state": notice.state}


@router.get("/notifications")
def delivery_list(
    db: DatabaseSession, user: Admin, page: Page = 1, page_size: PageSize = 20
) -> dict[str, Any]:
    records = db.scalars(
        select(Notification)
        .where(notification_visible(user))
        .order_by(Notification.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [notifications.delivery_view(record) for record in records],
        "total": db.scalar(select(func.count(Notification.id)).where(notification_visible(user))),
        "page": page,
        "page_size": page_size,
    }


@router.get("/agent/commands")
def next_command(request: Request, db: DatabaseSession) -> dict[str, Any]:
    device = devices.authenticate_device(db, request.headers.get("Authorization"), lock=True)
    return dispatch.command(db, device, settings(request), instant(request))


@router.get("/agent/packages/{version_id}")
def download(version_id: DeviceId, request: Request, db: DatabaseSession) -> Response:
    device = devices.authenticate_device(db, request.headers.get("Authorization"), lock=True)
    return Response(dispatch.package_for(db, device, version_id), media_type="application/zip")


@router.post("/agent/runs/{run_id}/authorize")
def authorize(
    run_id: DeviceId, body: EmptyRequest, request: Request, db: DatabaseSession
) -> dict[str, Any]:
    device = devices.authenticate_device(db, request.headers.get("Authorization"), lock=True)
    return dispatch.authorize(db, device, run_id, settings(request), instant(request))


@router.get("/agent/runs/{run_id}")
def command_status(run_id: DeviceId, request: Request, db: DatabaseSession) -> dict[str, Any]:
    device = devices.authenticate_device(db, request.headers.get("Authorization"), lock=True)
    run = dispatch.owned(db, device, run_id)
    return {"state": run.state, "stop_requested": run.stop_requested}


@router.post("/agent/runs/{run_id}/events")
def event(
    run_id: DeviceId, body: EventInput, request: Request, db: DatabaseSession
) -> dict[str, Any]:
    return dispatch.receive_event(
        db, request.headers.get("Authorization"), run_id, body, instant(request)
    )
