"""由显式公开维护源生成可下载资料与摘要；不读取运行配置或用户数据。"""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
from pathlib import Path

from build_mcp_bundle import ROOT, VERSION, build, source_bytes

DOCUMENTS = (
    ("start", "快速开始", "使用入门", "从第一项任务的准备、试跑到自动执行。", "getting-started.md"),
    ("agent", "执行电脑接入", "使用入门", "Windows与Python、首次配对、启停和网络排查。", "agent-setup.md"),
    ("settings", "任务与参数规则", "任务开发", "参数类型、输入输出目录、环境复用和每日/Cron定时。", "task-settings.md"),
    ("scripts", "脚本编写与结果规范", "任务开发", "任务包、SDK、成功失败、停止与测试要求。", "script-guide.md"),
    ("skill-guide", "Codex与Skill接入", "任务开发", "完整安装Skill，复用MCP连接并按需求部署脚本。", "skill-setup.md"),
    ("api", "HTTP API接口说明", "系统集成", "任务触发、查询状态、结果、授权及错误处理。", "api-guide.md"),
    ("client", "Python API调用示例", "系统集成", "标准库示例，支持传参、异步查询和中断后续查。", "api-client.py"),
    ("accounts", "账号权限与通知", "平台维护", "个人/平台令牌、钉钉、离线等待和渠道维护。", "accounts-notifications.md"),
    ("changes", "系统更新日志", "平台维护", "逐版本查看新增功能、修改和兼容事项。", "changelog.md"),
)


def payloads() -> dict[str, bytes]:
    """先完整读取和构建，源文件不齐时不生成看似成功的部分资料。"""
    contents = {name: source_bytes(ROOT / "docs/user" / name) for *_, name in DOCUMENTS}
    contents["script_sdk.py"] = source_bytes(ROOT / "apps/agent/src/autojobs_agent/script_sdk.py")
    standard = source_bytes(ROOT / "docs/standards/ai-script-integration.md").decode("utf-8")
    heading = "## 附录 标准 script_sdk.py 完整内容"
    body, separator, _appendix = standard.partition(heading)
    if not separator:
        raise ValueError("完整脚本规范缺少SDK附录，请核对维护源")
    # 原有完整规范继续提供；SDK附录由唯一实现注入，避免文档复制品过时。
    contents["ai-script-standard.md"] = (body + heading + "\n\n"
        + "下面SDK与同版Skill和独立SDK下载同源；正文日期为规范原维护基线。\n\n```python\n"
        + contents["script_sdk.py"].decode("utf-8").rstrip() + "\n```\n").encode("utf-8")
    with tempfile.TemporaryDirectory(prefix="autojobs-documents-") as directory:
        result = build(Path(directory) / "skill")
        archive = Path(str(result["archive"]))
        contents[archive.name] = archive.read_bytes()
        checksum = archive.with_suffix(".SHA256SUMS.txt")
        contents[checksum.name] = checksum.read_bytes()
    metadata = [*DOCUMENTS,
        ("full-standard", "完整AI脚本接入规范", "任务开发", "原有完整规范、CSV入口示例与同源SDK附录，可直接交给编写脚本的AI。", "ai-script-standard.md"),
        ("sdk", "脚本SDK", "任务开发", "与执行端及Skill同源，保存为入口旁的script_sdk.py。", "script_sdk.py"),
        ("skill", "AutoJobs Skill完整包", "任务开发", "包含技能、模板、SDK、打包和上传工具。", f"AutoJobs-MCP-Skill-{VERSION}.zip"),
        ("sha", "Skill SHA256校验文件", "任务开发", "解压前核对压缩包完整性。", f"AutoJobs-MCP-Skill-{VERSION}.SHA256SUMS.txt"),
    ]
    entries = [{"id": identifier, "title": title, "category": category, "description": description,
                "filename": name, "size_bytes": len(contents[name]),
                "sha256": hashlib.sha256(contents[name]).hexdigest()}
               for identifier, title, category, description, name in metadata]
    contents["catalog.json"] = (json.dumps({"version": VERSION, "items": entries},
                                           ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    return contents


def generate(destination: Path, *, check: bool = False) -> int:
    expected = payloads()
    destination = destination.absolute()
    for part in (destination, *destination.parents):
        if part.is_symlink() or part.is_junction():
            raise ValueError("文档输出目录不能经过链接。")
    if destination.exists():
        unexpected = {entry.name for entry in destination.iterdir()} - set(expected)
        if unexpected:
            raise ValueError("输出目录含未登记文件；请核对后移走，禁止混入发布资料。")
        for filename in expected:
            target = destination / filename
            if target.is_symlink() or target.is_junction() or (target.exists() and not target.is_file()):
                raise ValueError("输出资料必须是普通文件。")
    if check:
        if any(not (destination / name).is_file() or (destination / name).read_bytes() != content
               for name, content in expected.items()):
            raise ValueError("文档与维护源不一致，请重新生成。")
    else:
        destination.mkdir(parents=True, exist_ok=True)
        for name, content in expected.items():
            (destination / name).write_bytes(content)
    return len(expected)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "apps/frontend/public/documents")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        count = generate(args.output, check=args.check)
    except (ValueError, OSError) as error:
        parser.exit(1, f"文档生成未完成（{type(error).__name__}），请核对维护源与输出目录。\n")
    print(f"文档中心{'校验' if args.check else '生成'}完成：{count}个文件，版本{VERSION}。")


if __name__ == "__main__":
    main()
