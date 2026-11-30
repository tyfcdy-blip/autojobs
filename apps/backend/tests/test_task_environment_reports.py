from datetime import UTC, datetime

from autojobs.persistence.operations import Run, Task
from autojobs.services.task_environments import bound_python, record_environment

NOW = datetime(2026, 11, 28, tzinfo=UTC)
PYTHON = r"C:\Python312\python.exe"
MANAGED = r"C:\state\environments\task-one\Scripts\python.exe"


def test_failed_old_prepare_invalidates_ready_report_even_without_binding() -> None:
    task = Task(
        device_id="device",
        current_version_id="new",
        configuration={"python": PYTHON},
        environment={"report": {"ready": True}, "report_order": 1},
    )
    run = Run(
        device_id="device",
        version_id="old",
        snapshot={"python": PYTHON},
        operation="prepare",
        state="failed",
        order_number=2,
        result=None,
    )
    record_environment(task, run, NOW)
    assert task.environment is None


def test_late_preparation_cannot_replace_newer_binding_or_report() -> None:
    environment = {
        "prepared_python": MANAGED,
        "binding_order": 5,
        "report_order": 5,
        "report": {"ready": True},
        "stale": False,
    }
    task = Task(
        device_id="device",
        current_version_id="new",
        configuration={"python": PYTHON},
        environment=environment,
    )
    run = Run(
        device_id="device",
        version_id="old",
        snapshot={"python": PYTHON},
        operation="prepare",
        state="succeeded",
        order_number=3,
        result={"ready": True, "python": r"C:\old\Scripts\python.exe"},
    )
    record_environment(task, run, NOW)
    assert task.environment == environment


def test_legacy_environment_binding_remains_compatible() -> None:
    environment = {"version_id": "legacy", "prepared_python": MANAGED}
    assert bound_python(environment, "device", PYTHON) == MANAGED
    assert bound_python({**environment, "binding_device_id": "other"}, "device", PYTHON) is None
    assert bound_python({**environment, "binding_base_python": "other"}, "device", PYTHON) is None


def test_preparation_metadata_cannot_override_validated_interpreter() -> None:
    task = Task(device_id="device", current_version_id="new", configuration={"python": PYTHON})
    run = Run(
        id="prepare",
        device_id="device",
        version_id="new",
        snapshot={"python": PYTHON},
        operation="prepare",
        state="succeeded",
        order_number=1,
        result={"ready": True, "python": MANAGED, "result": {"anything": 1}},
    )
    record_environment(task, run, NOW)
    assert task.environment and task.environment["prepared_python"] == MANAGED
