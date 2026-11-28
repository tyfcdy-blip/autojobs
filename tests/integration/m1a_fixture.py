"""M1A 浏览器测试的真实进程夹具；只允许本机数据库和独立临时 schema。"""

from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Callable
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from autojobs.migration import upgrade
from autojobs.persistence.database import Database
from autojobs.services.auth import create_admin
from autojobs.settings import Settings
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]
ORIGIN = "http://127.0.0.1:8000"
AGENT_PYTHON = ROOT / "apps/agent/.venv/Scripts/python.exe"


class LiveFixture:
    def __init__(
        self, stack: ExitStack,
        settings_overrides: Callable[[Path], dict[str, str]] | None = None,
    ) -> None:
        if sys.platform != "win32" or not AGENT_PYTHON.is_file():
            raise RuntimeError("此链路需要已安装依赖的 Windows 执行端")
        config_path = Path(os.environ.get(
            "AUTOJOBS_E2E_DATABASE_CONFIG", ROOT / "data/tmp/m1a-database-config.json"))
        database_url = json.loads(config_path.read_text(encoding="utf-8"))["url"]
        parsed = make_url(database_url)
        if (parsed.host not in {"127.0.0.1", "localhost", "::1"}
                or parsed.database != "autojobs_dev" or parsed.port != 54329):
            raise RuntimeError("联调夹具只允许本仓库54329端口的本机开发数据库")
        self.directory = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="autojobs-e2e-")))
        self._stack = stack
        self._worker_number = 0
        self.state = self.directory / "agent-state"
        self.schema = "autojobs_e2e_" + uuid.uuid4().hex
        engine = create_engine(database_url, hide_parameters=True)
        stack.callback(engine.dispose)
        with engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{self.schema}"'))

        def remove_schema() -> None:
            with engine.begin() as connection:
                connection.execute(text(f'DROP SCHEMA "{self.schema}" CASCADE'))

        stack.callback(remove_schema)
        extra_settings = settings_overrides(self.directory) if settings_overrides else {}
        settings = Settings(database_url=database_url, database_schema=self.schema,
                            secure_cookies=False, heartbeat_interval_seconds=1,
                            offline_after_seconds=4, **extra_settings)
        self.settings = settings
        upgrade(settings)
        self.username = "e2e_admin"
        self.password = secrets.token_urlsafe(24)
        database = Database(settings)
        try:
            with database.sessions() as session:
                create_admin(session, self.username, self.password, datetime.now(UTC))
                create_admin(session, "e2e_maintainer", secrets.token_urlsafe(24), datetime.now(UTC))
        finally:
            database.close()
        self.environment = {
            **os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
            "AUTOJOBS_DATABASE_URL": database_url, "AUTOJOBS_DATABASE_SCHEMA": self.schema,
            "AUTOJOBS_SECURE_COOKIES": "false", "AUTOJOBS_HEARTBEAT_INTERVAL_SECONDS": "1",
            "AUTOJOBS_OFFLINE_AFTER_SECONDS": "4",
            "AUTOJOBS_ALLOWED_ORIGINS": '["http://127.0.0.1:5173"]',
        }
        self.environment.update({
            f"AUTOJOBS_{key.upper()}": value for key, value in extra_settings.items()
        })
        self.server: subprocess.Popen[bytes] | None = None
        self.worker: subprocess.Popen[bytes] | None = None
        self.server_log = stack.enter_context((self.directory / "server.log").open("wb"))
        self.worker_log = None
        self.worker_log_path: Path | None = None
        stack.callback(self.close)
        self.start_server()

    def start_server(self) -> None:
        if self.server is not None:
            raise RuntimeError("服务已经启动")
        # 不能意外复用开发者原有服务。
        with httpx.Client(timeout=1, trust_env=False) as client:
            try:
                client.get(ORIGIN + "/api/auth/session")
            except httpx.TransportError:
                pass
            else:
                raise RuntimeError("8000 端口已有服务，未接管或终止它")
        self.server = subprocess.Popen(
            [sys.executable, "-m", "autojobs.cli", "serve", "--port", "8000"],
            cwd=ROOT, env=self.environment, stdout=self.server_log, stderr=subprocess.STDOUT,
        )
        deadline = time.monotonic() + 20
        with httpx.Client(timeout=1, trust_env=False) as client:
            while time.monotonic() < deadline:
                if self.server.poll() is not None:
                    raise RuntimeError("联调 API 启动失败")
                try:
                    if client.get(ORIGIN + "/api/auth/session").status_code == 401:
                        return
                except httpx.TransportError:
                    pass
                time.sleep(0.1)
        raise RuntimeError("联调 API 启动超时")

    @staticmethod
    def stop_process(process: subprocess.Popen[bytes] | None) -> None:
        if process is not None and process.poll() is None:
            # Windows venv 的 Popen.pid 是 launcher；必须终止本夹具拥有的完整子树。
            try:
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               check=True, capture_output=True, timeout=15)
            except subprocess.CalledProcessError:
                if process.poll() is None:
                    raise
            process.wait(timeout=15)

    def close(self) -> None:
        try:
            self.stop_process(self.worker)
        finally:
            self.stop_process(self.server)

    def probe(self, request: dict[str, Any]) -> dict[str, Any]:
        process = subprocess.run(
            [str(AGENT_PYTHON), str(ROOT / "tests/integration/agent_probe.py")],
            input=json.dumps({**request, "state_dir": str(self.state)}), text=True,
            encoding="utf-8", capture_output=True, env=self.environment, timeout=25,
        )
        if process.returncode:
            diagnostic = re.sub(r"[A-Za-z0-9_-]{32,}", "[redacted]", process.stderr)
            diagnostic = diagnostic.replace(self.password, "[redacted]")
            (ROOT / "data/tmp/m1a-probe-error.txt").write_text(diagnostic, encoding="utf-8")
            raise RuntimeError("真实执行端探测失败；未输出可能含秘密的子进程输入/异常")
        return json.loads(process.stdout)

    def command(self, request: dict[str, Any]) -> dict[str, Any]:
        operation = request["command"]
        if operation == "pair":
            return self.probe({**request, "origin": ORIGIN})
        if operation == "worker_start":
            if self.worker is not None and self.worker.poll() is None:
                raise RuntimeError("worker 已启动")
            self._worker_number += 1
            self.worker_log_path = self.directory / f"worker-{self._worker_number}.log"
            self.worker_log = self._stack.enter_context(self.worker_log_path.open("wb"))
            self.worker = subprocess.Popen(
                [str(AGENT_PYTHON), "-m", "autojobs_agent.cli", "--state-dir",
                 str(self.state), "serve"], cwd=ROOT, env=self.environment,
                stdin=subprocess.DEVNULL, stdout=self.worker_log, stderr=subprocess.STDOUT,
            )
        elif operation == "worker_stop":
            self.stop_process(self.worker)
            self.worker = None
        elif operation == "server_stop":
            self.stop_process(self.server)
            self.server = None
        elif operation == "server_start":
            self.start_server()
        elif operation == "status":
            return {**self.probe(request),
                    "worker_process_exit_code": self.worker.poll() if self.worker else None}
        elif operation == "diagnostics":
            if self.worker_log is None or self.worker_log_path is None:
                return {"worker_exit": None, "processes": []}
            self.worker_log.flush()
            contents = self.worker_log_path.read_text(encoding="utf-8", errors="replace")
            contents = re.sub(r"[A-Za-z0-9_-]{32,}", "[redacted]", contents)
            contents = contents.replace(self.password, "[redacted]")
            (ROOT / "data/tmp/m1a-e2e-worker-failure.log").write_text(contents, encoding="utf-8")
            processes = self.probe({"command": "processes", "pid": self.worker.pid}) if self.worker else {}
            return {**processes, "worker_exit": self.worker.poll() if self.worker else None}
        elif operation == "submit":
            folder = self.directory / ("task-" + uuid.uuid4().hex)
            folder.mkdir()
            (folder / "task.py").write_text(
                "import time\nfrom autojobs_agent.script_sdk import write_result\n"
                "time.sleep(12)\nwrite_result('success', '真实联调任务完成')\n", encoding="utf-8")
            manifest = folder / "task.json"
            manifest.write_text(json.dumps({
                "protocol_version": "0.1", "task_id": "e2e-isolated-task",
                "python": str(AGENT_PYTHON), "entrypoint": "task.py",
                "queue_timeout_seconds": 60, "timeout_seconds": 30, "stop_grace_seconds": 1,
            }), encoding="utf-8")
            process = subprocess.run(
                [str(AGENT_PYTHON), "-m", "autojobs_agent.cli", "--state-dir", str(self.state),
                 "submit", str(manifest)], env=self.environment, capture_output=True,
                text=True, encoding="utf-8", timeout=15,
            )
            if process.returncode:
                raise RuntimeError("本地联调任务提交失败")
            return json.loads(process.stdout)
        else:
            raise ValueError("未知联调指令")
        return {"ok": True}


def main() -> None:
    with ExitStack() as stack:
        fixture = LiveFixture(stack)
        print(json.dumps({"ready": True, "username": fixture.username,
                          "password": fixture.password}), flush=True)
        for line in sys.stdin:
            request = json.loads(line)
            if request["command"] == "shutdown":
                break
            try:
                result = fixture.command(request)
            except Exception as error:
                # 只输出异常类型；不得将含配对码的输入或数据库 URL 带入测试日志。
                result = {"error": type(error).__name__}
            print(json.dumps(result, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()
