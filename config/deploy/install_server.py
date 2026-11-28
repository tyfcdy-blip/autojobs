"""共享服务器的全新安装入口；所有生产写操作由操作者显式选择子命令。"""

from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import json
import os
import re
import secrets
import stat
import sys
import uuid
import warnings
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator
from urllib.parse import urlsplit

from install_database import (
    DatabaseInstallError,
    default_admin_user,
    ensure_database,
    inspect_database,
)
from install_nginx import NginxConfigError, patch_site, plan_nginx_change
from install_runtime import (
    create_accounts,
    public_ready,
    require_idle,
    verify_database_identity,
    wait_api,
)
from install_support import (
    InstallError,
    atomic_write,
    digest,
    mapped_path,
    plain_path,
    private_json,
    run,
    verify_bundle,
    verify_loaded_image,
)

INCLUDE = "/etc/nginx/conf.d/autojobs.locations.inc"
STATE_DIR = ".autojobs-install"


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("check", "install", "start", "status", "rollback")
    )
    parser.add_argument(
        "--bundle-dir", type=Path, default=Path(__file__).resolve().parent
    )
    parser.add_argument("--nginx-container", default="nginx")
    parser.add_argument("--postgres-container", default="muyaju-data-reservoir-db-1")
    parser.add_argument("--proxy-network", default="basic_basic_net")
    parser.add_argument("--database-network", default="muyaju-data-reservoir_database")
    parser.add_argument("--project-name", default="autojobs-shared")
    parser.add_argument("--public-url", default="https://ai.muyaju.net/autojobs/")
    parser.add_argument("--database-admin", default=None)
    return parser.parse_args()


def settings(options: argparse.Namespace) -> dict[str, str]:
    for name in (
        "nginx_container",
        "postgres_container",
        "proxy_network",
        "database_network",
        "project_name",
    ):
        if not re.fullmatch(
            r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,100}", getattr(options, name)
        ):
            raise InstallError("容器、网络或项目名称包含非法字符。")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,100}", options.project_name):
        raise InstallError("Compose项目名限小写字母、数字、下划线和连字符。")
    url = urlsplit(options.public_url)
    if (
        url.scheme != "https"
        or url.username
        or url.password
        or url.query
        or url.fragment
        or url.path != "/autojobs/"
        or not url.hostname
        or not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,252}", url.hostname)
        or any(char.isspace() for char in options.public_url)
    ):
        raise InstallError(
            "公网地址需为 https://域名[:端口]/autojobs/，不能含账号、查询或片段。"
        )
    if url.port is not None and not 1 <= url.port <= 65535:
        raise InstallError("公网地址端口无效。")
    return {
        name: getattr(options, name)
        for name in (
            "nginx_container",
            "postgres_container",
            "proxy_network",
            "database_network",
            "project_name",
            "public_url",
        )
    }


def load_state(folder: Path, configured: dict[str, str]) -> dict[str, Any]:
    path = plain_path(folder / STATE_DIR / "state.json")
    if not path.exists():
        return {}
    if stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise InstallError("安装状态包含秘密，权限必须为600；请先修正权限再继续。")
    state = json.loads(path.read_text("utf-8"))
    if state.get("settings") != configured or state.get("bundle_sha256") != digest(
        folder / "manifest.json"
    ):
        raise InstallError(
            "本目录安装状态属于不同配置或发布包；不支持把新包覆盖在原安装目录上。"
        )
    return state


@contextmanager
def installation_lock(folder: Path) -> Iterator[None]:
    import fcntl

    directory = plain_path(folder / STATE_DIR)
    directory.mkdir(mode=0o700, exist_ok=True)
    if stat.S_IMODE(directory.stat().st_mode) & 0o077:
        raise InstallError("安装状态目录权限必须为700。")
    path = plain_path(directory / "install.lock")
    with path.open("a") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise InstallError("另一个安装操作正在执行，请等待其结束。") from exc
        yield


def compose_command(folder: Path, configured: dict) -> list:
    return [
        "docker",
        "compose",
        "--project-name",
        configured["project_name"],
        "--env-file",
        str(folder / ".env.shared"),
        "-f",
        str(folder / "compose.shared.yml"),
    ]


def container_details(name: str) -> dict:
    # 只读取公开结构，不导出容器环境里的密码。
    template = '{"mounts":{{json .Mounts}},"networks":{{json .NetworkSettings.Networks}},"running":{{json .State.Running}}}'
    result = json.loads(run(["docker", "inspect", "--format", template, name]))
    if not result["running"]:
        raise InstallError("现有Nginx或数据库容器未运行；不自动重启其他项目。")
    return result


def check_runtime() -> None:
    if sys.platform != "linux" or os.geteuid() != 0:
        raise InstallError("请在Linux服务器使用root运行；本脚本不在Windows本机部署。")
    engine = json.loads(
        run(
            [
                "docker",
                "info",
                "--format",
                '{"os":{{json .OSType}},"arch":{{json .Architecture}}}',
            ]
        )
    )
    if engine["os"] != "linux" or engine["arch"] not in ("x86_64", "amd64"):
        raise InstallError("部署包仅支持Linux x86_64服务器。")
    run(["docker", "compose", "version", "--short"])


def preflight(folder: Path, configured: dict, state: dict) -> dict:
    nginx = container_details(configured["nginx_container"])
    postgres = container_details(configured["postgres_container"])
    if (
        configured["proxy_network"] not in nginx["networks"]
        or configured["database_network"] not in postgres["networks"]
    ):
        raise InstallError("指定的现有网络与容器不一致。")
    for network in (configured["proxy_network"], configured["database_network"]):
        run(["docker", "network", "inspect", network, "--format", "{{.Name}}"])
        ids = run(["docker", "ps", "-aq", "--filter", "network=" + network]).split()
        for identifier in ids:
            details = json.loads(
                run(
                    [
                        "docker",
                        "inspect",
                        identifier,
                        "--format",
                        '{"networks":{{json .NetworkSettings.Networks}},"labels":{{json .Config.Labels}}}',
                    ]
                )
            )
            aliases = [
                alias
                for entry in details["networks"].values()
                for alias in (entry.get("Aliases") or [])
            ]
            if "autojobs-api" in aliases and (
                not state
                or details["labels"].get("com.docker.compose.project")
                != configured["project_name"]
            ):
                raise InstallError(
                    "共享网络已存在autojobs-api别名，拒绝与其他安装冲突。"
                )
    existing = run(
        [
            "docker",
            "ps",
            "-aq",
            "--filter",
            "label=com.docker.compose.project=" + configured["project_name"],
        ]
    ).strip()
    if existing and not state:
        raise InstallError("同名Compose项目已存在但本目录无安装状态，拒绝接管。")
    dump = run(["docker", "exec", configured["nginx_container"], "nginx", "-T"])
    planned = plan_nginx_change(
        dump, domain=urlsplit(configured["public_url"]).hostname, include_path=INCLUDE
    )
    site = mapped_path(planned.source_path, nginx["mounts"], directory_mount=True)
    original = site.read_bytes().decode("utf-8")
    if original.replace("\r\n", "\n").rstrip("\n") != planned.original_text.replace(
        "\r\n", "\n"
    ).rstrip("\n"):
        raise InstallError("Nginx配置与宿主文件不一致，可能正在被其他管理员修改。")
    change = patch_site(
        original,
        domain=urlsplit(configured["public_url"]).hostname,
        include_path=INCLUDE,
        source_path=planned.source_path,
    )
    snippet = mapped_path(INCLUDE, nginx["mounts"], directory_mount=True)
    html = mapped_path("/etc/nginx/html", nginx["mounts"])
    if not html.is_dir() or not snippet.parent.is_dir():
        raise InstallError("Nginx静态目录或配置目录不存在。")
    if (snippet.exists() or change.already_present) and not state.get("nginx"):
        raise InstallError("已有AutoJobs入口或片段无本次安装记录，拒绝覆盖。")
    if (folder / ".env.shared").exists() and not state:
        raise InstallError(
            "目录已有真实环境配置但没有安装记录，拒绝覆盖；请使用新的完整安装包目录。"
        )
    return {"site": site, "snippet": snippet, "html": html, "change": change}


def prepare_files(
    folder: Path, configured: dict, state: dict, manifest: dict, layout: dict
) -> None:
    release = layout["html"] / "autojobs" / "releases" / state["installation_id"]
    plain_path(release)
    release.mkdir(parents=True, exist_ok=True, mode=0o755)
    for relative, record in manifest["files"].items():
        if not relative.startswith("frontend/"):
            continue
        destination = plain_path(release / relative[len("frontend/") :])
        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
        if destination.exists() and digest(destination) != record["sha256"]:
            raise InstallError("本次静态发布目录存在不同内容，拒绝覆盖。")
        if not destination.exists():
            atomic_write(destination, (folder / relative).read_bytes(), 0o644)
    config = environment_content(configured, state, manifest)
    path = plain_path(folder / ".env.shared")
    if path.exists() and path.read_bytes() != config:
        raise InstallError("环境配置已被修改，拒绝重写；请核对本次安装状态。")
    atomic_write(path, config)


def environment_content(configured: dict, state: dict, manifest: dict) -> bytes:
    url = urlsplit(configured["public_url"])
    return (
        f"AUTOJOBS_SERVER_IMAGE={manifest['image']['tag']}\n"
        f"AUTOJOBS_PROXY_NETWORK={configured['proxy_network']}\n"
        f"AUTOJOBS_DATABASE_NETWORK={configured['database_network']}\n"
        f"AUTOJOBS_DATABASE_URL=postgresql+psycopg://autojobs:{state['database_password']}@{configured['postgres_container']}:5432/autojobs\n"
        f"AUTOJOBS_ALLOWED_ORIGINS='[\"https://{url.netloc}\"]'\n"
        f"AUTOJOBS_NOTIFICATION_KEY={state['notification_key']}\n"
    ).encode()


def validate_environment(
    folder: Path, configured: dict, state: dict, manifest: dict, required: bool
) -> None:
    path = plain_path(folder / ".env.shared")
    if not path.exists():
        if required:
            raise InstallError("本次安装环境配置缺失；请先运行install恢复。")
        return
    if path.read_bytes() != environment_content(configured, state, manifest):
        raise InstallError(
            "环境配置已改变，拒绝将启动或回退操作应用到其他数据库/项目。"
        )
    if stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise InstallError("环境配置含秘密，权限必须为600。")


def apply_nginx(
    folder: Path, configured: dict, state: dict, layout: dict, save: Callable[[], None]
) -> None:
    site, snippet = layout["site"], layout["snippet"]
    rendered = (
        (folder / "nginx.shared.conf.template")
        .read_text("utf-8")
        .replace(
            "__AUTOJOBS_HTML_ROOT__",
            "/etc/nginx/html/autojobs/releases/" + state["installation_id"],
        )
        .encode()
    )
    if not state.get("nginx"):
        if site.read_bytes() != layout["change"].original_text.encode():
            raise InstallError("预检后站点已被修改；本次未覆盖，请重新检查。")
        backup = folder / STATE_DIR / "site.before"
        if backup.exists():
            raise InstallError("备份文件已存在但缺少对应记录，请先核查安装状态。")
        atomic_write(backup, site.read_bytes())
        state["nginx"] = {
            "site": str(site),
            "container_site": layout["change"].source_path,
            "snippet": str(snippet),
            "before_sha256": digest(site),
            "after_sha256": hashlib.sha256(
                layout["change"].updated_text.encode()
            ).hexdigest(),
            "snippet_sha256": hashlib.sha256(rendered).hexdigest(),
            "mode": stat.S_IMODE(site.stat().st_mode),
        }
        save()
    change = state["nginx"]
    if change["site"] != str(site) or change["snippet"] != str(snippet):
        raise InstallError("Nginx挂载或目标文件发生变化，拒绝自动修改。")
    if digest(site) not in (change["before_sha256"], change["after_sha256"]):
        raise InstallError("Nginx站点已被其他人修改；请先核查差异。")
    if snippet.exists() and digest(snippet) != change["snippet_sha256"]:
        raise InstallError("AutoJobs片段已被修改；拒绝覆盖。")
    atomic_write(snippet, rendered, 0o644)
    if digest(site) == change["before_sha256"]:
        atomic_write(site, layout["change"].updated_text.encode(), change["mode"])
    try:
        run(["docker", "exec", configured["nginx_container"], "nginx", "-t"])
        run(["docker", "exec", configured["nginx_container"], "nginx", "-s", "reload"])
    except InstallError:
        restore_nginx(folder, configured, state)
        raise InstallError(
            "Nginx检查或重载失败，已恢复本次修改前的配置。其他步骤保留，可核查后重跑。"
        ) from None


def restore_nginx(folder: Path, configured: dict, state: dict) -> None:
    change = state.get("nginx")
    if not change:
        return
    site, snippet = (
        plain_path(Path(change["site"])),
        plain_path(Path(change["snippet"])),
    )
    backup = plain_path(folder / STATE_DIR / "site.before")
    if digest(backup) != change["before_sha256"]:
        raise InstallError("原配置备份校验失败；未执行回退。")
    if digest(site) not in (change["before_sha256"], change["after_sha256"]):
        raise InstallError(
            "站点已被其他人修改；拒绝覆盖。请保留备份并人工合并撤销AutoJobs include。"
        )
    if snippet.exists() and digest(snippet) != change["snippet_sha256"]:
        raise InstallError("新增片段已被其他人修改；拒绝删除。请人工核查后回退。")
    atomic_write(site, backup.read_bytes(), change["mode"])
    if snippet.exists():
        snippet.unlink()
    run(["docker", "exec", configured["nginx_container"], "nginx", "-t"])
    run(["docker", "exec", configured["nginx_container"], "nginx", "-s", "reload"])


def verify_resource_ownership(folder: Path, configured: dict, state: dict) -> None:
    change = state.get("nginx")
    if change:
        mounts = container_details(configured["nginx_container"])["mounts"]
        if mapped_path(change["container_site"], mounts, directory_mount=True) != Path(
            change["site"]
        ) or mapped_path(INCLUDE, mounts, directory_mount=True) != Path(
            change["snippet"]
        ):
            raise InstallError("Nginx挂载已改变，拒绝操作原路径或接管新站点。")
        site, snippet = Path(change["site"]), Path(change["snippet"])
        if digest(site) not in (change["before_sha256"], change["after_sha256"]):
            raise InstallError("站点已被其他管理员修改，拒绝自动启动或回退。")
        if snippet.exists() and digest(snippet) != change["snippet_sha256"]:
            raise InstallError("AutoJobs片段已被修改，拒绝自动启动或回退。")
        if state.get("phase") in ("installed", "started") and (
            not snippet.exists() or digest(site) != change["after_sha256"]
        ):
            raise InstallError("安装记录与Nginx入口不一致，请先核查配置。")
    identifiers = run(
        [
            "docker",
            "ps",
            "-aq",
            "--filter",
            "label=com.docker.compose.project=" + configured["project_name"],
        ]
    ).split()
    for identifier in identifiers:
        labels = json.loads(
            run(
                [
                    "docker",
                    "inspect",
                    identifier,
                    "--format",
                    "{{json .Config.Labels}} ",
                ]
            )
        )
        if labels.get("com.docker.compose.project.working_dir") != str(folder):
            raise InstallError("同名Compose容器属于其他安装目录，拒绝接管。")


def rollback_services(folder: Path, configured: dict, state: dict) -> None:
    compose = compose_command(folder, configured)
    # 先拒绝已知活动，再冻结入口、复查竞态；拒绝时恢复原来运行的服务。
    require_idle(compose)
    running = set(run([*compose, "ps", "--services", "--status", "running"]).split())
    original_services = sorted(running & {"autojobs-api", "autojobs-control"})
    try:
        run([*compose, "stop", "autojobs-control"])
        run([*compose, "stop", "autojobs-api"])
        require_idle(compose)
        restore_nginx(folder, configured, state)
    except (InstallError, OSError):
        if original_services:
            try:
                run([*compose, "up", "-d", *original_services])
            except InstallError as exc:
                raise InstallError(
                    "回退被拒绝且原服务恢复失败；保留配置和数据库，请检查Docker并手动恢复本项目服务。"
                ) from exc
        raise


def install(
    folder: Path,
    configured: dict,
    state: dict,
    manifest: dict,
    layout: dict,
    admin: str,
) -> None:
    if state:
        verify_resource_ownership(folder, configured, state)
    if state.get("phase") in ("installed", "started"):
        print("本目录已安装完成；未重复修改。可运行status查看，或start启动调度。")
        return

    def save() -> None:
        private_json(folder / STATE_DIR / "state.json", state)

    if not state:
        state.update(
            {
                "settings": configured,
                "bundle_sha256": digest(folder / "manifest.json"),
                "installation_id": uuid.uuid4().hex,
                "database_password": secrets.token_hex(32),
                "notification_key": base64.urlsafe_b64encode(
                    secrets.token_bytes(32)
                ).decode(),
                "phase": "prepared",
            }
        )
        save()
    print("[1/5] 导入并核对离线镜像。", flush=True)
    run(["docker", "load", "--input", str(folder / "server-image.tar")], timeout=600)
    verify_loaded_image(folder, manifest["image"]["tag"])
    print("[2/5] 准备本次安装专用数据库。", flush=True)
    admin_password = None
    try:
        inspect_database(run, configured["postgres_container"], admin)
    except (DatabaseInstallError, InstallError):
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            admin_password = getpass.getpass(
                "数据库管理员密码（仅在连接需要时输入，不保存）："
            )

    def checkpoint(stage: str) -> None:
        state["database_stage"] = stage
        save()

    ensure_database(
        run,
        container=configured["postgres_container"],
        admin_user=admin,
        password=state["database_password"],
        installation_id=state["installation_id"],
        checkpoint=checkpoint,
        admin_password=admin_password,
    )
    prepare_files(folder, configured, state, manifest, layout)
    compose = compose_command(folder, configured)
    run([*compose, "config", "--quiet"])
    print("[3/5] 创建表并设置两个管理员。密码仅在当前终端隐藏输入。", flush=True)
    run([*compose, "run", "--rm", "-T", "migrate"], timeout=180)
    state["migrated"] = True
    save()
    create_accounts(compose)
    print("[4/5] 启动API并接入现有HTTPS站点。", flush=True)
    run([*compose, "up", "-d", "autojobs-api"])
    wait_api(compose)
    layout = preflight(folder, configured, state)
    apply_nginx(folder, configured, state, layout, save)
    state["phase"] = "installed"
    save()
    print("[5/5] 安装完成：" + configured["public_url"], flush=True)
    print(
        "请先用浏览器检查新网页及原有项目；确认正常后运行 bash install.sh start 开启调度。"
    )


def main() -> int:
    options = arguments()
    try:
        configured = settings(options)
        folder = plain_path(options.bundle_dir)
        manifest = verify_bundle(folder)
        state = load_state(folder, configured)
        check_runtime()
        if state:
            validate_environment(
                folder,
                configured,
                state,
                manifest,
                options.action in ("start", "rollback"),
            )
        if options.action in ("start", "rollback"):
            verify_loaded_image(folder, manifest["image"]["tag"])
            if state:
                verify_resource_ownership(folder, configured, state)
                verify_database_identity(
                    compose_command(folder, configured), state["installation_id"]
                )
        if options.action == "status":
            print("安装状态：" + state.get("phase", "未安装"))
            if state and (folder / ".env.shared").exists():
                print(run([*compose_command(folder, configured), "ps"]))
            return 0
        if options.action in ("check", "install"):
            layout = preflight(folder, configured, state)
            admin = options.database_admin or default_admin_user(
                run, configured["postgres_container"]
            )
            if options.action == "check":
                inventory = inspect_database(
                    run, configured["postgres_container"], admin
                )
                if (inventory["role"] or inventory["database"]) and not state:
                    raise InstallError(
                        "autojobs库或角色已存在且没有本次安装状态，拒绝接管。"
                    )
                print(
                    "检查通过：离线包、Docker、网络、挂载与唯一HTTPS站点可用；未执行安装。"
                )
                return 0
        with installation_lock(folder):
            # 加锁后重读，避免另一进程在预检期间刚完成安装。
            state = load_state(folder, configured)
            if options.action == "install":
                layout = preflight(folder, configured, state)
                install(folder, configured, state, manifest, layout, admin)
            elif not state or not state.get("migrated"):
                raise InstallError("当前目录尚未完成应用准备，请先运行install。")
            elif options.action == "start":
                if state["phase"] not in ("installed", "started"):
                    raise InstallError(
                        "站点安装尚未完成或已回退，请先运行install恢复。"
                    )
                compose = compose_command(folder, configured)
                run([*compose, "up", "-d", "autojobs-api"])
                wait_api(compose)
                public_ready(configured["public_url"])
                run([*compose, "up", "-d", "autojobs-control"])
                state["phase"] = "started"
                private_json(folder / STATE_DIR / "state.json", state)
                print("调度已启动：" + configured["public_url"])
            elif options.action == "rollback":
                rollback_services(folder, configured, state)
                state["phase"] = "rolled_back"
                private_json(folder / STATE_DIR / "state.json", state)
                print(
                    "已停止AutoJobs并撤回本次Nginx入口；独立库、账号、密钥及备份均保留。"
                )
        return 0
    except (
        InstallError,
        DatabaseInstallError,
        NginxConfigError,
        OSError,
        ValueError,
        KeyError,
        EOFError,
        getpass.GetPassWarning,
    ) as exc:
        if isinstance(exc, (InstallError, DatabaseInstallError, NginxConfigError)):
            print("未完成：" + str(exc), file=sys.stderr)
        else:
            print(
                "未完成：输入、文件或运行环境不符合要求；请保留安装状态检查，不显示敏感原始异常。",
                file=sys.stderr,
            )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
