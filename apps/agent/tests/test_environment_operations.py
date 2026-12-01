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


def test_new_code_reuses_same_task_environment(tmp_path: Path) -> None:
    state, journal = operation(tmp_path, "prepare")
    Worker(state).serve(once=True)
    initial = journal.get("environment-1")
    assert initial["state"] == "succeeded"
    prepared = Path(initial["result"]["python"])
    # 使用真实 venv 自带的 pip 验证依赖版本复用，无需访问外部包源。
    metadata = next((prepared.parent.parent / "Lib/site-packages").glob("pip-*.dist-info"))
    version = metadata.name.removeprefix("pip-").removesuffix(".dist-info")
    request = RunRequest.model_validate(initial["request"])
    (Path(request.task_root) / "main.py").write_text("raise RuntimeError('updated code must not run')")
    for run_id, kind in [("version-two-check", "check"), ("version-two-prepare", "prepare")]:
        changed = request.model_copy(update={"run_id": run_id, "operation": kind,
            "manifest": request.manifest.model_copy(update={"requirements": [f"PIP=={version}"]})})
        journal.enqueue(run_id=run_id, task_id=changed.manifest.task_id,
                        request=changed.model_dump(), queue_timeout_seconds=120)
        Worker(state).serve(once=True)
        result = journal.get(run_id)
        assert result["state"] == "succeeded", result
        assert result["result"]["installation_performed"] is False
        if kind == "prepare":
            assert result["result"]["python"] == str(prepared)
            assert result["result"]["environment_reused"] is True
            assert result["result"]["requirements_installed"] == []
    missing = request.model_copy(update={"run_id": "missing-new-dependency", "operation": "check",
        "manifest": request.manifest.model_copy(update={"requirements": [f"pip=={version}",
                                                               "autojobs-never-installed==1"]})})
    journal.enqueue(run_id=missing.run_id, task_id=missing.manifest.task_id,
                    request=missing.model_dump(), queue_timeout_seconds=120)
    Worker(state).serve(once=True)
    result = journal.get(missing.run_id)
    assert result["state"] == "failed"
    missing_components = [check["component"] for check in result["result"]["checks"] if not check["ready"]]
    assert missing_components == ["package:autojobs-never-installed"]
    # 冻结旧版本清单若与当前共享环境不符，应失败并指出真实版本，而非自动改环境。
    conflict = request.model_copy(update={"run_id": "older-version", "operation": "run",
        "manifest": request.manifest.model_copy(update={"requirements": ["pip==0"]})})
    journal.enqueue(run_id=conflict.run_id, task_id=conflict.manifest.task_id,
                    request=conflict.model_dump(), queue_timeout_seconds=120)
    Worker(state).serve(once=True)
    result = journal.get(conflict.run_id)
    assert result["state"] == "failed" and result["error_code"] == "ENVIRONMENT_NOT_READY"
    assert any(check["component"] == "package:pip" and version in check["message"]
               for check in result["result"]["checks"])
