from __future__ import annotations

import os
import threading
from pathlib import Path

import pytest

from autojobs_agent.contracts import read_json_file
from autojobs_agent.runtime import atomic_json
from autojobs_agent.windows.files import snapshot_lock

pytestmark = pytest.mark.windows


def test_reader_and_atomic_writer_share_bounded_lock(tmp_path: Path) -> None:
    path = tmp_path / "worker.json"
    atomic_json(path, {"version": 1})
    entered, finished = threading.Event(), threading.Event()
    failures: list[BaseException] = []

    def write() -> None:
        try:
            entered.set()
            atomic_json(path, {"version": 2})
        except BaseException as error:
            failures.append(error)
        finally:
            finished.set()

    writer = threading.Thread(target=write)
    with snapshot_lock(path), path.open("rb"):
        writer.start()
        assert entered.wait(timeout=5)
        assert not finished.wait(timeout=0.05)
        assert read_json_file(path, limit=4096) == {"version": 1}
    writer.join(timeout=5)
    assert not writer.is_alive()
    assert not failures
    assert read_json_file(path, limit=4096) == {"version": 2}


def test_snapshot_lock_wait_is_bounded(tmp_path: Path) -> None:
    path = tmp_path / "worker.json"
    failures: list[BaseException] = []

    def acquire() -> None:
        try:
            with snapshot_lock(path, timeout_ms=10):
                pytest.fail("另一个线程持有快照锁时不能进入")
        except OSError as error:
            failures.append(error)

    with snapshot_lock(path):
        thread = threading.Thread(target=acquire)
        thread.start()
        thread.join(timeout=5)
        assert not thread.is_alive()
    assert len(failures) == 1


def test_concurrent_readers_and_replacements_keep_complete_json(tmp_path: Path) -> None:
    path = tmp_path / "worker.json"
    atomic_json(path, {"version": 0})
    stop = threading.Event()
    failures: list[BaseException] = []
    reads: list[int] = []

    def read() -> None:
        try:
            while not stop.is_set():
                snapshot = read_json_file(path, limit=4096)
                assert type(snapshot["version"]) is int
                reads.append(snapshot["version"])
        except BaseException as error:
            failures.append(error)

    readers = [threading.Thread(target=read) for _ in range(4)]
    for reader in readers:
        reader.start()
    try:
        for version in range(1, 301):
            atomic_json(path, {"version": version})
    finally:
        stop.set()
        for reader in readers:
            reader.join(timeout=5)
    assert all(not reader.is_alive() for reader in readers)
    assert not failures
    assert reads
    assert read_json_file(path, limit=4096) == {"version": 300}


def test_external_temporary_sharing_conflict_retries_without_losing_snapshot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "state.json"
    atomic_json(target, {"version": 1})
    replace = os.replace
    attempts = []

    def sometimes_busy(source: str, destination: Path) -> None:
        attempts.append(1)
        if len(attempts) < 3:
            raise PermissionError("external reader")
        replace(source, destination)

    monkeypatch.setattr(os, "replace", sometimes_busy)
    atomic_json(target, {"version": 2})
    assert len(attempts) == 3
    assert read_json_file(target, limit=4096) == {"version": 2}


def test_permanent_write_failure_is_not_swallowed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "state.json"
    atomic_json(target, {"version": 1})
    def always_busy(source: str, destination: Path) -> None:
        raise PermissionError("permanent failure")
    monkeypatch.setattr(os, "replace", always_busy)
    with pytest.raises(PermissionError):
        atomic_json(target, {"version": 2})
    assert read_json_file(target, limit=4096) == {"version": 1}
    assert not list(tmp_path.glob(".state-*.tmp"))
