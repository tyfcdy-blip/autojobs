# 脚本接入契约

## 一次调用完成一轮业务

执行电脑为Windows，任务指定该电脑绝对`python.exe`路径。脚本启动后读取本轮参数、完成本轮业务、写结果并退出。定时交给中台，不在脚本里套`while True`或第二套定时器；耗时循环定期检查`cancellation_requested()`，收到取消后停止新增业务并清理自己打开的资源。

中台上传的ZIP根目录含`autojobs.json`，例如模板文件。入口为包内相对`.py`文件；工作目录是任务包目录，不能依赖开发电脑的当前目录。包上限20 MiB，解压后100 MiB、最多1000个文件。完整校验由服务器共享协议验证器执行。

`autojobs.json`只声明`protocol_version`、`entrypoint`、`requirements`、`required_files`、`browser_executable`。任务的设备、Python、超时、参数和定时由MCP的configuration传入，不能塞进这个文件。requirements应使用本次实际测试的固定版本或明确范围，不支持URL或extras；依赖准备由中台触发，不能在业务入口自行pip安装。

## 参数与路径

中台配置或MCP接收`[{name,kind,value}]`，SDK的`get_parameters()`得到`{name:value}`。kind仅为`string`、`number`、`boolean`及四种路径类型，不是`text`、`int`或`object`。最多64个唯一参数，总JSON不超过32 KiB；名称使用字母/下划线开头且最长64字符，字符串最长2048字符。禁止数组/对象/null，数字必须有限，整数绝对值不超过9007199254740991。

例如无表头Excel按列处理时，任务参数可以是：

```json
[
  {"name":"input_file","kind":"input_file","value":"D:\\Automation\\input\\keywords.xlsx"},
  {"name":"column","kind":"string","value":"B"},
  {"name":"has_header","kind":"boolean","value":false},
  {"name":"output_dir","kind":"output_directory","value":"D:\\Automation\\output"}
]
```

这些是说明用执行电脑路径，部署前换成真实路径并检查。脚本用`parameters["column"]`读取B，自己验证列字母/表头/业务范围；不要把字符串`"false"`当布尔false，也不要把平台已校验当作业务规则已校验。运行时覆盖是本轮完整参数替换，定时采用任务保存的默认参数。

路径kind包括`input_file/input_directory/output_file/output_directory`。路径属于执行电脑，必须是Windows绝对路径或普通UNC，共享目录权限取决于执行端Windows用户。输入必须存在可读；输出目录或输出文件的父目录须事先存在可写，不能指望环境检查自动创建。路径不得经过链接/重解析点。输出目录参数通过检查后，脚本可在其下创建已约定的每轮子目录；不能用自由输入文件名逃出目标目录。

## SDK结果与本地测试

`script_sdk.py` 来自 AutoJobs 执行端唯一维护源；不要再写第二套结果协议：

```python
from script_sdk import cancellation_requested, get_parameters, write_result
parameters = get_parameters()
# 进行本轮业务，并自行清理资源。
write_result("success", "处理完成", {"rows": 3})
```

业务失败写`write_result("failed", "脱敏后的错误说明", error={"code": "BUSINESS_FAILED"})`，并以非零状态退出。成功须在文件已写完/接口业务回执已确认后写success并退出0；部分失败是否算失败按用户约定，不把异常吞掉后仍返回成功。SDK消息最长4096字符，结果整体最多1 MiB，只返回JSON可序列化值，禁止NaN/Infinity；不要把完整表格、图片二进制或敏感数据塞进result。

不能只依赖print或进程退出码。SDK使用本轮`AUTOJOBS_RUN_ID`、`AUTOJOBS_RESULT_PATH`，参数由`AUTOJOBS_PARAMETERS_PATH`指定，取消标记为`AUTOJOBS_CANCEL_PATH`。这些由执行端注入，脚本不硬编码或改写。直接运行main.py通常缺少这些变量，先用初始化模板自带test_task.py：它设置临时参数/结果路径并真实启动脚本。替换业务逻辑时同步更新测试，保留本轮run_id、输出和失败断言；本地输入JSON是值字典，不是中台的带kind列表。

模板要求 `message` 文本和 `output_file` 输出文件路径，使用排他创建避免覆盖已有文件。更换运行输出路径或根据业务制定可重试策略。模板不做浏览器登录、不发钉钉、不访问外部系统。

## 文件、浏览器和接口任务

- 文件输出应有明确命名策略，如业务日期或run_id子目录；按天命名仍需处理当天补跑冲突，不能天然视为幂等。文件写入关闭完成后才报告成功。用户要读写的本地Excel/截图在执行电脑，不随代码ZIP上传，也不会自动回传到Codex电脑。
- 网页任务声明Python依赖，并按实际情况填写browser_executable的Windows绝对路径。平台只检查文件是否存在，准备环境只安装requirements；Playwright浏览器二进制、驱动匹配、登录、扫码验证码、锁屏影响均需单独核验。脚本自己启动的浏览器/会话自己关闭；连接已有浏览器时不擅自关闭用户整个浏览器。
- 浏览器和API设置有界超时；只在可安全重复的操作上有限重试。写入接口需业务幂等键或回执核查，失败后不能无条件重发。循环处理中用脱敏日志标明当前条目序号和错误分类，避免打印Cookie、请求授权头或整份原始业务数据。
- 中台当前不提供脚本秘密注入功能。执行端只继承Windows环境允许清单，不能假设开发电脑或执行端任意环境变量里的API Key自动传入业务脚本。确需业务凭据时由维护人员在执行电脑配置适当权限的本地秘密存储，脚本通过明确约定读取；不放进ZIP、普通参数、Skill或交付记录。MCP Token只用于Codex接入中台。

## 显式打包

打包示例（使用全新输出 ZIP 路径）：

```text
python <Skill目录>/scripts/build_task.py --source <脚本目录> --file main.py --output <新ZIP路径>
```

`autojobs.json` 与 SDK 自动加入。其他业务模块使用重复的 `--file` 明确列出。工具不执行入口代码，不打包未列出的文件。已有输出 ZIP 拒绝覆盖；文件链接、目录逃逸和敏感配置名拒绝打包。构建成功不代表环境或业务测试通过。

定时配置和运行/通知验收见[部署与验收](deployment.md)，不在脚本内实现调度或钉钉机器人。

