from __future__ import annotations

import pytest
from pydantic import ValidationError

from autojobs_protocol.parameters import (
    TaskParameter,
    parameters_supported,
    validate_parameters,
)


@pytest.mark.parametrize("kind,value", [
    ("string", "中文 with spaces"), ("string", ""), ("number", 3), ("number", 2.5),
    ("boolean", True), ("input_file", r"D:\输入目录\报表.xlsx"),
    ("output_directory", "D:\\"), ("input_directory", r"\\server\共享"),
    ("output_file", "C:/测试/输出.csv"),
])
def test_typed_parameters_roundtrip(kind: str, value: object) -> None:
    parameter = TaskParameter.model_validate({"name": "input_path", "kind": kind, "value": value})
    assert parameter.value == value
    assert type(parameter.value) is type(value)
    assert validate_parameters([parameter]) == [parameter]


@pytest.mark.parametrize("kind,value", [
    ("number", True), ("number", "1"), ("number", float("inf")), ("number", float("nan")),
    ("number", 2**53), ("number", -(2**53)), ("number", float(2**53)),
    ("boolean", 1), ("boolean", "false"), ("string", 2), ("string", "x" * 2049),
    ("string", "\ud800"), ("string", None), ("string", {}),
    ("input_file", "relative.csv"), ("input_file", r"C:relative.csv"),
    ("input_file", "C:\\foo\nbar"), ("input_file", r"C:\foo:stream"),
    ("input_file", r"C:\foo\..\bar"), ("input_file", r"C:\foo\.\bar"),
    ("input_file", r"C:\NUL.txt"), ("input_file", "C:\\foo.\\bar"),
    ("input_file", r"C:\foo\*.csv"), ("input_file", r"\\?\C:\foo.csv"),
    ("input_file", r"\\.\PIPE\pipe"), ("input_file", r"\\server\share:stream\file"),
])
def test_invalid_parameter_values_are_rejected(kind: str, value: object) -> None:
    with pytest.raises((ValidationError, UnicodeError)):
        TaskParameter.model_validate({"name": "param", "kind": kind, "value": value})


@pytest.mark.parametrize("name", ["x\n", "参数", "1name", "a-b", "a" * 65, ""])
def test_invalid_parameter_names(name: str) -> None:
    with pytest.raises(ValidationError):
        TaskParameter(name=name, kind="string", value="ok")


def test_parameter_collection_limits_and_duplicate_names() -> None:
    parameter = TaskParameter(name="x", kind="string", value="ok")
    with pytest.raises(ValueError, match="重复"):
        validate_parameters([parameter, parameter])
    with pytest.raises(ValueError, match="64"):
        validate_parameters([TaskParameter(name=f"p{i}", kind="string", value="") for i in range(65)])
    with pytest.raises(ValueError, match="32 KiB"):
        validate_parameters([TaskParameter(name=f"p{i}", kind="string", value="中" * 2048)
                             for i in range(6)])
    assert validate_parameters([]) == []


@pytest.mark.parametrize("version,expected", [
    ("0.2.0", False), ("0.3.0", True), ("0.3.1", True), ("1.0.0", True),
    ("unknown", False), ("0.3.0rc1", False), ("0.4.0.dev1", False),
])
def test_parameter_capability(version: str, expected: bool) -> None:
    assert parameters_supported(version) is expected
