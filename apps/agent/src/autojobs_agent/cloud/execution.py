"""持久化命令与结果补传；业务进程仍由唯一 Worker 串行执行。"""

from __future__ import annotations

import hashlib
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from types import TracebackType

from autojobs_protocol.artifacts import PackageError, RunCommand, extract_package

from autojobs_agent.cloud.credentials import CredentialStore
from autojobs_agent.cloud.errors import CloudError
from autojobs_agent.cloud.execution_client import ExecutionClient
from autojobs_agent.contracts import (
    ProtocolError,
    RunRequest,
    TaskManifest,
    read_json_file,
    require_plain_path,
)
from autojobs_agent.journal import TERMINAL, Journal, NotFound
from autojobs_agent.runtime import atomic_json, run_directory


def deadline(value: str) -> float:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ProtocolError("INVALID_DEADLINE", "云端截止时间必须包含时区。")
    return parsed.timestamp()


def authorize(state_dir: Path, request: RunRequest) -> None:
    if request.remote is None:
        return
    identity = CredentialStore(state_dir).load()
    client = (ExecutionClient(identity.server_url) if identity.ca_pem is None
              else ExecutionClient(identity.server_url, ca_pem=identity.ca_pem))
    try:
        response = client.exchange("POST", f"/api/agent/runs/{request.run_id}/authorize",
                                   identity.identity.device_token, payload={})
        if (not isinstance(response, dict) or response.get("authorized") is not True
                or response.get("stop_requested") is not False):
            raise ProtocolError("START_DENIED", "本轮启动未获授权，未启动业务进程。")
        expiry = deadline(response["expires_at"])
        if expiry <= time.time() or time.time() >= deadline(request.remote.queue_deadline_at):
            raise ProtocolError("START_EXPIRED", "启动凭据已过期，本轮未启动。")
    finally:
        client.close()


class RemoteExecution:
    def __init__(self, state_dir: Path) -> None:
        self.state_dir = state_dir
        self.journal = Journal(state_dir / "journal.sqlite3")
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._client: ExecutionClient | None = None

    def __enter__(self) -> RemoteExecution:
        if CredentialStore(self.state_dir).exists():
            self._thread = threading.Thread(target=self._loop, daemon=True, name="autojobs-commands")
            self._thread.start()
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None,
                 traceback: TracebackType | None) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=0.25)

    def _loop(self) -> None:
        try:
            registration = CredentialStore(self.state_dir).load()
            self._client = (ExecutionClient(registration.server_url) if registration.ca_pem is None
                            else ExecutionClient(registration.server_url, ca_pem=registration.ca_pem))
            while not self._stop.is_set():
                try:
                    self.poll(self._client, registration.identity.device_token)
                    atomic_json(self.state_dir / "execution-connection.json", {
                        "connected": True, "checked_at": time.time(), "error_code": None,
                    })
                except Exception as exc:
                    code = exc.code if isinstance(exc, (CloudError, ProtocolError)) else type(exc).__name__
                    try:
                        atomic_json(self.state_dir / "execution-connection.json", {
                            "connected": False, "checked_at": time.time(), "error_code": code,
                        })
                    except (OSError, ProtocolError):
                        # 本机记录失败时停止接单，避免无法留证仍继续执行。
                        return
                    if code == "DEVICE_UNAUTHORIZED":
                        return
                self._stop.wait(3)
        finally:
            if self._client:
                self._client.close()

    def poll(self, client: ExecutionClient, token: str) -> None:
        active = self.journal.active_run()
        if active and active["request"].get("remote"):
            response = client.exchange("GET", f"/api/agent/runs/{active['run_id']}", token)
            if response.get("stop_requested") is True:
                self.journal.request_stop(active["run_id"])
        self._send_events(client, token)
        if self._stop.is_set() or self.journal.active_run() is not None:
            return
        command = client.command(token)
        if command is not None and not self._stop.is_set():
            self.receive(client, token, command)

    def receive(self, client: ExecutionClient, token: str, command: RunCommand) -> None:
        try:
            previous = self.journal.get(command.run_id)
            saved_command = previous["request"].get("remote")
            # 0.2 账本不含 parameters，按新模型默认值比较，升级后重领不误判冲突。
            if saved_command is None or RunCommand.model_validate(saved_command) != command:
                raise ProtocolError("COMMAND_CONFLICT", "相同运行标识的执行快照已改变，拒绝覆盖本地记录。")
            return  # 本地唯一 run_id 保留到终态；重复领取永远不重新入队。
        except NotFound:
            pass
        remaining = deadline(command.queue_deadline_at) - time.time()
        if remaining <= 0:
            return
        payload = client.exchange("GET", f"/api/agent/packages/{command.version_id}", token, binary=True)
        versions = require_plain_path(self.state_dir / "versions")
        versions.mkdir(exist_ok=True)
        # 每次接收用独立 staging；不覆盖其他运行曾使用的目录。
        directory = versions / f"{command.package_sha256}-{uuid.uuid4().hex}"
        request = RunRequest(run_id=command.run_id, task_root=str(directory),
                             operation=command.operation, remote=command,
                             parameters=command.parameters,
                             manifest=TaskManifest(task_id=command.task_id, python=command.python,
                                 queue_timeout_seconds=max(0.001, deadline(command.queue_deadline_at) - time.time()),
                                 timeout_seconds=command.timeout_seconds,
                                 stop_grace_seconds=command.stop_grace_seconds,
                                 **command.manifest.model_dump()))
        rejection: tuple[str, str] | None = None
        try:
            if hashlib.sha256(payload).hexdigest() != command.package_sha256:
                raise ProtocolError("PACKAGE_DIGEST_MISMATCH", "下载包摘要不匹配，拒绝分发。")
            manifest = extract_package(payload, directory)
            if manifest != command.manifest:
                raise ProtocolError("PACKAGE_MANIFEST_MISMATCH", "下载包与指令声明不一致。")
        except (PackageError, ProtocolError) as error:
            rejection = (error.code if isinstance(error, ProtocolError) else "INVALID_PACKAGE", str(error))
        except OSError:
            rejection = ("PACKAGE_WRITE_FAILED", "任务包无法写入本地目录，本轮未启动。")
        if self._stop.is_set():
            return
        self.journal.enqueue(run_id=request.run_id, task_id=request.manifest.task_id,
                             request=request.model_dump(), queue_timeout_seconds=request.manifest.queue_timeout_seconds,
                             rejection=rejection)

    def _send_events(self, client: ExecutionClient, token: str) -> None:
        for event in self.journal.pending_events(limit=50, remote_only=True):
            if self._stop.is_set():
                return
            record = event["payload"]
            directory = run_directory(self.state_dir, event["run_id"])
            payload_path = directory / f"event-{event['event_id']}.json"
            if record["state"] in TERMINAL:
                directory.mkdir(parents=True, exist_ok=True)
            # 日志仅在终态冻结后读取，重试采用同一正文，避免同序号内容发生变化。
            logs = ""
            if record["state"] in TERMINAL:
                for filename in ("stdout.log", "stderr.log"):
                    path = require_plain_path(directory / filename)
                    if path.is_file():
                        with path.open("rb") as source:
                            source.seek(max(0, path.stat().st_size - 16000))
                            logs += f"\n[{filename}]\n" + source.read(16000).decode("utf-8", errors="replace")
            event_payload = {"sequence": event["event_id"], "state": record["state"],
                "detail": {key: record[key] for key in ("message", "error_code", "exit_code", "result", "started_at", "finished_at")},
                "logs": logs[-32768:]}
            event_payload["detail"]["process_exited"] = record["state"] in TERMINAL
            # 保持正文序列稳定，无需将凭据或HTTP响应写盘。
            if payload_path.exists():
                event_payload = read_json_file(payload_path, limit=1200000)
            elif record["state"] in TERMINAL:
                atomic_json(payload_path, event_payload)
            response = client.exchange("POST", f"/api/agent/runs/{event['run_id']}/events", token,
                                       payload=event_payload)
            if response.get("accepted_sequence") != event["event_id"]:
                raise CloudError("INVALID_ACK", "运行事件确认序号不一致。")
            self.journal.ack_events([event["event_id"]])
