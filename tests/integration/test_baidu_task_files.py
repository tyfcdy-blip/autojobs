"""合成 Excel 验证百度任务的参数和文件边界，不联网、不触发通知。"""

from __future__ import annotations

import io
import math
import re
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zipfile import ZipFile

import pytest
from openpyxl import Workbook

from examples.baidu_keywords import task_files
from examples.baidu_keywords.task_files import (
    Keyword,
    TaskInputError,
    create_run_directory,
    parse_settings,
    read_keywords,
    screenshot_name,
)


def write_workbook(path: Path, rows: list[tuple[Any, ...]], *, sheet: str = "关键词") -> None:
    workbook = Workbook()
    try:
        worksheet = workbook.active
        worksheet.title = sheet
        for row in rows:
            worksheet.append(row)
        workbook.save(path)
    finally:
        workbook.close()


@pytest.fixture
def parameters(tmp_path: Path) -> dict[str, Any]:
    source = tmp_path / "无表头 关键词.xlsx"
    output = tmp_path / "截图 输出"
    output.mkdir()
    write_workbook(source, [("第一词", "B列词"), ("  ",), ("第二词",), ("第一词",)])
    return {"input_file": str(source), "output_dir": str(output)}


def test_defaults_read_first_column_and_keep_duplicates(parameters: dict[str, Any]) -> None:
    original = Path(parameters["input_file"]).read_bytes()
    configured = parse_settings(parameters)
    assert configured.keyword_column == "A" and configured.start_row == 1
    assert configured.interval_seconds == 3.0 and configured.headless is False
    assert read_keywords(configured) == [
        Keyword(1, "第一词"),
        Keyword(3, "第二词"),
        Keyword(4, "第一词"),
    ]
    assert Path(parameters["input_file"]).read_bytes() == original
    assert list(configured.output_dir.iterdir()) == []


def test_second_sheet_column_and_start_row(parameters: dict[str, Any]) -> None:
    path = Path(parameters["input_file"])
    workbook = Workbook()
    try:
        workbook.active.append(["不应读取"])
        worksheet = workbook.create_sheet("指定页")
        worksheet["AA1"] = "跳过首行"
        worksheet["AA2"] = 123
        worksheet["AA3"] = 1.25
        worksheet["AA4"] = "  中文 空格  "
        workbook.save(path)
    finally:
        workbook.close()
    settings = parse_settings(
        {**parameters, "sheet_name": "指定页", "keyword_column": "aa", "start_row": 2}
    )
    assert settings.keyword_column == "AA"
    assert read_keywords(settings) == [
        Keyword(2, "123"),
        Keyword(3, "1.25"),
        Keyword(4, "中文 空格"),
    ]


@pytest.mark.parametrize(
    "name,value",
    [
        ("keyword_column", "A1"),
        ("keyword_column", "XFE"),
        ("keyword_column", "AAAA"),
        ("keyword_column", " A "),
        ("keyword_column", 1),
        ("start_row", 0),
        ("start_row", 1_048_577),
        ("start_row", True),
        ("start_row", 1.0),
        ("max_keywords", 0),
        ("max_keywords", 1001),
        ("max_keywords", False),
        ("page_timeout_seconds", 4),
        ("page_timeout_seconds", 121),
        ("interval_seconds", 0),
        ("interval_seconds", 61),
        ("interval_seconds", True),
        ("interval_seconds", math.inf),
        ("interval_seconds", math.nan),
        ("interval_seconds", 10**500),
        ("headless", "false"),
        ("headless", 1),
        ("sheet_name", None),
        ("sheet_name", "x" * 32),
        ("unsupported_option", "value"),
    ],
)
def test_reject_invalid_parameters(parameters: dict[str, Any], name: str, value: Any) -> None:
    with pytest.raises(TaskInputError):
        parse_settings({**parameters, name: value})


@pytest.mark.parametrize("name", ["input_file", "output_dir"])
def test_reject_missing_and_relative_paths(parameters: dict[str, Any], name: str) -> None:
    missing = {key: value for key, value in parameters.items() if key != name}
    with pytest.raises(TaskInputError, match=name):
        parse_settings(missing)
    with pytest.raises(TaskInputError, match="绝对路径"):
        parse_settings({**parameters, name: "relative/path.xlsx"})


def test_reject_missing_output_without_creating_it(parameters: dict[str, Any]) -> None:
    output = Path(parameters["output_dir"]) / "尚未创建"
    with pytest.raises(TaskInputError, match="不存在"):
        parse_settings({**parameters, "output_dir": str(output)})
    assert not output.exists()


def test_reject_non_file_and_non_xlsx(parameters: dict[str, Any]) -> None:
    with pytest.raises(TaskInputError, match="类型"):
        parse_settings({**parameters, "input_file": parameters["output_dir"]})
    original = Path(parameters["input_file"])
    old = original.with_suffix(".xls")
    old.write_bytes(original.read_bytes())
    with pytest.raises(TaskInputError, match=".xlsx"):
        parse_settings({**parameters, "input_file": str(old)})


def test_reparse_input_is_refused(
    parameters: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    source = Path(parameters["input_file"])
    real_lstat = Path.lstat

    def reparse_metadata(path: Path) -> Any:
        metadata = real_lstat(path)
        if path == source:
            return SimpleNamespace(st_mode=metadata.st_mode, st_file_attributes=0x400)
        return metadata

    monkeypatch.setattr(Path, "lstat", reparse_metadata)
    with pytest.raises(TaskInputError, match="重解析点"):
        parse_settings(parameters)


def test_writable_probe_failure_is_explicit(
    parameters: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    def denied(**_: Any) -> None:
        raise PermissionError("synthetic fixture")

    monkeypatch.setattr(task_files.tempfile, "mkstemp", denied)
    with pytest.raises(TaskInputError, match="不可写"):
        parse_settings(parameters)


@pytest.mark.parametrize("value", [True, datetime(2026, 11, 23), "=1+1", "#DIV/0!", "a" * 201])
def test_bad_cell_reports_row_not_cell_contents(parameters: dict[str, Any], value: Any) -> None:
    write_workbook(Path(parameters["input_file"]), [("合法",), (value,)])
    with pytest.raises(TaskInputError, match="第 2 行"):
        read_keywords(parse_settings(parameters))


def test_empty_or_wrong_range_or_sheet_refused(parameters: dict[str, Any]) -> None:
    settings = parse_settings(parameters)
    for changed in [
        replace(settings, sheet_name="不存在"),
        replace(settings, start_row=30),
        replace(settings, keyword_column="C"),
    ]:
        with pytest.raises(TaskInputError):
            read_keywords(changed)
    write_workbook(settings.input_file, [(None,), ("   ",)])
    with pytest.raises(TaskInputError, match="没有有效关键词"):
        read_keywords(settings)


def test_max_keywords_refuses_instead_of_truncating(parameters: dict[str, Any]) -> None:
    with pytest.raises(TaskInputError, match="max_keywords"):
        read_keywords(parse_settings({**parameters, "max_keywords": 2}))


def test_scan_boundary_is_enforced(parameters: dict[str, Any]) -> None:
    workbook = Workbook()
    try:
        workbook.active["A10001"] = "超出检查上限"
        workbook.save(parameters["input_file"])
    finally:
        workbook.close()
    with pytest.raises(TaskInputError, match="10000"):
        read_keywords(parse_settings(parameters))


@pytest.mark.parametrize("column", ["A", "B", "AA"])
def test_low_reported_dimensions_do_not_hide_real_rows(
    parameters: dict[str, Any], column: str
) -> None:
    source = Path(parameters["input_file"])
    workbook = Workbook()
    try:
        workbook.active[f"{column}1"] = "第一词"
        workbook.active[f"{column}2"] = "低报范围之外的真实关键词"
        workbook.save(source)
    finally:
        workbook.close()
    # 模拟第三方生成器错误填报dimension，底层sheetData仍保留真实两行。
    patched = io.BytesIO()
    with ZipFile(source) as original, ZipFile(patched, "w") as output:
        for entry in original.infolist():
            content = original.read(entry.filename)
            if entry.filename == "xl/worksheets/sheet1.xml":
                content, replacements = re.subn(
                    rb'<dimension ref="[^"]+"\s*/>', b'<dimension ref="A1:A1"/>', content
                )
                assert replacements == 1
            output.writestr(entry, content)
    source.write_bytes(patched.getvalue())
    settings = parse_settings({**parameters, "keyword_column": column})
    assert read_keywords(settings) == [Keyword(1, "第一词"), Keyword(2, "低报范围之外的真实关键词")]


def test_corrupt_xlsx_is_safe_error(parameters: dict[str, Any]) -> None:
    Path(parameters["input_file"]).write_bytes(b"not a zip workbook")
    with pytest.raises(TaskInputError, match="无法读取"):
        read_keywords(parse_settings(parameters))


def test_workbook_closes_when_cell_is_rejected(
    parameters: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    closed = []
    worksheet = SimpleNamespace(
        iter_rows=lambda **_: [(SimpleNamespace(value="=1", data_type="f"),)],
        reset_dimensions=lambda: None,
    )
    workbook = SimpleNamespace(
        worksheets=[worksheet], sheetnames=["Sheet"], close=lambda: closed.append(True)
    )
    monkeypatch.setattr(task_files, "load_workbook", lambda *_, **__: workbook)
    with pytest.raises(TaskInputError, match="公式"):
        read_keywords(parse_settings(parameters))
    assert closed == [True]


def test_output_directory_is_exclusive(parameters: dict[str, Any]) -> None:
    output = Path(parameters["output_dir"])
    target = create_run_directory(output, "example-001")
    original = target / "keep.txt"
    original.write_text("保留", encoding="utf-8")
    with pytest.raises(TaskInputError, match="已经存在"):
        create_run_directory(output, "example-001")
    assert original.read_text(encoding="utf-8") == "保留"
    assert create_run_directory(output, "example-002") != target


@pytest.mark.parametrize(
    "run_id", ["", "../escape", "a/b", "a\\b", " leading", "a.", "a" * 129, None]
)
def test_invalid_run_id_refused(parameters: dict[str, Any], run_id: Any) -> None:
    with pytest.raises(TaskInputError, match="运行标识"):
        create_run_directory(Path(parameters["output_dir"]), run_id)


def test_screenshot_names_are_safe_stable_and_unique() -> None:
    for text in ["CON", "../目录/关键词:*?", "  ... ", "中文" * 80, "a\nb"]:
        first = screenshot_name(Keyword(1, text))
        assert first == screenshot_name(Keyword(1, text))
        assert first != screenshot_name(Keyword(2, text))
        assert first.startswith("row_0000001_") and first.endswith(".png")
        assert not any(character in first for character in '<>:"/\\|?*\n\r')
        assert len(first) < 80
    assert screenshot_name(Keyword(1, "a/b")) != screenshot_name(Keyword(1, "a?b"))
