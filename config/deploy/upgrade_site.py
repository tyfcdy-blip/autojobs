"""显式批准共享站点新基线；保留历史材料，兼容Python3.6宿主。"""
# ruff: noqa: UP006, UP035, UP045 -- 本入口必须能由Python3.6执行。

import copy
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlsplit

from install_container import verify_payload
from upgrade_support import DOCKER, UpgradeError, inspect, private_path, run, save, sha

PARSER_PROGRAM = '''
import json,sys
packet=json.load(sys.stdin)
plan=plan_nginx_change(packet['dump'], domain=packet['domain'])
if not plan.already_present or plan.source_path != packet['site']:
    raise NginxConfigError('已有AutoJobs入口归属不匹配')
if not patch_site(packet['current'], domain=packet['domain']).already_present:
    raise NginxConfigError('磁盘站点缺少已有AutoJobs入口')
print(json.dumps({'valid':True}))
'''


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _object(content: bytes) -> Dict[str, Any]:
    try:
        result = json.loads(content.decode("utf-8"))
    except (UnicodeError, ValueError) as exc:
        raise UpgradeError("共享站点批准材料格式无效，拒绝继续。") from exc
    if not isinstance(result, dict):
        raise UpgradeError("共享站点批准材料必须是对象。")
    return result


def _read(path: Path) -> bytes:
    # 配置正文只在私有进程内使用，不将异常中的路径或配置值暴露给操作者。
    from install_container import plain_path

    path = plain_path(str(path))
    if path.stat().st_size > 16 * 1024 * 1024:
        raise UpgradeError("共享站点材料过大，拒绝自动承接。")
    return path.read_bytes()


def _match(path: str, expected: str) -> None:
    if not re.fullmatch(r"[a-f0-9]{64}", str(expected)) or sha(Path(path)) != expected:
        raise UpgradeError("共享站点批准材料或关联配置已变化，拒绝继续。")


def _nginx_dump(container: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}", container):
        raise UpgradeError("共享站点容器身份无效。")
    dump = run(DOCKER + ["exec", container, "nginx", "-T"], timeout=45)
    if len(dump.encode("utf-8")) > 16 * 1024 * 1024:
        raise UpgradeError("共享站点配置图过大，拒绝自动承接。")
    return dump


def _validate_graph(bundle: Path, image: str, dump: str, current: str, site: str, domain: str) -> None:
    """借用既有不可变镜像的Python3.12，仅解析可信包代码和配置数据。"""
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", image) or inspect(image)["Id"] != image:
        raise UpgradeError("共享站点检查镜像身份不匹配。")
    metadata = verify_payload(bundle)
    source_bytes = _read(bundle / "install_nginx.py")
    if _digest(source_bytes) != metadata["files"]["install_nginx.py"]["sha256"]:
        raise UpgradeError("共享站点检查代码与候选包不一致。")
    source = source_bytes.decode("utf-8")
    marker = uuid.uuid4().hex
    name = "autojobs-site-check-" + marker[:12]
    command = DOCKER + ["run", "--rm", "-i", "--pull", "never", "--name", name,
                        "--label", "com.autojobs.site-check=" + marker,
                        "--network", "none", "--read-only", "--memory", "256m",
                        "--pids-limit", "64", "--cap-drop", "ALL",
                        "--security-opt", "no-new-privileges:true",
                        "--entrypoint", "python", image, "-c", source + "\n" + PARSER_PROGRAM]
    try:
        payload = json.dumps({"dump": dump, "current": current, "site": site, "domain": domain}).encode("utf-8")
        result = json.loads(run(command, input_bytes=payload, timeout=60))
        if result != {"valid": True}:
            raise UpgradeError("当前共享站点入口检查未通过。")
    finally:
        ids = run(DOCKER + ["ps", "-aq", "--filter", "name=^/" + name + "$"]).split()
        if ids:
            if len(ids) != 1:
                raise UpgradeError("共享站点临时检查容器身份不唯一，停止清理。")
            current_container = inspect(ids[0])
            if (current_container["Image"] != image
                    or (current_container["Config"].get("Labels") or {}).get("com.autojobs.site-check") != marker):
                raise UpgradeError("共享站点临时检查容器归属不匹配，停止清理。")
            run(DOCKER + ["container", "rm", "--force", ids[0]])


def build_site_context(installed: Path, bundle: Path, state: Dict[str, Any],
                       previous: Optional[Dict[str, Any]], accepted_sha: str) -> Optional[Dict[str, Any]]:
    """显式摘要只批准当前site；其他保护项和历史记录保持原规则。"""
    if not re.fullmatch(r"[a-f0-9]{64}", accepted_sha):
        raise UpgradeError("批准的共享站点摘要必须为64位小写SHA256。")
    if not previous or previous.get("phase") not in ("complete", "recovered"):
        raise UpgradeError("共享站点批准仅能承接已完成升级，不能跳过未完成阶段。")
    journal = private_path(installed / ".autojobs-upgrade/current.json")
    journal_bytes = _read(journal)
    if _object(journal_bytes) != previous:
        raise UpgradeError("共享站点批准前升级记录已变化。")
    if (previous.get("installed_dir") != str(installed)
            or previous.get("installation_id") != state.get("installation_id")):
        raise UpgradeError("共享站点批准的安装身份不匹配。")
    site = str(state["nginx"]["site"])
    proxy = previous.get("proxy") or {}
    if proxy.get("site") != site or proxy.get("snippet") != state["nginx"]["snippet"]:
        raise UpgradeError("共享站点批准的路径归属不匹配。")
    _match(site, accepted_sha)
    old_sha = previous["protected"].get(site)
    if old_sha == accepted_sha:
        return None
    if previous["phase"] != "complete":
        raise UpgradeError("已恢复阶段不能批准新的共享站点变化。")
    if proxy.get("site_sha256") != old_sha:
        raise UpgradeError("原共享站点基线记录不一致。")
    verify_payload(bundle)
    _match(str(Path(previous["bundle_dir"]) / "manifest.json"), previous["bundle_sha256"])
    checks = dict(previous["protected"])
    checks.pop(site)
    checks[proxy["snippet"]] = proxy["after_sha256"]
    checks[previous["candidate_override"]] = previous["candidate_override_sha256"]
    checks.update(previous.get("guards", {}))
    for name, expected in checks.items():
        _match(name, expected)
    for metadata in previous["files"].values():
        backup = private_path(Path(metadata["backup"]))
        _match(str(backup), metadata["sha256"])
    _match(str(Path(previous["frontend"]) / "index.html"), previous["new_index_sha256"])
    for field, expected in (("backup", "before_sha256"), ("candidate", "after_sha256")):
        _match(str(private_path(Path(proxy[field]))), proxy[expected])
    current = _read(Path(site)).decode("utf-8")
    nginx = previous["settings"]["nginx_container"]
    url = urlsplit(state["settings"]["public_url"])
    if url.scheme != "https" or not url.hostname or url.username or url.password or url.path != "/autojobs/" or url.query or url.fragment:
        raise UpgradeError("共享站点批准的公网地址无效。")
    dump = _nginx_dump(nginx)
    _validate_graph(bundle, previous["candidate_image_id"], dump, current, state["nginx"]["container_site"], url.hostname)
    context = {
        "format_version": 1, "installed_dir": str(installed), "installation_id": state["installation_id"],
        "site": site, "previous_site_sha256": old_sha, "accepted_site_sha256": accepted_sha,
        "snippet": proxy["snippet"], "snippet_sha256": proxy["after_sha256"],
        "nginx_container": nginx, "nginx_dump_sha256": _digest(dump.encode("utf-8")),
        "previous_journal_path": str(journal), "previous_journal_sha256": _digest(journal_bytes),
        "candidate_manifest_path": str(bundle / "manifest.json"),
        "candidate_manifest_sha256": sha(bundle / "manifest.json"),
        "source_image_id": previous["candidate_image_id"],
        "approval_action": "--accept-site-sha256",
        "approved_at": datetime.now(timezone.utc).isoformat(),  # noqa: UP017 -- Python3.6没有UTC别名。
    }
    verify_site_context(context)
    return context


def accepted_previous(previous: Dict[str, Any], context: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if context is None:
        return previous
    result = copy.deepcopy(previous)
    result["protected"][context["site"]] = context["accepted_site_sha256"]
    result["proxy"]["site_sha256"] = context["accepted_site_sha256"]
    return result


def store_site_context(context: Dict[str, Any], transaction: Path, files: Dict[str, Any],
                       previous_journal_path: Path) -> Dict[str, str]:
    """本轮私密批准回执绑定原始历史字节及已备份的当前站点。"""
    verify_site_context(context)
    private_path(transaction, directory=True)
    _match(str(private_path(previous_journal_path)), context["previous_journal_sha256"])
    metadata = files[context["site"]]
    if metadata["sha256"] != context["accepted_site_sha256"]:
        raise UpgradeError("本轮共享站点备份不是已批准的字节。")
    backup = private_path(Path(metadata["backup"]))
    _match(str(backup), context["accepted_site_sha256"])
    receipt = copy.deepcopy(context)
    receipt["previous_journal_path"] = str(previous_journal_path)
    receipt["site_backup"] = str(backup)
    path = transaction / "accepted-site.json"
    if path.exists() or path.is_symlink():
        raise UpgradeError("本轮共享站点批准回执已存在，拒绝覆盖。")
    save(path, receipt)
    reference = {"path": str(path), "sha256": sha(path)}
    verify_site_context(reference)
    return reference


def verify_site_context(reference: Dict[str, Any], check_current: bool = True) -> None:
    """完成态仅保护不可变审批材料；在途阶段另锁定当前site和整张配置图。"""
    if "path" in reference:
        path = private_path(Path(reference["path"]))
        _match(str(path), reference["sha256"])
        context = _object(_read(path))
        _match(str(private_path(Path(context["site_backup"]))), context["accepted_site_sha256"])
    else:
        context = reference
    if context.get("format_version") != 1:
        raise UpgradeError("共享站点批准回执版本不受支持。")
    _match(str(private_path(Path(context["previous_journal_path"]))), context["previous_journal_sha256"])
    _match(context["candidate_manifest_path"], context["candidate_manifest_sha256"])
    if check_current:
        _match(context["site"], context["accepted_site_sha256"])
        _match(context["snippet"], context["snippet_sha256"])
        if _digest(_nginx_dump(context["nginx_container"]).encode("utf-8")) != context["nginx_dump_sha256"]:
            raise UpgradeError("批准后的共享Nginx配置图发生变化，拒绝继续。")
