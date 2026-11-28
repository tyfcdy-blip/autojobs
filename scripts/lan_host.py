"""本机试点的 HTTPS 设备入口；只代理既有设备协议，不暴露管理 API。"""

from __future__ import annotations

import argparse
import asyncio
import ipaddress
import json
import re
import ssl
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask

MAX_REQUEST_BYTES = 2 * 1024 * 1024
MAX_REQUEST_SECONDS = 10
DEVICE_ROUTES = (
    ("POST", re.compile(r"/api/agent/(register|heartbeat)")),
    ("GET", re.compile(r"/api/agent/(commands|self)")),
    ("GET", re.compile(r"/api/agent/packages/[0-9a-fA-F-]{36}")),
    ("GET", re.compile(r"/api/agent/runs/[0-9a-fA-F-]{36}")),
    ("POST", re.compile(r"/api/agent/runs/[0-9a-fA-F-]{36}/(authorize|events)")),
)


def validate_host(host: str) -> str:
    address = ipaddress.ip_address(host)
    networks = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    if address.version != 4 or not any(address in ipaddress.ip_network(net) for net in networks):
        raise ValueError("试点入口需要本机局域网 IPv4 地址")
    if address.is_link_local or address.is_unspecified or address.is_multicast:
        raise ValueError("此地址不能用于局域网接入")
    return str(address)


def validate_upstream(upstream: str) -> str:
    parsed = urlsplit(upstream)
    if (parsed.scheme != "http" or parsed.hostname != "127.0.0.1"
            or parsed.path or parsed.query or parsed.fragment or parsed.username
            or parsed.password or parsed.port is None):
        raise ValueError("上游必须是显式端口的本机 127.0.0.1 HTTP 来源")
    return upstream


def provision(directory: Path, host: str, port: int, upstream: str) -> dict[str, object]:
    host = validate_host(host)
    validate_upstream(upstream)
    if not 1024 <= port <= 65535:
        raise ValueError("端口必须在 1024–65535 之间")
    directory.mkdir(parents=True, exist_ok=True)
    config_file = directory / "host-config.json"
    expected = {"host": host, "port": port, "upstream": upstream}
    if config_file.exists():
        existing = json.loads(config_file.read_text(encoding="utf-8"))
        if existing != expected:
            raise ValueError("已有入口配置不同，请使用新目录并重发执行端包")
        certificate = x509.load_pem_x509_certificate((directory / "server.pem").read_bytes())
        if certificate.not_valid_after_utc <= datetime.now(UTC) + timedelta(days=1):
            raise ValueError("接入证书即将过期，需要生成新包并重新配对")
        # 证书和私钥必须匹配，避免把进程存活误报为 TLS 可用。
        ssl_context(directory)
        return expected
    if any(directory.glob("*.pem")):
        raise ValueError("证书目录已有不完整文件，未覆盖；请检查或使用新目录")
    now = datetime.now(UTC)
    issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "AutoJobs LAN Pilot CA")])
    issuer_key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    root = (
        x509.CertificateBuilder().subject_name(issuer).issuer_name(issuer)
        .public_key(issuer_key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.KeyUsage(False, False, False, False, False, True, True,
                                    False, False), critical=True)
        .sign(issuer_key, hashes.SHA256())
    )
    server_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    server = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host)]))
        .issuer_name(issuer).public_key(server_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=90))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(host))]),
                       critical=False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(issuer_key, hashes.SHA256())
    )
    # CA 私钥只在生成时存在内存中；分发包仅含 root-ca.pem 公共证书。
    (directory / "root-ca.pem").write_bytes(root.public_bytes(serialization.Encoding.PEM))
    (directory / "server.pem").write_bytes(server.public_bytes(serialization.Encoding.PEM))
    (directory / "server-key.pem").write_bytes(server_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ))
    config_file.write_text(json.dumps(expected, indent=2) + "\n", encoding="utf-8")
    return expected


def ssl_context(directory: Path) -> ssl.SSLContext:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(directory / "server.pem", directory / "server-key.pem")
    return context


def create_gateway(upstream: str, *, transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    validate_upstream(upstream)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with httpx.AsyncClient(
            base_url=upstream, trust_env=False, follow_redirects=False,
            timeout=httpx.Timeout(30, connect=3), transport=transport,
            limits=httpx.Limits(max_connections=32, max_keepalive_connections=8),
        ) as client:
            app.state.upstream = client
            yield

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"])
    async def proxy(request: Request, path: str) -> Response:
        client: httpx.AsyncClient = request.app.state.upstream
        if request.url.path == "/health" and request.method == "GET":
            try:
                response = await client.get("/api/auth/session")
                ready = response.status_code == 401
            except httpx.HTTPError:
                ready = False
            return JSONResponse({"ready": ready}, status_code=200 if ready else 503)
        if not any(request.method == method and pattern.fullmatch(request.url.path)
                   for method, pattern in DEVICE_ROUTES):
            return JSONResponse({"error": {"code": "NOT_FOUND"}}, status_code=404)
        payload = bytearray()
        try:
            async with asyncio.timeout(MAX_REQUEST_SECONDS):
                async for chunk in request.stream():
                    if len(payload) + len(chunk) > MAX_REQUEST_BYTES:
                        return JSONResponse({"error": {"code": "REQUEST_TOO_LARGE"}}, status_code=413)
                    payload.extend(chunk)
        except TimeoutError:
            return JSONResponse({"error": {"code": "REQUEST_TIMEOUT"}}, status_code=408)
        headers = {name: request.headers[name] for name in ("authorization", "content-type")
                   if name in request.headers}
        headers["accept-encoding"] = "identity"
        try:
            # 丢弃 Cookie、Origin 和转发头；后台继续使用现有设备 Bearer 鉴权。
            outbound = client.build_request(request.method, request.url.path,
                                            headers=headers, content=bytes(payload))
            response = await client.send(outbound, stream=True)
        except httpx.HTTPError:
            return JSONResponse({"error": {"code": "UPSTREAM_UNAVAILABLE"}}, status_code=503)
        if response.headers.get("content-encoding", "identity").lower() != "identity":
            await response.aclose()
            return JSONResponse({"error": {"code": "UPSTREAM_ENCODING_UNSUPPORTED"}}, status_code=502)
        safe_headers = {name: response.headers[name] for name in ("content-type", "content-length")
                        if name in response.headers}
        safe_headers["cache-control"] = "no-store"

        async def forward_body() -> AsyncIterator[bytes]:
            # 中途读取失败或用户断连也释放上游连接；后台回调只作为正常退出兜底。
            try:
                async for chunk in response.aiter_raw():
                    yield chunk
            finally:
                await response.aclose()

        return StreamingResponse(forward_body(), status_code=response.status_code,
                                 headers=safe_headers, background=BackgroundTask(response.aclose))

    return app


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="AutoJobs 局域网设备 HTTPS 入口")
    parser.add_argument("--directory", required=True, type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare")
    prepare.add_argument("--host", required=True)
    prepare.add_argument("--port", type=int, default=8443)
    prepare.add_argument("--upstream", default="http://127.0.0.1:8000")
    commands.add_parser("serve")
    commands.add_parser("probe")
    options = parser.parse_args()
    if options.command == "prepare":
        print(json.dumps(provision(options.directory, options.host, options.port, options.upstream)))
        return
    config = json.loads((options.directory / "host-config.json").read_text(encoding="utf-8"))
    validate_host(config["host"])
    validate_upstream(config["upstream"])
    if options.command == "probe":
        context = ssl.create_default_context(cafile=str(options.directory / "root-ca.pem"))
        with httpx.Client(verify=context, timeout=3, trust_env=False) as client:
            response = client.get(f"https://{config['host']}:{config['port']}/health")
            response.raise_for_status()
            if response.json() != {"ready": True}:
                raise RuntimeError("接入入口未就绪")
            print("HTTPS 入口与本机 API 均已就绪")
        return
    import uvicorn

    ssl_context(options.directory)
    uvicorn.run(create_gateway(config["upstream"]), host=config["host"], port=config["port"],
                ssl_certfile=str(options.directory / "server.pem"),
                ssl_keyfile=str(options.directory / "server-key.pem"),
                ssl_version=ssl.PROTOCOL_TLS_SERVER, access_log=False,
                server_header=False, proxy_headers=False, limit_concurrency=32)


if __name__ == "__main__":
    main()
