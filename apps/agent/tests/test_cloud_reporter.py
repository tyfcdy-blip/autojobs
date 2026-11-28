from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import httpx
import pytest
from test_cloud_credentials import registration
from test_runtime import submit, wait_for

from autojobs_agent.cloud.client import DeviceClient
from autojobs_agent.cloud.credentials import CredentialStore
from autojobs_agent.cloud.errors import CloudError
from autojobs_agent.cloud.reporter import DeviceReporter
from autojobs_agent.cloud.state import STATUS_FILE, connection_state
from autojobs_agent.runtime import Worker
from autojobs_agent.status import StatusReader
from autojobs_agent.windows.mutex import AgentAlreadyRunning, MachineMutex

pytestmark = pytest.mark.windows


def identity(last_sequence: int = 0) -> dict[str, object]:
    saved = registration()
    return {"device_id": saved.identity.device_id, "device_name": saved.identity.device_name,
            "last_sequence": last_sequence, "heartbeat_interval_seconds": 1, "offline_after_seconds": 60}


def receipt(sequence: int) -> httpx.Response:
    return httpx.Response(200, json={"accepted_sequence": sequence,
                                   "received_at": "2026-11-20T00:00:00Z", "heartbeat_interval_seconds": 1})


def manual_reporter(state: Path, handler: object) -> DeviceReporter:
    saved = registration()
    store = CredentialStore(state)
    store.save(saved, create=True)
    reporter = DeviceReporter(state)
    reporter._registration = saved
    reporter._client = DeviceClient(saved.server_url, transport=httpx.MockTransport(handler))  # type: ignore[arg-type]
    return reporter


def test_startup_sync_persist_before_send_and_lost_ack_resync(tmp_path: Path) -> None:
    attempts: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/self"):
            return httpx.Response(200, json=identity(9 if not attempts else 10))
        attempts.append(request.content)
        assert CredentialStore(tmp_path).load().sequence == 9 + len(attempts)
        if len(attempts) == 1:
            raise httpx.ReadTimeout("ACK lost", request=request)
        return receipt(11)

    reporter = manual_reporter(tmp_path, handler)
    try:
        with pytest.raises(CloudError, match="超时") as caught:
            reporter.report_once()
        reporter._report_error(caught.value.code)
        reporter.report_once()
        assert [json.loads(payload)["sequence"] for payload in attempts] == [10, 11]
        assert connection_state(tmp_path, worker_online=True)["status"] == "connected"
        assert "T" * 43 not in (tmp_path / STATUS_FILE).read_text(encoding="utf-8")
        assert not (tmp_path / "journal.sqlite3").exists()
    finally:
        assert reporter._client is not None
        reporter._client.close()


@pytest.mark.parametrize("server_received", [False, True])
def test_reconnect_samples_new_activity_instead_of_sending_stale_idle(
    tmp_path: Path, server_received: bool,
) -> None:
    from autojobs_agent.journal import Journal

    attempts: list[dict[str, object]] = []
    queries: list[str] = []
    journal = Journal(tmp_path / "journal.sqlite3")

    def handler(request: httpx.Request) -> httpx.Response:
        queries.append(request.url.path)
        if request.url.path.endswith("/self"):
            return httpx.Response(200, json=identity(1 if server_received and attempts else 0))
        attempts.append(json.loads(request.content))
        if len(attempts) == 1:
            raise httpx.ReadTimeout("ACK lost or request not received", request=request)
        return receipt(2)

    reporter = manual_reporter(tmp_path, handler)
    try:
        with pytest.raises(CloudError) as caught:
            reporter.report_once()
        reporter._report_error(caught.value.code)
        # 真实账本在断网期间出现活动，不替换 StatusReader 或序号存储。
        journal.enqueue(run_id="offline-run", task_id="offline-task", request={}, queue_timeout_seconds=60)
        journal.claim_next()
        reporter.report_once()
        assert queries == ["/api/agent/self", "/api/agent/heartbeat"] * 2
        assert attempts[0]["active_run"] is None
        assert attempts[1]["active_run"] == {
            "run_id": "offline-run", "task_id": "offline-task", "state": "starting",
        }
        assert [report["sequence"] for report in attempts] == [1, 2]
        assert CredentialStore(tmp_path).load().sequence == 2
    finally:
        assert reporter._client is not None
        reporter._client.close()


def test_disk_failure_does_not_send_unpersisted_heartbeat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return httpx.Response(200, json=identity())

    reporter = manual_reporter(tmp_path, handler)

    def fail(*args: object, **kwargs: object) -> None:
        raise CloudError("CREDENTIAL_WRITE_FAILED", "磁盘写入失败")

    monkeypatch.setattr(reporter.store, "save", fail)
    try:
        with pytest.raises(CloudError):
            reporter.report_once()
        assert paths == ["/api/agent/self"]
        assert CredentialStore(tmp_path).load().sequence == 0
    finally:
        assert reporter._client is not None
        reporter._client.close()


def test_revocation_ends_background_reports_and_is_visible(tmp_path: Path) -> None:
    CredentialStore(tmp_path).save(registration(), create=True)
    attempts = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(request.url.path)
        return httpx.Response(401)

    with DeviceReporter(tmp_path, client_factory=lambda origin: DeviceClient(origin, transport=httpx.MockTransport(handler))) as reporter:
        wait_for(lambda: reporter._revoked)
        assert reporter._thread is not None
        reporter._thread.join(timeout=2)
        assert not reporter._thread.is_alive()
        assert attempts == ["/api/agent/self"]
        assert StatusReader(tmp_path).get_status()["cloud"]["status"] == "revoked"
    assert StatusReader(tmp_path).get_status()["cloud"]["status"] == "revoked"


def test_failed_machine_lock_never_constructs_network_context(tmp_path: Path) -> None:
    called = []

    def background() -> DeviceReporter:
        called.append(True)
        return DeviceReporter(tmp_path)

    with MachineMutex():
        with pytest.raises(AgentAlreadyRunning):
            Worker(tmp_path).serve(once=True, background=background)
    assert called == []
    assert not (tmp_path / STATUS_FILE).exists()


@pytest.mark.integration
def test_network_block_does_not_delay_local_timeout_or_change_outbox(tmp_path: Path) -> None:
    state, journal = submit(tmp_path, "import time\ntime.sleep(30)\n", timeout=0.25)
    CredentialStore(state).save(registration(), create=True)
    entered, release = threading.Event(), threading.Event()

    def handler(request: httpx.Request) -> httpx.Response:
        entered.set()
        assert release.wait(timeout=10)
        raise httpx.ConnectTimeout("isolated network failure", request=request)

    reporter = DeviceReporter(state, client_factory=lambda origin: DeviceClient(origin, transport=httpx.MockTransport(handler)))
    started = time.monotonic()
    try:
        Worker(state, poll_seconds=0.02).serve(once=True, background=lambda: reporter)
        assert entered.is_set()
        assert journal.get("run-1")["state"] == "timed_out"
        assert [event["state"] for event in journal.pending_events()] == [
            "queued", "starting", "running", "stopping", "timed_out",
        ]
        assert time.monotonic() - started < 5
        assert StatusReader(state).get_status()["cloud"]["status"] == "offline"
    finally:
        release.set()
        assert reporter._thread is not None
        reporter._thread.join(timeout=5)
        assert not reporter._thread.is_alive()
    assert StatusReader(state).get_status()["cloud"]["status"] == "offline"


def test_conflict_resyncs_and_retries_with_server_maximum(tmp_path: Path) -> None:
    queries, sent = [], []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/self"):
            queries.append(True)
            return httpx.Response(200, json=identity(0 if len(queries) == 1 else 20))
        heartbeat = json.loads(request.content)
        sent.append(heartbeat["sequence"])
        return httpx.Response(409) if len(sent) == 1 else receipt(21)

    reporter = manual_reporter(tmp_path, handler)
    try:
        with pytest.raises(CloudError) as caught:
            reporter.report_once()
        reporter._report_error(caught.value.code)
        reporter.report_once()
        assert sent == [1, 21]
        assert CredentialStore(tmp_path).load().sequence == 21
    finally:
        assert reporter._client is not None
        reporter._client.close()


def test_stale_and_damaged_connection_state_never_claims_connected(tmp_path: Path) -> None:
    CredentialStore(tmp_path).save(registration(), create=True)
    assert connection_state(tmp_path, worker_online=False)["status"] == "paired"
    (tmp_path / STATUS_FILE).write_text('{"status":"connected","updated_at":0}', encoding="utf-8")
    assert connection_state(tmp_path, worker_online=True)["status"] == "offline"
    (tmp_path / STATUS_FILE).write_text("invalid", encoding="utf-8")
    assert connection_state(tmp_path, worker_online=True)["status"] == "error"


def test_thread_start_failure_does_not_escape_worker_background(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    CredentialStore(tmp_path).save(registration(), create=True)

    def failed_start(thread: threading.Thread) -> None:
        raise RuntimeError("test thread creation failure")

    monkeypatch.setattr(threading.Thread, "start", failed_start)
    with DeviceReporter(tmp_path):
        status = connection_state(tmp_path, worker_online=True)
        assert status["status"] == "error"
        assert status["error_code"] == "LOCAL_REPORTER_START_FAILED"


def test_corrupt_credentials_keep_local_execution_available(tmp_path: Path) -> None:
    CredentialStore(tmp_path).path.write_bytes(b"corrupt protected identity")
    with DeviceReporter(tmp_path) as reporter:
        assert reporter._thread is None
        status = connection_state(tmp_path, worker_online=True)
        assert status["status"] == "error"
        assert status["error_code"] == "CREDENTIAL_READ_FAILED"


def test_stale_response_does_not_overwrite_shutdown_state(tmp_path: Path) -> None:
    CredentialStore(tmp_path).save(registration(), create=True)
    entered, release = threading.Event(), threading.Event()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/self"):
            return httpx.Response(200, json=identity())
        entered.set()
        assert release.wait(timeout=5)
        return receipt(1)

    reporter = DeviceReporter(tmp_path, client_factory=lambda origin: DeviceClient(origin, transport=httpx.MockTransport(handler)))
    try:
        with reporter:
            assert entered.wait(timeout=5)
        assert connection_state(tmp_path, worker_online=True)["status"] == "offline"
    finally:
        release.set()
        assert reporter._thread is not None
        reporter._thread.join(timeout=5)
    assert connection_state(tmp_path, worker_online=True)["status"] == "offline"
