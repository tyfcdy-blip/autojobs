"""读取中台参数与本地 Excel，逐行百度搜索，写截图、清单及中台最终结果。"""

from __future__ import annotations

import csv
import json
import os
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from baidu_browser import SearchError, check_cancelled, pause, search_and_capture
from browser_support import open_browser
from script_sdk import get_parameters, write_result
from selenium.webdriver.remote.webdriver import WebDriver
from task_files import (
    Settings,
    TaskInputError,
    create_run_directory,
    parse_settings,
    read_keywords,
    screenshot_name,
)

CSV_COLUMNS = ("source_row", "keyword", "status", "captured_at", "url", "screenshot", "error")


def csv_text(value: object) -> str:
    text = str(value)
    # 清单可用Excel打开，外部标题/关键词不能变成可执行公式。
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text


def execute(
    settings: Settings,
    progress: dict[str, Any],
    browser_factory: Callable[[], AbstractContextManager[WebDriver]] = open_browser,
) -> None:
    keywords = read_keywords(settings)
    check_cancelled()
    directory = create_run_directory(settings.output_dir, os.environ.get("AUTOJOBS_RUN_ID", ""))
    manifest_path, summary_path = directory / "results.csv", directory / "summary.json"
    progress.update(
        total=len(keywords),
        completed=0,
        failed=0,
        unprocessed=len(keywords),
        output_directory=str(directory),
        manifest_file=str(manifest_path),
        summary_file=str(summary_path),
    )
    os.environ["AUTOJOBS_DEMO_HEADLESS"] = "1" if settings.headless else "0"
    with manifest_path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        stream.flush()
        with browser_factory() as browser:
            for index, entry in enumerate(keywords):
                check_cancelled()
                if index:
                    pause(settings.interval_seconds)
                capture = directory / screenshot_name(entry)
                record: dict[str, Any] = {
                    "source_row": entry.source_row,
                    "keyword": entry.keyword,
                    "status": "failed",
                    "captured_at": "",
                    "url": "",
                    "screenshot": "",
                    "error": "",
                }
                try:
                    outcome = search_and_capture(
                        browser, entry.keyword, capture, settings.page_timeout_seconds
                    )
                    record.update(
                        status="success",
                        captured_at=datetime.now(UTC).isoformat(),
                        url=outcome["url"],
                        screenshot=outcome["screenshot"],
                    )
                    progress["completed"] += 1
                    progress["unprocessed"] -= 1
                    print(
                        f"已完成 {progress['completed']}/{len(keywords)}，来源 Excel 第 {entry.source_row} 行。",
                        flush=True,
                    )
                except Exception as exc:
                    progress["failed"] += 1
                    progress["unprocessed"] -= 1
                    # 原始WebDriver异常可能包含页面内容；清单与通知只记录有界诊断。
                    record["error"] = (
                        str(exc)
                        if isinstance(exc, SearchError)
                        else f"搜索或截图失败（{type(exc).__name__}）。"
                    )
                    raise
                finally:
                    writer.writerow({name: csv_text(record[name]) for name in CSV_COLUMNS})
                    stream.flush()
                    os.fsync(stream.fileno())
    check_cancelled()


def main(*, browser_factory: Callable[[], AbstractContextManager[WebDriver]] = open_browser) -> int:
    progress: dict[str, Any] = {"total": 0, "completed": 0, "failed": 0, "unprocessed": 0}
    status, message, code = "failed", "任务尚未完成。", "BAIDU_CAPTURE_FAILED"
    try:
        execute(parse_settings(get_parameters()), progress, browser_factory)
        status = "success"
        message = f"百度搜索截图完成：{progress['completed']} 个关键词，截图与执行清单已保存。"
    except (TaskInputError, SearchError) as exc:
        message = str(exc)
    except Exception as exc:
        message = f"任务失败（{type(exc).__name__}）；请检查 Excel、目录权限、浏览器及网络，已完成文件保留。"
    if "summary_file" in progress:
        try:
            with Path(progress["summary_file"]).open("x", encoding="utf-8") as summary:
                json.dump(
                    {"status": status, "message": message, **progress},
                    summary,
                    ensure_ascii=False,
                    indent=2,
                )
        except OSError:
            status, message = "failed", "无法写入最终执行清单；已完成截图保留，请检查磁盘及权限。"
    write_result(status, message, progress, error=None if status == "success" else {"code": code})
    return 0 if status == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
