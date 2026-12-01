import pytest
from pydantic import ValidationError

from autojobs_mcp.models import CreateTask, UpdateTask


def configuration() -> dict[str, object]:
    return {
        "name": "隔离任务", "device_id": "10000000-0000-0000-0000-000000000001",
        "python": r"C:\Python312\python.exe", "queue_timeout_seconds": 60,
        "timeout_seconds": 86400, "stop_grace_seconds": 10, "notify_success": False,
        "schedule_times": [], "schedule_enabled": False, "schedule_mode": "daily",
        "schedule_cron": "", "parameters": [],
    }


def test_create_task_never_implicitly_enables_schedule() -> None:
    minimal = {key: configuration()[key] for key in ("name", "device_id", "python", "queue_timeout_seconds")}
    result = CreateTask.model_validate(minimal)
    assert result.schedule_enabled is False and result.parameters == []
    with pytest.raises(ValidationError):
        CreateTask.model_validate({**minimal, "schedule_enabled": True})


@pytest.mark.parametrize("field", list(configuration()))
def test_update_requires_every_configuration_field(field: str) -> None:
    payload = configuration()
    payload.pop(field)
    with pytest.raises(ValidationError):
        UpdateTask.model_validate(payload)


def test_update_has_no_implicit_parameter_or_schedule_change() -> None:
    payload = configuration()
    payload.update({"schedule_mode": "cron", "schedule_cron": "*/5 * * * *", "schedule_enabled": True})
    assert UpdateTask.model_validate(payload).model_dump() == payload


@pytest.mark.parametrize("change", [
    {"current_version": {}}, {"name": "\x00secret"}, {"timeout_seconds": float("inf")},
    {"parameters": [{"name": "path", "kind": "input_file", "value": "relative.xlsx"}]},
    {"parameters": [{"name": "x", "kind": "number", "value": True}]},
    {"notify_success": "false"},
])
def test_invalid_configuration_is_rejected(change: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        UpdateTask.model_validate({**configuration(), **change})
