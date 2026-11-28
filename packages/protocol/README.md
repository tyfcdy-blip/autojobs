# autojobs 共享接入协议

中台与 Windows 执行端使用同一套 Pydantic 模型：`models.py` 负责接入/心跳，`artifacts.py` 负责任务包/运行命令，`parameters.py` 负责参数类型与执行电脑路径。模型包需要 Python 3.12，不连接网络或保存凭据。

接口与状态语义见 [接口约定](../../docs/architecture/m1a-api-contract.md)。后端和执行端各自通过 uv 的本地 source dependency 引用本包；独立分发时需同时构建并安装本包 wheel，不能把开发路径依赖当作已发布 PyPI 包。

从本目录运行：

```text
uv sync --frozen
uv run --frozen pytest -q
uv run --frozen ruff check src tests
uv run --frozen mypy src
uv build
```

输入严格拒绝未知字段、错误类型、非安全整数序号、控制字符和非 UTC 回执时间。设备 ID 由服务器颁发；客户端心跳不能自选目标设备、携带业务结果或用终态替代活动摘要。

## 运行参数（包版本 0.2.0）

wire 协议继续为 `0.1`。`RunCommand.parameters` 为可选数组，省略时为空；每项包含 `name/kind/value`。参数最多 64 项、UTF-8 JSON 总大小至多 32 KiB；名称为 ASCII 标识符，1–64 字符且唯一。类型为 string、number、boolean、input_file、input_directory、output_file、output_directory。字符串最长 2048 字符；数字须有限，整数须在 ±9007199254740991 内；布尔值不作为数字接受。

路径类型必须为执行电脑的普通 Windows 绝对路径，可用盘符或 UNC；拒绝设备路径、控制字符、通配符、ADS、保留名及 `.`/`..` 歧义段。此处只做跨平台格式校验，存在和权限由执行端检查；不是上传本机文件的接口。

参数要求执行端 0.3.0 或以上。服务器对旧端不发送空 `parameters` 字段，避免旧版严格模型拒绝；非空参数由服务端提交与派发门禁拦截。脚本包 manifest 保持原样，参数不写进 ZIP manifest。新执行端对旧账本命令按缺省空数组比较，重领不重复执行。
