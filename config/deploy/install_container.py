"""旧宿主只负责验证与引导，安装逻辑仍由交付镜像中的 Python 运行。兼容 Python 3.6。"""

# Python 3.6 不支持内置泛型注解；本文件必须保留 typing.List。
# ruff: noqa: UP006, UP035

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import uuid
from pathlib import Path, PurePosixPath
from typing import List

SOCKET = "/var/run/docker.sock"
REQUIRED = {
    "compose.shared.yml",
    "nginx.shared.conf.template",
    "server-image.tar",
    "frontend/index.html",
    "install.sh",
    "install_server.py",
    "install_support.py",
    "install_runtime.py",
    "install_nginx.py",
    "install_database.py",
}


class BootstrapError(ValueError):
    """可以直接向操作者展示的引导错误。"""


def clean_environment() -> dict:
    return {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("AUTOJOBS_", "COMPOSE_"))
        and key
        not in (
            "DOCKER_HOST",
            "DOCKER_CONTEXT",
            "DOCKER_TLS_VERIFY",
            "DOCKER_CERT_PATH",
        )
    }


def command(arguments: List[str], timeout: int = 120) -> str:
    try:
        result = subprocess.run(  # noqa: UP022 -- Python 3.6 没有 capture_output。
            arguments,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,  # noqa: UP021 -- Python 3.6 没有 text 参数。
            encoding="utf-8",
            errors="replace",
            env=clean_environment(),
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise BootstrapError("引导命令不可用或超时；请检查本机 Docker 和文件权限。") from exc
    if result.returncode:
        raise BootstrapError(
            f"引导命令失败（退出码 {result.returncode}）；未显示可能含秘密的原始输出。"
        )
    return result.stdout.strip()


def plain_path(value: str, directory: bool = False) -> Path:
    path = Path(value).absolute()
    for entry in (path,) + tuple(path.parents):
        if entry.is_symlink():
            raise BootstrapError("安装数据路径不能包含符号链接。")
    if any(character in str(path) for character in (",", "\n", "\r", "\x00")):
        raise BootstrapError("挂载路径含不支持的字符。")
    if not (path.is_dir() if directory else path.is_file()):
        raise BootstrapError("需要存在的普通目录或文件。")
    if not directory and not stat.S_ISREG(path.stat().st_mode):
        raise BootstrapError("需要普通文件。")
    return path.resolve()


def executable(value: str) -> str:
    # 系统命令允许经过正常符号链接，但只挂载解析后的单个普通文件。
    path = plain_path(os.path.realpath(value))
    if not os.access(str(path), os.X_OK):
        raise BootstrapError("Docker CLI 或 Compose 插件不可执行。")
    return str(path)


def verify_payload(folder: Path) -> dict:
    """在运行包内任何 Python 代码前建立完整性边界，不导入较新解释器模块。"""
    manifest_path = plain_path(str(folder / "manifest.json"))
    if manifest_path.stat().st_size > 8 * 1024 * 1024:
        raise BootstrapError("部署包清单过大。")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("format_version") != 1:
        raise BootstrapError("部署包清单版本无效。")
    files = manifest.get("files")
    if not isinstance(files, dict) or not REQUIRED <= files.keys() or len(files) > 10050:
        raise BootstrapError("部署包文件清单不完整。")
    for relative, record in files.items():
        name = PurePosixPath(relative)
        if (
            not relative
            or name.is_absolute()
            or ".." in name.parts
            or "\\" in relative
            or str(name) != relative
        ):
            raise BootstrapError("部署包清单含非法路径。")
        if (
            not isinstance(record, dict)
            or type(record.get("size")) is not int
            or record["size"] < 0
            or not isinstance(record.get("sha256"), str)
            or not re.fullmatch(r"[a-f0-9]{64}", record["sha256"])
        ):
            raise BootstrapError("部署包校验字段无效。")
        path = plain_path(str(folder / relative))
        digest = hashlib.sha256()
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        if path.stat().st_size != record["size"] or digest.hexdigest() != record["sha256"]:
            raise BootstrapError("部署包内容与校验清单不一致，请重新上传原发布包。")
    image = manifest.get("image")
    if (
        not isinstance(image, dict)
        or image.get("platform") != "linux/amd64"
        or not isinstance(image.get("tag"), str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,254}", image["tag"])
        or ":" not in image["tag"].rsplit("/", 1)[-1]
    ):
        raise BootstrapError("部署镜像标签或平台无效。")
    return manifest


def image_identity(docker: List[str], folder: Path, tag: str) -> str:
    with tarfile.open(str(folder / "server-image.tar"), "r") as archive:

        def read_json(name: str) -> object:
            member = archive.getmember(name)
            if not member.isfile() or member.size > 8 * 1024 * 1024:
                raise BootstrapError("镜像元数据不是有界普通文件。")
            with archive.extractfile(member) as source:
                return json.load(source)

        entries = read_json("manifest.json")
        if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
            raise BootstrapError("镜像归档的清单格式无效。")
        candidates = [entry for entry in entries if tag in (entry.get("RepoTags") or [])]
        if len(candidates) != 1:
            raise BootstrapError("镜像归档的标签不唯一。")
        expected = read_json(candidates[0]["Config"])
    inspected = json.loads(command(docker + ["image", "inspect", tag]))
    if (
        not isinstance(expected, dict)
        or not isinstance(inspected, list)
        or len(inspected) != 1
        or not isinstance(inspected[0], dict)
    ):
        raise BootstrapError("镜像配置或实际身份格式无效。")
    actual = inspected[0]
    if (
        actual.get("Os") != "linux"
        or actual.get("Architecture") != "amd64"
        or not re.fullmatch(r"sha256:[a-f0-9]{64}", actual.get("Id", ""))
        or actual.get("RootFS", {}).get("Layers") != expected.get("rootfs", {}).get("diff_ids")
    ):
        raise BootstrapError("导入镜像的内容或平台与发布包不一致。")
    keys = (
        "User",
        "Env",
        "Entrypoint",
        "Cmd",
        "WorkingDir",
        "Labels",
        "Volumes",
        "ExposedPorts",
        "StopSignal",
        "Healthcheck",
        "OnBuild",
        "Shell",
        "ArgsEscaped",
    )
    if any(
        actual.get("Config", {}).get(key) != expected.get("config", {}).get(key) for key in keys
    ):
        raise BootstrapError("导入镜像的启动配置与发布包不一致。")
    return actual["Id"]


def compose_plugin(docker: List[str]) -> str:
    plugins = json.loads(command(docker + ["info", "--format", "{{json .ClientInfo.Plugins}} "]))
    if plugins is not None and (
        not isinstance(plugins, list) or not all(isinstance(entry, dict) for entry in plugins)
    ):
        raise BootstrapError("Docker Compose 插件元数据格式无效。")
    candidates = [entry.get("Path") for entry in (plugins or []) if entry.get("Name") == "compose"]
    configuration = os.environ.get("DOCKER_CONFIG", str(Path.home() / ".docker"))
    candidates.extend(
        str(Path(base) / "docker-compose")
        for base in (
            str(Path(configuration) / "cli-plugins"),
            "/usr/local/lib/docker/cli-plugins",
            "/usr/local/libexec/docker/cli-plugins",
            "/usr/lib/docker/cli-plugins",
            "/usr/libexec/docker/cli-plugins",
        )
    )
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return executable(candidate)
    raise BootstrapError("没有找到 Docker Compose 插件；未执行安装，请保留当前环境。")


def nginx_directories(
    docker: List[str], name: str, allowed_root: Path, bundle_folder: Path
) -> List[str]:
    root = plain_path(str(allowed_root), directory=True)
    bundle = plain_path(str(bundle_folder), directory=True)
    forbidden_trees = (
        "/etc",
        "/proc",
        "/sys",
        "/dev",
        "/usr",
        "/bin",
        "/sbin",
        "/lib",
        "/lib64",
        "/boot",
        "/root",
        "/run",
        "/var/run",
        "/var/lib/containerd",
        "/var/lib/kubelet",
    )
    broad_roots = (
        "/var/lib",
        "/var/lib/docker",
        "/var/lib/docker/volumes",
        "/var/tmp",
        "/mnt/docker",
    )
    if (
        len(root.parts) < 3
        or str(root) in broad_roots
        or any(root == Path(tree) or Path(tree) in root.parents for tree in forbidden_trees)
    ):
        raise BootstrapError("Nginx 授权根过于宽泛或属于系统目录。")
    mounts = json.loads(command(docker + ["inspect", name, "--format", "{{json .Mounts}} "]))
    if not isinstance(mounts, list) or not all(isinstance(entry, dict) for entry in mounts):
        raise BootstrapError("Nginx 挂载信息格式无效。")
    result = []
    for destination in ("/etc/nginx/conf.d", "/etc/nginx/html"):
        selected = [mount for mount in mounts if mount.get("Destination") == destination]
        if len(selected) != 1 or selected[0].get("Type") != "bind":
            raise BootstrapError("容器安装要求 Nginx 的 conf.d 和 html 使用独立目录 bind 挂载。")
        path = plain_path(selected[0]["Source"], directory=True)
        # 目录名称来自 Docker 元数据，只有已确认授权根之内的子目录才可获得写权限。
        if root not in path.parents:
            raise BootstrapError("Nginx 挂载源不在已确认的授权根子目录内。")
        for previous in [bundle] + [Path(value) for value in result]:
            if path == previous or path in previous.parents or previous in path.parents:
                raise BootstrapError("Nginx 两个挂载源及部署包目录不能相同或相互包含。")
        result.append(str(path))
    return result


def mount(source: str, destination: str, readonly: bool = False) -> List[str]:
    suffix = ",readonly" if readonly else ""
    return [
        "--mount",
        f"type=bind,source={source},target={destination}{suffix}",
    ]


def container_arguments(
    docker: List[str], options: argparse.Namespace, cli: str, plugin: str, directories: List[str]
) -> List[str]:
    folder = str(options.bundle_dir)
    arguments = docker + [
        "run",
        "--rm",
        "--user",
        "0:0",
        "--read-only",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,size=64m",
        "--security-opt",
        "no-new-privileges",
        "--security-opt",
        "label=disable",
        "--network",
        options.proxy_network,
        "--workdir",
        folder,
        "--entrypoint",
        "/usr/local/bin/python",
    ]
    arguments += mount(SOCKET, SOCKET)
    for directory in dict.fromkeys([folder] + directories):
        arguments += mount(directory, directory)
    arguments += mount(cli, "/usr/local/bin/docker", True)
    arguments += mount(plugin, "/root/.docker/cli-plugins/docker-compose", True)
    ca = os.environ.get("SSL_CERT_FILE")
    if ca:
        certificate = str(plain_path(ca))
        arguments += mount(certificate, "/tmp/autojobs-install-ca.pem", True)
        arguments += ["--env", "SSL_CERT_FILE=/tmp/autojobs-install-ca.pem"]
    return arguments


def arguments(argv: List[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "install", "start", "status", "rollback"))
    parser.add_argument("--bundle-dir", type=Path, default=Path(__file__).absolute().parent)
    parser.add_argument("--nginx-container", default="nginx")
    parser.add_argument("--nginx-root", type=Path, default=Path("/mnt/docker/basic/nginx"))
    parser.add_argument("--postgres-container", default="muyaju-data-reservoir-db-1")
    parser.add_argument("--proxy-network", default="basic_basic_net")
    parser.add_argument("--database-network", default="muyaju-data-reservoir_database")
    parser.add_argument("--project-name", default="autojobs-shared")
    parser.add_argument("--public-url", default="https://ai.muyaju.net/autojobs/")
    parser.add_argument("--database-admin")
    options = parser.parse_args(argv)
    for name in (
        "nginx_container",
        "postgres_container",
        "proxy_network",
        "database_network",
        "project_name",
    ):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}", getattr(options, name)):
            raise BootstrapError("容器、网络或项目名称包含非法字符。")
    return options


def cleanup_probe(docker: List[str], name: str, marker: str, image: str) -> None:
    """只清理本次检查的残余容器，按不可变 ID 删除以避免同名替换竞态。"""
    try:
        container = command(
            docker
            + ["ps", "--all", "--no-trunc", "--filter", f"name=^/{name}$", "--format", "{{.ID}}"],
            timeout=30,
        )
        if not container:
            return
        if not re.fullmatch(r"[a-f0-9]{64}", container):
            raise BootstrapError("检查容器身份不唯一，拒绝删除。")
        try:
            details = json.loads(
                command(
                    docker
                    + [
                        "inspect",
                        container,
                        "--format",
                        '{"name":{{json .Name}},"image":{{json .Config.Image}},"labels":{{json .Config.Labels}}}',
                    ],
                    timeout=30,
                )
            )
            if (
                not isinstance(details, dict)
                or details.get("name") != "/" + name
                or details.get("image") != image
                or not isinstance(details.get("labels"), dict)
                or details["labels"].get("autojobs.installer.probe") != marker
            ):
                raise BootstrapError("检查容器归属不匹配，拒绝删除。")
            command(docker + ["rm", "--force", container], timeout=30)
        except BootstrapError:
            # --rm 可能刚好在 inspect/rm 之间完成；已消失的本次 ID 不算清理失败。
            remaining = command(
                docker
                + [
                    "ps",
                    "--all",
                    "--no-trunc",
                    "--filter",
                    "id=" + container,
                    "--format",
                    "{{.ID}}",
                ],
                timeout=30,
            )
            if remaining:
                raise
    except (BootstrapError, ValueError, KeyError, TypeError) as exc:
        raise BootstrapError(
            f"检查容器清理未确认完成：{name}；请保留此名称核查，未清理其他容器。"
        ) from exc


def probe_runtime(base: List[str], docker: List[str], image: str) -> None:
    marker = uuid.uuid4().hex
    name = "autojobs-install-probe-" + marker
    probe = (
        "import sys, subprocess; assert sys.version_info >= (3,9); "
        "import install_server; "
        "subprocess.run(['docker','--host=unix:///var/run/docker.sock','version'],check=True,timeout=30); "
        "subprocess.run(['docker','--host=unix:///var/run/docker.sock','compose','version'],check=True,timeout=30)"
    )
    try:
        command(
            base
            + [
                "--name",
                name,
                "--label",
                "autojobs.installer.probe=" + marker,
                image,
                "-B",
                "-c",
                probe,
            ],
            timeout=120,
        )
    except BootstrapError as exc:
        raise BootstrapError(
            "安装容器兼容检查失败：请检查 Docker CLI/Compose 是否可在镜像中运行；尚未执行安装主体。"
        ) from exc
    finally:
        cleanup_probe(docker, name, marker, image)


def bootstrap(options: argparse.Namespace) -> int:
    if sys.platform != "linux" or os.geteuid() != 0:
        raise BootstrapError("容器安装引导仅支持 Linux root 操作者。")
    if not Path(SOCKET).exists() or not stat.S_ISSOCK(Path(SOCKET).stat().st_mode):
        raise BootstrapError("本机 Docker socket 不可用。")
    options.bundle_dir = plain_path(str(options.bundle_dir), directory=True)
    if len(options.bundle_dir.parts) < 4:
        raise BootstrapError("请在独立部署子目录运行，不能挂载宿主根目录或顶层目录。")
    if options.action == "install" and not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise BootstrapError("安装需要交互终端隐藏输入密码，请在 FinalShell 终端直接执行。")
    found = shutil.which("docker")
    if not found:
        raise BootstrapError("未找到 Docker CLI。")
    cli = executable(found)
    docker = [cli, "--host=unix://" + SOCKET]
    manifest = verify_payload(options.bundle_dir)
    plugin = compose_plugin(docker)
    directories = nginx_directories(
        docker, options.nginx_container, options.nginx_root, options.bundle_dir
    )
    base = container_arguments(docker, options, cli, plugin, directories)
    print("[引导] 校验通过；导入包内运行镜像，不安装或升级系统 Python。", flush=True)
    command(docker + ["load", "--input", str(options.bundle_dir / "server-image.tar")], timeout=600)
    identity = image_identity(docker, options.bundle_dir, manifest["image"]["tag"])
    # 先实测宿主 CLI/插件在镜像中的动态库兼容性，再允许原安装器操作服务。
    probe_runtime(base, docker, identity)
    child = base + (["-it"] if sys.stdin.isatty() and sys.stdout.isatty() else ["-i"])
    child += [identity, "-B", str(options.bundle_dir / "install_server.py"), options.action]
    for key, value in vars(options).items():
        if key not in ("action", "nginx_root") and value is not None:
            child += ["--" + key.replace("_", "-"), str(value)]
    print("[引导] 容器运行时与 Docker/Compose 检查通过，进入原安装器。", flush=True)
    try:
        status = subprocess.call(child, env=clean_environment())
    except OSError as exc:
        raise BootstrapError("安装容器未能启动，请保留现场检查。") from exc
    if status == 0 and options.action == "install":
        print(
            "旧系统后续命令请使用：bash install-container.sh start / status / rollback。",
            flush=True,
        )
    return status


def main() -> int:
    try:
        return bootstrap(arguments(sys.argv[1:]))
    except (BootstrapError, OSError, ValueError, KeyError, TypeError, tarfile.TarError) as exc:
        message = (
            str(exc)
            if isinstance(exc, BootstrapError)
            else "输入、文件或运行环境无效；未显示敏感原始信息。"
        )
        print("引导未完成：" + message, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
