"""构建局域网联调 ZIP；仅使用标准库，不安装依赖或连接任何业务系统。"""

from __future__ import annotations

import io
import json
from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples/lan"
DEPENDENCIES = {"browser": ["selenium==4.53.0"], "excel": ["openpyxl==3.1.5"]}
SAMPLE_ROWS = (
    ("DEMO-001", "演示笔记本", 12), ("DEMO-002", "演示签字笔", 8),
    ("DEMO-003", "演示文件夹", 5), ("DEMO-004", "演示便签纸", 10),
    ("DEMO-005", "演示订书机", 7), ("DEMO-006", "演示收纳盒", 13),
)


def sample_workbook(rows: tuple[tuple[str, str, int], ...]) -> bytes:
    """生成最小标准 XLSX 素材，使构建工具不依赖运行脚本的 openpyxl。"""
    namespace = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    worksheet_rows = []
    for row_number, values in enumerate((("编号", "名称", "数量"), *rows), start=1):
        cells = []
        for column, value in zip("ABC", values, strict=True):
            reference = f"{column}{row_number}"
            if isinstance(value, int):
                cells.append(f'<c r="{reference}"><v>{value}</v></c>')
            else:
                cells.append(f'<c r="{reference}" t="inlineStr"><is><t>{escape(value)}</t></is></c>')
        worksheet_rows.append(f'<row r="{row_number}">{"".join(cells)}</row>')
    payload = io.BytesIO()
    with ZipFile(payload, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", (
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '</Types>'
        ))
        archive.writestr("_rels/.rels", (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>'
        ))
        archive.writestr("xl/workbook.xml", (
            f'<workbook xmlns="{namespace}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="演示数据" sheetId="1" r:id="rId1"/></sheets></workbook>'
        ))
        archive.writestr("xl/_rels/workbook.xml.rels", (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '</Relationships>'
        ))
        archive.writestr("xl/worksheets/sheet1.xml", (
            f'<worksheet xmlns="{namespace}"><dimension ref="A1:C{len(rows) + 1}"/>'
            f'<sheetData>{"".join(worksheet_rows)}</sheetData></worksheet>'
        ))
    return payload.getvalue()


def build_packages(destination: Path) -> list[Path]:
    destination.mkdir(parents=True, exist_ok=True)
    packages: list[Path] = []
    definitions = (
        ("01_web_form", "web_form", "browser", ("pages/form.html",)),
        ("02_web_table", "web_table", "browser", ("pages/table-1.html", "pages/table-2.html")),
        ("03_excel_merge", "excel_merge", "excel", ("inputs/part-1.xlsx", "inputs/part-2.xlsx", "inputs/part-3.xlsx")),
        ("04_expected_failure", "expected_failure", "none", ()),
    )
    for package_name, entrypoint, category, resources in definitions:
        target = destination / f"{package_name}.zip"
        helpers = ["example_support.py"] if category != "none" else []
        if category == "browser":
            helpers.append("browser_support.py")
        manifest = {
            "protocol_version": "0.1", "entrypoint": "main.py",
            "requirements": DEPENDENCIES.get(category, []),
            "required_files": ["script_sdk.py", *helpers, *resources],
        }
        with ZipFile(target, "w", compression=ZIP_DEFLATED) as archive:
            archive.writestr("autojobs.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            archive.write(EXAMPLES / f"{entrypoint}.py", "main.py")
            archive.write(ROOT / "apps/agent/src/autojobs_agent/script_sdk.py", "script_sdk.py")
            archive.write(EXAMPLES / "README.md", "README.md")
            archive.write(EXAMPLES / "VERIFICATION.md", "VERIFICATION.md")
            for helper in helpers:
                archive.write(EXAMPLES / helper, helper)
            for number, resource in enumerate(resources):
                if category == "excel":
                    archive.writestr(resource, sample_workbook(SAMPLE_ROWS[number * 2:number * 2 + 2]))
                else:
                    archive.write(EXAMPLES / resource, resource)
        packages.append(target)
    (destination / "README.md").write_bytes((EXAMPLES / "README.md").read_bytes())
    (destination / "VERIFICATION.md").write_bytes((EXAMPLES / "VERIFICATION.md").read_bytes())
    return packages


if __name__ == "__main__":
    for package in build_packages(ROOT / "data/tmp/lan-delivery/examples"):
        print(package)
