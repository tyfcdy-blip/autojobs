"""协调本项目进程的快照读写，避免 Windows 打开句柄阻止原子替换。"""

from __future__ import annotations

import hashlib
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def snapshot_lock(path: Path, *, timeout_ms: int = 1000) -> Iterator[None]:
    if sys.platform != "win32":
        yield
        return
    import pywintypes
    import win32event

    # 不在获得锁前 resolve 目标文件：路径解析本身也可能短时打开它。
    identity = os.path.normcase(os.path.abspath(path)).encode("utf-8")
    name = "Global\\AutojobsSnapshot-" + hashlib.sha256(identity).hexdigest()
    handle = None
    acquired = False
    try:
        handle = win32event.CreateMutex(pywintypes.SECURITY_ATTRIBUTES(), False, name)
        outcome = win32event.WaitForSingleObject(int(handle), timeout_ms)
        if outcome not in (win32event.WAIT_OBJECT_0, win32event.WAIT_ABANDONED):
            raise OSError("本地状态文件正在使用，未读取或替换快照")
        acquired = True
        # 允许同一线程嵌套读取；进程异常退出后只读取原子写入的完整旧/新版本。
        yield
    except pywintypes.error as error:
        raise OSError(None, "本地状态文件同步失败", None, error.winerror) from None
    finally:
        if handle is not None:
            try:
                if acquired:
                    win32event.ReleaseMutex(int(handle))
            finally:
                handle.Close()
