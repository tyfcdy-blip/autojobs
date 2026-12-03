"""只升级既有 AutoJobs 代理片段；兼容宿主 Python 3.6，不接管共享站点。"""
# ruff: noqa: UP006, UP035 -- Python3.6运行时不支持内置泛型。

import hashlib
import re
import stat
from pathlib import Path
from typing import Any, Dict

from upgrade_support import DOCKER, UpgradeError, atomic, plain_path, run, sha

MCP_LOCATION = "location = /autojobs/api/mcp/ {\n"
API_LOCATION = "location ^~ /autojobs/api/ {"


def _text(content: bytes) -> str:
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise UpgradeError("AutoJobs代理片段不是受支持的UTF-8配置。") from exc
    if "\r" in text.replace("\r\n", ""):
        raise UpgradeError("AutoJobs代理片段包含不支持的换行。")
    return text.replace("\r\n", "\n")


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def plan_proxy(
    state: Dict[str, Any], paths: Dict[str, Path], bundle: Path
) -> Dict[str, Any]:
    """仅接受登记过的旧模板；新增精确MCP入口，保留旧配置的所有原始字节。"""
    snippet = plain_path(str(paths["snippet"]))
    site = plain_path(str(paths["site"]))
    registered = state["nginx"]
    installation_id = state.get("installation_id", "")
    container = state["settings"]["nginx_container"]
    if not re.fullmatch(r"[a-f0-9]{32}", installation_id) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}", container
    ):
        raise UpgradeError("代理升级的安装身份或Nginx容器名称无效。")
    if str(snippet) != registered.get("snippet") or str(site) != registered.get("site"):
        raise UpgradeError("代理文件路径与原安装记录不一致，拒绝接管。")
    original = snippet.read_bytes()
    site_sha = sha(site)
    if _digest(original) != registered.get("snippet_sha256"):
        raise UpgradeError("AutoJobs代理片段已被修改，拒绝覆盖未知配置。")
    if site_sha != registered.get("after_sha256"):
        raise UpgradeError("共享站点已偏离原安装记录，需核对差异后再升级。")
    template_path = plain_path(str(bundle / "nginx.shared.conf.template"))
    template = _text(template_path.read_bytes())
    if (
        template.count('alias "__AUTOJOBS_HTML_ROOT__/";') != 1
        or template.count(MCP_LOCATION) != 1
    ):
        raise UpgradeError("候选代理模板缺少唯一的静态目录或MCP入口。")
    rendered = template.replace(
        "__AUTOJOBS_HTML_ROOT__",
        "/etc/nginx/html/autojobs/releases/" + installation_id,
    )
    start = rendered.index(MCP_LOCATION)
    end = rendered.find("\n}\n\n", start)
    if end < 0:
        raise UpgradeError("候选MCP代理片段结构无法可靠识别。")
    end += len("\n}\n\n")
    addition = rendered[start:end]
    legacy = rendered[:start] + rendered[end:]
    normalized = _text(original)
    if normalized == rendered:
        updated = original
    elif normalized == legacy and normalized.count(API_LOCATION) == 1:
        # 只插入新location；不重写其他location、alias、注释或换行形式。
        newline = "\r\n" if b"\r\n" in original else "\n"
        original_text = original.decode("utf-8")
        offset = original_text.index(API_LOCATION)
        updated = (
            original_text[:offset]
            + addition.replace("\n", newline)
            + original_text[offset:]
        ).encode("utf-8")
    else:
        raise UpgradeError("既有代理不是受支持的托管片段，或已有冲突MCP入口。")
    return {
        "snippet": str(snippet),
        "site": str(site),
        "nginx_container": container,
        "before_sha256": _digest(original),
        "after_sha256": _digest(updated),
        "site_sha256": site_sha,
        "mode": stat.S_IMODE(snippet.stat().st_mode),
        "candidate_text": updated.decode("utf-8"),
    }


def prepare_proxy(plan: Dict[str, Any], transaction: Path) -> Dict[str, Any]:
    """在切换前保存本轮原片段及候选文件，返回须先持久化到升级记录的材料。"""
    directory = plain_path(str(transaction), directory=True)
    record = dict(plan)
    candidate = record.pop("candidate_text").encode("utf-8")
    record["backup"] = str(directory / "nginx-snippet.before")
    record["candidate"] = str(directory / "nginx-snippet.candidate")
    _unchanged_site(record)
    if sha(Path(record["snippet"])) != record["before_sha256"]:
        raise UpgradeError("预检后AutoJobs代理片段发生变化，未准备切换。")
    if _digest(candidate) != record["after_sha256"]:
        raise UpgradeError("候选代理内容与升级计划不一致。")
    if any(Path(record[key]).exists() for key in ("backup", "candidate")):
        raise UpgradeError("本轮代理备份已存在，拒绝覆盖恢复材料。")
    atomic(Path(record["backup"]), Path(record["snippet"]).read_bytes())
    atomic(Path(record["candidate"]), candidate)
    _materials(record)
    return record


def _unchanged_site(record: Dict[str, Any]) -> None:
    if sha(Path(record["site"])) != record["site_sha256"]:
        raise UpgradeError("共享站点在代理升级期间被修改，拒绝继续或覆盖回退。")


def _materials(record: Dict[str, Any]) -> None:
    _unchanged_site(record)
    for key, checksum in (("backup", "before_sha256"), ("candidate", "after_sha256")):
        if sha(Path(record[key])) != record[checksum]:
            raise UpgradeError("代理备份或候选文件校验失败，未执行配置切换。")


def _reload(record: Dict[str, Any]) -> None:
    command = DOCKER + ["exec", record["nginx_container"], "nginx"]
    run(command + ["-t"])
    run(command + ["-s", "reload"])


def verify_proxy(record: Dict[str, Any]) -> None:
    """完成态必须是本轮候选字节，不能接受升级前片段冒充完成。"""
    _materials(record)
    if sha(Path(record["snippet"])) != record["after_sha256"]:
        raise UpgradeError("当前AutoJobs代理片段不是已验证的候选配置。")


def restore_proxy(record: Dict[str, Any]) -> None:
    """只恢复本轮片段；从不删除AutoJobs入口或写共享站点。"""
    _materials(record)
    snippet = Path(record["snippet"])
    if sha(snippet) not in (record["before_sha256"], record["after_sha256"]):
        raise UpgradeError("AutoJobs代理片段被外部修改，拒绝覆盖回退。")
    if record["before_sha256"] == record["after_sha256"]:
        # 无片段变更时不重载共享Nginx，避免顺带发布其他项目尚未加载的配置。
        verify_proxy(record)
        return
    atomic(snippet, Path(record["backup"]).read_bytes(), record["mode"])
    _reload(record)
    _materials(record)
    if sha(snippet) != record["before_sha256"]:
        raise UpgradeError("代理恢复后字节校验失败，请保留现场核查。")


def apply_proxy(record: Dict[str, Any]) -> None:
    """检查通过才重载；切换或重载失败后恢复本轮备份并再次检查、重载。"""
    _materials(record)
    snippet = Path(record["snippet"])
    if sha(snippet) not in (record["before_sha256"], record["after_sha256"]):
        raise UpgradeError("AutoJobs代理片段在切换前被修改，拒绝覆盖。")
    if record["before_sha256"] == record["after_sha256"]:
        # 材料及现场仍须完整核验；相等摘要仅决定不写文件、不触发共享服务重载。
        verify_proxy(record)
        return
    try:
        atomic(snippet, Path(record["candidate"]).read_bytes(), record["mode"])
        _reload(record)
        verify_proxy(record)
    except (UpgradeError, OSError) as exc:
        try:
            restore_proxy(record)
        except (UpgradeError, OSError) as restore_error:
            raise UpgradeError(
                "代理切换失败且回退未确认；保留备份和现场，不得继续开放新版。"
            ) from restore_error
        raise UpgradeError("代理切换失败，已恢复本轮升级前片段并重新加载。") from exc
