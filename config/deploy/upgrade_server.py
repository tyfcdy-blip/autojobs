"""只替换已有AutoJobs程序的升级编排；宿主Python3.6标准库入口。"""
# ruff: noqa: UP006, UP035, UP045 -- Python3.6运行时不支持内置泛型或联合类型运算。

import argparse
import json
import os
import re
import shlex
import stat
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

from install_container import BootstrapError, image_identity, plain_path, verify_payload
from upgrade_nginx import apply_proxy, plan_proxy, prepare_proxy, verify_proxy
from upgrade_site import (
    accepted_previous,
    build_site_context,
    store_site_context,
    verify_site_context,
)
from upgrade_support import (
    DOCKER,
    SERVICES,
    SOURCE_REVISION,
    TARGET_REVISION,
    UpgradeError,
    atomic,
    backup_database,
    backup_files,
    compose,
    containers,
    ensure_runtime_preserved,
    identity,
    inspect,
    layout,
    migrate,
    prepare_assets,
    private_path,
    probe,
    protected_files,
    public_ready,
    reject_external_configuration,
    run,
    safe_target,
    same_snapshot,
    save,
    sha,
    stop_migration,
    unchanged,
    validate_container,
    wait_api,
)

REQUIRED = {
    "upgrade.sh",
    "upgrade_server.py",
    "upgrade_support.py",
    "upgrade_probe.py",
    "upgrade_nginx.py",
    "upgrade_site.py",
}
MIGRATION_PHASES = {"migrating", "migrated", "migration_blocked", "verified"}
OPEN_PHASES = {
    "opening_api",
    "api_open",
    "starting_control",
    "complete",
    "recovery_blocked",
}


def read_state(installed: Path) -> Dict[str, Any]:
    private_path(installed / ".autojobs-install", directory=True)
    private_path(installed / ".env.shared")
    path = private_path(installed / ".autojobs-install/state.json")
    state = json.loads(path.read_text(encoding="utf-8"))
    if (
        state.get("phase") not in ("started", "installed")
        or not re.fullmatch(r"[a-f0-9]{32}", state.get("installation_id", ""))
        or state.get("bundle_sha256") != sha(installed / "manifest.json")
    ):
        raise UpgradeError("旧安装身份或清单不匹配；不能在新目录冒充旧安装。")
    configured = state.get("settings", {})
    for key in (
        "project_name",
        "nginx_container",
        "postgres_container",
        "proxy_network",
        "database_network",
    ):
        if not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}", configured.get(key, "")
        ):
            raise UpgradeError("旧安装设置不完整或格式无效。")
    if "nginx" not in state or "public_url" not in configured:
        raise UpgradeError("旧安装缺少已确认的入口记录。")
    return state


@contextmanager
def locks(installed: Path, directory: Path) -> Iterator[None]:
    import fcntl

    streams = []
    try:
        for path in (
            installed / ".autojobs-install/install.lock",
            directory / "upgrade.lock",
        ):
            safe_target(path)
            stream = path.open("a")
            streams.append(stream)
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise UpgradeError("另一个安装或升级操作尚未结束。") from exc
        yield
    finally:
        for stream in streams:
            stream.close()


def journal_path(installed: Path) -> Path:
    return installed / ".autojobs-upgrade/current.json"


def load_journal(installed: Path) -> Optional[Dict[str, Any]]:
    path = safe_target(journal_path(installed))
    if not path.exists():
        return None
    private_path(path)
    record = json.loads(path.read_text(encoding="utf-8"))
    if (
        record.get("installed_dir") != str(installed)
        or record.get("format_version") != 1
    ):
        raise UpgradeError("升级记录归属或格式无效。")
    return record


def active_override(previous: Optional[Dict[str, Any]]) -> Optional[Path]:
    if previous and previous["phase"] == "recovered" and previous.get("old_override"):
        return Path(previous["old_override"])
    return (
        Path(previous["candidate_override"])
        if previous and previous["phase"] == "complete"
        else None
    )


def expected_files(installed: Path, override: Optional[Path]) -> List[str]:
    return [str(installed / "compose.shared.yml")] + (
        [str(override)] if override else []
    )


def supported_source(snapshot: Dict[str, Any], installation_id: str) -> str:
    revisions = snapshot.get("revision")
    if revisions not in ([SOURCE_REVISION], [TARGET_REVISION]):
        raise UpgradeError(
            "源数据库版本不在本升级包支持的0004/0005范围；旧版请先使用2.0.1升级包。"
        )
    revision = revisions[0]
    identity(snapshot, installation_id, revision)
    return revision


def proxy_state(
    state: Dict[str, Any], previous: Optional[Dict[str, Any]]
) -> Dict[str, Any]:
    """承接已核验的上一轮片段摘要，不改初次安装记录或接管未知文件。"""
    if not previous or not previous.get("proxy"):
        return state
    restored = previous["phase"] == "recovered"
    if restored:
        unchanged_configuration(previous)
        if (
            sha(Path(previous["frontend"]) / "index.html")
            != previous["old_index_sha256"]
        ):
            raise UpgradeError("已恢复的旧首页已被修改，拒绝重新升级。")
    elif previous["phase"] != "complete":
        raise UpgradeError("代理承接要求上次升级已完成或已安全恢复。")
    proxy = previous["proxy"]
    if (
        proxy["snippet"] != state["nginx"]["snippet"]
        or proxy["site"] != state["nginx"]["site"]
    ):
        raise UpgradeError("上一轮代理归属与原安装不一致。")
    result = json.loads(json.dumps(state))
    result["nginx"]["snippet_sha256"] = (
        proxy["before_sha256"] if restored else proxy["after_sha256"]
    )
    # 仅承接已通过完整状态检查的事务基线；初装记录及原历史文件不回写。
    if "site_sha256" in proxy:
        result["nginx"]["after_sha256"] = proxy["site_sha256"]
    return result


def check(
    installed: Path, bundle: Path, previous: Optional[Dict[str, Any]],
    site_context: Optional[Dict[str, Any]] = None,
) -> Tuple[
    Dict[str, Any],
    Dict[str, Any],
    Dict[str, Path],
    List[str],
    Dict[str, Any],
    Dict[str, Any],
]:
    if previous and previous["phase"] not in ("complete", "recovered"):
        raise UpgradeError(
            "发现未完成升级；先查看status，迁移已开始时用同包resume，不得覆盖恢复记录。"
        )
    effective_previous = accepted_previous(previous, site_context) if site_context else previous
    inherited = previous.get("site_acceptance") if previous and previous["phase"] == "recovered" else None
    if site_context:
        verify_site_context(site_context)
    if inherited:
        if previous["bundle_sha256"] != sha(bundle / "manifest.json"):
            raise UpgradeError("已批准共享站点的恢复重试必须使用同一修复包。")
        verify_site_context(inherited)
    if previous and previous["phase"] == "complete":
        status(installed, effective_previous)
    manifest = verify_payload(bundle)
    if not REQUIRED <= manifest["files"].keys():
        raise UpgradeError("候选包缺少完整升级文件或校验清单。")
    state = read_state(installed)
    paths = layout(state)
    override = active_override(previous)
    command = compose(installed, state["settings"], override)
    configuration, existing = containers(
        command, installed, state["settings"], expected_files(installed, override)
    )
    reject_external_configuration(installed, configuration)
    tags = {configuration["services"][service]["image"] for service in SERVICES}
    if len(tags) != 1 or len({existing[service]["Image"] for service in SERVICES}) != 1:
        raise UpgradeError("原API与control必须使用同一已知镜像版本。")
    for service in SERVICES:
        if (
            inspect(configuration["services"][service]["image"])["Id"]
            != existing[service]["Image"]
        ):
            raise UpgradeError("原镜像不可用于恢复，拒绝开始升级。")
    # 旧宿主的证书库/TLS能力与应用镜像可能不同；停服前先验证同一条公网路径。
    public_ready(state["settings"]["public_url"], sha(paths["frontend"] / "index.html"))
    snapshot = probe(
        command,
        (bundle / "upgrade_probe.py").read_bytes(),
        expected_image=existing["autojobs-api"]["Image"],
    )
    supported_source(snapshot, state["installation_id"])
    if (site_context or inherited) and snapshot["revision"] != [TARGET_REVISION]:
        raise UpgradeError("共享站点批准仅支持0005同结构更新，不承接数据库迁移。")
    if snapshot["active_runs"]:
        raise UpgradeError("仍有运行、排队或待核实轮次；先处理完成，定时开关不必修改。")
    plan = plan_proxy(proxy_state(state, effective_previous), paths, bundle)
    if site_context or inherited:
        if plan["before_sha256"] != plan["after_sha256"]:
            raise UpgradeError("本次批准要求AutoJobs代理片段保持原字节，不能同时修改代理。")
        verify_site_context(site_context or inherited)
    return manifest, state, paths, command, configuration, existing


def install_guards(installed: Path, bundle: Path, record: Dict[str, Any]) -> None:
    target = str(bundle / "upgrade.sh")
    message = f"此安装已由升级器接管；禁止旧install/start/rollback造成降级。请使用：bash {target} status --installed-dir {installed}"
    content = (
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        f'if [ "${{1:-}}" = status ]; then exec bash {shlex.quote(target)} '
        f"status --installed-dir {shlex.quote(str(installed))}; fi\n"
        f"printf '%s\\n' {shlex.quote(message)} >&2\nexit 2\n"
    ).encode()
    import hashlib

    record["guards"] = {
        str(installed / name): hashlib.sha256(content).hexdigest()
        for name in ("install.sh", "install-container.sh")
    }
    save(journal_path(installed), record)
    for filename in record["guards"]:
        before = record["files"][filename]
        current = sha(Path(filename))
        if current == record["guards"][filename]:
            continue
        if current != before["sha256"]:
            raise UpgradeError("旧入口在升级期间改变，拒绝覆盖。")
        atomic(Path(filename), content, before["mode"])


def verify_guards(record: Dict[str, Any]) -> None:
    for filename, expected in record.get("guards", {}).items():
        if sha(Path(filename)) != expected:
            raise UpgradeError("升级后的旧入口保护已被修改；请保留现场核查。")


def stage(installed: Path, record: Dict[str, Any], phase: str) -> None:
    record["phase"] = phase
    save(journal_path(installed), record)


def unchanged_configuration(
    record: Dict[str, Any], changing_proxy: bool = False
) -> None:
    if record.get("site_acceptance"):
        verify_site_context(
            record["site_acceptance"],
            check_current=record.get("phase") not in ("complete", "recovered"),
        )
    if (
        record.get("candidate_override_sha256")
        and sha(Path(record["candidate_override"]))
        != record["candidate_override_sha256"]
    ):
        raise UpgradeError("本次升级镜像覆盖文件已改变，拒绝继续。")
    protected = dict(record["protected"])
    proxy = record.get("proxy")
    if proxy and changing_proxy:
        protected.pop(proxy["snippet"], None)
        if sha(Path(proxy["snippet"])) not in (
            proxy["before_sha256"],
            proxy["after_sha256"],
        ):
            raise UpgradeError("代理片段已被外部修改，拒绝覆盖现场。")
    unchanged(protected)


def verify_migrated(record: Dict[str, Any], snapshot: Dict[str, Any]) -> None:
    identity(snapshot, record["installation_id"], TARGET_REVISION)
    if not snapshot.get("migration_initial") or not same_snapshot(
        record["frozen"], snapshot.get("legacy_snapshot", {})
    ):
        raise UpgradeError("迁移后的原数据摘要或新增字段初始状态不符；保持服务冻结。")


def stop(command: List[str]) -> None:
    for service in reversed(SERVICES):
        run(command + ["stop", service], timeout=90)


def old_command(installed: Path, record: Dict[str, Any]) -> List[str]:
    override = Path(record["old_override"]) if record.get("old_override") else None
    return compose(installed, record["settings"], override)


def create_checked(
    command: List[str],
    installed: Path,
    settings: Dict[str, str],
    override: Optional[Path],
    expected_images: Dict[str, str],
    original_runtime: Dict[str, Any],
) -> None:
    run(command + ["create", "--no-build", "--pull", "never", *SERVICES], timeout=120)
    _, created = containers(
        command, installed, settings, expected_files(installed, override), running=False
    )
    for service in SERVICES:
        if created[service]["Image"] != expected_images[service]:
            raise UpgradeError("创建的容器镜像与已验证不可变ID不同，未启动任何服务。")
        ensure_runtime_preserved(original_runtime[service], created[service])


def restore_program(installed: Path, bundle: Path, record: Dict[str, Any]) -> None:
    if record["phase"] in ("complete", "recovered"):
        raise UpgradeError("已完成的升级不能通过recover无条件降级。")
    if record.get("migration_started"):
        # 即使命令超时，迁移可能已经提交；绝不根据宿主退出码推断可安全降级。
        stop_migration(record["operation_id"], record["candidate_image_id"])
        stop(compose(installed, record["settings"], Path(record["candidate_override"])))
        stage(installed, record, "migration_blocked")
        raise UpgradeError(
            "数据库迁移已开始；服务保持冻结，请用同包resume继续新版，禁止旧版接管。"
        )
    unchanged_configuration(record)
    if record["phase"] == "backed_up":
        # 尚未冻结的失败不能为了恢复而打断此时刚开始的原任务。
        stage(installed, record, "recovered")
        return
    settings = record["settings"]
    old = old_command(installed, record)
    candidate = compose(installed, settings, Path(record["candidate_override"]))
    # 先冻结当前入口，再判断是否可能出现了新版写入；绝不整库覆盖。
    stop(candidate)
    if record["phase"] in OPEN_PHASES:
        if not record.get("frozen"):
            raise UpgradeError("缺少冻结证据，不能自动回退。")
        current = probe(
            candidate,
            (bundle / "upgrade_probe.py").read_bytes(),
            expected_image=record["candidate_image_id"],
        )
        if not same_snapshot(record["frozen"], current):
            stage(installed, record, "recovery_blocked")
            raise UpgradeError(
                "新版开放后数据库已有变化；调度保持停止，禁止旧版接管或覆盖数据，请人工核查。"
            )
    for service in SERVICES:
        definition = json.loads(run(old + ["config", "--format", "json"]))["services"][
            service
        ]
        if inspect(definition["image"])["Id"] != record["old_images"][service]:
            raise UpgradeError("原镜像身份不可验证，不能自动回退。")
    for filename, metadata in record["files"].items():
        if filename not in record.get("guards", {}):
            continue
        if sha(Path(filename)) not in (record["guards"][filename], metadata["sha256"]):
            raise UpgradeError("旧入口文件已被外部修改，拒绝覆盖恢复。")
        if sha(Path(metadata["backup"])) != metadata["sha256"]:
            raise UpgradeError("旧入口备份校验失败。")
        atomic(Path(filename), Path(metadata["backup"]).read_bytes(), metadata["mode"])
    backup = Path(record["backup_dir"]) / "index.before"
    index = Path(record["frontend"]) / "index.html"
    if sha(backup) != record["old_index_sha256"] or sha(index) not in (
        record["old_index_sha256"],
        record["new_index_sha256"],
    ):
        raise UpgradeError("首页或首页备份已被修改，拒绝覆盖恢复。")
    atomic(index, backup.read_bytes(), record["index_mode"])
    create_checked(
        old,
        installed,
        settings,
        Path(record["old_override"]) if record.get("old_override") else None,
        record["old_images"],
        record["old_runtime"],
    )
    run(old + ["start", "autojobs-api"], timeout=120)
    wait_api(old)
    run(old + ["start", "autojobs-control"], timeout=120)
    containers(
        old,
        installed,
        settings,
        expected_files(
            installed,
            Path(record["old_override"]) if record.get("old_override") else None,
        ),
    )
    stage(installed, record, "recovered")
    print("原程序已恢复；数据库、配对和任务配置未回写。", flush=True)


def apply(installed: Path, bundle: Path, previous: Optional[Dict[str, Any]],
          site_context: Optional[Dict[str, Any]] = None) -> None:
    if (
        previous
        and previous["phase"] == "complete"
        and previous["bundle_sha256"] == sha(bundle / "manifest.json")
    ):
        verify_payload(bundle)
        status(installed, previous)
        print("同一升级包已完成，未重复更换程序。", flush=True)
        return
    if site_context:
        result = check(installed, bundle, previous, site_context=site_context)
    else:
        result = check(installed, bundle, previous)
    manifest, state, paths, old, configuration, existing = result
    image = manifest["image"]["tag"]
    if image in {configuration["services"][service]["image"] for service in SERVICES}:
        raise UpgradeError("升级镜像标签与原版本相同，必须使用独立标签。")
    present = run(DOCKER + ["image", "ls", "-q", "--filter", "reference=" + image])
    if not present:
        run(DOCKER + ["load", "--input", str(bundle / "server-image.tar")], timeout=600)
    candidate_id = image_identity(DOCKER, bundle, image)
    transaction = installed / ".autojobs-upgrade" / uuid.uuid4().hex
    transaction.mkdir(mode=0o700)
    if previous:
        if site_context or previous.get("site_acceptance"):
            original_journal = private_path(journal_path(installed)).read_bytes()
            if json.loads(original_journal.decode("utf-8")) != previous:
                raise UpgradeError("预检后历史升级记录已变化，未建立新事务。")
            if site_context:
                verify_site_context(site_context)
            # 审批锚定历史文件原始字节，不能重排JSON后冒充原历史。
            atomic(transaction / "previous.json", original_journal)
        else:
            save(transaction / "previous.json", previous)
    protected = protected_files(installed, state, paths)
    old_override = active_override(previous)
    if old_override:
        protected[str(old_override)] = sha(private_path(old_override))
    files = backup_files(transaction, installed, paths, protected)
    effective_previous = accepted_previous(previous, site_context) if site_context else previous
    proxy = prepare_proxy(
        plan_proxy(proxy_state(state, effective_previous), paths, bundle), transaction
    )
    override = transaction / "image-override.json"
    save(
        override,
        {"services": {service: {"image": candidate_id} for service in SERVICES}},
    )
    candidate = compose(installed, state["settings"], override)
    candidate_configuration = json.loads(
        run(candidate + ["config", "--format", "json"])
    )
    expected = json.loads(json.dumps(configuration))
    for service in SERVICES:
        expected["services"][service]["image"] = candidate_id
    if candidate_configuration != expected:
        raise UpgradeError("候选Compose除镜像外还改变了配置，拒绝升级。")
    record = {
        "format_version": 1,
        "operation_id": transaction.name,
        "installed_dir": str(installed),
        "bundle_dir": str(bundle),
        "bundle_sha256": sha(bundle / "manifest.json"),
        "settings": state["settings"],
        "installation_id": state["installation_id"],
        "candidate_override": str(override),
        "candidate_override_sha256": sha(override),
        "old_override": str(active_override(previous))
        if active_override(previous)
        else None,
        "old_images": {service: existing[service]["Image"] for service in SERVICES},
        "old_runtime": existing,
        "candidate_image": image,
        "candidate_image_id": candidate_id,
        "backup_dir": str(transaction),
        "protected": protected,
        "files": files,
        "proxy": proxy,
        "previous_journal": str(transaction / "previous.json") if previous else None,
        "source_revision": SOURCE_REVISION,
        "target_revision": TARGET_REVISION,
        "frontend": str(paths["frontend"]),
        "old_index_sha256": sha(paths["frontend"] / "index.html"),
        "new_index_sha256": manifest["files"]["frontend/index.html"]["sha256"],
        "index_mode": stat.S_IMODE((paths["frontend"] / "index.html").stat().st_mode),
        "phase": "backed_up",
    }
    if site_context:
        record["site_acceptance"] = store_site_context(
            site_context, transaction, files, transaction / "previous.json"
        )
    elif previous and previous["phase"] == "recovered" and previous.get("site_acceptance"):
        # 同包恢复重试沿用已批准的精确字节，仍重新冻结、备份和核对全配置图。
        record["site_acceptance"] = previous["site_acceptance"]
        verify_site_context(record["site_acceptance"])
    save(journal_path(installed), record)
    try:
        prepare_assets(bundle, manifest, paths["frontend"])
        unchanged(protected)
        if record.get("site_acceptance"):
            unchanged_configuration(record)
        stage(installed, record, "freezing")
        stop(old)
        frozen = probe(
            old,
            (bundle / "upgrade_probe.py").read_bytes(),
            expected_image=existing["autojobs-api"]["Image"],
        )
        record["source_revision"] = supported_source(frozen, state["installation_id"])
        if frozen["active_runs"]:
            raise UpgradeError("冻结后发现活动轮次；已拒绝升级，定时配置保持不变。")
        record["frozen"] = frozen
        stage(installed, record, "frozen")
        record["database_backup"] = backup_database(
            transaction, configuration, state["settings"]
        )
        save(journal_path(installed), record)
        if inspect(image)["Id"] != candidate_id:
            raise UpgradeError("候选镜像标签在校验后改变，未让未验证镜像连接数据库。")
        unchanged_configuration(record)
        candidate_frozen = probe(
            candidate,
            (bundle / "upgrade_probe.py").read_bytes(),
            expected_image=candidate_id,
        )
        if not same_snapshot(frozen, candidate_frozen):
            raise UpgradeError("新版迁移前读取的原数据库或有效设置不同，拒绝执行迁移。")
        if record["source_revision"] != TARGET_REVISION:
            record["migration_started"] = True
            stage(installed, record, "migrating")
            migrate(
                candidate,
                candidate_id,
                record["operation_id"],
                (bundle / "upgrade_probe.py").read_bytes(),
                frozen,
            )
        checked = probe(
            candidate,
            (bundle / "upgrade_probe.py").read_bytes(),
            validate=True,
            expected_image=candidate_id,
        )
        if record.get("migration_started"):
            verify_migrated(record, checked)
        else:
            identity(checked, state["installation_id"], TARGET_REVISION)
            if not same_snapshot(frozen, checked):
                raise UpgradeError("补丁升级改变了原数据库或有效设置，拒绝开放新版。")
        record["post_migration"] = checked
        stage(installed, record, "migrated")
        record["validation"] = checked.get("validation", {})
        stage(installed, record, "verified")
        if record.get("site_acceptance"):
            unchanged_configuration(record)
        create_checked(
            candidate,
            installed,
            state["settings"],
            override,
            {service: candidate_id for service in SERVICES},
            existing,
        )
        unchanged(protected)
        if record.get("site_acceptance"):
            unchanged_configuration(record)
        apply_proxy(record["proxy"])
        install_guards(installed, bundle, record)
        atomic(
            paths["frontend"] / "index.html",
            (bundle / "frontend/index.html").read_bytes(),
            record["index_mode"],
        )
        if record.get("site_acceptance"):
            unchanged_configuration(record, changing_proxy=True)
        # 在任何新版API对外启动前持久记录风险边界，断电后同样受恢复校验保护。
        record["api_was_opened"] = True
        stage(installed, record, "opening_api")
        run(candidate + ["start", "autojobs-api"], timeout=120)
        wait_api(candidate)
        stage(installed, record, "api_open")
        public_ready(state["settings"]["public_url"], record["new_index_sha256"])
        unchanged_configuration(record, changing_proxy=True)
        verify_proxy(record["proxy"])
        verify_guards(record)
        stage(installed, record, "starting_control")
        run(candidate + ["start", "autojobs-control"], timeout=120)
        _, final = containers(
            candidate, installed, state["settings"], expected_files(installed, override)
        )
        if any(final[service]["Image"] != candidate_id for service in SERVICES):
            raise UpgradeError("启动后的镜像身份不匹配。")
        if record.get("site_acceptance"):
            unchanged_configuration(record, changing_proxy=True)
        stage(installed, record, "complete")
        print(
            "2.1升级完成：原配置与数据库完整性检查通过，钉钉配置可解密；原定时已由新调度继续管理。",
            flush=True,
        )
        print("备份目录：" + str(transaction), flush=True)
    except (BootstrapError, OSError, ValueError, KeyError, TypeError):
        try:
            restore_program(installed, bundle, record)
        except (
            BootstrapError,
            OSError,
            ValueError,
            KeyError,
            TypeError,
        ) as recovery_error:
            if record.get("migration_started"):
                raise UpgradeError(
                    "升级迁移尚未完成；请先运行status确认冻结状态，再使用同一完整升级包resume。禁止重装、启动旧版或覆盖数据库。"
                ) from recovery_error
            raise UpgradeError(
                "升级未完成且自动恢复未通过安全门禁；禁止重新安装或覆盖数据库，请保留升级记录人工核查。"
            ) from recovery_error
        raise UpgradeError(
            "升级未完成，已恢复原程序；配置与数据库保留，请检查后重试。"
        ) from None


def status(installed: Path, record: Optional[Dict[str, Any]]) -> None:
    if not record:
        print("尚未通过本升级器更新。")
        return
    if record["phase"] == "complete":
        unchanged_configuration(record, changing_proxy=bool(record.get("proxy")))
        if record.get("proxy"):
            verify_proxy(record["proxy"])
        verify_guards(record)
        command = compose(
            installed, record["settings"], Path(record["candidate_override"])
        )
        _, actual = containers(
            command,
            installed,
            record["settings"],
            expected_files(installed, Path(record["candidate_override"])),
        )
        if any(
            actual[service]["Image"] != record["candidate_image_id"]
            for service in SERVICES
        ):
            raise UpgradeError("当前程序与已完成升级记录不一致。")
    print("升级状态：" + record["phase"])
    print("备份目录：" + record["backup_dir"])


def resume(installed: Path, bundle: Path, record: Optional[Dict[str, Any]]) -> None:
    """发布后合法新写入禁止降级，但可以完成同一新版，不回写业务数据。"""
    if not record or record["phase"] not in OPEN_PHASES | MIGRATION_PHASES:
        raise UpgradeError("resume仅用于迁移已开始或新版已开始开放后的未完成升级。")
    manifest = verify_payload(bundle)
    if (
        record["bundle_sha256"] != sha(bundle / "manifest.json")
        or not REQUIRED <= manifest["files"].keys()
    ):
        raise UpgradeError("继续升级必须使用同一份完整升级包。")
    if record["phase"] == "complete":
        status(installed, record)
        return
    if record.get("migration_started"):
        resume_migration(installed, bundle, record, manifest)
        return
    state = read_state(installed)
    if (
        state["installation_id"] != record["installation_id"]
        or state["settings"] != record["settings"]
    ):
        raise UpgradeError("继续升级的安装身份已经变化。")
    unchanged_configuration(record, changing_proxy=bool(record.get("proxy")))
    verify_guards(record)
    if sha(Path(record["frontend"]) / "index.html") != record["new_index_sha256"]:
        raise UpgradeError("新版静态入口已改变，不能猜测恢复。")
    if (
        image_identity(DOCKER, bundle, manifest["image"]["tag"])
        != record["candidate_image_id"]
    ):
        raise UpgradeError("继续升级的镜像身份不匹配。")
    override = Path(record["candidate_override"])
    command = compose(installed, state["settings"], override)
    _, current = containers(
        command,
        installed,
        state["settings"],
        expected_files(installed, override),
        running=False,
    )
    for service in SERVICES:
        if current[service]["Image"] != record["candidate_image_id"]:
            raise UpgradeError("现有容器不是本次已验证新版，拒绝接管。")
        ensure_runtime_preserved(record["old_runtime"][service], current[service])
    try:
        stop(command)
        checked = probe(
            command,
            (bundle / "upgrade_probe.py").read_bytes(),
            validate=True,
            expected_image=record["candidate_image_id"],
        )
        identity(
            checked,
            state["installation_id"],
            record.get("target_revision", SOURCE_REVISION),
        )
        # 允许新版已产生的合法业务/心跳记录；部署设置仍必须与冻结证据相同。
        if any(
            checked[key] != record["frozen"][key]
            for key in ("settings_sha256", "environment_sha256")
        ):
            raise UpgradeError("继续升级时部署设置发生变化。")
        record["resumed_snapshot"] = checked
        if record.get("site_acceptance"):
            unchanged_configuration(record, changing_proxy=True)
        stage(installed, record, "opening_api")
        run(command + ["start", "autojobs-api"], timeout=120)
        wait_api(command)
        stage(installed, record, "api_open")
        public_ready(state["settings"]["public_url"], record["new_index_sha256"])
        unchanged_configuration(record, changing_proxy=bool(record.get("proxy")))
        verify_guards(record)
        if record.get("proxy"):
            verify_proxy(record["proxy"])
        stage(installed, record, "starting_control")
        run(command + ["start", "autojobs-control"], timeout=120)
        _, final = containers(
            command, installed, state["settings"], expected_files(installed, override)
        )
        for service in SERVICES:
            if final[service]["Image"] != record["candidate_image_id"]:
                raise UpgradeError("继续启动后的镜像身份不匹配。")
            ensure_runtime_preserved(record["old_runtime"][service], final[service])
        if record.get("site_acceptance"):
            unchanged_configuration(record, changing_proxy=True)
        stage(installed, record, "complete")
        print(
            "已继续完成同一新版；已有新数据保留，没有执行降级或数据库恢复。", flush=True
        )
    except (BootstrapError, OSError, ValueError, KeyError, TypeError):
        stage(installed, record, "recovery_blocked")
        try:
            run(command + ["stop", "autojobs-control"], timeout=90)
        except BootstrapError as exc:
            raise UpgradeError(
                "继续升级失败且调度停止未确认；请立即核查本项目进程，未覆盖数据库。"
            ) from exc
        raise UpgradeError(
            "继续升级未通过；保留新版数据、调度已停止，请修复原因后重新resume。"
        ) from None


def verify_resume_runtime(
    installed: Path, record: Dict[str, Any], command: List[str]
) -> None:
    """中断时容器可处于原版或候选版，但不能接管外部改动或其他项目。"""
    configuration = json.loads(run(command + ["config", "--format", "json"]))
    for service in SERVICES:
        identifiers = run(command + ["ps", "--all", "-q", service]).split()
        if len(identifiers) != 1:
            raise UpgradeError("继续迁移要求每项服务有一个归属已确认的容器。")
        current = inspect(identifiers[0])
        original = record["old_runtime"][service]
        definition = dict(configuration["services"][service])
        if current["Image"] == record["candidate_image_id"]:
            allowed = expected_files(installed, Path(record["candidate_override"]))
        elif current["Image"] == record["old_images"][service]:
            definition["image"] = original["Config"]["Image"]
            allowed = expected_files(
                installed,
                Path(record["old_override"]) if record.get("old_override") else None,
            )
        else:
            raise UpgradeError("现有容器镜像不属于升级前或本次候选版本，拒绝接管。")
        validate_container(
            current,
            service,
            installed,
            record["settings"],
            definition,
            allowed,
            running=False,
        )
        ensure_runtime_preserved(original, current)


def resume_migration(
    installed: Path, bundle: Path, record: Dict[str, Any], manifest: Dict[str, Any]
) -> None:
    """显式迁移一旦开始，只能完成同一目标版本；保留冻结前备份与所有新写入。"""
    state = read_state(installed)
    if (
        state["installation_id"] != record["installation_id"]
        or state["settings"] != record["settings"]
        or record.get("source_revision") != SOURCE_REVISION
        or record.get("target_revision") != TARGET_REVISION
    ):
        raise UpgradeError("继续迁移的安装身份或版本边界已经变化。")
    unchanged_configuration(record, changing_proxy=True)
    for filename, expected in record.get("guards", {}).items():
        if sha(Path(filename)) not in (expected, record["files"][filename]["sha256"]):
            raise UpgradeError("升级入口已被外部修改，拒绝覆盖。")
    index = Path(record["frontend"]) / "index.html"
    if sha(index) not in (record["old_index_sha256"], record["new_index_sha256"]):
        raise UpgradeError("静态入口已被外部修改，拒绝覆盖。")
    candidate_id = image_identity(DOCKER, bundle, manifest["image"]["tag"])
    if candidate_id != record["candidate_image_id"]:
        raise UpgradeError("继续迁移的镜像身份不匹配。")
    override = Path(record["candidate_override"])
    command = compose(installed, record["settings"], override)
    verify_resume_runtime(installed, record, command)
    try:
        stop_migration(record["operation_id"], candidate_id)
        stop(command)
        current = probe(
            command,
            (bundle / "upgrade_probe.py").read_bytes(),
            expected_image=candidate_id,
        )
        revisions = current["revision"]
        if revisions not in ([SOURCE_REVISION], [TARGET_REVISION]):
            raise UpgradeError("中断后的数据库版本不在本次迁移链中。")
        identity(current, record["installation_id"], revisions[0])
        opened = record.get("api_was_opened", False)
        if opened and revisions != [TARGET_REVISION]:
            raise UpgradeError("已开放新版的数据库版本发生变化，禁止重放迁移。")
        if not opened:
            legacy = (
                current
                if revisions == [SOURCE_REVISION]
                else current.get("legacy_snapshot", {})
            )
            if not same_snapshot(record["frozen"], legacy) or (
                revisions != [SOURCE_REVISION] and not current.get("migration_initial")
            ):
                raise UpgradeError(
                    "迁移中断期间原数据或新增初始状态改变，保持服务冻结。"
                )
        if revisions != [TARGET_REVISION]:
            stage(installed, record, "migrating")
            migrate(
                command,
                candidate_id,
                record["operation_id"],
                (bundle / "upgrade_probe.py").read_bytes(),
                record["frozen"],
            )
        checked = probe(
            command,
            (bundle / "upgrade_probe.py").read_bytes(),
            validate=True,
            expected_image=candidate_id,
        )
        identity(checked, record["installation_id"], TARGET_REVISION)
        if not opened:
            verify_migrated(record, checked)
        elif any(
            checked[key] != record["frozen"][key]
            for key in ("settings_sha256", "environment_sha256")
        ):
            raise UpgradeError("继续升级时部署设置发生变化。")
        record["resumed_snapshot"] = checked
        stage(installed, record, "migrated")
        create_checked(
            command,
            installed,
            record["settings"],
            override,
            {service: candidate_id for service in SERVICES},
            record["old_runtime"],
        )
        unchanged_configuration(record, changing_proxy=True)
        apply_proxy(record["proxy"])
        install_guards(installed, bundle, record)
        atomic(
            index, (bundle / "frontend/index.html").read_bytes(), record["index_mode"]
        )
        record["api_was_opened"] = True
        stage(installed, record, "opening_api")
        run(command + ["start", "autojobs-api"], timeout=120)
        wait_api(command)
        stage(installed, record, "api_open")
        public_ready(record["settings"]["public_url"], record["new_index_sha256"])
        unchanged_configuration(record, changing_proxy=True)
        verify_proxy(record["proxy"])
        verify_guards(record)
        stage(installed, record, "starting_control")
        run(command + ["start", "autojobs-control"], timeout=120)
        _, final = containers(
            command, installed, record["settings"], expected_files(installed, override)
        )
        for service in SERVICES:
            if final[service]["Image"] != candidate_id:
                raise UpgradeError("继续启动后的镜像身份不匹配。")
            ensure_runtime_preserved(record["old_runtime"][service], final[service])
        stage(installed, record, "complete")
        print(
            "已继续完成2.1迁移与升级；原配置及已有新数据保留，未降级或覆盖数据库。",
            flush=True,
        )
    except (BootstrapError, OSError, ValueError, KeyError, TypeError):
        stage(installed, record, "migration_blocked")
        stop_migration(record["operation_id"], candidate_id)
        stop(command)
        raise UpgradeError(
            "继续迁移未通过；服务保持冻结，请修复原因后用同包resume，禁止启动旧程序。"
        ) from None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("check", "apply", "status", "recover", "resume")
    )
    parser.add_argument("--installed-dir", required=True, type=Path)
    parser.add_argument(
        "--bundle-dir", type=Path, default=Path(__file__).resolve().parent
    )
    parser.add_argument("--accept-site-sha256", help="仅承接已确认的共享站点精确SHA256；只用于check/apply")
    options = parser.parse_args()
    if options.accept_site_sha256 and options.action not in ("check", "apply"):
        raise UpgradeError("共享站点批准参数只用于check/apply，状态与继续操作沿用已记录材料。")
    if sys.platform != "linux" or os.geteuid() != 0:
        raise UpgradeError("升级器仅在Linux服务器由root运行；不会在Windows开发机部署。")
    os.umask(0o077)
    installed = plain_path(str(options.installed_dir), directory=True)
    bundle = plain_path(str(options.bundle_dir), directory=True)
    if (
        installed == bundle
        or installed in bundle.parents
        or bundle in installed.parents
    ):
        raise UpgradeError("新包与原安装目录必须分开且不能互相嵌套。")
    read_state(installed)
    directory = safe_target(installed / ".autojobs-upgrade")
    directory.mkdir(mode=0o700, exist_ok=True)
    private_path(directory, directory=True)
    with locks(installed, directory):
        previous = load_journal(installed)
        site_context = None
        if options.accept_site_sha256:
            site_context = build_site_context(
                installed, bundle, read_state(installed), previous, options.accept_site_sha256
            )
        if options.action == "status":
            status(installed, previous)
        elif options.action == "resume":
            resume(installed, bundle, previous)
        elif options.action == "recover":
            if previous is None or previous["bundle_sha256"] != sha(
                bundle / "manifest.json"
            ):
                raise UpgradeError("恢复需要同一个已校验升级包及原升级记录。")
            verify_payload(bundle)
            restore_program(installed, bundle, previous)
        elif options.action == "check":
            if site_context:
                check(installed, bundle, previous, site_context=site_context)
            else:
                check(installed, bundle, previous)
            print("预检通过：原配置可复用、无在途轮次；未修改任务或定时，未停止服务。")
        else:
            if site_context:
                apply(installed, bundle, previous, site_context=site_context)
            else:
                apply(installed, bundle, previous)


if __name__ == "__main__":
    try:
        main()
    except BootstrapError as error:
        print("升级操作未完成：" + str(error), file=sys.stderr)
        raise SystemExit(1) from None
    except (OSError, ValueError, KeyError, TypeError):
        print(
            "升级操作未完成：文件或状态校验失败；原始异常已隐藏，请保留现场核查。",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
