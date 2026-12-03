"""构建远程 MCP Skill 分发包；仅复制显式公开文件，不携带运行配置。"""

from __future__ import annotations

import argparse
import hashlib
import json
import stat
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL_NAME = "autojobs-automation"
VERSION = "2.1.1"
SKILL_FILES = (
    "SKILL.md", "agents/openai.yaml", "references/connection.md", "references/scripts.md",
    "references/new-project.md", "references/deployment.md", "references/external-api.md",
    "assets/task-template/autojobs.json", "assets/task-template/main.py",
    "assets/task-template/test_task.py",
    "scripts/init_task.py", "scripts/build_task.py", "scripts/upload_task.py",
)


def source_bytes(path: Path) -> bytes:
    for part in (path, *path.parents):
        if part.is_symlink() or part.is_junction():
            raise ValueError("打包源路径不能包含链接。")
    if not path.is_file() or path.stat().st_size > 2 * 1024 * 1024:
        raise ValueError("打包源文件不存在或过大。")
    return path.read_bytes()


def build(destination: Path) -> dict[str, object]:
    destination = destination.absolute()
    for part in (destination, *destination.parents):
        if part.is_symlink() or part.is_junction():
            raise ValueError("输出路径不能包含链接。")
    if destination.exists():
        raise ValueError("输出目录必须为新目录，以免覆盖历史分发包。")
    contents = {name: source_bytes(ROOT / "skills" / SKILL_NAME / name) for name in SKILL_FILES}
    contents["assets/script_sdk.py"] = source_bytes(
        ROOT / "apps/agent/src/autojobs_agent/script_sdk.py")
    contents["DISTRIBUTION.md"] = (
        f"# AutoJobs {VERSION} 远程 MCP Skill\n\n"
        "此包只包含 Skill、脚本模板、SDK 分发副本和标准库辅助脚本，不启动本地 MCP。\n"
        "先核验外部 SHA256 校验文件，将autojobs-automation目录解压到新项目的.agents/skills/。"
        "从SKILL.md开始，首次项目流程见references/new-project.md，连接见references/connection.md。"
        "首次配置你自己的中台地址与MCP令牌，后续可直接描述业务需求。"
        "放入Skill不等于已经连接MCP；基础流程兼容2.0/2.0.1/2.1远程入口。\n"
        "2.1外部HTTP调用见references/external-api.md，需要另在网页签发API令牌，"
        "不能与MCP令牌混用；MCP工具不会代为签发。仅使用定时任务无需API令牌。\n"
        "更新时保留旧Skill备份至发现目录之外，比较本地自定义内容后替换完整目录，"
        "不要只复制SKILL.md。已有MCP配置与有效令牌继续沿用，不重复注册或重新配对电脑。"
        "重新打开会话后先确认实际连接；更换此目录不改中台任务、定时或凭据。\n\n"
        "脚本 SDK 的唯一维护源为 apps/agent/src/autojobs_agent/script_sdk.py。"
        "本包不含账号、Token、Webhook、生产数据或依赖环境。\n\n"
        "项目目前未声明开源许可证；本包不擅自新增许可或授权声明。"
        "对外开源的许可选择由项目权利人决定。"
        "服务端使用官方 MCP Python SDK（MIT）："
        "https://github.com/modelcontextprotocol/python-sdk；该第三方运行代码不包含在此包中。\n"
    ).encode()
    manifest = {"format_version": 1, "name": SKILL_NAME, "version": VERSION,
                "transport": "streamable_http", "files": {
                    name: {"sha256": hashlib.sha256(payload).hexdigest(), "size_bytes": len(payload)}
                    for name, payload in sorted(contents.items())}}
    contents["bundle-manifest.json"] = (json.dumps(manifest, ensure_ascii=False, indent=2)
                                         + "\n").encode()
    destination.mkdir(parents=True, exist_ok=False)
    archive_path = destination / f"AutoJobs-MCP-Skill-{VERSION}.zip"
    with zipfile.ZipFile(archive_path, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, payload in sorted(contents.items()):
            entry = zipfile.ZipInfo(f"{SKILL_NAME}/{name}", (2026, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(entry, payload)
    digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    checksum = destination / f"AutoJobs-MCP-Skill-{VERSION}.SHA256SUMS.txt"
    checksum.write_text(f"{digest}  {archive_path.name}\n", encoding="utf-8", newline="\n")
    return {"archive": str(archive_path), "sha256": digest, "files": len(contents),
            "size_bytes": archive_path.stat().st_size}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.output), ensure_ascii=False, indent=2))
    except (ValueError, OSError) as error:
        parser.exit(1, f"Skill 打包未完成：{type(error).__name__}；请检查新输出目录与必要源文件。\n")


if __name__ == "__main__":
    main()
