"""完整平台浏览器夹具：真实数据库、API、control 和 Windows worker。"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
from contextlib import ExitStack
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

from m1a_fixture import AGENT_PYTHON, ROOT, LiveFixture


class PlatformFixture(LiveFixture):
    def __init__(self, stack: ExitStack) -> None:
        self.control: subprocess.Popen[bytes] | None = None
        key = base64.urlsafe_b64encode(os.urandom(32)).decode("ascii")
        super().__init__(stack, settings_overrides=lambda directory: {"notification_key": key})
        self.control_log = stack.enter_context((self.directory / "control.log").open("wb"))
        sys.path.insert(0, str(ROOT / "scripts"))
        from build_example_packages import build_packages

        self.packages = build_packages(self.directory / "packages")
        delayed = self.directory / "packages/delayed.zip"
        with ZipFile(self.packages[0]) as source, ZipFile(delayed, "w", ZIP_DEFLATED) as target:
            for member in source.infolist():
                payload = source.read(member)
                if member.filename == "main.py":
                    payload = b"import time\ntime.sleep(10)\n" + payload
                target.writestr(member.filename, payload)
        self.packages.append(delayed)
        from build_parameter_example import build_example

        parameter_package = build_example(self.directory / "parameter-example")
        self.packages.append(parameter_package)
        self.parameter_input = self.directory / "中文输入 空格"
        self.parameter_output = self.directory / "中文输出 空格"
        self.parameter_input.mkdir()
        self.parameter_output.mkdir()
        for source in parameter_package.parent.glob("part-*.csv"):
            (self.parameter_input / source.name).write_bytes(source.read_bytes())
        self.start_control()

    def start_control(self) -> None:
        if self.control is not None and self.control.poll() is None:
            raise RuntimeError("控制进程已启动")
        self.control = subprocess.Popen(
            [sys.executable, "-m", "autojobs.cli", "control"], cwd=ROOT,
            env=self.environment, stdin=subprocess.DEVNULL,
            stdout=self.control_log, stderr=subprocess.STDOUT,
        )

    def close(self) -> None:
        try:
            self.stop_process(self.control)
        finally:
            super().close()

    def command(self, request: dict[str, Any]) -> dict[str, Any]:
        if request["command"] == "control_stop":
            self.stop_process(self.control)
            self.control = None
            return {"ok": True}
        if request["command"] == "control_start":
            self.start_control()
            return {"ok": True}
        if request["command"] == "runtime":
            return {
                "python": str(AGENT_PYTHON),
                "packages": {package.stem: str(package) for package in self.packages},
                "control_exit": self.control.poll() if self.control else None,
                "parameter_paths": {
                    "input_dir": str(self.parameter_input),
                    "output_dir": str(self.parameter_output),
                },
            }
        return super().command(request)


def main() -> None:
    with ExitStack() as stack:
        fixture = PlatformFixture(stack)
        print(json.dumps({"ready": True, "username": fixture.username,
                          "password": fixture.password}), flush=True)
        for line in sys.stdin:
            request = json.loads(line)
            if request["command"] == "shutdown":
                break
            try:
                response = fixture.command(request)
            except Exception as error:
                response = {"error": type(error).__name__}
            print(json.dumps(response, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()
