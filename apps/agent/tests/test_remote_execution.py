from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from autojobs_protocol.artifacts import RunCommand, make_script_package, validate_package
from autojobs_protocol.parameters import TaskParameter

from autojobs_agent.cloud.errors import CloudError
from autojobs_agent.cloud.execution import RemoteExecution, authorize
from autojobs_agent.cloud.execution_client import ExecutionClient
from autojobs_agent.contracts import ProtocolError, RunRequest, TaskManifest
from autojobs_agent.journal import Journal


def command_for(package: bytes) -> RunCommand:
    return RunCommand(run_id="remote-1", task_id="task-1", version_id="version-1", operation="run",
        package_sha256=hashlib.sha256(package).hexdigest(), manifest=validate_package(package),
        python=r"C:\Python312\python.exe", timeout_seconds=30, stop_grace_seconds=1,
        queue_deadline_at=(datetime.now(UTC) + timedelta(minutes=5)).isoformat())


class FakeClient:
    def __init__(self, package: bytes) -> None:
        self.package = package
        self.requests: list[dict[str, Any]] = []
        self.failed_ack = False

    def exchange(self, method: str, path: str, token: str, **kwargs: Any) -> Any:
        if kwargs.get("binary"):
            return self.package
        payload = kwargs["payload"]
        self.requests.append(payload)
        if self.failed_ack:
            raise CloudError("NETWORK_UNAVAILABLE", "test")
        return {"accepted_sequence": payload["sequence"]}


def test_remote_retransmission_is_single_local_run(tmp_path: Path) -> None:
    package = make_script_package(b"print('ok')", "main.py")
    client = FakeClient(package)
    remote = RemoteExecution(tmp_path)
    command = command_for(package)
    remote.receive(client, "secret", command)  # type: ignore[arg-type]
    remote.receive(client, "secret", command)  # type: ignore[arg-type]
    assert len(remote.journal.list_runs()) == 1
    assert len(list((tmp_path / "versions").iterdir())) == 1
    with pytest.raises(ProtocolError, match="快照"):
        remote.receive(client, "secret", command.model_copy(update={"operation": "prepare"}))  # type: ignore[arg-type]
    assert remote.journal.get(command.run_id)["request"]["operation"] == "run"


def test_parameter_command_is_frozen_and_package_manifest_unchanged(tmp_path: Path) -> None:
    package = make_script_package(b"print('ok')", "main.py")
    command = command_for(package).model_copy(update={"parameters": [
        TaskParameter(name="input_path", kind="input_file", value=r"D:\资料\输入.csv")]})
    remote = RemoteExecution(tmp_path)
    client = FakeClient(package)
    remote.receive(client, "secret", command)  # type: ignore[arg-type]
    stored = remote.journal.get(command.run_id)["request"]
    assert stored["parameters"] == [parameter.model_dump() for parameter in command.parameters]
    assert stored["remote"]["manifest"] == validate_package(package).model_dump()
    with pytest.raises(ProtocolError, match="快照"):
        remote.receive(client, "secret", command.model_copy(update={"parameters": []}))  # type: ignore[arg-type]


def test_upgraded_agent_accepts_repeat_of_legacy_command(tmp_path: Path) -> None:
    package = make_script_package(b"print('ok')", "main.py")
    command = command_for(package)
    legacy_command = command.model_dump(exclude={"parameters"})
    remote = RemoteExecution(tmp_path)
    remote.journal.enqueue(run_id=command.run_id, task_id=command.task_id,
                           request={"remote": legacy_command}, queue_timeout_seconds=60)
    remote.receive(FakeClient(package), "secret", command)  # type: ignore[arg-type]
    assert not (tmp_path / "versions").exists()
    assert remote.journal.get(command.run_id)["request"] == {"remote": legacy_command}


def test_digest_mismatch_and_expired_command_never_enqueue(tmp_path: Path) -> None:
    package = make_script_package(b"print('ok')", "main.py")
    remote = RemoteExecution(tmp_path)
    command = command_for(package)
    remote.receive(FakeClient(b"wrong"), "secret", command)  # type: ignore[arg-type]
    assert remote.journal.get(command.run_id)["state"] == "failed"
    assert remote.journal.get(command.run_id)["error_code"] == "PACKAGE_DIGEST_MISMATCH"
    assert remote.journal.claim_next() is None
    remote.receive(FakeClient(package), "secret", command.model_copy(update={"run_id": "expired",  # type: ignore[arg-type]
        "queue_deadline_at": (datetime.now(UTC) - timedelta(seconds=1)).isoformat()}))
    assert len(remote.journal.list_runs()) == 1


def test_event_ack_loss_replays_identical_and_preserves_local_events(tmp_path: Path) -> None:
    package = make_script_package(b"print('ok')", "main.py")
    remote = RemoteExecution(tmp_path)
    client = FakeClient(package)
    remote.journal.enqueue(run_id="local", task_id="local", request={}, queue_timeout_seconds=60)
    remote.journal.request_stop("local")
    remote.receive(client, "secret", command_for(package))  # type: ignore[arg-type]
    remote.journal.request_stop("remote-1")
    client.failed_ack = True
    with pytest.raises(CloudError):
        remote._send_events(client, "secret")  # type: ignore[arg-type]
    client.failed_ack = False
    remote._send_events(client, "secret")  # type: ignore[arg-type]
    assert client.requests[0] == client.requests[1]
    assert len(remote.journal.pending_events()) == 2
    assert remote.journal.pending_events(remote_only=True) == []


@pytest.mark.parametrize("status", [401, 302, 503])
def test_client_rejects_auth_redirect_and_server_errors(status: int) -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(status, text="sensitive-server-body"))
    client = ExecutionClient("http://127.0.0.1:8000", transport=transport)
    try:
        with pytest.raises(CloudError) as error:
            client.exchange("GET", "/api/agent/commands", "test-secret")
        assert "sensitive" not in str(error.value)
        assert "test-secret" not in str(error.value)
    finally:
        client.close()


def test_journal_filter_is_backward_compatible(tmp_path: Path) -> None:
    journal = Journal(tmp_path / "journal.sqlite3")
    journal.enqueue(run_id="old", task_id="task", request={"remote": None}, queue_timeout_seconds=60)
    assert len(journal.pending_events()) == 1
    assert journal.pending_events(remote_only=True) == []


@pytest.mark.parametrize("authorized,stopping,offset", [(False, False, 30), (True, True, 30), (True, False, -1)])
def test_start_requires_fresh_authorization(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                           authorized: bool, stopping: bool, offset: int) -> None:
    package = make_script_package(b"print('ok')", "main.py")
    command = command_for(package)
    request = RunRequest(run_id=command.run_id, task_root=str(tmp_path), remote=command,
        manifest=TaskManifest(task_id=command.task_id, python=command.python,
                              entrypoint="main.py", queue_timeout_seconds=30))
    registration = SimpleNamespace(server_url="http://127.0.0.1:8000", ca_pem=None,
                                   identity=SimpleNamespace(device_token="test"))
    class Store:
        def __init__(self, path: Path) -> None:
            pass
        def load(self) -> Any:
            return registration
    class Client:
        closed = False
        def __init__(self, origin: str) -> None:
            pass
        def exchange(self, *args: Any, **kwargs: Any) -> Any:
            return {"authorized": authorized, "stop_requested": stopping,
                    "expires_at": (datetime.now(UTC) + timedelta(seconds=offset)).isoformat()}
        def close(self) -> None:
            Client.closed = True
    monkeypatch.setattr("autojobs_agent.cloud.execution.CredentialStore", Store)
    monkeypatch.setattr("autojobs_agent.cloud.execution.ExecutionClient", Client)
    with pytest.raises(ProtocolError):
        authorize(tmp_path, request)
    assert Client.closed
