# AutoJobs 脚本开发与接入规范 供 AI 使用

版本：1.0。日期：2026-11-23。适用基线：AutoJobs 执行端 0.4.0、Windows 10/11、64 位 Python 3.12、任务包及结果协议 0.1。

请把本文件与业务需求一起交给编写脚本的 AI。本文件完整定义当前接入方式，包含可复制的入口示例和标准 SDK。AI 必须遵守当前协议，不能编造平台 API；业务规则、网站操作、成功标准由需求方确认。

## 1 给 AI 的执行指令

你是业务自动化脚本开发者。请阅读本文件后，先列明业务输入、输出、成功条件、依赖、浏览器登录前提及重复执行的影响，再实现可以上传到 AutoJobs 的任务 ZIP。

- 在已有脚本上改造时保留原业务口径，只调整单次入口、参数、结果、清理和必要错误处理。
- 不清楚数据来源、输出覆盖规则、业务成功标准、认证方式或重跑影响时，向需求方确认；不能用假数据、固定成功返回或猜测规则补齐。
- 交付完整源码、ZIP、参数表、依赖说明、运行说明及真实测试结果。未实际执行的测试写“未验证”，不能声称通过。
- 不开发中台或执行端，不自行实现配对、心跳、调度、钉钉发送或远程执行接口。

## 2 平台负责什么 脚本负责什么

| 平台负责 | 业务脚本负责 |
| --- | --- |
| 固定电脑分发、排队、定时及运行记录 | 一次启动执行一轮，完成后退出 |
| 选定 Python、检查声明环境、按确认准备独立 venv | 声明全部依赖，判断浏览器及业务前提是否满足 |
| 注入本轮参数、运行标识和结果路径 | 校验业务参数、完成实际业务、提交最终结果 |
| 停止、超时、进程树管理及结果补传 | 及时响应取消、释放自有资源、说明部分完成结果 |
| 按任务配置发送钉钉通知 | 给出可公开的失败说明和业务返回值 |

同一电脑串行执行。不要在业务脚本里使用无限调度循环、`schedule` 常驻任务、Windows 定时任务或另起后台进程等待下一轮。切换到中台前停用原定时，避免两边重复执行。

执行电脑需持续运行执行端；当前包重启后需手动启动。执行端身份与当前 Windows 用户绑定。浏览器自动化需核实用户会话、浏览器 profile 和登录状态，不能承诺锁屏、注销或重启后业务仍可运行。

## 3 交付的 ZIP 目录

推荐用 ZIP 交付，直接把下列文件压到 ZIP 根目录，不要额外套一层文件夹：

```text
task.zip
├── autojobs.json
├── main.py
├── script_sdk.py
├── README.md
└── assets/            # 可选，放无敏感信息的模板或静态资源
```

`script_sdk.py` 使用本文件附录的官方实现，原样保存；只依赖 Python 标准库，无须 pip 安装。不要重新实现结果协议。业务代码使用 `from script_sdk import ...`。

完整的 `autojobs.json` 示例（适用于第 8 节 CSV 计数脚本）：

```json
{
  "protocol_version": "0.1",
  "entrypoint": "main.py",
  "requirements": [],
  "required_files": ["script_sdk.py"],
  "browser_executable": null
}
```

- `entrypoint` 为包内相对 `.py` 路径，必须实际存在；包内路径使用 `/`，禁止绝对路径、`..` 和链接。
- `requirements` 是真正被平台读取的依赖数组，例如 Excel 脚本使用 `["openpyxl==3.1.5"]`。仅附 `requirements.txt` 不会自动安装；可以作为说明文件，但须与数组保持一致。
- 当前依赖声明支持包名、版本约束及环境 marker，不支持 extras（如 `package[extra]`）或直接 URL。声明测试过的版本，脚本执行期间不能自行 pip 安装或升级。
- `required_files` 声明运行所必需的固定文件；相对路径以包目录为基准。经常变化的业务输入/输出路径使用任务参数。
- `browser_executable` 可声明执行电脑上浏览器的 Windows 绝对路径，只表示路径检查，不代表浏览器、驱动或网站登录已可用。
- 包声明只使用上述字段。Python 路径、定时、超时和默认参数配置在中台任务中，不往 `autojobs.json` 添加自造字段。
- ZIP 最大 20 MiB，解压总量最大 100 MiB，最多 1000 个条目。平台还拒绝异常压缩比、加密 ZIP、链接、大小写重名、Windows 保留名及损坏文件。
- 不打包 `.venv`、执行端状态、Cookie、完整浏览器资料目录、密码、Token、Webhook 或真实敏感业务数据。

平台也支持单 `.py` 上传，但自动封装不会为你补充第三方依赖清单或其他模块。本规范优先使用完整 ZIP。

## 4 参数如何配置与读取

中台“任务管理 → 任务详情 → 编辑默认参数”保存默认值；定时运行使用默认值。“调整参数运行”修改本轮副本，不改后续定时。配置及参数在入队时冻结，后续编辑不会改变已排队轮次。

参数名与代码读取名称严格一致，区分大小写。支持类型如下：

| 界面类型 | 协议 kind | SDK 读取的值 |
| --- | --- | --- |
| 文本 | string | str |
| 数字 | number | int 或 float |
| 是 / 否 | boolean | bool |
| 输入文件 | input_file | 路径字符串 |
| 输入文件夹 | input_directory | 路径字符串 |
| 输出文件 | output_file | 路径字符串 |
| 输出文件夹 | output_directory | 路径字符串 |

最多 64 项；参数名符合 `[A-Za-z_][A-Za-z0-9_]{0,63}` 且不能重复；文本/路径最多 2048 字符，全部参数合计最多 32 KiB。数字必须有限，整数不超出 ±9007199254740991。当前不支持嵌套对象、数组、null 或通过参数上传文件。密码和 Token 不放普通参数，其内容可在管理和运行记录中查看。

```python
from script_sdk import get_parameters

parameters = get_parameters()
input_file = parameters["input_file"]
output_file = parameters["output_file"]
```

执行端通过 `AUTOJOBS_PARAMETERS_PATH` 指向的 UTF-8 JSON 文件传值，SDK 返回名称到标量值的字典。无需解析命令行，不能用 shell 拼接参数或 eval。参数不会自动替换脚本里写死的路径；脚本必须主动读取。无参数文件环境变量时 SDK 返回空字典，脚本需自行判断必填项，不能悄悄换成生产路径。

路径必须属于**执行电脑**，例如 `D:\业务数据\输入.csv`。不是 Linux 服务器、浏览器所在电脑或 AI 开发机的路径。

- 输入文件/文件夹必须已存在且执行端当前 Windows 用户可读。
- 输出文件夹或输出文件的父文件夹必须预先存在且可写；平台预检不创建业务目录，也不覆盖文件。
- 只用普通 Windows 绝对路径；不支持符号链接、junction、重解析点、设备路径或含 `..` 的路径。
- UNC 共享和映射盘依赖执行端登录用户权限；管理员会话或换用户后盘符可能不可见。
- 文件类型、表头、日期范围、数值范围、覆盖/追加/跳过规则由业务脚本继续验证。预检不证明内容正确，也不保证检查后文件不再变化。
- 相对路径以脚本包目录为工作目录，用于包内资源。长期业务输入/输出不要依赖某次下载目录，应通过参数指向固定业务目录。
- 输出格式与文件名由业务需求约定，不凭文件后缀假装转换格式。

## 5 结果必须怎样返回

```python
from script_sdk import write_result

write_result("success", "已完成本轮处理", {"processed_rows": 12})
```

`processed_rows: 12` 只是调用格式示意。真实脚本必须使用实际处理结果，不得固定填成功值。API 签名为：

```text
write_result(status, message, result=None, *, error=None)
cancellation_requested() -> bool
get_parameters() -> dict
```

- 成功：业务真正完成后写 `success`，清理资源，进程退出码 `0`。
- 失败：写 `failed`、可读的脱敏原因及必要返回值，然后非零退出，通常为 `1`。
- 仅有 `print()`、函数 `return` 或退出码 `0` 都不能替代结构化结果。缺结果、非法 JSON、错误运行标识或“success + 非零退出码”都不能判定成功。
- 每轮提交一个最终业务结果；入口及自有子进程全部结束后才释放电脑。停止/超时以执行端确认的终态为准，不能由迟到的成功结果覆盖。
- `message` 非空，最多 4096 字符；完整结果文件最多 1 MiB。`result` 是合法 JSON 值，不能包含 DataFrame、Path、datetime 实例、二进制、NaN 或 Infinity；先显式转换为业务认可的值。
- `error` 可为对象，例如 `{"code": "LOGIN_REQUIRED", "details": "需要维护人员恢复登录"}`。不把异常原文、请求响应或堆栈直接发到群里。
- 结果字段可以包含输出路径，但当前平台不自动上传/下载业务产物。文件仍在执行电脑；结果文件也不是存放大表格和完整截图的附件通道。
- 脚本不持有机器人 Webhook。中台负责通知，成功通知默认关闭；失败重传不等于重新执行业务。

执行端提供的环境变量是 `AUTOJOBS_RUN_ID`、`AUTOJOBS_RESULT_PATH`、`AUTOJOBS_CANCEL_PATH`、`AUTOJOBS_PARAMETERS_PATH`。由 SDK 使用；禁止自行生成另一运行标识、覆盖这些变量或假定存在 `AUTOJOBS_INPUT`、`ScriptReporter` 等接口。

## 6 Python 依赖 浏览器和认证

在中台任务填写执行电脑上真实的 Python 解释器绝对路径。先“检查环境”，缺依赖时确认“准备独立环境”；它使用选定 Python 创建独立 venv 并安装声明依赖，不更改原共享环境。

环境检查按声明识别 Python、包元数据、固定文件和浏览器文件，不分析源码猜出所有隐含依赖。准备环境不等于自动安装 Python 本体、浏览器本体/驱动、Playwright 浏览器资源或恢复网站登录。

浏览器脚本需说明：自动化工具及版本、浏览器路径、驱动/资源准备、profile 固定位置、是否连接既有应用、登录失效时怎么恢复。登录失效、扫码或验证码无法自动处理时明确失败，不能无限等待或假装采集成功。

业务凭据通过需求方确认的执行电脑本地受限文件或其他已授权方式获取；当前不要假设平台已提供通用秘密参数服务，也不要假设会继承 Windows 会话中的任意环境变量。凭据不进代码、ZIP、普通参数、日志或结果；AI 交付说明中只写配置方法，不包含真实值。

## 7 停止 清理 日志与重跑

循环、分页、分批处理之间检查 `cancellation_requested()`，及时结束。网络请求和浏览器等待须有超时，重试次数有限；单个长阻塞调用也要受限，不能只依赖平台最后强杀。

文件、连接、浏览器等通过上下文管理器或 `try/finally` 释放。只关闭本轮拥有的资源；连接已有浏览器时不要擅自关闭整个实例。禁止 `taskkill /IM chrome.exe` 或批量结束所有 Python 等按进程名清理方式。不得让后台子进程逃离本轮继续写业务数据。

定时、手动、失败重跑可能产生新一轮业务操作。必须说明幂等键、是否覆盖旧文件、是否重复入库、部分成功后的恢复办法和实时数据是否允许补跑。停止进程不会撤销已发送的接口请求或已写入数仓的数据；平台不保证业务自动回滚，第一版失败也不默认自动重跑。

可用 `print(..., flush=True)` 记录脱敏步骤与计数。stdout/stderr 本地每条流默认各保留最多 1 MiB，中台日志只展示有界尾部；不能用海量日志代替结果或假定中台实时显示每一步/百分比。当前本文件只使用上述 SDK 三个函数。

## 8 可直接运行的最小参考脚本

此参考实现读取 CSV、统计数据行数，将摘要写成 JSON 文件，拒绝覆盖已有输出。它只演示接入，不替代你要实现的真实业务。请先保存附录为 `script_sdk.py`，将下列代码保存为 `main.py`。

中台配置参数：

| 参数名 | 类型 | 示例值 |
| --- | --- | --- |
| input_file | 输入文件 | D:\业务数据\输入.csv |
| output_file | 输出文件 | D:\业务数据\输出\摘要.json |

输入 CSV 使用 UTF-8（可带 BOM），必须有非空表头，每行列数与表头一致。输出父目录需预先创建；再次运行时指定新的输出名。

```python
import csv
import json
import os
import tempfile
from pathlib import Path

from script_sdk import cancellation_requested, get_parameters, write_result


def check_cancelled() -> None:
    if cancellation_requested():
        raise InterruptedError("已收到停止请求")


def process_csv() -> dict:
    parameters = get_parameters()
    for name in ("input_file", "output_file"):
        value = parameters.get(name)
        if not isinstance(value, str) or not value.strip() or not Path(value).is_absolute():
            raise ValueError("缺少有效的文件路径参数")
    source = Path(parameters["input_file"])
    destination = Path(parameters["output_file"])
    if destination.suffix.lower() != ".json":
        raise ValueError("输出必须是 JSON 文件")
    if destination.exists():
        raise FileExistsError("输出文件已存在")
    check_cancelled()
    row_count = 0
    with source.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader, None)
        if not header or any(not column.strip() for column in header):
            raise ValueError("CSV 缺少有效表头")
        for row in reader:
            check_cancelled()
            if len(row) != len(header):
                raise ValueError("CSV 行列数与表头不一致")
            row_count += 1
    summary = {"processed_rows": row_count, "output_file": str(destination)}
    descriptor, pending_name = tempfile.mkstemp(prefix=".autojobs-", dir=destination.parent)
    pending = Path(pending_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(summary, stream, ensure_ascii=False, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        check_cancelled()
        # Windows 的 rename 在目标已存在时失败，避免检查后另一进程创建文件被覆盖。
        pending.rename(destination)
    finally:
        pending.unlink(missing_ok=True)
    return summary


def main() -> int:
    try:
        outcome = process_csv()
    except (OSError, ValueError, csv.Error) as exc:
        code = "CANCEL_REQUESTED" if isinstance(exc, InterruptedError) else "CSV_SUMMARY_FAILED"
        write_result("failed", "本轮未完成，请检查参数、输入格式、文件权限或停止请求。",
                     error={"code": code, "exception_type": type(exc).__name__})
        return 1
    write_result("success", "CSV 摘要已生成", outcome)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

运行环境未注入变量时直接双击 `main.py`，无法向中台报告结果，属于正常限制。本地调试需在独立临时目录准备参数 JSON 字典，并设置上文四个环境变量（本轮 ID 如 `local-test-001`，其余为真实绝对路径；取消路径指向尚不存在的标记文件）。不要把本地调试逻辑变成生产默认路径，不连接真实业务做故障演练。

## 9 AI 必须交付的内容与验收

交付 README 至少说明：业务用途、入口、支持的 Python/依赖、参数名称/类型/必填/示例、成功标准、返回值含义、输出格式与覆盖规则、浏览器与认证前提、停止与部分完成、能否安全重跑。

按实际业务适用性执行并记录测试：正常输入、无数据、缺参/类型不符、输入不存在、中文及空格路径、输出已存在/不可写、文件格式异常、网络超时/登录失效、手动停止、部分失败、重复运行及清理。没有相关网络/浏览器业务的项目说明不适用；不能编造执行结果。

接入中台时先不开启定时：选择电脑和 Python → 上传 ZIP → 配置默认参数 → 检查/准备环境 → 手动运行 → 核对业务输出、返回值与日志 → 测试停止和失败 → 确认原定时已停用后启用中台定时。成功返回不能代替实际业务验收。

AI 最后逐项检查：

- ZIP 根有声明、入口和 SDK，所需依赖已声明，未混入秘密或环境目录。
- 参数读取名称与中台参数表一致，路径属于执行电脑，无未经确认的固定生产路径。
- 一次只跑一轮；正常、失败、停止均能结束，资源按所有权清理。
- 成功有实际证据，失败原因脱敏；结果、退出码一致，不吞异常制造成功。
- 测试列出实际命令、结果及未验证项，提供可重复的脱敏数据，不操作生产数据进行测试。

本文件不授权 AI 安装系统软件、修改其他任务环境、访问未授权账号或执行生产数据变更。具体业务操作仍以需求方明确授权为准。

## 附录 标准 script_sdk.py 完整内容

将下一代码块原样保存为入口旁的 `script_sdk.py`。该版本来自 AutoJobs 0.4.0 仓库标准实现；不需要访问本仓库即可使用。以后升级执行端时由维护人员提供匹配版本，AI 不应自行扩展协议。

```python
"""仅使用标准库的结果写入工具，可直接复制到业务脚本目录使用。"""

from __future__ import annotations

import json
import math
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Literal


def _parameter_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    parameters: dict[str, Any] = {}
    for name, value in pairs:
        if name in parameters:
            raise ValueError("本轮参数包含重复名称。")
        parameters[name] = value
    return parameters


def get_parameters() -> dict[str, str | int | float | bool]:
    """读取本轮冻结参数；旧执行端或直接运行脚本未传参数时返回空字典。"""
    target_text = os.environ.get("AUTOJOBS_PARAMETERS_PATH")
    if target_text is None:
        return {}
    target = Path(target_text)
    if not target_text or not target.is_absolute():
        raise ValueError("缺少有效的本轮参数文件路径。")
    for component in (target, *target.parents):
        if component.is_symlink() or component.is_junction():
            raise ValueError("本轮参数文件不能经过链接目录。")
        if getattr(component.lstat(), "st_file_attributes", 0) & 0x400:
            raise ValueError("本轮参数文件不能经过重解析点。")
    with target.open("rb") as source:
        contents = source.read(32 * 1024 + 1)
    if len(contents) > 32 * 1024:
        raise ValueError("本轮参数超过 32 KiB。")
    try:
        parameters = json.loads(contents.decode("utf-8"), object_pairs_hook=_parameter_fields)
        if not isinstance(parameters, dict) or len(parameters) > 64:
            raise ValueError
        for name, value in parameters.items():
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", name) is None:
                raise ValueError
            if type(value) not in (str, int, float, bool):
                raise ValueError
            if isinstance(value, str):
                if len(value) > 2048:
                    raise ValueError
                value.encode("utf-8")
            elif type(value) in (int, float) and not math.isfinite(value):
                raise ValueError
            elif type(value) in (int, float) and int(value) == value and abs(value) > 2**53 - 1:
                raise ValueError
        return parameters
    except (ValueError, UnicodeError, OverflowError, RecursionError) as exc:
        raise ValueError("本轮参数文件内容无效。") from exc


def cancellation_requested() -> bool:
    """脚本自行检查取消标记，并在返回前清理其拥有的资源。"""
    marker = os.environ.get("AUTOJOBS_CANCEL_PATH")
    return bool(marker and Path(marker).is_file())


def write_result(
    status: Literal["success", "failed"],
    message: str,
    result: Any = None,
    *,
    error: dict[str, Any] | None = None,
) -> None:
    run_id = os.environ.get("AUTOJOBS_RUN_ID", "")
    target_text = os.environ.get("AUTOJOBS_RESULT_PATH", "")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", run_id):
        raise ValueError("缺少有效的本轮运行标识。")
    target = Path(target_text)
    if not target_text or not target.is_absolute() or not target.parent.is_dir():
        raise ValueError("缺少有效的本轮结果路径。")
    if status not in {"success", "failed"} or not isinstance(message, str) or not message.strip():
        raise ValueError("结果状态与说明无效。")
    if len(message) > 4096 or (error is not None and not isinstance(error, dict)):
        raise ValueError("结果说明或诊断格式无效。")
    payload = json.dumps(
        {"protocol_version": "0.1", "run_id": run_id, "status": status,
         "message": message, "result": result, "error": error},
        ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")
    if len(payload) > 1024 * 1024:
        raise ValueError("最终结果不能超过 1 MiB。")
    descriptor, temporary = tempfile.mkstemp(prefix=".result-", suffix=".tmp", dir=target.parent)
    temporary_path = Path(temporary)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, target)
    finally:
        temporary_path.unlink(missing_ok=True)
```
