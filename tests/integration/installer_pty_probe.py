"""Linux 夹具中以真实 PTY 输入合成密码，不给安装器增加测试专用密码接口。"""

import json
import os
import pty
import select
import signal
import sys
import time


def main() -> None:
    specification = json.load(sys.stdin)
    password = specification["password"]
    child, terminal = pty.fork()
    if child == 0:
        os.execvpe(
            specification["arguments"][0], specification["arguments"], os.environ
        )
    transcript = bytearray()
    pending = ""
    prompts = 0
    deadline = time.monotonic() + 300
    status = None
    try:
        while time.monotonic() < deadline:
            readable, _, _ = select.select([terminal], [], [], 0.2)
            if readable:
                try:
                    chunk = os.read(terminal, 65536)
                except OSError:
                    break
                if not chunk:
                    break
                transcript.extend(chunk)
                pending += chunk.decode("utf-8", errors="replace")
                if "密码" in pending and pending.endswith(("：", ": ")):
                    if prompts >= 8:
                        raise RuntimeError("安装器异常重复请求密码")
                    os.write(terminal, (password + "\n").encode("utf-8"))
                    prompts += 1
                    pending = ""
            ended, child_status = os.waitpid(child, os.WNOHANG)
            if ended:
                status = child_status
                break
        if status is None:
            # PTY关闭可早于子进程退出；保留既定期限，不能把这段正常退出窗口判作超时。
            while time.monotonic() < deadline:
                ended, child_status = os.waitpid(child, os.WNOHANG)
                if ended:
                    status = child_status
                    break
                time.sleep(0.05)
            if status is None:
                os.kill(child, signal.SIGTERM)
                os.waitpid(child, 0)
                raise RuntimeError("安装器交互超时")
    finally:
        os.close(terminal)
    text = transcript.decode("utf-8", errors="replace").replace(password, "[redacted]")
    print(
        json.dumps(
            {
                "exit_code": os.WEXITSTATUS(status)
                if os.WIFEXITED(status)
                else -os.WTERMSIG(status),
                "prompts": prompts,
                "output": text,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
