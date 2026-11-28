"""独立控制进程扫描持久化时点；重启不依赖内存队列。"""

import logging
import threading
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from autojobs.persistence.database import Database
from autojobs.persistence.models import Device
from autojobs.persistence.operations import Run, Task
from autojobs.services.notifications import enqueue_notification, notify_run, send_one
from autojobs.services.runs import ACTIVE, enqueue
from autojobs.services.tasks import next_time
from autojobs.settings import Settings


def tick(database: Database, settings: Settings, now: datetime, *, deliver: bool = True) -> None:
    with database.sessions() as db:
        tasks = db.scalars(
            select(Task)
            .where(Task.next_scheduled_at <= now)
            .with_for_update(skip_locked=True)
            .limit(100)
        ).all()
        for task in tasks:
            scheduled = task.next_scheduled_at
            assert scheduled is not None
            run = enqueue(
                db,
                task,
                f"schedule:{task.id}:{scheduled.isoformat()}",
                "run",
                settings,
                now,
                scheduled,
            )
            if run.state == "failed":
                notify_run(db, run, now)
            elif run.queue_deadline_at <= now:
                run.state, run.finished_at, run.message = (
                    "missed",
                    now,
                    "平台恢复时已超过该计划的等待时限，未补跑。",
                )
                notify_run(db, run, now)
            task.next_scheduled_at = next_time(task.configuration["schedule_times"], scheduled)
        db.commit()
    with database.sessions() as db:
        # 与授权采用相同设备→运行锁顺序，避免过期与派发竞争释放已经启动的任务。
        ids = db.scalars(select(Device.id).order_by(Device.id)).all()
        for device_id in ids:
            device = db.scalar(select(Device).where(Device.id == device_id).with_for_update())
            assert device is not None
            offline = device.last_seen_at is not None and device.last_seen_at <= now - timedelta(
                seconds=settings.offline_after_seconds
            )
            if offline and not device.revoked_at and device.last_seen_at is not None:
                enqueue_notification(
                    db,
                    f"offline:{device.id}:{device.last_seen_at.isoformat()}",
                    "device_offline",
                    f"AutoJobs · 执行电脑 {device.name} 已离线，请检查网络及执行程序。",
                    now,
                )
            records = db.scalars(
                select(Run)
                .where(Run.device_id == device_id, Run.state.in_(("queued", *ACTIVE)))
                .with_for_update()
            ).all()
            for run in records:
                if run.authorized_at is None and run.queue_deadline_at <= now:
                    run.state, run.finished_at, run.message = (
                        "queue_expired",
                        now,
                        "超过最长排队时间，本轮已取消。",
                    )
                    notify_run(db, run, now)
                elif run.authorized_at is not None and offline and run.state != "reconciling":
                    run.state, run.message = (
                        "reconciling",
                        "电脑失联，执行结果待核实；不会自动重新执行。",
                    )
                    enqueue_notification(
                        db,
                        f"reconciling:{run.id}",
                        "reconciling",
                        f"AutoJobs · {run.task_name} 执行情况待核实。",
                        now,
                        run.id,
                    )
            db.commit()
    if not deliver:
        return
    for _ in range(10):
        with database.sessions() as db:
            if not send_one(db, settings, now):
                break


def notification_loop(settings: Settings, stopped: threading.Event) -> None:
    database = Database(settings)
    try:
        while not stopped.is_set():
            try:
                with database.sessions() as db:
                    send_one(db, settings, datetime.now(UTC))
            except SQLAlchemyError:
                logging.getLogger("autojobs.control").error("notification_database_unavailable")
            except Exception as error:
                # 线程边界记录安全错误类型并恢复；不输出Webhook或对端原文。
                logging.getLogger("autojobs.control").error(
                    "notification_worker_failed (%s)", type(error).__name__
                )
            stopped.wait(settings.control_interval_seconds)
    finally:
        database.close()


def serve(settings: Settings, *, once: bool = False) -> None:
    database = Database(settings)
    stopped = threading.Event()
    sender = threading.Thread(
        target=notification_loop,
        args=(settings, stopped),
        name="autojobs-notifications",
        daemon=True,
    )
    if not once:
        sender.start()
    try:
        while True:
            try:
                tick(database, settings, datetime.now(UTC), deliver=once)
            except SQLAlchemyError:
                logging.getLogger("autojobs.control").error("control_database_unavailable")
                if once:
                    raise
            if once:
                return
            time.sleep(settings.control_interval_seconds)
    finally:
        stopped.set()
        if sender.ident is not None:
            sender.join(timeout=1)
        database.close()
