"""向启动器的独立 Windows 控制台发送正常退出请求，不强杀进程。"""

from __future__ import annotations

import argparse
import ctypes
import os
import sqlite3
from contextlib import closing
from ctypes import wintypes
from pathlib import Path


def ensure_idle(state_dir: Path) -> None:
    """状态窗口最多显示 50 轮；停止必须检查账本全部排队项，避免漏掉较早的队列。"""
    uri = (state_dir / "journal.sqlite3").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=5)) as connection:
        pending = connection.execute(
            "SELECT 1 FROM runs WHERE state IN ('queued','starting','running','stopping','reconciling') LIMIT 1"
        ).fetchone()
    if pending:
        raise ValueError("仍有运行中或排队任务")


def request_stop(process_id: int, started_utc_ticks: int, executable: str,
                 *, worker_id: int, state_dir: Path) -> None:
    import psutil

    if os.name != "nt" or process_id <= 0:
        raise ValueError("只支持有效的 Windows 执行端进程")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.AttachConsole.argtypes = [wintypes.DWORD]
    kernel.SetConsoleCtrlHandler.argtypes = [ctypes.c_void_p, wintypes.BOOL]
    kernel.GenerateConsoleCtrlEvent.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel.GetConsoleProcessList.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.DWORD]
    handle = kernel.OpenProcess(0x1000, False, process_id)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        created, exited, system, user = (wintypes.FILETIME() for _ in range(4))
        if not kernel.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited), ctypes.byref(system), ctypes.byref(user)):
            raise ctypes.WinError(ctypes.get_last_error())
        # FILETIME 从 1601 年开始，DateTime ticks 从公元 1 年开始，两者单位均为 100ns。
        actual_ticks = ((created.dwHighDateTime << 32) | created.dwLowDateTime) + 504911232000000000
        path = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(path))
        if not kernel.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        if actual_ticks != started_utc_ticks or os.path.normcase(path.value) != os.path.normcase(executable):
            raise ValueError("进程身份不匹配，拒绝发送信号")
        # Windows venv 的 python.exe 是父级重定向器，真实 worker PID 必须是其后代。
        descendants = {process.pid for process in psutil.Process(process_id).children(recursive=True)}
        owned = descendants | {process_id}
        if worker_id not in owned:
            raise ValueError("worker 不属于本启动器")
        ensure_idle(state_dir)
        # 只分离本助手，不影响调用者；AttachConsole 仅连接已校验 PID 的控制台。
        kernel.FreeConsole()
        if not kernel.AttachConsole(process_id):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            console_processes = (wintypes.DWORD * 1024)()
            count = kernel.GetConsoleProcessList(console_processes, len(console_processes))
            if not count or count > len(console_processes) or not set(console_processes[:count]) <= owned | {os.getpid()}:
                raise ValueError("控制台含有其他程序，拒绝广播停止信号")
            if not kernel.SetConsoleCtrlHandler(None, True):
                raise ctypes.WinError(ctypes.get_last_error())
            if not kernel.GenerateConsoleCtrlEvent(0, 0):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            kernel.FreeConsole()
    finally:
        kernel.CloseHandle(handle)


def main() -> int:
    import psutil

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--started-utc-ticks", type=int, required=True)
    parser.add_argument("--executable", required=True)
    parser.add_argument("--worker-pid", type=int, required=True)
    parser.add_argument("--state-dir", type=Path, required=True)
    options = parser.parse_args()
    try:
        request_stop(options.pid, options.started_utc_ticks, options.executable,
                     worker_id=options.worker_pid, state_dir=options.state_dir)
    except (OSError, ValueError, sqlite3.Error, psutil.Error):
        # AttachConsole 后标准流可能已关闭；调用窗口负责提供可见错误，不向错误控制台输出。
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
