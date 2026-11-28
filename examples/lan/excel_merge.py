"""合并可信演示 Excel，校验每行并保留来源文件。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from example_support import check_cancelled, output_directory, run_example


def merge_excel() -> dict[str, Any]:
    from openpyxl import Workbook, load_workbook

    source = Path(__file__).resolve().parent / "inputs"
    files = sorted(source.glob("*.xlsx"))
    if not files or len(files) > 100:
        raise ValueError("输入目录须包含 1 到 100 个 Excel 文件。")
    combined: list[tuple[str, str, int, str]] = []
    identifiers: set[str] = set()
    for workbook_path in files:
        check_cancelled()
        if workbook_path.stat().st_size > 2 * 1024 * 1024:
            raise ValueError("单个演示输入文件超过 2 MiB。")
        workbook = load_workbook(workbook_path, read_only=True, data_only=False)
        try:
            sheet = workbook.active
            if sheet is None or sheet.max_column != 3 or sheet.max_row > 10001:
                raise ValueError("输入工作表须为 3 列且不超过 10000 条数据。")
            rows = sheet.iter_rows(values_only=True)
            if next(rows, None) != ("编号", "名称", "数量"):
                raise ValueError("输入表头必须为：编号、名称、数量。")
            count_before = len(combined)
            for identifier, name, quantity in rows:
                if (not isinstance(identifier, str) or not identifier.startswith("DEMO-")
                        or not isinstance(name, str) or not name.strip() or name.startswith("=")
                        or type(quantity) is not int or not 0 <= quantity <= 1000000):
                    raise ValueError("输入含空值、公式或非法数量；只接受演示编号和非负整数数量。")
                if identifier in identifiers:
                    raise ValueError("输入包含重复编号。")
                identifiers.add(identifier)
                combined.append((identifier, name, quantity, workbook_path.name))
                if len(combined) > 10000:
                    raise ValueError("演示合并总行数不能超过 10000。")
            if len(combined) == count_before:
                raise ValueError("输入文件没有数据行。")
            print(f"已读取 {workbook_path.name}：{len(combined) - count_before} 行。", flush=True)
        finally:
            workbook.close()
    destination = output_directory()
    output = destination / "merged.xlsx"
    result_book = Workbook()
    try:
        sheet = result_book.active
        sheet.title = "合并结果"
        sheet.append(("编号", "名称", "数量", "来源文件"))
        for row in combined:
            sheet.append(row)
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for column, width in (("A", 18), ("B", 24), ("C", 12), ("D", 24)):
            sheet.column_dimensions[column].width = width
        result_book.save(output)
    finally:
        result_book.close()
    return {"file_count": len(files), "row_count": len(combined),
            "quantity_total": sum(row[2] for row in combined), "output_path": str(output)}


if __name__ == "__main__":
    raise SystemExit(run_example("Excel 文件合并", merge_excel))
