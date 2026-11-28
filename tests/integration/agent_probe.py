"""真实 Windows 执行端联调入口；仅测试使用，秘密从父进程管道输入。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import psutil
from autojobs_agent.cloud.pairing import pair_device
from autojobs_agent.status import StatusReader


def main() -> None:
    request = json.load(sys.stdin)
    state = Path(request["state_dir"])
    if request["command"] == "pair":
        response = pair_device(state, request["origin"], lambda: request["code"])
    elif request["command"] == "status":
        response = StatusReader(state).get_status()
    elif request["command"] == "processes":
        try:
            parent = psutil.Process(request["pid"])
            response = {"processes": [
                {"pid": process.pid, "parent_pid": process.ppid(),
                 "created_at": process.create_time(), "status": process.status()}
                for process in [parent, *parent.children(recursive=True)]
            ]}
        except psutil.NoSuchProcess:
            response = {"processes": []}
    else:
        raise ValueError("不支持的联调命令")
    print(json.dumps(response, ensure_ascii=True))


if __name__ == "__main__":
    main()
