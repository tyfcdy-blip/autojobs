"""百度截图任务的参数、Excel 输入与输出路径边界，不访问网页。"""

from __future__ import annotations

import hashlib
import math
import os
import re
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.cell import column_index_from_string
from openpyxl.utils.exceptions import InvalidFileException

MAX_SCAN_ROWS = 10_000
MAX_KEYWORD_LENGTH = 200


class TaskInputError(ValueError):
    """不包含业务单元格原文的可展示错误。"""


@dataclass(frozen=True)
class Settings:
    input_file: Path
    output_dir: Path
    keyword_column: str = "A"
    sheet_name: str = ""
    start_row: int = 1
    interval_seconds: float = 3.0
    page_timeout_seconds: int = 30
    max_keywords: int = 100
    headless: bool = False


@dataclass(frozen=True)
class Keyword:
    source_row: int
    keyword: str


def _plain_path(value: Any, *, directory: bool, parameter: str) -> Path:
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise TaskInputError(f"参数 {parameter} 必须是执行电脑上的绝对路径。")
    path = Path(value)
    if not path.is_absolute() or ".." in path.parts:
        raise TaskInputError(f"参数 {parameter} 必须是绝对路径，不能包含上级目录。")
    try:
        for component in (path, *path.parents):
            metadata = component.lstat()
            if stat.S_ISLNK(metadata.st_mode) or getattr(metadata, "st_file_attributes", 0) & 0x400:
                raise TaskInputError(f"参数 {parameter} 不能经过链接或重解析点。")
        valid_type = path.is_dir() if directory else stat.S_ISREG(path.stat().st_mode)
        if not valid_type:
            raise TaskInputError(f"参数 {parameter} 路径类型不正确。")
    except OSError as exc:
        raise TaskInputError(f"参数 {parameter} 不存在或当前 Windows 用户无法访问。") from exc
    return path


def _integer(
    parameters: dict[str, Any], name: str, default: int, minimum: int, maximum: int
) -> int:
    value = parameters.get(name, default)
    if type(value) is not int or not minimum <= value <= maximum:
        raise TaskInputError(f"参数 {name} 必须是 {minimum}–{maximum} 的整数。")
    return value


def _writable_directory(path: Path) -> None:
    # 排他创建并清理探针文件，不以可能失真的 os.access 判断 Windows ACL。
    try:
        descriptor, probe = tempfile.mkstemp(prefix=".autojobs-baidu-write-", dir=path)
        try:
            os.close(descriptor)
        finally:
            Path(probe).unlink()
    except OSError as exc:
        raise TaskInputError(
            "输出目录不可写或无法清理检查文件，请检查当前 Windows 用户权限。"
        ) from exc


def parse_settings(parameters: dict[str, Any]) -> Settings:
    if not isinstance(parameters, dict):
        raise TaskInputError("本轮参数必须是名称到值的字典。")
    allowed = {
        "input_file",
        "output_dir",
        "keyword_column",
        "sheet_name",
        "start_row",
        "interval_seconds",
        "page_timeout_seconds",
        "max_keywords",
        "headless",
    }
    if set(parameters) - allowed:
        raise TaskInputError("存在不支持的参数，请核对任务包说明中的参数名称。")
    source = _plain_path(parameters.get("input_file"), directory=False, parameter="input_file")
    destination = _plain_path(parameters.get("output_dir"), directory=True, parameter="output_dir")
    if source.suffix.lower() != ".xlsx":
        raise TaskInputError("input_file 只支持 .xlsx，请先将旧版 Excel 转为 .xlsx。")
    column = parameters.get("keyword_column", "A")
    if not isinstance(column, str) or re.fullmatch(r"[A-Za-z]{1,3}", column) is None:
        raise TaskInputError("keyword_column 必须是 Excel 列字母，例如 A、B、AA。")
    column = column.upper()
    if column_index_from_string(column) > 16_384:
        raise TaskInputError("keyword_column 超出 Excel 列范围 A–XFD。")
    sheet_name = parameters.get("sheet_name", "")
    if not isinstance(sheet_name, str) or len(sheet_name) > 31 or "\x00" in sheet_name:
        raise TaskInputError("sheet_name 应为工作表名称，留空使用首个工作表。")
    interval = parameters.get("interval_seconds", 3.0)
    if type(interval) not in (int, float) or not 1 <= interval <= 60 or not math.isfinite(interval):
        raise TaskInputError("interval_seconds 必须是 1–60 的有限数字。")
    headless = parameters.get("headless", False)
    if type(headless) is not bool:
        raise TaskInputError("headless 必须是布尔值（是/否）。")
    settings = Settings(
        input_file=source,
        output_dir=destination,
        keyword_column=column,
        sheet_name=sheet_name,
        start_row=_integer(parameters, "start_row", 1, 1, 1_048_576),
        interval_seconds=float(interval),
        page_timeout_seconds=_integer(parameters, "page_timeout_seconds", 30, 5, 120),
        max_keywords=_integer(parameters, "max_keywords", 100, 1, 1000),
        headless=headless,
    )
    try:
        with source.open("rb") as stream:
            stream.read(1)
    except OSError as exc:
        raise TaskInputError("输入 Excel 不可读或被占用，请检查当前 Windows 用户权限。") from exc
    _writable_directory(destination)
    return settings


def _cell_keyword(value: Any, data_type: str, row_number: int) -> str | None:
    if value is None:
        return None
    if data_type in {"f", "e"}:
        raise TaskInputError(f"第 {row_number} 行是公式或错误单元格，请改为关键词文本。")
    if isinstance(value, str):
        keyword = value.strip()
        if not keyword:
            return None
    elif type(value) in (int, float) and math.isfinite(value):
        keyword = str(int(value)) if isinstance(value, float) and value.is_integer() else str(value)
    else:
        raise TaskInputError(f"第 {row_number} 行不是文本或有限数字，请改为关键词文本。")
    if len(keyword) > MAX_KEYWORD_LENGTH or any(ord(character) < 32 for character in keyword):
        raise TaskInputError(f"第 {row_number} 行关键词超过 200 字符或含控制字符。")
    return keyword


def read_keywords(settings: Settings) -> list[Keyword]:
    # 执行前再次检查路径，避免参数解析后被替换为链接；不修改原始工作簿。
    source = _plain_path(str(settings.input_file), directory=False, parameter="input_file")
    workbook = None
    try:
        workbook = load_workbook(source, read_only=True, data_only=False, keep_links=False)
        if not workbook.worksheets:
            raise TaskInputError("Excel 没有可读取的工作表。")
        if settings.sheet_name and settings.sheet_name not in workbook.sheetnames:
            raise TaskInputError("指定的工作表不存在，请核对 sheet_name。")
        worksheet = workbook[settings.sheet_name] if settings.sheet_name else workbook.worksheets[0]
        # 第三方生成的dimension可能低报范围；按真实XML行读取，避免漏词仍报成功。
        # 下方10000行与关键词数量上限继续限制实际读取，不依赖该元数据做截断。
        worksheet.reset_dimensions()
        column = column_index_from_string(settings.keyword_column)
        keywords: list[Keyword] = []
        for offset, cells in enumerate(
            worksheet.iter_rows(
                min_row=settings.start_row,
                min_col=column,
                max_col=column,
            )
        ):
            if offset >= MAX_SCAN_ROWS:
                raise TaskInputError("从 start_row 起最多检查 10000 行，请拆分 Excel 后运行。")
            row_number = settings.start_row + offset
            cell = cells[0]
            text = _cell_keyword(cell.value, cell.data_type, row_number)
            if text is None:
                continue
            keywords.append(Keyword(row_number, text))
            if len(keywords) > settings.max_keywords:
                raise TaskInputError(
                    "有效关键词超过 max_keywords，本轮未执行搜索；请调整参数或拆分文件。"
                )
        if not keywords:
            raise TaskInputError("所选工作表、列和起始行范围内没有有效关键词。")
        return keywords
    except TaskInputError:
        raise
    except (OSError, BadZipFile, InvalidFileException, KeyError, ValueError, ParseError) as exc:
        raise TaskInputError("Excel 无法读取或文件格式损坏，请关闭占用并检查 .xlsx 文件。") from exc
    finally:
        if workbook is not None:
            workbook.close()


def create_run_directory(output_dir: Path, run_id: str) -> Path:
    if (
        not isinstance(run_id, str)
        or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", run_id) is None
        or run_id.endswith(".")
    ):
        raise TaskInputError("缺少有效的 AutoJobs 本轮运行标识。")
    destination = _plain_path(str(output_dir), directory=True, parameter="output_dir")
    target = destination / ("run_" + run_id)
    try:
        target.mkdir(exist_ok=False)
    except FileExistsError as exc:
        raise TaskInputError("本轮输出目录已经存在，保留原结果；请使用新的运行轮次。") from exc
    except OSError as exc:
        raise TaskInputError("无法创建本轮输出目录，请检查权限、磁盘空间及完整路径长度。") from exc
    return target


def screenshot_name(keyword: Keyword) -> str:
    if type(keyword.source_row) is not int or not 1 <= keyword.source_row <= 1_048_576:
        raise TaskInputError("关键词来源行号无效。")
    if not isinstance(keyword.keyword, str) or not keyword.keyword:
        raise TaskInputError("截图关键词不能为空。")
    # 行号使重复词保留独立文件；摘要防止不同非法字符清洗后发生名称碰撞。
    label = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", keyword.keyword)[:40].strip(" .") or "keyword"
    digest = hashlib.sha256(keyword.keyword.encode("utf-8")).hexdigest()[:10]
    return f"row_{keyword.source_row:07d}_{label}_{digest}.png"
