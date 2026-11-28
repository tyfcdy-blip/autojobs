"""从执行电脑指定目录合并 CSV；参数由中台为本轮冻结。"""

from __future__ import annotations

import csv
import os
import tempfile
from fnmatch import fnmatch
from itertools import islice
from pathlib import Path

from script_sdk import get_parameters, write_result


def merge_tables() -> dict[str, object]:
    parameters = get_parameters()
    input_directory = Path(parameters["input_dir"])
    output_file = Path(parameters["output_file"])
    pattern = parameters.get("file_pattern", "*.csv")
    if not isinstance(pattern, str) or any(part in pattern for part in ("/", "\\", "..")):
        raise ValueError("file_pattern 只允许当前输入目录中的文件名模式，例如 *.csv。")
    # Python 3.12 的 Path.glob 会先收集目录项，使用 scandir 在枚举阶段限量。
    with os.scandir(input_directory) as entries:
        files = sorted(islice((Path(entry.path) for entry in entries
                               if fnmatch(entry.name, pattern) and entry.is_file()), 1001))
    if not files:
        raise ValueError("输入目录中没有匹配的 CSV 文件。")
    if output_file.suffix.lower() != ".csv":
        raise ValueError("本示例只输出 .csv 文件，请指定带 .csv 后缀的输出文件名。")
    if output_file.exists():
        raise ValueError("输出文件已存在，请换一个文件名；本示例不覆盖已有文件。")
    if len(files) > 1000:
        raise ValueError("单次最多合并 1000 个文件，请缩小文件名模式。")
    descriptor, temporary_name = tempfile.mkstemp(prefix=".autojobs-csv-", dir=output_file.parent)
    temporary = Path(temporary_name)
    row_count = 0
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8-sig", newline="") as output:
            writer = csv.writer(output)
            expected_header: list[str] | None = None
            for source in files:
                with source.open(encoding="utf-8-sig", newline="") as stream:
                    reader = csv.reader(stream)
                    header = next(reader, None)
                    if not header:
                        raise ValueError("输入 CSV 为空或缺少表头。")
                    if expected_header is None:
                        expected_header = header
                        writer.writerow(header)
                    elif header != expected_header:
                        raise ValueError("输入文件表头不一致，未生成输出文件。")
                    for row in reader:
                        if len(row) != len(header):
                            raise ValueError("输入 CSV 的某行列数与表头不一致。")
                        writer.writerow(row)
                        row_count += 1
            output.flush()
            os.fsync(output.fileno())
        # Windows rename 在目标存在时失败，避免检查后并发创建导致覆盖业务文件。
        temporary.rename(output_file)
    finally:
        temporary.unlink(missing_ok=True)
    return {"input_files": len(files), "rows": row_count, "output_file": str(output_file)}


if __name__ == "__main__":
    try:
        outcome = merge_tables()
        write_result("success", "已按本轮参数合并 CSV 表格。", outcome)
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        write_result("failed", str(exc), error={"code": "CSV_MERGE_FAILED"})
        raise SystemExit(1) from exc
