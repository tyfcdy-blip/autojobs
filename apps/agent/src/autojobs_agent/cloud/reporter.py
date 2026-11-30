"""独立心跳线程；任何网络故障不改变本机运行账本或进程监督。"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path
from types import TracebackType
from typing import Any, Literal

from autojobs_protocol.models import MAX_SEQUENCE, ActiveRun, Heartbeat
from pydantic import ValidationError

from autojobs_agent.cloud.client import DeviceClient, machine_info
from autojobs_agent.cloud.connection_history import append_connection_event
from autojobs_agent.cloud.credentials import CredentialStore, Registration
from autojobs_agent.cloud.errors import CloudError
from autojobs_agent.cloud.state import STATUS_FILE, ConnectionState
from autojobs_agent.contracts import ProtocolError
from autojobs_agent.runtime import atomic_json
from autojobs_agent.status import StatusReader


class DeviceReporter:
    def __init__(self, state_dir: Path, *,
                 client_factory: Callable[..., DeviceClient] = DeviceClient) -> None:
        self.state_dir = state_dir
        self.store = CredentialStore(state_dir)
        self._client_factory = client_factory
        self._client: DeviceClient | None = None
        self._registration: Registration | None = None
        self._pending: Heartbeat | None = None
        self._synced = False
        self._revoked = False
        self._stop = threading.Event()
        self._state_lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._last_success_at: float | None = None
        self._interval = 15.0
        self._health: ConnectionState | None = None
        self._failures = 0
        self._first_failure_at: float | None = None
        self._snapshot_failures = 0
        self._snapshot_first_failure_at: float | None = None
        self._history_error_logged = False

    def _record(
        self, event: Literal["failed", "recovered", "connected", "stopped"], *,
        stage: Literal["startup", "heartbeat", "local_snapshot"] = "heartbeat",
        code: str | None = None, exception_type: str | None = None,
    ) -> None:
        local = stage == "local_snapshot"
        try:
            append_connection_event(
                self.state_dir, occurred_at=time.time(), stage=stage, event=event, code=code,
                exception_type=exception_type,
                consecutive_failures=self._snapshot_failures if local else self._failures,
                first_failure_at=self._snapshot_first_failure_at if local else self._first_failure_at,
                last_success_at=self._last_success_at,
            )
            self._history_error_logged = False
        except (OSError, ProtocolError, ValueError):
            # 诊断介质失败不能再阻断心跳；固定告警只写一次，不输出原始异常或路径。
            if not self._history_error_logged:
                logging.getLogger(__name__).warning("connection_history_write_failed")
                self._history_error_logged = True

    def _publish(self, status: str, *, error_code: str | None = None) -> None:
        registration = self._registration
        self._health = ConnectionState.model_validate({
            "status": status,
            "device_id": registration.identity.device_id if registration else None,
            "device_name": registration.identity.device_name if registration else None,
            "server_url": registration.server_url if registration else None,
            "last_success_at": self._last_success_at,
            "updated_at": time.time(),
            "offline_after_seconds": registration.identity.offline_after_seconds if registration else 60,
            "error_code": error_code,
        })
        atomic_json(self.state_dir / STATUS_FILE, self._health.model_dump())

    def _report_error(
        self, code: str, *, exception_type: str | None = None,
        stage: Literal["startup", "heartbeat"] = "heartbeat",
    ) -> None:
        with self._state_lock:
            if self._stop.is_set():
                return
            if code == "DEVICE_UNAUTHORIZED":
                self._revoked = True
            self._failures += 1
            if self._first_failure_at is None:
                self._first_failure_at = time.time()
            self._record("failed", stage=stage, code=code, exception_type=exception_type)
            # 发送失败时无法知道服务端是否已接收；恢复后先核对序号，再采集当前状态。
            # 不能把断网前的空闲快照作为新心跳补发，否则会暂时掩盖本机正在运行的任务。
            self._synced = False
            self._pending = None
            status = "revoked" if self._revoked else (
                "error" if code.startswith(("CREDENTIAL", "LOCAL", "SEQUENCE")) else "offline")
            try:
                self._publish(status, error_code=code)
            except (OSError, ProtocolError, ValidationError):
                # 状态文件也可能遇到磁盘故障。旧状态有期限，不能据此中止任务。
                # 内存中保留失败状态，下一轮继续尝试持久化。
                self._health = ConnectionState(status="error", updated_at=time.time(),
                                               error_code="CONNECTION_STATE_WRITE_FAILED")

    def __enter__(self) -> DeviceReporter:
        try:
            if not self.store.exists():
                return self
            self._registration = self.store.load()
            self._interval = float(self._registration.identity.heartbeat_interval_seconds)
            self._thread = threading.Thread(target=self._run, name="autojobs-device-reporter", daemon=True)
            self._thread.start()
        except CloudError as exc:
            self._report_error(exc.code, exception_type=type(exc).__name__, stage="startup")
        except Exception as error:
            self._report_error("LOCAL_REPORTER_START_FAILED", exception_type=type(error).__name__,
                               stage="startup")
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None,
                 traceback: TracebackType | None) -> None:
        # 不等待网络 I/O；关闭标志与状态写共用锁，迟到响应不能覆盖离线/撤销状态。
        with self._state_lock:
            self._stop.set()
            if self._registration is not None and not self._revoked:
                self._record("stopped")
                try:
                    self._publish("offline")
                except (OSError, ProtocolError, ValidationError):
                    self._health = ConnectionState(status="error", updated_at=time.time(),
                                                   error_code="CONNECTION_STATE_WRITE_FAILED")
        if self._thread is not None and self._thread.ident is not None:
            self._thread.join(timeout=0.25)

    def _run(self) -> None:
        try:
            assert self._registration is not None
            registration = self._registration
            while not self._stop.is_set() and not self._revoked:
                stage: Literal["startup", "heartbeat"] = "startup" if self._client is None else "heartbeat"
                try:
                    if self._client is None:
                        # 状态写入或客户端构造的暂时失败也需重试，不能使后台线程永久退出。
                        with self._state_lock:
                            if self._stop.is_set():
                                return
                            self._publish("connecting")
                        self._client = (
                            self._client_factory(registration.server_url) if registration.ca_pem is None
                            else self._client_factory(registration.server_url, ca_pem=registration.ca_pem)
                        )
                    self.report_once()
                except CloudError as exc:
                    self._report_error(exc.code, exception_type=type(exc).__name__, stage=stage)
                except Exception as error:
                    self._report_error("LOCAL_REPORT_FAILED", exception_type=type(error).__name__,
                                       stage=stage)
                if not self._revoked:
                    self._stop.wait(self._interval)
        except Exception as error:
            self._report_error("LOCAL_REPORTER_FAILED", exception_type=type(error).__name__)
        finally:
            if self._client is not None:
                self._client.close()

    def report_once(self) -> None:
        """单轮最多一次身份查询和一次心跳；失败后以新序号发送当前快照。"""
        registration, client = self._registration, self._client
        if registration is None or client is None or self._stop.is_set() or self._revoked:
            return
        if not self._synced:
            identity = client.identity(registration.identity.device_token)
            if identity.device_id != registration.identity.device_id:
                raise CloudError("DEVICE_UNAUTHORIZED", "中台返回了不同设备身份，已停止上报。")
            with self._state_lock:
                if self._stop.is_set():
                    return
                details = registration.identity.model_copy(update={
                    "device_name": identity.device_name,
                    "heartbeat_interval_seconds": identity.heartbeat_interval_seconds,
                    "offline_after_seconds": identity.offline_after_seconds,
                })
                registration = registration.model_copy(update={
                    "sequence": max(registration.sequence, identity.last_sequence), "identity": details,
                })
                self.store.save(registration)
                self._registration = registration
                self._interval = float(identity.heartbeat_interval_seconds)
                self._synced = True
        if self._pending is None:
            snapshot = StatusReader(self.state_dir).get_heartbeat_status()
            active: dict[str, Any] | None = snapshot["active_run"]
            with self._state_lock:
                if self._stop.is_set():
                    return
                if snapshot["error_code"]:
                    self._snapshot_failures += 1
                    if self._snapshot_first_failure_at is None:
                        self._snapshot_first_failure_at = time.time()
                    self._record("failed", stage="local_snapshot", code=snapshot["error_code"])
                elif self._snapshot_failures:
                    self._record("recovered", stage="local_snapshot")
                    self._snapshot_failures = 0
                    self._snapshot_first_failure_at = None
                if registration.sequence >= MAX_SEQUENCE:
                    raise CloudError("SEQUENCE_EXHAUSTED", "设备序号已达到上限，需要管理员核实。")
                heartbeat = Heartbeat(
                    protocol_version="0.1", sequence=registration.sequence + 1,
                    worker_online=snapshot["worker_online"],
                    active_run=ActiveRun.model_validate({key: active[key] for key in ("run_id", "task_id", "state")}) if active else None,
                    machine=machine_info(),
                )
                registration = registration.model_copy(update={"sequence": heartbeat.sequence})
                # 必须先落盘再发；磁盘失败不能产生未登记的新序号。
                self.store.save(registration)
                self._registration = registration
                self._pending = heartbeat
        receipt = client.heartbeat(registration.identity.device_token, self._pending)
        with self._state_lock:
            if self._stop.is_set():
                return
            self._pending = None
            first_success = self._last_success_at is None
            self._last_success_at = time.time()
            self._interval = float(receipt.heartbeat_interval_seconds)
            self._publish("connected", error_code="LOCAL_STATUS_UNAVAILABLE" if self._snapshot_failures else None)
            if self._failures or first_success:
                self._record("recovered" if self._failures else "connected")
            self._failures = 0
            self._first_failure_at = None
