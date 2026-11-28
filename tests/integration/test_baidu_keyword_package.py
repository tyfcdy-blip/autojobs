"""真实任务包、Excel、结果文件及本地浏览器联调；不访问百度或钉钉。"""

from __future__ import annotations

import base64
import csv
import hashlib
import html
import importlib.util
import json
import struct
import sys
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import ModuleType
from typing import Any
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

import pytest
from autojobs_protocol.artifacts import extract_package, validate_package
from openpyxl import Workbook

from scripts.build_baidu_keyword_package import ROOT, build_package

SMALL_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a0uoAAAAASUVORK5CYII="
)


@pytest.fixture
def packaged_task(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    package = build_package(tmp_path / "delivery")
    root = tmp_path / "unpacked"
    extract_package(package.read_bytes(), root)
    monkeypatch.syspath_prepend(str(root))
    for name in ("baidu_browser", "browser_support", "example_support", "script_sdk", "task_files"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    specification = importlib.util.spec_from_file_location(
        "baidu_package_test_entry", root / "main.py"
    )
    assert specification is not None and specification.loader is not None
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    monkeypatch.setenv("AUTOJOBS_DEMO_HEADLESS", "1")
    monkeypatch.delenv("AUTOJOBS_CANCEL_PATH", raising=False)
    return module


def task_inputs(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    keywords: list[str],
    *,
    run_id: str = "package-run-01",
) -> tuple[Path, Path, Path]:
    source, output = root / "本地关键词.xlsx", root / "截图目录"
    output.mkdir()
    workbook = Workbook()
    try:
        for index, keyword in enumerate(keywords, start=1):
            cell = workbook.active.cell(index, 1, keyword)
            cell.data_type = "s"
        workbook.save(source)
    finally:
        workbook.close()
    parameter_file = root / "parameters.json"
    parameter_file.write_text(
        json.dumps({"input_file": str(source), "output_dir": str(output), "headless": True}),
        encoding="utf-8",
    )
    result = root / "platform-result.json"
    monkeypatch.setenv("AUTOJOBS_PARAMETERS_PATH", str(parameter_file))
    monkeypatch.setenv("AUTOJOBS_RESULT_PATH", str(result))
    monkeypatch.setenv("AUTOJOBS_RUN_ID", run_id)
    return source, output, result


def fake_search(
    module: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    *,
    fail_at: int = 0,
    cancel_after: Path | None = None,
) -> list[str]:
    calls: list[str] = []

    def capture(_: object, keyword: str, destination: Path, timeout: int) -> dict[str, Any]:
        assert timeout == 30
        calls.append(keyword)
        if len(calls) == fail_at:
            raise module.SearchError("受控网页错误，保留前面完成的截图。")
        with destination.open("xb") as stream:
            stream.write(SMALL_PNG)
        if cancel_after:
            cancel_after.touch()
        return {"url": "https://www.baidu.com/s?wd=fixture", "screenshot": str(destination)}

    monkeypatch.setattr(module, "search_and_capture", capture)
    monkeypatch.setattr(module, "pause", lambda _: None)
    return calls


@contextmanager
def fake_browser():
    yield object()


def read_result(result_path: Path) -> dict[str, Any]:
    return json.loads(result_path.read_text(encoding="utf-8"))


def read_csv(result: dict[str, Any]) -> list[dict[str, str]]:
    with Path(result["result"]["manifest_file"]).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def test_real_package_has_canonical_sdk_dependencies_and_checksums(tmp_path: Path) -> None:
    package = build_package(tmp_path / "delivery")
    manifest = validate_package(package.read_bytes())
    assert manifest.entrypoint == "main.py"
    assert manifest.requirements == ["selenium==4.53.0", "openpyxl==3.1.5"]
    with ZipFile(package) as archive:
        assert archive.testzip() is None
        assert (
            archive.read("script_sdk.py")
            == (ROOT / "apps/agent/src/autojobs_agent/script_sdk.py").read_bytes()
        )
        assert set(manifest.required_files) <= set(archive.namelist())
        assert not any(name.endswith((".xlsx", ".dpapi")) for name in archive.namelist())
    checksums = (package.parent / "SHA256SUMS.txt").read_bytes()
    assert b"\r" not in checksums
    assert checksums.decode().split()[0] == hashlib.sha256(package.read_bytes()).hexdigest()
    with pytest.raises(FileExistsError):
        build_package(package.parent)


def test_success_writes_png_csv_summary_and_platform_result(
    packaged_task: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, _, result_path = task_inputs(tmp_path, monkeypatch, ["中文词", "重复词", "重复词"])
    original = source.read_bytes()
    calls = fake_search(packaged_task, monkeypatch)
    assert packaged_task.main(browser_factory=fake_browser) == 0
    result = read_result(result_path)
    progress = result["result"]
    assert result["status"] == "success" and result["error"] is None
    assert result["run_id"] == "package-run-01"
    assert (
        progress["total"],
        progress["completed"],
        progress["failed"],
        progress["unprocessed"],
    ) == (3, 3, 0, 0)
    assert calls == ["中文词", "重复词", "重复词"]
    rows = read_csv(result)
    assert [row["source_row"] for row in rows] == ["1", "2", "3"]
    assert all(row["status"] == "success" for row in rows)
    assert len({row["screenshot"] for row in rows}) == 3
    assert all(Path(row["screenshot"]).read_bytes() == SMALL_PNG for row in rows)
    summary = json.loads(Path(progress["summary_file"]).read_text(encoding="utf-8"))
    assert summary["status"] == "success" and summary["completed"] == 3
    assert source.read_bytes() == original


def test_partial_failure_preserves_finished_records_and_stops_remaining_keywords(
    packaged_task: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, _, result_path = task_inputs(tmp_path, monkeypatch, ["已完成", "失败", "尚未开始"])
    calls = fake_search(packaged_task, monkeypatch, fail_at=2)
    closed = []

    @contextmanager
    def owned_browser():
        try:
            yield object()
        finally:
            closed.append(True)

    assert packaged_task.main(browser_factory=owned_browser) == 1
    result = read_result(result_path)
    assert result["status"] == "failed" and result["error"]["code"] == "BAIDU_CAPTURE_FAILED"
    progress = result["result"]
    assert (
        progress["total"],
        progress["completed"],
        progress["failed"],
        progress["unprocessed"],
    ) == (3, 1, 1, 1)
    assert calls == ["已完成", "失败"] and closed == [True]
    rows = read_csv(result)
    assert [row["status"] for row in rows] == ["success", "failed"]
    assert Path(rows[0]["screenshot"]).is_file() and rows[1]["screenshot"] == ""
    summary = json.loads(Path(progress["summary_file"]).read_text(encoding="utf-8"))
    assert summary["status"] == "failed" and summary["unprocessed"] == 1


def test_repeated_run_id_does_not_replace_previous_files(
    packaged_task: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, output, result_path = task_inputs(tmp_path, monkeypatch, ["原截图"])
    calls = fake_search(packaged_task, monkeypatch)
    assert packaged_task.main(browser_factory=fake_browser) == 0
    before = {str(path): path.read_bytes() for path in output.rglob("*") if path.is_file()}
    assert packaged_task.main(browser_factory=fake_browser) == 1
    assert "已经存在" in read_result(result_path)["message"]
    assert {str(path): path.read_bytes() for path in output.rglob("*") if path.is_file()} == before
    assert calls == ["原截图"]


@pytest.mark.parametrize("when", ["before", "after_first"])
def test_cancellation_preserves_completed_work_without_searching_next(
    packaged_task: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, when: str
) -> None:
    _, output, result_path = task_inputs(tmp_path, monkeypatch, ["第一词", "第二词"])
    marker = tmp_path / "cancel.flag"
    monkeypatch.setenv("AUTOJOBS_CANCEL_PATH", str(marker))
    if when == "before":
        marker.touch()
    calls = fake_search(
        packaged_task, monkeypatch, cancel_after=marker if when == "after_first" else None
    )
    assert packaged_task.main(browser_factory=fake_browser) == 1
    result = read_result(result_path)
    assert result["status"] == "failed" and "停止请求" in result["message"]
    if when == "before":
        assert calls == [] and list(output.iterdir()) == []
    else:
        assert calls == ["第一词"] and result["result"]["completed"] == 1
        assert result["result"]["unprocessed"] == 1


def test_csv_prevents_formula_execution_without_changing_search_keyword(
    packaged_task: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    keywords = ["=1+1", "+SUM(1,2)", "-1", "@SUM(1,2)"]
    _, _, result_path = task_inputs(tmp_path, monkeypatch, keywords)
    calls = fake_search(packaged_task, monkeypatch)
    assert packaged_task.main(browser_factory=fake_browser) == 0
    assert calls == keywords
    assert [row["keyword"] for row in read_csv(read_result(result_path))] == [
        "'" + keyword for keyword in keywords
    ]


def test_browser_cleanup_failure_is_not_success(
    packaged_task: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, _, result_path = task_inputs(tmp_path, monkeypatch, ["已截取"])
    fake_search(packaged_task, monkeypatch)

    @contextmanager
    def failing_cleanup():
        yield object()
        raise RuntimeError("fixture cleanup failure")

    assert packaged_task.main(browser_factory=failing_cleanup) == 1
    result = read_result(result_path)
    assert result["status"] == "failed" and result["result"]["completed"] == 1


@pytest.mark.parametrize("filename", ["results.csv", "summary.json"])
def test_output_write_failure_is_reported_to_platform(
    packaged_task: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, filename: str
) -> None:
    _, _, result_path = task_inputs(tmp_path, monkeypatch, ["关键词"])
    fake_search(packaged_task, monkeypatch)
    original_open = Path.open

    def denied(path: Path, *args: Any, **kwargs: Any):
        if path.name == filename and args and args[0] == "x":
            raise PermissionError("fixture permission denied")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", denied)
    assert packaged_task.main(browser_factory=fake_browser) == 1
    result = read_result(result_path)
    assert result["status"] == "failed" and result["error"]["code"] == "BAIDU_CAPTURE_FAILED"
    assert result["result"]["completed"] == (1 if filename == "summary.json" else 0)


@pytest.fixture(scope="module")
def search_site():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            address = urlsplit(self.path)
            if address.path == "/":
                markup = """<!doctype html><meta charset="utf-8"><title>本地搜索夹具</title>
<form action="/s"><input id="kw" hidden><textarea id="chat-textarea" name="wd"></textarea>
<button id="chat-submit-button" type="submit">百度一下</button></form>"""
            else:
                keyword = parse_qs(address.query).get("wd", [""])[0]
                if keyword == "wrong-query":
                    self.send_response(302)
                    self.send_header("Location", "/s?wd=previous-query")
                    self.end_headers()
                    return
                title = (
                    "百度安全验证" if keyword == "captcha" else html.escape(keyword) + "_百度搜索"
                )
                content = (
                    "正在加载" if keyword == "timeout" else "<h3>" + html.escape(keyword) + "</h3>"
                )
                height = 25_000 if keyword == "huge" else 2400
                markup = f"""<!doctype html><meta charset="utf-8"><title>{title}</title>
<style>body {{height:{height}px;background:#f8fbff}} h3 {{color:#123456}}</style>
<div id="content_left">{content}</div>"""
            encoded = markup.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, *_: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        assert not thread.is_alive()


def test_real_browser_clicks_search_and_saves_full_page_png(
    packaged_task: ModuleType, search_site: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    browser_module = sys.modules["baidu_browser"]
    monkeypatch.setattr(browser_module, "HOME", search_site)
    monkeypatch.setenv("AUTOJOBS_DEMO_HEADLESS", "1")
    with packaged_task.open_browser() as browser:
        for index, keyword in enumerate(["中文 & 空格", "下一词", "百度安全验证"]):
            target = tmp_path / f"real-capture-{index}.png"
            outcome = browser_module.search_and_capture(browser, keyword, target, 5)
            image = target.read_bytes()
            assert image.startswith(b"\x89PNG\r\n\x1a\n")
            width, height = struct.unpack(">II", image[16:24])
            assert width == outcome["width"] and height == outcome["height"]
            assert height >= 2400 and height > browser.get_window_size()["height"]
            assert parse_qs(urlsplit(outcome["url"]).query)["wd"] == [keyword]


@pytest.mark.parametrize(
    "keyword,message",
    [
        ("wrong-query", "超时"),
        ("timeout", "超时"),
        ("captcha", "安全验证"),
        ("huge", "尺寸"),
    ],
)
def test_real_browser_rejects_stale_query_timeout_verification_and_oversize(
    packaged_task: ModuleType,
    search_site: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    keyword: str,
    message: str,
) -> None:
    browser_module = sys.modules["baidu_browser"]
    monkeypatch.setattr(browser_module, "HOME", search_site)
    monkeypatch.setenv("AUTOJOBS_DEMO_HEADLESS", "1")
    target = tmp_path / "must-not-exist.png"
    with packaged_task.open_browser() as browser:
        with pytest.raises(browser_module.SearchError, match=message):
            browser_module.search_and_capture(browser, keyword, target, 1)
    assert not target.exists()
