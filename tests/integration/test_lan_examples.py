"""解包后执行真实脚本、真实浏览器和真实 Excel，不启动平台共享执行端。"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from autojobs_protocol.artifacts import extract_package, validate_package
from openpyxl import Workbook, load_workbook

from scripts.build_lan_examples import ROOT, build_packages


@pytest.fixture(scope="module")
def packages(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    return {path.stem: path for path in build_packages(tmp_path_factory.mktemp("lan-packages"))}


def unpack(packages: dict[str, Path], package: str, destination: Path) -> Path:
    root = destination / package
    extract_package(packages[package].read_bytes(), root)
    return root


def execute(root: Path, run_id: str = "lan-example-test", *, cancelled: bool = False) -> tuple[int, dict]:
    result_path = root.parent / f"{run_id}.json"
    environment = {**os.environ, "AUTOJOBS_RUN_ID": run_id,
                   "AUTOJOBS_RESULT_PATH": str(result_path), "PYTHONIOENCODING": "utf-8"}
    environment.setdefault("AUTOJOBS_DEMO_HEADLESS", "1")
    if cancelled:
        marker = root.parent / "cancel.flag"
        marker.touch()
        environment["AUTOJOBS_CANCEL_PATH"] = str(marker)
    else:
        environment.pop("AUTOJOBS_CANCEL_PATH", None)
    completed = subprocess.run(
        [sys.executable, str(root / "main.py")], cwd=root, env=environment,
        timeout=150, capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert result_path.is_file(), completed.stdout + completed.stderr
    return completed.returncode, json.loads(result_path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", ["01_web_form", "02_web_table", "03_excel_merge", "04_expected_failure"])
def test_lan_e01_packages_validate_and_copy_current_sdk(packages: dict[str, Path], name: str) -> None:
    manifest = validate_package(packages[name].read_bytes())
    assert manifest.entrypoint == "main.py"
    with ZipFile(packages[name]) as archive:
        assert archive.read("script_sdk.py") == (ROOT / "apps/agent/src/autojobs_agent/script_sdk.py").read_bytes()
        assert all(path in archive.namelist() for path in manifest.required_files)


def test_lan_e02_browser_form(packages: dict[str, Path], tmp_path: Path) -> None:
    code, report = execute(unpack(packages, "01_web_form", tmp_path))
    assert code == 0 and report["status"] == "success", report
    result = report["result"]
    assert result["answer"] == 42
    assert Path(result["screenshot"]).read_bytes().startswith(b"\x89PNG")
    assert json.loads(Path(result["output_path"]).read_text(encoding="utf-8"))["answer"] == 42


def test_lan_e03_browser_table(packages: dict[str, Path], tmp_path: Path) -> None:
    code, report = execute(unpack(packages, "02_web_table", tmp_path))
    assert code == 0 and report["status"] == "success", report
    result = report["result"]
    with Path(result["output_path"]).open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert result["page_count"] == 2
    assert len(rows) == result["row_count"] == 6
    assert sum(int(row["数量"]) for row in rows) == result["quantity_total"] == 55
    assert len({row["编号"] for row in rows}) == 6


def test_lan_e04_excel_merge_and_lan_e07_repeat(packages: dict[str, Path], tmp_path: Path) -> None:
    root = unpack(packages, "03_excel_merge", tmp_path)
    outputs = []
    for run_id in ("excel-first", "excel-second"):
        code, report = execute(root, run_id)
        assert code == 0 and report["status"] == "success", report
        result = report["result"]
        output = Path(result["output_path"])
        workbook = load_workbook(output, read_only=True, data_only=True)
        try:
            rows = list(workbook.active.values)[1:]
        finally:
            workbook.close()
        assert len(rows) == result["row_count"] == 6
        assert sum(row[2] for row in rows) == result["quantity_total"] == 55
        assert len({row[3] for row in rows}) == result["file_count"] == 3
        outputs.append(output)
    assert outputs[0] != outputs[1] and all(path.is_file() for path in outputs)


def test_lan_e05_expected_failure(packages: dict[str, Path], tmp_path: Path) -> None:
    code, report = execute(unpack(packages, "04_expected_failure", tmp_path))
    assert code == 1 and report["status"] == "failed"
    assert report["error"]["code"] == "LAN_DEMO_EXPECTED_FAILURE"
    assert report["result"]["expected_failure"] is True


@pytest.mark.parametrize("invalid", ["missing", "header", "empty", "quantity", "duplicate", "formula"])
def test_lan_e06_invalid_excel(packages: dict[str, Path], tmp_path: Path, invalid: str) -> None:
    root = unpack(packages, "03_excel_merge", tmp_path)
    for source in (root / "inputs").glob("*.xlsx"):
        source.unlink()
    if invalid != "missing":
        workbook = Workbook()
        try:
            sheet = workbook.active
            sheet.append(("wrong", "名称", "数量") if invalid == "header" else ("编号", "名称", "数量"))
            if invalid != "empty":
                sheet.append(("DEMO-100", "=1+1" if invalid == "formula" else "演示输入", 1.5 if invalid == "quantity" else 10))
            if invalid == "duplicate":
                sheet.append(("DEMO-100", "重复输入", 2))
            workbook.save(root / "inputs/invalid.xlsx")
        finally:
            workbook.close()
    code, report = execute(root)
    assert code == 1 and report["status"] == "failed"
    assert report["error"]["code"] == "LAN_DEMO_FAILED"
    assert not list(root.glob("outputs/**/merged.xlsx"))


def test_cancelled_example_does_not_write_output(packages: dict[str, Path], tmp_path: Path) -> None:
    root = unpack(packages, "03_excel_merge", tmp_path)
    code, report = execute(root, cancelled=True)
    assert code == 1 and report["status"] == "failed"
    assert "停止请求" in report["message"]
    assert not (root / "outputs").exists()
