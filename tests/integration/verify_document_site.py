"""用独占Nginx容器验证生产子路径的真实构建资料；不连接生产或数据库。"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]


def command(arguments: list[str]) -> str:
    result = subprocess.run(arguments, check=True, capture_output=True, text=True, timeout=30)
    return result.stdout.strip()


def main() -> None:
    dist = ROOT / "apps/frontend/dist"
    name = "autojobs-document-check-" + uuid4().hex[:12]
    started = False
    with tempfile.TemporaryDirectory(prefix="autojobs-document-nginx-") as directory:
        config = Path(directory) / "default.conf"
        fragment = (ROOT / "config/deploy/nginx.shared.conf.template").read_text(encoding="utf-8")
        config.write_text("server { listen 80; server_name _;\n" + fragment.replace("__AUTOJOBS_HTML_ROOT__", "/srv/site") + "\n}\n", encoding="utf-8", newline="\n")
        try:
            command(["docker", "run", "--rm", "-d", "--name", name, "-p", "127.0.0.1::80",
                     "--mount", f"type=bind,source={dist},target=/srv/site,readonly",
                     "--mount", f"type=bind,source={config},target=/etc/nginx/conf.d/default.conf,readonly",
                     "nginx:1.31.1"])
            started = True
            port = command(["docker", "port", name, "80/tcp"])
            if not re.fullmatch(r"127\.0\.0\.1:\d+", port):
                raise ValueError("临时容器端口不符合回环地址约束")
            root = "http://" + port + "/autojobs/"
            opener = build_opener(ProxyHandler({}))
            for attempt in range(30):
                try:
                    with opener.open(root, timeout=2) as response:
                        index = response.read()
                    break
                except (URLError, OSError):
                    if attempt == 29:
                        raise
                    time.sleep(0.2)
            assert b"/autojobs/assets/" in index
            with opener.open(root + "documents/catalog.json", timeout=5) as response:
                catalog = json.load(response)
            verified = []
            for entry in catalog["items"]:
                with opener.open(root + "documents/" + entry["filename"], timeout=5) as response:
                    payload = response.read()
                    assert response.headers["X-Content-Type-Options"] == "nosniff"
                assert hashlib.sha256(payload).hexdigest() == entry["sha256"]
                assert payload == (dist / "documents" / entry["filename"]).read_bytes()
                verified.append(entry["filename"])
            receipt = {"version": catalog["version"], "nginx_image": "nginx:1.31.1", "base_path": "/autojobs/",
                       "verified_downloads": verified, "index_prefix_verified": True, "all_hashes_match": True}
        finally:
            if started:
                command(["docker", "stop", "--time", "5", name])
                assert command(["docker", "ps", "-aq", "--filter", "name=^/" + name + "$"]) == ""
    receipt["temporary_container_removed"] = True
    evidence = ROOT / "docs/delivery/2026-12-03-v2.1.1/static-site.json"
    evidence.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == "__main__":
    main()
