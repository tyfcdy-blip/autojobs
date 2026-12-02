"""钉钉 Markdown 的有界展示；业务文本不能注入链接、图片或标题。"""

import html
import re
from datetime import datetime, timedelta, timezone
from typing import Any

SHANGHAI = timezone(timedelta(hours=8))
STATE_NAMES = {
    "succeeded": "成功",
    "failed": "失败",
    "queue_expired": "排队超时",
    "timed_out": "运行超时",
    "missed": "漏跑",
    "reconciling": "执行待核实",
}
FIELD_NAMES = {
    "total": "总数",
    "completed": "完成数",
    "failed": "失败数",
    "unprocessed": "未处理数",
    "rows": "行数",
    "processed_rows": "处理行数",
    "output_dir": "输出目录",
    "output_file": "输出文件",
    "exception_type": "异常类型",
}


def literal(value: Any, limit: int = 600) -> str:
    text = str(value)
    text = " ".join(text.split())
    if len(text) > limit:
        text = text[:limit] + "…"
    text = html.escape(text, quote=False)
    return re.sub(r"([\\`*_{}\[\]()#+!|>~])", r"\\\1", text)


def run_message(
    *,
    task_name: str,
    device_name: str,
    run_id: str,
    state: str,
    source: str,
    operation: str,
    now: datetime,
    message: str,
    result: dict[str, Any] | None,
    error_code: str | None,
) -> str:
    source_name = {"schedule": "定时", "manual": "手动", "api": "API", "mcp": "MCP"}.get(source, source)
    status = STATE_NAMES.get(state, state)
    heading = "任务完成" if state == "succeeded" else "任务异常"
    lines = [
        f"### AutoJobs · {heading} · {status}",
        "",
        f"- **任务：** {literal(task_name, 80)}",
        f"- **执行电脑：** {literal(device_name, 80)}",
        f"- **时间：** {now.astimezone(SHANGHAI).strftime('%Y-%m-%d %H:%M:%S')}（上海）",
        f"- **触发：** {source_name} / "
        f"{'环境准备' if operation == 'prepare' else '脚本运行'}",
        f"- **运行编号：** {literal(run_id, 128)}",
        "",
        "**执行说明**",
        "",
        f"> {literal(message or '请查看中台运行记录。')}",
    ]
    outcome = result or {}
    error = outcome.get("error")
    code = error_code or (error.get("code") if isinstance(error, dict) else None)
    if code:
        lines.extend(["", f"- **错误代码：** {literal(code, 128)}"])
    if isinstance(error, dict) and error.get("exception_type"):
        lines.append(f"- **异常类型：** {literal(error['exception_type'], 120)}")
    details = error.get("details") if isinstance(error, dict) else None
    if isinstance(details, str) and details != message:
        lines.extend(["", f"> {literal(details, 400)}"])
    # 只展开真实业务返回值，避免重复打印 protocol_version/status/message 整套协议。
    value = outcome.get("result")
    if isinstance(value, dict) and value:
        lines.extend(["", "**业务摘要**", ""])
        for key, child in list(value.items())[:6]:
            if isinstance(child, (dict, list)):
                child = "详细内容请查看中台"
            lines.append(f"- {literal(FIELD_NAMES.get(key, key), 60)}：{literal(child, 180)}")
        if len(value) > 6:
            lines.append("- 更多字段请查看中台运行记录。")
    elif value is not None:
        lines.extend(["", "**业务摘要**", "", literal(value, 400)])
    lines.extend(["", "请在中台“运行记录”按运行编号查看完整结果与日志。"])
    return "\n".join(lines)


def markdown_payload(message: str) -> dict[str, Any]:
    # 兼容升级前尚未发送的纯文本记录；旧文本作为引用，不能被解释为主动链接。
    if not message.startswith("### AutoJobs · "):
        message = "### AutoJobs · 运行通知\n\n> " + literal(message, 1800)
    suffix = "\n\n内容较长，完整信息请查看中台运行记录。"
    limit = 3500
    if len(message.encode("utf-8")) > limit:
        message = (
            message.encode("utf-8")[: limit - len(suffix.encode("utf-8"))].decode(
                "utf-8", errors="ignore"
            )
            + suffix
        )
    title = message.splitlines()[0].removeprefix("### ")[:100]
    return {"msgtype": "markdown", "markdown": {"title": title, "text": message}}


def device_offline_message(name: str, last_seen: datetime, now: datetime) -> str:
    return "\n".join(
        [
            "### AutoJobs · 执行电脑离线",
            "",
            f"- **执行电脑：** {literal(name, 80)}",
            f"- **最近心跳：** {last_seen.astimezone(SHANGHAI).strftime('%Y-%m-%d %H:%M:%S')}",
            f"- **发现时间：** {now.astimezone(SHANGHAI).strftime('%Y-%m-%d %H:%M:%S')}（上海）",
            "",
            "> 暂未收到近期心跳，尚不能确认是网络、休眠还是执行端异常。",
            "",
            "请在执行电脑打开“查看状态”，核对进程、连接与错误码；如有运行待核实，请勿重复提交业务。",
        ]
    )
