"""真实 Nginx 对 MCP 大包的前置限制，独占随机容器并校验归属后清理。"""

import base64
import io
import json
import os
import subprocess
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
from test_mcp_http import ROOT, https_stack, tool  # noqa: F401


def docker(*args: str) -> str:
    result = subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8",
                            timeout=60)
    if result.returncode:
        raise RuntimeError(f"隔离 Nginx {args[0]} 失败；退出码 {result.returncode}")
    return result.stdout.strip()


@pytest.mark.skipif(os.environ.get("AUTOJOBS_TEST_DOCKER_MCP") != "1",
                    reason="需显式开启独占 Docker Nginx 集成验证")
def test_shared_nginx_large_mcp_upload_and_limits(
    request: pytest.FixtureRequest, tmp_path: Path,
) -> None:
    stack: dict[str, Any] = request.getfixturevalue("https_stack")
    admin = stack["admin"]
    secret = admin.post("mcp-tokens", json={"name": "proxy-isolated", "profile": "admin"}).json()["token"]
    pairing = tool(stack, secret, "create_pairing_code", name="proxy-isolated")
    device = admin.post("agent/register", json={"pairing_code": pairing["code"], "machine": {
        "hostname": "proxy-test", "os_version": "Windows 11", "python_version": "3.12",
        "agent_version": "1.1.0"}}).json()
    task = tool(stack, secret, "create_task", configuration={"name": "proxy-upload",
        "device_id": device["device_id"], "python": "C:\\Python312\\python.exe", "queue_timeout_seconds": 120})
    upstream_port = urlsplit(stack["origin"]).port
    template = (ROOT / "config/deploy/nginx.shared.conf.template").read_text(encoding="utf-8")
    # 只替换隔离测试的上游地址和 TLS；生产 location 路径、限额及 rewrite 原样验证。
    template = template.replace("__AUTOJOBS_HTML_ROOT__", "/usr/share/nginx/html")
    template = template.replace("autojobs-api:8000", f"host.docker.internal:{upstream_port}")
    template = template.replace("proxy_pass http://", "proxy_pass https://")
    (tmp_path / "locations.inc").write_text(template, encoding="utf-8", newline="\n")
    (tmp_path / "nginx.conf").write_text("""events {}
http {
  server {
    listen 443 ssl;
    ssl_certificate /test/test-ca.pem;
    ssl_certificate_key /test/test.key;
    proxy_ssl_verify on;
    proxy_ssl_trusted_certificate /test/test-ca.pem;
    proxy_ssl_name localhost;
    include /test/locations.inc;
  }
}
""", encoding="utf-8", newline="\n")
    marker, container = uuid.uuid4().hex, None
    network = "autojobs-mcp-proxy-" + marker[:12]
    docker("network", "create", "--label", f"autojobs.validation={marker}", network)
    try:
        container = docker("run", "--detach", "--label", f"autojobs.validation={marker}",
            "--network", network,
            "--publish", "127.0.0.1::443", "--mount", f"type=bind,source={tmp_path},target=/test,readonly",
            "nginx:1.31.1", "nginx", "-c", "/test/nginx.conf", "-g", "daemon off;")
        port = json.loads(docker("inspect", "--format",
            '{{json (index .NetworkSettings.Ports "443/tcp")}}', container))[0]["HostPort"]
        url = f"https://127.0.0.1:{port}/autojobs/api/mcp/"
        headers = {"Host": urlsplit(stack["origin"]).netloc, "Authorization": "Bearer " + secret,
                   "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"}
        with httpx.Client(verify=stack["context"], trust_env=False, timeout=60) as client:
            for _attempt in range(20):
                try:
                    ready = client.post(url, headers=headers, json={"jsonrpc": "2.0", "id": 1,
                        "method": "tools/list", "params": {}})
                    if ready.status_code == 200:
                        break
                    if ready.status_code >= 500:
                        raise AssertionError("隔离 Nginx 上游连接失败")
                except httpx.ConnectError:
                    pass
                time.sleep(0.1)
            else:
                raise AssertionError("隔离 Nginx 上游未就绪")
            content = io.BytesIO()
            with zipfile.ZipFile(content, "w", zipfile.ZIP_STORED) as archive:
                archive.writestr("autojobs.json", '{"entrypoint":"main.py"}')
                archive.writestr("main.py", "print('isolated')\n")
                archive.writestr("fixture.txt", b"x" * (16 * 1024 * 1024))
            request = {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
                "name": "autojobs_upload_version", "arguments": {"task_id": task["id"],
                    "filename": "large.zip", "content_base64": base64.b64encode(content.getvalue()).decode()}}}
            assert len(json.dumps(request)) > 20 * 1024 * 1024
            uploaded = client.post(url, headers=headers, json=request)
            assert uploaded.status_code == 200
            assert uploaded.json()["result"].get("isError") is False
            assert uploaded.json()["result"]["structuredContent"]["size_bytes"] == len(content.getvalue())
            too_large = client.post(url, headers={**headers, "Content-Type": "application/json"},
                                   content=b"x" * (28 * 1024 * 1024 + 1))
            assert too_large.status_code == 413
            rest_upload = client.post(f"https://127.0.0.1:{port}/autojobs/api/tasks/{task['id']}/versions",
                                      headers={**headers, "Content-Type": "application/zip"},
                                      content=b"x" * (20 * 1024 * 1024 + 1))
            assert rest_upload.status_code == 413
    finally:
        if container:
            assert docker("inspect", "--format", '{{index .Config.Labels "autojobs.validation"}}', container) == marker
            docker("rm", "--force", "--volumes", container)
        assert docker("network", "inspect", "--format", '{{index .Labels "autojobs.validation"}}', network) == marker
        docker("network", "rm", network)
