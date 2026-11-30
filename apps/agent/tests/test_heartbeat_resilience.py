from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any

import httpx
import psutil
import pytest
from test_cloud_credentials import registration
from test_cloud_reporter import identity, manual_reporter, receipt
from test_runtime import wait_for

from autojobs_agent.cloud.client import DeviceClient
from autojobs_agent.cloud.connection_history import (
    HISTORY_FILE,
    MAX_HISTORY_BYTES,
    append_connection_event,
)
from autojobs_agent.cloud.credentials import CredentialStore
from autojobs_agent.cloud.errors import CloudError
from autojobs_agent.cloud.reporter import DeviceReporter
from autojobs_agent.cloud.state import connection_state
from autojobs_agent.journal import Journal
from autojobs_agent.runtime import atomic_json
from autojobs_agent.status import StatusReader

pytestmark = pytest.mark.windows


def worker_marker(state: Path) -> None:
    atomic_json(state / "worker.json", {
        "online": True, "pid": os.getpid(), "created_at": psutil.Process().create_time(),
        "last_seen_at": time.time(),
    })


def successful_handler(reports: list[dict[str, Any]], request: httpx.Request) -> httpx.Response:
    if request.url.path.endswith("/self"):
        return httpx.Response(200, json=identity())
    reports.append(json.loads(request.content))
    return receipt(reports[-1]["sequence"])


def history(state: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (state / HISTORY_FILE).read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("damaged", ["execution-connection.json", "cloud-status.json", "old_result"])
def test_sidecar_or_old_result_damage_cannot_block_heartbeat(tmp_path: Path, damaged: str) -> None:
    journal = Journal(tmp_path / "journal.sqlite3")
    worker_marker(tmp_path)
    if damaged == "old_result":
        journal.enqueue(run_id="old-run", task_id="task", request={}, queue_timeout_seconds=60)
        journal.claim_next()
        journal.finish("old-run", status="succeeded", exit_code=0, result={"rows": 1},
                       error_code=None, message="finished")
        with sqlite3.connect(tmp_path / "journal.sqlite3") as db:
            db.execute("UPDATE runs SET result_json=? WHERE run_id=?", ("broken-json", "old-run"))
    else:
        (tmp_path / damaged).write_text("broken-json", encoding="utf-8")
    reports: list[dict[str, Any]] = []
    reporter = manual_reporter(tmp_path, lambda req: successful_handler(reports, req))
    try:
        for _ in range(3):
            reporter.report_once()
        assert len(reports) == 3
        assert all(report["worker_online"] and report["active_run"] is None for report in reports)
        assert connection_state(tmp_path, worker_online=True)["status"] == "connected"
    finally:
        assert reporter._client is not None
        reporter._client.close()


@pytest.mark.parametrize("damaged", ["worker", "missing_journal", "journal", "active_result",
                                     "deep_request", "overflow_timestamp"])
def test_critical_status_damage_keeps_connection_but_never_reports_idle(
    tmp_path: Path, damaged: str,
) -> None:
    worker_marker(tmp_path)
    if damaged != "missing_journal":
        journal = Journal(tmp_path / "journal.sqlite3")
        if damaged in {"active_result", "deep_request"}:
            journal.enqueue(run_id="active-run", task_id="task", request={}, queue_timeout_seconds=60)
            journal.claim_next()
            with sqlite3.connect(tmp_path / "journal.sqlite3") as db:
                if damaged == "active_result":
                    db.execute("UPDATE runs SET result_json=? WHERE run_id=?", ("broken", "active-run"))
                else:
                    db.execute("UPDATE runs SET request_json=? WHERE run_id=?",
                               ("[" * 3000 + "0" + "]" * 3000, "active-run"))
    if damaged == "worker":
        (tmp_path / "worker.json").write_text("broken", encoding="utf-8")
    if damaged == "journal":
        (tmp_path / "journal.sqlite3").write_bytes(b"broken sqlite database")
    if damaged == "overflow_timestamp":
        marker = json.loads((tmp_path / "worker.json").read_text(encoding="utf-8"))
        marker["last_seen_at"] = 10**1000
        atomic_json(tmp_path / "worker.json", marker)
    reports: list[dict[str, Any]] = []
    reporter = manual_reporter(tmp_path, lambda req: successful_handler(reports, req))
    try:
        reporter.report_once()
        assert len(reports) == 1
        assert reports[0]["worker_online"] is False
        assert reports[0]["active_run"] is None
        assert connection_state(tmp_path, worker_online=True)["error_code"] == "LOCAL_STATUS_UNAVAILABLE"
        assert history(tmp_path)[0]["stage"] == "local_snapshot"
        assert history(tmp_path)[0]["error_code"] == "LOCAL_STATUS_UNAVAILABLE"
    finally:
        assert reporter._client is not None
        reporter._client.close()


def test_local_status_recovery_records_failure_count_and_does_not_clear_occupancy(tmp_path: Path) -> None:
    journal = Journal(tmp_path / "journal.sqlite3")
    journal.enqueue(run_id="active-run", task_id="task", request={}, queue_timeout_seconds=60)
    journal.claim_next()
    journal.mark_interrupted()
    (tmp_path / "worker.json").write_text("broken", encoding="utf-8")
    reports: list[dict[str, Any]] = []
    reporter = manual_reporter(tmp_path, lambda req: successful_handler(reports, req))
    try:
        reporter.report_once()
        reporter.report_once()
        worker_marker(tmp_path)
        reporter.report_once()
        assert reports[-1]["active_run"]["state"] == "reconciling"
        assert journal.active_run()["state"] == "reconciling"  # type: ignore[index]
        recovery = [event for event in history(tmp_path) if event["stage"] == "local_snapshot"][-1]
        assert recovery["event"] == "recovered"
        assert recovery["consecutive_failures"] == 2
        assert recovery["first_failure_at"]
        assert recovery["occurred_at"].endswith("+00:00")
        assert connection_state(tmp_path, worker_online=True)["error_code"] is None
    finally:
        assert reporter._client is not None
        reporter._client.close()


def test_network_history_is_bounded_metadata_without_tokens_or_exception_text(tmp_path: Path) -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        if request.url.path.endswith("/self"):
            return httpx.Response(200, json=identity())
        attempts += 1
        if attempts < 3:
            raise httpx.ReadTimeout("secret-business-URL-token", request=request)
        return receipt(3)

    reporter = manual_reporter(tmp_path, handler)
    try:
        for _ in range(2):
            with pytest.raises(CloudError) as caught:
                reporter.report_once()
            reporter._report_error(caught.value.code, exception_type=type(caught.value).__name__)
        reporter.report_once()
        records = history(tmp_path)
        assert [event["event"] for event in records] == ["failed", "failed", "recovered"]
        assert records[-1]["consecutive_failures"] == 2
        assert records[-1]["last_success_at"]
        raw = (tmp_path / HISTORY_FILE).read_text(encoding="utf-8")
        for forbidden in ("secret-business", "http://", "T" * 43, "Authorization"):
            assert forbidden not in raw
    finally:
        assert reporter._client is not None
        reporter._client.close()


def test_history_rotation_keeps_only_two_bounded_files(tmp_path: Path) -> None:
    for count in range(1400):
        append_connection_event(tmp_path, occurred_at=1_700_000_000 + count,
                                stage="heartbeat", event="failed", code="NETWORK_TIMEOUT",
                                consecutive_failures=count + 1, first_failure_at=1_700_000_000)
    paths = list(tmp_path.glob("connection-history*"))
    assert len(paths) == 2
    assert all(path.stat().st_size <= MAX_HISTORY_BYTES for path in paths)
    assert history(tmp_path)[-1]["consecutive_failures"] == 1400
    for path in paths:
        assert all(json.loads(line) for line in path.read_text(encoding="utf-8").splitlines())


def test_history_io_failure_does_not_stop_heartbeats(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    def fail(*args: Any, **kwargs: Any) -> None:
        raise OSError("sensitive path")

    monkeypatch.setattr("autojobs_agent.cloud.reporter.append_connection_event", fail)
    reports: list[dict[str, Any]] = []
    reporter = manual_reporter(tmp_path, lambda req: successful_handler(reports, req))
    try:
        reporter._report_error("NETWORK_TIMEOUT")
        reporter.report_once()
        reporter._report_error("NETWORK_TIMEOUT")
        reporter.report_once()
        assert len(reports) == 2
        assert caplog.text.count("connection_history_write_failed") == 1
        assert "sensitive path" not in caplog.text
    finally:
        assert reporter._client is not None
        reporter._client.close()


@pytest.mark.parametrize("failure", ["client_initialization", "connecting_state_write"])
def test_transient_startup_failure_retries_without_worker_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str,
) -> None:
    saved = registration()
    saved = saved.model_copy(update={"identity": saved.identity.model_copy(
        update={"heartbeat_interval_seconds": 1})})
    CredentialStore(tmp_path).save(saved, create=True)
    reports: list[dict[str, Any]] = []
    attempts = 0

    def factory(origin: str) -> DeviceClient:
        nonlocal attempts
        attempts += 1
        if attempts == 1 and failure == "client_initialization":
            raise OSError("temporary initialization failure: secret")
        return DeviceClient(origin, transport=httpx.MockTransport(
            lambda req: successful_handler(reports, req)))

    original = DeviceReporter._publish
    writes = 0

    def publish(self: DeviceReporter, status: str, *, error_code: str | None = None) -> None:
        nonlocal writes
        writes += 1
        if writes == 1 and failure == "connecting_state_write":
            raise PermissionError("temporary antivirus lock")
        original(self, status, error_code=error_code)

    monkeypatch.setattr(DeviceReporter, "_publish", publish)
    with DeviceReporter(tmp_path, client_factory=factory) as reporter:
        wait_for(lambda: len(reports) >= 1)
        assert reporter._thread is not None and reporter._thread.is_alive()
        assert connection_state(tmp_path, worker_online=True)["status"] == "connected"
        records = history(tmp_path)
        assert records[0]["stage"] == "startup"
        assert records[0]["event"] == "failed"
        assert any(event["event"] == "recovered" for event in records)
    assert "temporary" not in (tmp_path / HISTORY_FILE).read_text(encoding="utf-8")


def test_heartbeat_projection_does_not_create_missing_state(tmp_path: Path) -> None:
    absent = tmp_path / "absent"
    assert StatusReader(absent).get_heartbeat_status() == {
        "worker_online": False, "active_run": None, "error_code": None,
    }
    assert not absent.exists()


def test_stopped_reporter_does_not_initialize_or_write_connecting(tmp_path: Path) -> None:
    def factory(origin: str) -> DeviceClient:
        pytest.fail("已停止的报告器不能创建新连接")

    reporter = DeviceReporter(tmp_path, client_factory=factory)
    reporter._registration = registration()
    reporter._stop.set()
    reporter._run()
    assert not (tmp_path / "cloud-status.json").exists()


@pytest.mark.parametrize("field", ["code", "exception_type"])
def test_history_rejects_unstructured_sensitive_text(tmp_path: Path, field: str) -> None:
    fields = {field: "https://private.example/?token=secret"}
    with pytest.raises(ValueError):
        append_connection_event(tmp_path, occurred_at=1_700_000_000,
                                stage="heartbeat", event="failed", **fields)  # type: ignore[arg-type]
    assert not (tmp_path / HISTORY_FILE).exists()
