"""原地升级的文件、进程与配置边界；兼容宿主 Python 3.6。"""
# ruff: noqa: UP006, UP035, UP045 -- Python3.6运行时不支持内置泛型或联合类型运算。

import hashlib
import json
import os
import re
import stat
import subprocess
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, BinaryIO, Dict, List, Optional
from urllib.parse import unquote, urlsplit

from install_container import BootstrapError, clean_environment, plain_path

DOCKER = ["docker", "--host=unix:///var/run/docker.sock"]
SERVICES = ("autojobs-api", "autojobs-control")
SOURCE_REVISION = "0004_account_ownership"
TARGET_REVISION = "0005_external_api"
SNAPSHOT_KEYS = (
    "snapshot_version",
    "identity",
    "revision",
    "tables",
    "sequences",
    "active_runs",
    "settings_sha256",
    "environment_sha256",
)
RESTORE_LIST_SCRIPT = (
    "pg_restore --list; restore_status=$?; cat >/dev/null; drain_status=$?; "
    'if [ "$restore_status" -ne 0 ]; then exit "$restore_status"; fi; exit "$drain_status"'
)


class UpgradeError(BootstrapError):
    """只显示固定脱敏信息的升级错误。"""


def run(
    arguments: List[Any],
    input_bytes: Optional[bytes] = None,
    stdout_file: Optional[BinaryIO] = None,
    stdin_file: Optional[BinaryIO] = None,
    timeout: int = 120,
) -> str:
    if input_bytes is not None and stdin_file is not None:
        raise UpgradeError("升级命令不能同时使用文本输入和文件输入。")
    input_options = {}
    if input_bytes is not None:
        input_options["input"] = input_bytes
    if stdin_file is not None:
        input_options["stdin"] = stdin_file
    try:
        result = subprocess.run(
            [str(part) for part in arguments],
            stdout=stdout_file if stdout_file is not None else subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=clean_environment(),
            timeout=timeout,
            check=False,
            **input_options,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise UpgradeError(
            "升级命令不可用或超时；未输出可能包含秘密的原始响应。"
        ) from exc
    if result.returncode:
        raise UpgradeError(
            f"升级命令执行失败（退出码 {result.returncode}）；原始响应已隐藏。"
        )
    return result.stdout.decode("utf-8").strip() if result.stdout is not None else ""


def sha(path: Path) -> str:
    plain_path(str(path))
    checksum = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            checksum.update(block)
    return checksum.hexdigest()


def safe_target(path: Path) -> Path:
    path = Path(path).absolute()
    for entry in (path,) + tuple(path.parents):
        if entry.is_symlink():
            raise UpgradeError("升级路径不能包含符号链接。")
    if any(character in str(path) for character in ("\n", "\r", "\x00", ",")):
        raise UpgradeError("升级路径包含不支持的字符。")
    return path


def private_path(path: Path, directory: bool = False) -> Path:
    path = plain_path(str(path), directory=directory)
    if stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise UpgradeError("私密升级文件或目录权限过宽，要求文件600、目录700。")
    return path


def atomic(path: Path, content: bytes, mode: int = 0o600) -> None:
    path = safe_target(path)
    original = path.stat() if path.exists() else None
    descriptor, name = tempfile.mkstemp(
        prefix=".autojobs-upgrade-", dir=str(path.parent)
    )
    try:
        with os.fdopen(descriptor, "wb") as stream:
            if hasattr(os, "fchmod"):
                os.fchmod(stream.fileno(), mode)
            else:
                os.chmod(name, mode)
            if original is not None and hasattr(os, "fchown"):
                os.fchown(stream.fileno(), original.st_uid, original.st_gid)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, str(path))
        if os.name == "posix":
            directory_fd = os.open(str(path.parent), os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def save(path: Path, record: Dict[str, Any]) -> None:
    atomic(
        path,
        (
            json.dumps(record, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        ).encode("utf-8"),
    )


def compose(
    installed: Path, settings: Dict[str, str], override: Optional[Path] = None
) -> List[str]:
    command = DOCKER + [
        "compose",
        "--project-name",
        settings["project_name"],
        "--project-directory",
        str(installed),
        "--env-file",
        str(installed / ".env.shared"),
        "-f",
        str(installed / "compose.shared.yml"),
    ]
    return command + (["-f", str(override)] if override else [])


def inspect(identifier: str) -> Dict[str, Any]:
    records = json.loads(run(DOCKER + ["inspect", identifier]))
    if not isinstance(records, list) or len(records) != 1:
        raise UpgradeError("容器身份不唯一。")
    return records[0]


def validate_container(
    record: Dict[str, Any],
    service: str,
    installed: Path,
    settings: Dict[str, str],
    definition: Dict[str, Any],
    allowed_files: List[str],
    running: bool = True,
) -> None:
    labels = record["Config"].get("Labels") or {}
    if (
        labels.get("com.docker.compose.project") != settings["project_name"]
        or labels.get("com.docker.compose.service") != service
        or labels.get("com.docker.compose.project.working_dir") != str(installed)
        or labels.get("com.docker.compose.project.config_files", "").split(",")
        != allowed_files
    ):
        raise UpgradeError(
            "运行容器不属于指定安装目录，或使用了未登记的Compose叠加配置。"
        )
    if running and not record["State"]["Running"]:
        raise UpgradeError("原API或调度未运行；请先核查现场，不自动接管停用服务。")
    expected = definition.get("environment", {})
    actual = dict(
        entry.split("=", 1) for entry in record["Config"].get("Env", []) if "=" in entry
    )
    if any(actual.get(key) != str(value) for key, value in expected.items()) or any(
        key.startswith("AUTOJOBS_") and key not in expected for key in actual
    ):
        raise UpgradeError(
            "运行环境与现有Compose有效配置不一致；未覆盖现场自定义设置。"
        )
    if record["Config"]["Image"] != definition["image"]:
        raise UpgradeError("运行镜像与现有Compose配置不一致。")
    host = record["HostConfig"]
    # 常见docker update漂移在替换容器之前识别；不能靠旧Compose猜测手工设置。
    for source, destination in (
        ("mem_limit", "Memory"),
        ("mem_reservation", "MemoryReservation"),
        ("memswap_limit", "MemorySwap"),
        ("cpu_shares", "CpuShares"),
        ("cpu_period", "CpuPeriod"),
        ("cpu_quota", "CpuQuota"),
    ):
        expected_value = definition.get(source, 0)
        if isinstance(expected_value, str) and not re.fullmatch(
            r"-?\d+", expected_value
        ):
            raise UpgradeError("资源配置没有解析成字节或整数，拒绝猜测宿主资源限制。")
        if int(expected_value) != host.get(destination, 0):
            # Docker把仅配置内存时的默认swap展开为两倍内存。
            if (
                source == "memswap_limit"
                and source not in definition
                and host.get(destination, 0) == int(definition.get("mem_limit", 0)) * 2
            ):
                continue
            raise UpgradeError("容器资源限制与Compose不一致，拒绝丢失宿主手工配置。")
    if host.get("ReadonlyRootfs", False) != definition.get("read_only", False):
        raise UpgradeError("容器只读设置与Compose不一致。")
    if (
        host.get("RestartPolicy", {}).get("Name", "no")
        != definition.get("restart", "no").split(":")[0]
    ):
        raise UpgradeError("容器重启策略与Compose不一致。")


def network_identity(reference: str) -> Dict[str, str]:
    records = json.loads(run(DOCKER + ["network", "inspect", reference]))
    if not isinstance(records, list) or len(records) != 1:
        raise UpgradeError("容器网络身份不唯一，拒绝开放服务。")
    network = records[0]
    if (
        not isinstance(network, dict)
        or not re.fullmatch(r"[0-9a-f]{64}", str(network.get("Id", "")))
        or not isinstance(network.get("Name"), str)
        or not network["Name"]
    ):
        raise UpgradeError("容器网络身份无效，拒绝开放服务。")
    return {"id": network["Id"], "name": network["Name"]}


def stable_container(record: Dict[str, Any]) -> Dict[str, Any]:
    config = record["Config"]
    host = dict(record["HostConfig"])
    # Docker inspect 对未指定的 OomKillDisable 可能返回 null 或 false；
    # 仅统一这个默认值，显式 true 及其他宿主配置仍须逐项保持一致。
    if host.get("OomKillDisable") is None:
        host["OomKillDisable"] = False
    labels = {
        key: value
        for key, value in (config.get("Labels") or {}).items()
        if not key.startswith("com.docker.compose.")
    }
    networks = {}
    for reference, endpoint in record["NetworkSettings"]["Networks"].items():
        # Created 态可能以网络 ID 作键且 NetworkID 为空；启动后通常以名称作键。
        # 必须由 Docker 核实同一不可变 ID，不能把同名重建的网络视为原网络。
        attached_id = endpoint.get("NetworkID")
        network = network_identity(attached_id or reference)
        if (
            reference not in (network["id"], network["name"])
            or (attached_id and attached_id != network["id"])
            or network["id"] in networks
        ):
            raise UpgradeError("容器网络身份已改变或重复，拒绝开放服务。")
        networks[network["id"]] = {
            key: endpoint.get(key)
            for key in ("Aliases", "IPAMConfig", "Links", "DriverOpts", "GwPriority")
        }
    return {
        "environment": sorted(config.get("Env") or []),
        "config": {
            key: config.get(key)
            for key in (
                "User",
                "Cmd",
                "Entrypoint",
                "WorkingDir",
                "StopSignal",
                "Volumes",
                "ExposedPorts",
                "Healthcheck",
                "StopTimeout",
                "Domainname",
            )
        },
        "labels": labels,
        "host": host,
        "mounts": record.get("Mounts", []),
        "networks": networks,
    }


def ensure_runtime_preserved(before: Dict[str, Any], after: Dict[str, Any]) -> None:
    if stable_container(before) != stable_container(after):
        raise UpgradeError(
            "容器资源、挂载、网络或启动配置与升级前不一致；拒绝开放服务。"
        )


def reject_external_configuration(
    installed: Path, configuration: Dict[str, Any]
) -> None:
    for service in SERVICES:
        definition = configuration["services"][service]
        if (
            definition.get("build")
            or definition.get("depends_on")
            or definition.get("pull_policy") != "never"
        ):
            raise UpgradeError(
                "升级要求服务不构建镜像、不启动额外依赖且pull_policy为never。"
            )
    source = (installed / "compose.shared.yml").read_text(encoding="utf-8")
    if re.search(
        r"""\b(?:env_file|include|extends|configs|secrets)["']?\s*:""", source
    ):
        raise UpgradeError(
            "现有Compose引用额外配置文件；请先纳入专门备份方案，未替换任何配置。"
        )
    if any(configuration["services"][service].get("volumes") for service in SERVICES):
        raise UpgradeError(
            "现有服务使用额外挂载；必须先核对其备份及恢复边界，未忽略挂载配置。"
        )


def containers(
    command: List[str],
    installed: Path,
    settings: Dict[str, str],
    allowed_files: List[str],
    running: bool = True,
) -> Any:
    configuration = json.loads(run(command + ["config", "--format", "json"]))
    records = {}
    for service in SERVICES:
        ids = run(command + ["ps", "--all", "-q", service]).split()
        if len(ids) != 1:
            raise UpgradeError("每个AutoJobs服务必须恰好有一个已有容器。")
        records[service] = inspect(ids[0])
        validate_container(
            records[service],
            service,
            installed,
            settings,
            configuration["services"][service],
            allowed_files,
            running,
        )
    return configuration, records


def mapped(source: str, mounts: List[Dict[str, Any]]) -> Path:
    matches = []
    for mount in mounts:
        destination = Path(mount["Destination"])
        try:
            relative = Path(source).relative_to(destination)
        except ValueError:
            continue
        if mount["Type"] == "bind":
            matches.append((len(destination.parts), Path(mount["Source"]) / relative))
    if not matches:
        raise UpgradeError("Nginx文件不在已确认的宿主绑定目录中。")
    return safe_target(max(matches, key=lambda pair: pair[0])[1])


def layout(state: Dict[str, Any]) -> Dict[str, Path]:
    settings = state["settings"]
    nginx = inspect(settings["nginx_container"])
    postgres = inspect(settings["postgres_container"])
    if not nginx["State"]["Running"] or not postgres["State"]["Running"]:
        raise UpgradeError("共享Nginx或PostgreSQL未运行，未重启其他项目服务。")
    if settings["database_network"] not in postgres["NetworkSettings"]["Networks"]:
        raise UpgradeError("数据库网络与安装记录不一致。")
    html_container = "/etc/nginx/html/autojobs/releases/" + state["installation_id"]
    html = plain_path(str(mapped(html_container, nginx["Mounts"])), directory=True)
    site = plain_path(str(mapped(state["nginx"]["container_site"], nginx["Mounts"])))
    snippet = plain_path(
        str(mapped("/etc/nginx/conf.d/autojobs.locations.inc", nginx["Mounts"]))
    )
    if str(site) != state["nginx"]["site"] or str(snippet) != state["nginx"]["snippet"]:
        raise UpgradeError("Nginx挂载路径已经改变，拒绝猜测前端目录。")
    aliases = re.findall(
        r'\balias\s+["\']?([^;"\']+)["\']?\s*;', snippet.read_text(encoding="utf-8")
    )
    if aliases != [html_container + "/"]:
        raise UpgradeError("当前AutoJobs静态目录与安装记录不一致。")
    return {"frontend": html, "site": site, "snippet": snippet}


def protected_files(
    installed: Path, state: Dict[str, Any], paths: Dict[str, Path]
) -> Dict[str, str]:
    files = [
        installed / name
        for name in (".env.shared", "compose.shared.yml", "manifest.json")
    ]
    files.extend(
        [installed / ".autojobs-install/state.json", paths["site"], paths["snippet"]]
    )
    return {str(path): sha(path) for path in files}


def unchanged(records: Dict[str, str]) -> None:
    if any(sha(Path(path)) != expected for path, expected in records.items()):
        raise UpgradeError("原配置在升级期间发生变化，已停止继续发布。")


def probe(
    command: List[str], source: bytes, validate: bool = False, *, expected_image: str
) -> Dict[str, Any]:
    output = image_python(
        command, source, expected_image, ["--validate"] if validate else []
    )
    result = json.loads(output)
    if result.get("ok") is not True or any(key not in result for key in SNAPSHOT_KEYS):
        raise UpgradeError("数据库只读兼容检查未通过。")
    return result


def image_python(
    command: List[str],
    source: bytes,
    expected_image: str,
    arguments: Optional[List[str]] = None,
    run_options: Optional[List[str]] = None,
) -> str:
    """在已核验镜像中执行固定入口；不会采用可漂移标签启动临时容器。"""
    configuration = json.loads(run(command + ["config", "--format", "json"]))
    definition = configuration["services"]["autojobs-api"]
    if (
        definition.get("build")
        or definition.get("depends_on")
        or definition.get("pull_policy") != "never"
    ):
        raise UpgradeError("只读探针必须使用禁止构建和拉取、无额外依赖的现有服务配置。")
    if (
        not re.fullmatch(r"sha256:[a-f0-9]{64}", expected_image)
        or inspect(definition["image"])["Id"] != expected_image
    ):
        raise UpgradeError("探针镜像身份已变化，未连接数据库。")
    # 旧版Compose的run不支持--pull；沿用never策略，并固定不可变ID消除标签竞态。
    with tempfile.TemporaryDirectory(prefix="autojobs-upgrade-probe-") as temporary:
        override = Path(temporary) / "probe-image.json"
        save(
            override,
            {
                "services": {
                    "autojobs-api": {"image": expected_image, "pull_policy": "never"}
                }
            },
        )
        output = run(
            command
            + [
                "-f",
                str(override),
                "run",
                "--rm",
                "-T",
                "--no-deps",
            ]
            + (run_options or [])
            + [
                "--entrypoint",
                "python",
                "autojobs-api",
                "-",
            ]
            + (arguments or []),
            input_bytes=source,
            timeout=600,
        )
    return output


def stop_migration(operation_id: str, expected_image: str) -> None:
    """宿主命令中断不代表容器退出；恢复前确认本事务迁移进程已停止。"""
    if not re.fullmatch(r"[a-f0-9]{32}", operation_id):
        raise UpgradeError("迁移操作身份无效。")
    name = "autojobs-migration-" + operation_id
    ids = run(
        DOCKER
        + ["container", "ls", "--all", "--quiet", "--filter", "name=^/" + name + "$"]
    ).split()
    if not ids:
        return
    if len(ids) != 1:
        raise UpgradeError("迁移容器身份不唯一，未操作未知容器。")
    current = inspect(ids[0])
    if (
        current["Image"] != expected_image
        or current["Config"].get("Labels", {}).get("com.autojobs.upgrade.transaction")
        != operation_id
    ):
        raise UpgradeError("迁移容器身份不匹配，未操作未知容器。")
    run(DOCKER + ["container", "rm", "--force", ids[0]], timeout=90)


def migrate(
    command: List[str],
    expected_image: str,
    operation_id: str,
    source: bytes,
    frozen: Dict[str, Any],
) -> None:
    stop_migration(operation_id, expected_image)
    expected = {
        key: frozen[key]
        for key in ("identity", "settings_sha256", "environment_sha256")
    }
    try:
        image_python(
            command,
            source,
            expected_image,
            arguments=["--migrate", json.dumps(expected, sort_keys=True)],
            run_options=[
                "--name",
                "autojobs-migration-" + operation_id,
                "--label",
                "com.autojobs.upgrade.transaction=" + operation_id,
            ],
        )
    finally:
        stop_migration(operation_id, expected_image)


def same_snapshot(before: Dict[str, Any], after: Dict[str, Any]) -> bool:
    return all(before.get(key) == after.get(key) for key in SNAPSHOT_KEYS)


def identity(
    snapshot: Dict[str, Any],
    installation_id: str,
    expected_revision: str = SOURCE_REVISION,
) -> None:
    if snapshot["identity"] != {
        "database": "autojobs",
        "user": "autojobs",
        "schema": "public",
        "comment": "autojobs-install:" + installation_id,
    }:
        raise UpgradeError("数据库身份与本次AutoJobs安装不一致。")
    if snapshot["revision"] != [expected_revision]:
        raise UpgradeError("数据库迁移版本与本次升级阶段不一致。")


def backup_files(
    destination: Path,
    installed: Path,
    paths: Dict[str, Path],
    protected: Dict[str, str],
) -> Dict[str, Any]:
    files = {}
    for number, name in enumerate(
        list(protected)
        + [str(installed / entry) for entry in ("install.sh", "install-container.sh")]
    ):
        source = plain_path(name)
        target = destination / f"file-{number:02d}.backup"
        atomic(target, source.read_bytes())
        files[name] = {
            "backup": str(target),
            "sha256": sha(target),
            "mode": stat.S_IMODE(source.stat().st_mode),
        }
    index = paths["frontend"] / "index.html"
    atomic(destination / "index.before", index.read_bytes())
    with tarfile.open(str(destination / "frontend.before.tar"), "x") as archive:
        for path in sorted(paths["frontend"].rglob("*")):
            plain_path(str(path), directory=path.is_dir())
            archive.add(
                str(path),
                arcname=str(path.relative_to(paths["frontend"])),
                recursive=False,
            )
    return files


def backup_database(
    destination: Path, configuration: Dict[str, Any], settings: Dict[str, str]
) -> Dict[str, Any]:
    connection = configuration["services"]["autojobs-api"]["environment"][
        "AUTOJOBS_DATABASE_URL"
    ]
    parsed = urlsplit(connection)
    if (
        parsed.scheme != "postgresql+psycopg"
        or parsed.hostname != settings["postgres_container"]
        or parsed.port not in (None, 5432)
        or unquote(parsed.username or "") != "autojobs"
        or parsed.path != "/autojobs"
        or not parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise UpgradeError("数据库备份目标不是已确认的AutoJobs专用数据库。")
    password = unquote(parsed.password)
    if any(character in password for character in ("\n", "\r", "\x00")):
        raise UpgradeError("数据库凭据格式不受当前安全备份入口支持。")
    archive = destination / "autojobs.dump"
    with archive.open("xb") as output:
        run(
            DOCKER
            + [
                "exec",
                "-i",
                settings["postgres_container"],
                "sh",
                "-c",
                "IFS= read -r PGPASSWORD; export PGPASSWORD; exec pg_dump -h 127.0.0.1 -U autojobs -d autojobs -Fc --create",
            ],
            input_bytes=(password + "\n").encode("utf-8"),
            stdout_file=output,
            timeout=600,
        )
        output.flush()
        os.fsync(output.fileno())
    if archive.stat().st_size < 5:
        raise UpgradeError("数据库备份为空。")
    with archive.open("rb") as source:
        # --list只读取TOC就退出；排空剩余归档避免Docker26提前关闭stdin导致假失败。
        # 必须保留pg_restore原退出码，损坏归档不能因cat成功变成通过。
        run(
            DOCKER
            + [
                "exec",
                "-i",
                settings["postgres_container"],
                "sh",
                "-c",
                RESTORE_LIST_SCRIPT,
            ],
            stdin_file=source,
        )
    return {
        "path": str(archive),
        "sha256": sha(archive),
        "size": archive.stat().st_size,
    }


def prepare_assets(bundle: Path, manifest: Dict[str, Any], frontend: Path) -> None:
    for relative, record in manifest["files"].items():
        if not relative.startswith("frontend/") or relative == "frontend/index.html":
            continue
        target = safe_target(frontend / relative[len("frontend/") :])
        if target.exists() and sha(target) != record["sha256"]:
            raise UpgradeError("新旧静态资源同名但内容不同；未覆盖原资源。")
        if not target.exists():
            pending = []
            directory = target.parent
            while not directory.exists():
                pending.append(directory)
                directory = directory.parent
            for directory in reversed(pending):
                directory.mkdir(mode=0o755)
                # 全局私密umask不能使新静态子目录无法被Nginx读取。
                os.chmod(str(directory), 0o755)
            atomic(target, (bundle / relative).read_bytes(), 0o644)


def wait_api(command: List[str]) -> None:
    source = (
        "import urllib.request,urllib.error\n"
        "try: urllib.request.urlopen('http://127.0.0.1:8000/api/auth/session',timeout=3)\n"
        "except urllib.error.HTTPError as error:\n"
        " if error.code==401: raise SystemExit(0)\n"
        "raise SystemExit(1)\n"
    )
    for _ in range(20):
        try:
            run(
                command + ["exec", "-T", "autojobs-api", "python", "-c", source],
                timeout=10,
            )
            return
        except UpgradeError:
            time.sleep(1)
    raise UpgradeError("新API未在就绪窗口内启动。")


def _public_ready_once(url: str, index_digest: str) -> None:
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.username
        or parsed.password
        or parsed.path != "/autojobs/"
        or parsed.query
        or parsed.fragment
    ):
        raise UpgradeError("已安装公网地址格式无效。")
    for suffix, expected in (("", 200), ("api/auth/session", 401)):
        try:
            with urllib.request.urlopen(url + suffix, timeout=20) as response:
                status, final_url = response.status, response.url
                body = response.read(8 * 1024 * 1024 + 1)
        except urllib.error.HTTPError as error:
            status, final_url, body = error.code, error.url, b""
        except (OSError, urllib.error.URLError) as exc:
            raise UpgradeError("公网HTTPS校验失败；未绕过证书校验。") from exc
        if status != expected or final_url != url + suffix:
            raise UpgradeError("公网入口返回状态或路径不符合预期。")
        if not suffix and hashlib.sha256(body).hexdigest() != index_digest:
            raise UpgradeError("公网首页与候选前端不一致。")


def public_ready(url: str, index_digest: str) -> None:
    # Docker重建后旧DNS缓存最多持续一段时间；有限等待，不能误判为需要降级。
    deadline = time.monotonic() + 45
    while True:
        try:
            _public_ready_once(url, index_digest)
            return
        except UpgradeError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(2)
