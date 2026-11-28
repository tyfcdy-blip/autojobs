from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from autojobs_agent.contracts import RunRequest, TaskManifest
from autojobs_agent.journal import Journal
from autojobs_agent.runtime import Worker

pytestmark = [pytest.mark.windows, pytest.mark.integration]


def operation(tmp_path: Path, kind: str, *, requirements: list[str] | None = None,
              timeout: float = 60) -> tuple[Path, Journal]:
    task = tmp_path / "task"
    task.mkdir()
    (task / "main.py").write_text("raise RuntimeError('environment operations must not run business')", encoding="utf-8")
    request = RunRequest.model_validate({"run_id": "environment-1", "task_root": str(task), "operation": kind,
        "manifest": TaskManifest(task_id="test-task", python=sys.executable, entrypoint="main.py",
            queue_timeout_seconds=120, timeout_seconds=timeout, stop_grace_seconds=0.1,
            requirements=requirements or []).model_dump()})
    state = tmp_path / "state"
    journal = Journal(state / "journal.sqlite3")
    journal.enqueue(run_id=request.run_id, task_id=request.manifest.task_id, request=request.model_dump(),
                    queue_timeout_seconds=120)
    return state, journal


def test_check_does_not_execute_business_or_install(tmp_path: Path) -> None:
    state, journal = operation(tmp_path, "check")
    Worker(state).serve(once=True)
    record = journal.get("environment-1")
    assert record["state"] == "succeeded"
    assert record["result"]["ready"] is True
    assert record["result"]["installation_performed"] is False
    assert not (state / "environments").exists()


def test_check_reports_missing_dependency(tmp_path: Path) -> None:
    state, journal = operation(tmp_path, "check", requirements=["autojobs-test-nonexistent==0.0.1"])
    Worker(state).serve(once=True)
    record = journal.get("environment-1")
    assert record["state"] == "failed"
    assert record["error_code"] == "ENVIRONMENT_NOT_READY"
    assert any(not check["ready"] for check in record["result"]["checks"])


def test_prepare_creates_separate_venv_and_preserves_base(tmp_path: Path) -> None:
    state, journal = operation(tmp_path, "prepare")
    base_size = Path(sys.executable).stat().st_size
    Worker(state).serve(once=True)
    record = journal.get("environment-1")
    assert record["state"] == "succeeded", json.dumps(record, ensure_ascii=False)
    prepared = Path(record["result"]["python"])
    assert prepared.is_file()
    assert prepared.is_relative_to(state / "environments")
    assert prepared != Path(sys.executable)
    assert Path(sys.executable).stat().st_size == base_size
    assert record["result"]["installation_performed"] is True


def test_prepare_timeout_ends_owned_process_and_releases_slot(tmp_path: Path) -> None:
    state, journal = operation(tmp_path, "prepare", timeout=0.01)
    Worker(state).serve(once=True)
    record = journal.get("environment-1")
    assert record["state"] == "timed_out"
    assert journal.active_run() is None
