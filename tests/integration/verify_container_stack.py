"""本机构建镜像的 Linux 容器冒烟；独占新项目/数据库卷，不接管已有数据。"""

from __future__ import annotations

import base64
import json
import os
import secrets
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    project = "autojobs-validation-" + uuid.uuid4().hex[:10]
    origin = "http://127.0.0.1:18080"
    with httpx.Client(trust_env=False, timeout=1) as client:
        try:
            client.get(origin)
        except httpx.TransportError:
            pass
        else:
            raise RuntimeError("18080端口已被占用，未启动测试容器。")
    with tempfile.TemporaryDirectory(prefix="container-validation-", dir=ROOT / "data/tmp") as folder:
        environment = Path(folder) / ".env"
        password = secrets.token_urlsafe(24)
        key = base64.urlsafe_b64encode(os.urandom(32)).decode()
        environment.write_text(
            f"POSTGRES_PASSWORD={password}\n"
            f"AUTOJOBS_DATABASE_URL=postgresql+psycopg://autojobs:{password}@postgres:5432/autojobs\n"
            f"AUTOJOBS_ALLOWED_ORIGINS=[\"{origin}\"]\n"
            "AUTOJOBS_SECURE_COOKIES=false\nAUTOJOBS_HTTP_PORT=18080\n"
            f"AUTOJOBS_NOTIFICATION_KEY={key}\n", encoding="utf-8",
        )
        command = ["docker", "compose", "--project-name", project, "--env-file", str(environment),
                   "-f", str(ROOT / "config/deploy/compose.platform.yml")]

        def compose(arguments: list[str], *, input_text: str | None = None) -> None:
            response = subprocess.run(command + arguments, cwd=ROOT, input=input_text,
                                      encoding="utf-8", capture_output=True, timeout=180, check=False)
            if response.returncode:
                raise RuntimeError(f"容器验证步骤失败：{arguments[0]}；退出码{response.returncode}")

        try:
            compose(["config", "--quiet"])
            compose(["up", "-d", "--wait", "postgres"])
            compose(["run", "--rm", "migrate"])
            compose(["up", "-d", "api", "control", "gateway"])
            account = {"username": "container_admin", "password": secrets.token_urlsafe(24)}
            create_admin = (
                "import json,sys; from datetime import UTC,datetime; "
                "from autojobs.settings import Settings; "
                "from autojobs.persistence.database import Database; "
                "from autojobs.services.auth import create_admin; "
                "account=json.load(sys.stdin); database=Database(Settings()); "
                "session=database.sessions(); "
                "create_admin(session,account['username'],account['password'],datetime.now(UTC)); "
                "session.close(); database.close()"
            )
            compose(["exec", "-T", "api", "python", "-c", create_admin], input_text=json.dumps(account))
            with httpx.Client(base_url=origin, trust_env=False, timeout=5, headers={"Origin": origin}) as client:
                for _ in range(30):
                    try:
                        if client.get("/api/auth/session").status_code == 401:
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(0.5)
                else:
                    raise RuntimeError("容器 API 未就绪")
                page = client.get("/")
                page.raise_for_status()
                assert "<div id=\"app\">" in page.text
                response = client.post("/api/auth/login", json=account)
                response.raise_for_status()
                client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
                for path in ("/api/task-overview", "/api/tasks", "/api/runs", "/api/notifications", "/api/devices"):
                    client.get(path).raise_for_status()
                client.post("/api/auth/logout", json={}).raise_for_status()
            print("Linux容器：迁移、非root API、独立control、网页代理、真实登录与五类查询均通过。")
        finally:
            # 唯一随机Compose项目只由本验证创建，删除其测试卷不会触及开发库。
            compose(["down", "--volumes", "--remove-orphans"])


if __name__ == "__main__":
    main()
