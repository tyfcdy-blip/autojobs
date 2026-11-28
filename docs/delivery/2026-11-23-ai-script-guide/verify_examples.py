"""提取交付文档的实际代码块，用合成文件验证，不启动执行端或访问外部系统。"""

from __future__ import annotations

import ast
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from autojobs_protocol.artifacts import validate_package

ROOT = Path(__file__).resolve().parents[3]


def verify() -> dict:
    document = ROOT / "docs/standards/ai-script-integration.md"
    text = document.read_text(encoding="utf-8")
    blocks = re.findall(r"```python\n(.*?)\n```", text, re.DOTALL)
    for block in blocks:
        ast.parse(block)
    entrypoint = next(block for block in blocks if "def process_csv()" in block)
    sdk = next(block for block in blocks if "def _parameter_fields" in block)
    assert (
        sdk.strip()
        == (ROOT / "apps/agent/src/autojobs_agent/script_sdk.py")
        .read_text(encoding="utf-8")
        .strip()
    )
    manifest = json.loads(re.findall(r"```json\n(.*?)\n```", text, re.DOTALL)[0])
    payload = io.BytesIO()
    with ZipFile(payload, "w", ZIP_DEFLATED) as archive:
        archive.writestr("main.py", entrypoint)
        archive.writestr("script_sdk.py", sdk)
        archive.writestr("autojobs.json", json.dumps(manifest))
    assert validate_package(payload.getvalue()).entrypoint == "main.py"
    results = []
    with tempfile.TemporaryDirectory(
        prefix="autojobs-guide-", dir=ROOT / "data/tmp"
    ) as name:
        folder = Path(name)
        (folder / "main.py").write_text(entrypoint, encoding="utf-8")
        (folder / "script_sdk.py").write_text(sdk, encoding="utf-8")
        for scenario in (
            "success",
            "existing",
            "missing_parameter",
            "missing_input",
            "cancel",
            "columns",
        ):
            case = folder / scenario
            case.mkdir()
            source = case / "中文 输入.csv"
            source.write_text("名称,数量\n甲,2\n乙,3\n", encoding="utf-8-sig")
            destination = case / "中文 输出.json"
            parameters = {"input_file": str(source), "output_file": str(destination)}
            if scenario == "existing":
                destination.write_bytes(b"keep-existing")
            elif scenario == "missing_parameter":
                parameters.pop("input_file")
            elif scenario == "missing_input":
                source.unlink()
            elif scenario == "columns":
                source.write_text("名称,数量\n只有一列\n", encoding="utf-8")
            marker = case / "cancel.flag"
            if scenario == "cancel":
                marker.touch()
            parameter_file = case / "parameters.json"
            parameter_file.write_text(json.dumps(parameters), encoding="utf-8")
            result_file = case / "result.json"
            process = subprocess.run(
                [sys.executable, str(folder / "main.py")],
                cwd=folder,
                env={
                    **os.environ,
                    "AUTOJOBS_RUN_ID": "guide-" + scenario,
                    "AUTOJOBS_PARAMETERS_PATH": str(parameter_file),
                    "AUTOJOBS_RESULT_PATH": str(result_file),
                    "AUTOJOBS_CANCEL_PATH": str(marker),
                },
                timeout=15,
                capture_output=True,
                check=False,
            )
            result = json.loads(result_file.read_text(encoding="utf-8"))
            assert result["run_id"] == "guide-" + scenario
            if scenario == "success":
                assert process.returncode == 0 and result["status"] == "success"
                assert result["result"]["processed_rows"] == 2
                assert (
                    json.loads(destination.read_text(encoding="utf-8"))
                    == result["result"]
                )
            else:
                assert process.returncode == 1 and result["status"] == "failed"
                assert "Traceback" not in result["message"]
                if scenario == "existing":
                    assert destination.read_bytes() == b"keep-existing"
                else:
                    assert not destination.exists()
                if scenario == "cancel":
                    assert result["error"]["code"] == "CANCEL_REQUESTED"
            assert not list(case.glob(".autojobs-*"))
            results.append(
                {"case": scenario, "exit_code": process.returncode, "passed": True}
            )
    return {
        "python": sys.version.split()[0],
        "python_blocks_compiled": len(blocks),
        "sdk_matches_source": True,
        "real_package_validation": True,
        "cases": results,
        "passed": True,
        "temporary_data_cleaned": True,
    }


if __name__ == "__main__":
    result = verify()
    Path(__file__).with_name("example-results.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
