from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from autojobs_agent.contracts import ProtocolError
from autojobs_agent.journal import Journal
from autojobs_agent.task_environments import environment_key, task_environment


def legacy_environment(state: Path, *, result_override: str | None = None) -> tuple[Journal, Path]:
    journal = Journal(state / "journal.sqlite3")
    destination = state / "environments" / hashlib.sha256(b"old-prepare").hexdigest()
    (destination / "Scripts").mkdir(parents=True)
    python = destination / "Scripts/python.exe"
    python.write_bytes(b"synthetic path ownership fixture, never executed")
    (destination / "pyvenv.cfg").write_text("home = synthetic")
    journal.enqueue(run_id="old-prepare", task_id="task-one", queue_timeout_seconds=100,
                    request={"operation": "prepare", "manifest": {"python": sys.executable,
                                                                   "task_id": "task-one"}})
    journal.claim_next()
    journal.finish("old-prepare", status="succeeded", exit_code=0, error_code=None,
                   message="synthetic preparation evidence", result={"ready": True,
                   "python": result_override or str(python)})
    return journal, destination


def test_new_task_binding_is_stable_and_separated_by_task_and_python(tmp_path: Path) -> None:
    journal = Journal(tmp_path / "journal.sqlite3")
    first = task_environment(tmp_path, journal, "task-one", sys.executable, prepare=True)
    assert first == task_environment(tmp_path, journal, "task-one", sys.executable, prepare=True)
    assert first != task_environment(tmp_path, journal, "task-two", sys.executable, prepare=True)
    assert first != task_environment(tmp_path, journal, "task-one", r"C:\Other\python.exe", prepare=True)
    assert first is not None and not first.exists()


def test_old_environment_is_adopted_in_place_with_journal_proof(tmp_path: Path) -> None:
    journal, old = legacy_environment(tmp_path)
    assert task_environment(tmp_path, journal, "task-one", sys.executable) == old
    assert not (tmp_path / "task-environments").exists()
    assert task_environment(tmp_path, journal, "task-one", sys.executable, prepare=True) == old
    assert task_environment(tmp_path, journal, "task-one", sys.executable) == old
    assert task_environment(tmp_path, journal, "task-two", sys.executable) is None
    assert task_environment(tmp_path, journal, "task-one", r"C:\Other\python.exe") is None


@pytest.mark.parametrize("corruption", ["outside", "missing", "invalid", "wrong-task"])
def test_invalid_or_missing_ownership_is_rejected(tmp_path: Path, corruption: str) -> None:
    journal, old = legacy_environment(tmp_path)
    if corruption == "missing":
        (old / "Scripts/python.exe").unlink()
    elif corruption == "outside":
        record = tmp_path / "task-environments" / f"{environment_key('task-one', sys.executable)}.json"
        record.parent.mkdir()
        record.write_text(json.dumps({"task_id": "task-one", "base_python": sys.executable.lower(),
                                      "directory": str(tmp_path.parent)}))
    else:
        task_environment(tmp_path, journal, "task-one", sys.executable, prepare=True)
        record = next((tmp_path / "task-environments").glob("*.json"))
        record.write_text("{" if corruption == "invalid" else json.dumps({"task_id": "other"}))
    with pytest.raises(ProtocolError):
        task_environment(tmp_path, journal, "task-one", sys.executable, prepare=True)


def test_existing_unregistered_destination_is_not_claimed(tmp_path: Path) -> None:
    journal = Journal(tmp_path / "journal.sqlite3")
    directory = tmp_path / "environments" / f"task-{environment_key('task-one', sys.executable)}"
    directory.mkdir(parents=True)
    sentinel = directory / "keep.txt"
    sentinel.write_text("unowned")
    with pytest.raises(ProtocolError, match="归属"):
        task_environment(tmp_path, journal, "task-one", sys.executable, prepare=True)
    assert sentinel.read_text() == "unowned"


def test_legacy_result_cannot_point_to_another_environment(tmp_path: Path) -> None:
    journal, _ = legacy_environment(tmp_path, result_override=str(tmp_path / "shared/python.exe"))
    with pytest.raises(ProtocolError, match="不匹配"):
        task_environment(tmp_path, journal, "task-one", sys.executable, prepare=True)


def test_registry_cannot_claim_another_tasks_managed_directory(tmp_path: Path) -> None:
    journal = Journal(tmp_path / "journal.sqlite3")
    other = task_environment(tmp_path, journal, "task-two", sys.executable, prepare=True)
    task_environment(tmp_path, journal, "task-one", sys.executable, prepare=True)
    registry = tmp_path / "task-environments" / f"{environment_key('task-one', sys.executable)}.json"
    record = json.loads(registry.read_text())
    record["directory"] = str(other)
    registry.write_text(json.dumps(record))
    with pytest.raises(ProtocolError, match="证据"):
        task_environment(tmp_path, journal, "task-one", sys.executable, prepare=True)


def test_adopted_environment_requires_original_local_evidence(tmp_path: Path) -> None:
    journal, _ = legacy_environment(tmp_path)
    task_environment(tmp_path, journal, "task-one", sys.executable, prepare=True)
    registry = next((tmp_path / "task-environments").glob("*.json"))
    record = json.loads(registry.read_text())
    record["origin_run_id"] = "unknown"
    registry.write_text(json.dumps(record))
    with pytest.raises(ProtocolError, match="证据"):
        task_environment(tmp_path, journal, "task-one", sys.executable, prepare=True)


@pytest.mark.windows
def test_registry_directory_junction_cannot_redirect_installation(tmp_path: Path) -> None:
    journal = Journal(tmp_path / "journal.sqlite3")
    directory = task_environment(tmp_path, journal, "task-one", sys.executable, prepare=True)
    assert directory is not None
    directory.parent.mkdir()
    outside = tmp_path / "external-environment"
    outside.mkdir()
    sentinel = outside / "keep.txt"
    sentinel.write_text("unchanged")
    subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(directory), str(outside)],
                   check=True, capture_output=True)
    try:
        with pytest.raises(ProtocolError, match="重解析"):
            task_environment(tmp_path, journal, "task-one", sys.executable, prepare=True)
        assert sentinel.read_text() == "unchanged"
    finally:
        directory.rmdir()
