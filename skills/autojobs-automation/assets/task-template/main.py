"""示例：读取本轮参数，将文本写入指定的新文件，并上报真实结果。"""

from pathlib import Path

from script_sdk import get_parameters, write_result


def main() -> None:
    parameters = get_parameters()
    message = parameters.get("message")
    output_file = parameters.get("output_file")
    if not isinstance(message, str) or not message.strip() or not isinstance(output_file, str):
        raise ValueError("请配置 message 文本参数与 output_file 输出文件参数。")
    target = Path(output_file)
    if not target.is_absolute() or not target.parent.is_dir():
        raise ValueError("输出文件须为绝对路径，父目录须已存在。")
    for component in (target, *target.parents):
        if component.is_symlink() or component.is_junction():
            raise ValueError("示例不允许通过链接目录写入文件。")
    # 排他创建使测试重复提交不会静默覆盖业务文件。
    with target.open("x", encoding="utf-8") as stream:
        stream.write(message + "\n")
    write_result("success", "文本已写入指定文件。", {"output_file": str(target)})


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        write_result("failed", "文件写入未完成，请检查参数、目录与同名文件。",
                     error={"code": "FILE_WRITE_FAILED", "exception_type": type(error).__name__})
        raise SystemExit(1) from None

