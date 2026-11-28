"""真实子进程读取参数文件与外部 CSV，不连接业务系统。"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from autojobs_protocol.artifacts import extract_package

from scripts.build_parameter_example import ROOT, build_example


def execute_example(tmp_path: Path, *, invalid: str | None = None) -> tuple[int, dict, Path]:
    delivery = tmp_path / "delivery"
    package = build_example(delivery)
    task_root = tmp_path / "script-package"
    extract_package(package.read_bytes(), task_root)
    output_directory = tmp_path / "中文 输出"
    output_directory.mkdir()
    output = output_directory / "合并.csv"
    parameters = {"input_dir": str(delivery), "output_file": str(output), "file_pattern": "part-*.csv"}
    if invalid == "header":
        (delivery / "part-2.csv").write_text("错表头,数量\n示例,1\n", encoding="utf-8")
    elif invalid == "columns":
        (delivery / "part-2.csv").write_text("名称,数量\n缺少列\n", encoding="utf-8")
    elif invalid == "empty":
        (delivery / "part-2.csv").write_bytes(b"")
    elif invalid == "pattern":
        parameters["file_pattern"] = "../*.csv"
    elif invalid == "missing":
        parameters["file_pattern"] = "not-present*.csv"
    elif invalid == "existing":
        output.write_bytes(b"keep-existing-output")
    elif invalid == "format":
        parameters["output_file"] = str(output.with_suffix(".xlsx"))
    elif invalid == "too_many":
        for number in range(3, 1002):
            (delivery / f"part-{number}.csv").write_text("名称,数量\n示例,1\n", encoding="utf-8")
    parameter_file = tmp_path / "parameters.json"
    parameter_file.write_text(json.dumps(parameters, ensure_ascii=False), encoding="utf-8")
    result_file = tmp_path / "result.json"
    completed = subprocess.run(
        [sys.executable, str(task_root / "main.py")], cwd=task_root,
        env={**os.environ, "AUTOJOBS_RUN_ID": "parameter-example-test",
             "AUTOJOBS_RESULT_PATH": str(result_file), "AUTOJOBS_PARAMETERS_PATH": str(parameter_file)},
        timeout=15, capture_output=True, check=False,
    )
    assert result_file.is_file(), completed.stderr.decode("utf-8", errors="replace")
    return completed.returncode, json.loads(result_file.read_text(encoding="utf-8")), output


def test_parameter_example_reads_external_input_and_writes_selected_output(tmp_path: Path) -> None:
    code, report, output = execute_example(tmp_path)
    assert code == 0 and report["status"] == "success"
    assert report["result"] == {"input_files": 2, "rows": 4, "output_file": str(output)}
    with output.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 4 and sum(int(row["数量"]) for row in rows) == 35
    assert not list(output.parent.glob(".autojobs-csv-*"))


@pytest.mark.parametrize("invalid", ["header", "columns", "empty", "pattern", "missing", "existing", "format", "too_many"])
def test_parameter_example_failure_does_not_replace_business_file(tmp_path: Path, invalid: str) -> None:
    code, report, output = execute_example(tmp_path, invalid=invalid)
    assert code == 1 and report["status"] == "failed"
    assert report["error"]["code"] == "CSV_MERGE_FAILED"
    if invalid == "existing":
        assert output.read_bytes() == b"keep-existing-output"
    else:
        assert not output.exists()
    assert not list(output.parent.glob(".autojobs-csv-*"))


def test_parameter_example_contains_canonical_sdk_and_no_embedded_business_paths(tmp_path: Path) -> None:
    package = build_example(tmp_path / "delivery")
    with ZipFile(package) as archive:
        assert archive.read("script_sdk.py") == (ROOT / "apps/agent/src/autojobs_agent/script_sdk.py").read_bytes()
        assert set(archive.namelist()) == {"main.py", "script_sdk.py", "autojobs.json", "README.md"}
