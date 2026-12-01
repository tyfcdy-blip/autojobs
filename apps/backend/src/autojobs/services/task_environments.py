"""任务环境绑定独立于版本检查报告，保持旧版 JSON 记录兼容。"""

from datetime import datetime
from typing import Any

from autojobs.persistence.operations import Run, Task


def invalidate_report(environment: dict[str, Any] | None) -> dict[str, Any] | None:
    if not environment or not isinstance(environment.get("prepared_python"), str):
        return None
    return {
        key: value
        for key, value in environment.items()
        if key in ("prepared_python", "binding_device_id", "binding_base_python", "binding_order")
    } | {"stale": True}


def bound_python(
    environment: dict[str, Any] | None, device_id: str, base_python: str
) -> str | None:
    environment = environment or {}
    if (
        environment.get("binding_device_id", device_id) != device_id
        or environment.get("binding_base_python", base_python) != base_python
    ):
        return None
    prepared = environment.get("prepared_python")
    return prepared if isinstance(prepared, str) else None


def record_environment(task: Task | None, run: Run, now: datetime) -> None:
    if (
        task is None
        or task.device_id != run.device_id
        or task.configuration["python"] != run.snapshot.get("base_python", run.snapshot["python"])
    ):
        return
    old = task.environment or {}
    report = run.result if isinstance(run.result, dict) else {}
    if "ready" not in report and isinstance(report.get("result"), dict):
        report = report["result"]
    updated = dict(old)
    # 报告可能因断网迟到；绑定按入队顺序更新，不让旧准备覆盖新环境。
    if (
        run.operation == "prepare"
        and run.state == "succeeded"
        and run.order_number >= old.get("binding_order", 0)
    ):
        updated.update(
            prepared_python=report["python"],
            binding_device_id=run.device_id,
            binding_base_python=task.configuration["python"],
            binding_order=run.order_number,
        )
    current = task.current_version_id == run.version_id and task.configuration.get(
        "parameters", []
    ) == run.snapshot.get("parameters", [])
    if current and run.order_number >= old.get("report_order", 0):
        updated.update(
            version_id=run.version_id,
            run_id=run.id,
            state=run.state,
            checked_at=now.isoformat(),
            report=report,
            stale=False,
            report_order=run.order_number,
        )
    elif run.operation == "prepare" and run.order_number >= old.get("report_order", 0):
        # 旧版本准备失败也可能已安装部分依赖，不能继续展示之前的就绪报告。
        updated = invalidate_report(updated) or {}
    task.environment = updated or None
