# Skill 独立前向验证

日期：2026-11-30。模式：独立审查，不修改 Skill 原实现。审查者实现过 MCP 工具，但未编写本次 Skill；从分发 ZIP 独立解压后按文档完成场景，不使用生产地址或真实令牌。

场景：“读取参数 message，往执行电脑指定 output_file 写 UTF-8 文本，并每工作日9点运行；已有远程 MCP 地址和 operator 令牌，不重新配对电脑。”

## 制品与前提

- 被测分发包：`data/tmp/v2-skill-release-01/AutoJobs-MCP-Skill-2.0.0.zip`。
- SHA256：`e8847d2742ccba7ed3d6e11b1b47a8df2acba123e545b37a6cde2b6d5fb6b46f`，与相邻校验文件一致。
- 独立临时目录：`data/tmp/v2-skill-forward-fac7c98175/`；实际结果为其 `evidence.json`、`protocol-plan.json`、`template-repeat.json`。这些目录不进入 Git。
- 解压后核验清单内10个文件全部大小/摘要匹配；分发 `assets/script_sdk.py` 与唯一维护源逐字节一致。包内没有虚拟环境或缓存文件。
- 本机 Python 3.12；脚本和辅助脚本依赖标准库。包内 SDK 足够完成参数读取和结果上报，不要求业务环境安装 `autojobs_agent` 或 `autojobs_mcp`。
- `codex mcp add --help` 实际退出0，支持文档中的 `--url` 和 `--bearer-token-env-var`；本次未执行注册命令、未修改 Codex 配置。

## 前向执行证据

按 Skill 的脚本契约在临时 `task-source/` 写了场景脚本，使用原 SDK，并选择“同内容重复运行成功，不覆盖已有不同内容”的安全策略。该策略仅用于本次隔离验证；真实业务是否覆盖、追加或按日期生成文件仍需按用户要求确定。

实际打包命令（仓库根目录）：

```text
apps/mcp/.venv/Scripts/python.exe data/tmp/v2-skill-forward-fac7c98175/unpacked/autojobs-automation/scripts/build_task.py --source data/tmp/v2-skill-forward-fac7c98175/task-source --file main.py --output data/tmp/v2-skill-forward-fac7c98175/weekday-text.zip
```

退出0，生成6619字节 ZIP，仅包含 `autojobs.json/main.py/script_sdk.py`。SHA256 为 `18beeb6c5cb87b2d3599d2bd67f453bfd8536be7d66b6c0e20ab4f1c29d2d87f`。随后使用真实 `autojobs_mcp.packages.decode_package` 和共享协议验证器接受该包，未调用远程上传。

脚本从 ZIP 解压后，在独立子进程中执行；使用实际 `AUTOJOBS_PARAMETERS_PATH/AUTOJOBS_RUN_ID/AUTOJOBS_RESULT_PATH`，检查实际文本字节、退出码及 SDK 结果文件：

| 用例 | 输入与预期 | 实际 |
| --- | --- | --- |
| SF-01 | 新输出文件、中文 message | 退出0，status=success，UTF-8文本正确 |
| SF-02 | 同路径、同文本再次执行 | 退出0，status=success，unchanged=true，bytes_written=0 |
| SF-03 | 同路径、不同文本 | 退出1，status=failed，旧文件保持原文 |
| SF-04 | 缺 message | 退出1，status=failed，无假成功 |
| SF-05 | 输出父目录不存在 | 退出1，status=failed，无擅自创建业务目录 |
| SF-06 | 上传辅助无Token | 退出1，INVALID_INPUT；代码在构造网络请求之前拒绝，未联网 |

5项脚本行为断言及无令牌拒绝断言通过；预期失败的脚本退出1属于成功覆盖异常场景，不作为失败测试掩盖。脚本局部运行不代替执行端队列/授权/进程管理验证。

## 与 MCP 契约和权限对齐

从真实 `create_server()` 获取25个工具的 JSON schema；使用 JSON Schema 验证以下13步的具体参数全部通过，仅验证协议，未执行远程调用。UUID为人工测试值，不能当作已注册设备/任务/运行标识。

1. `autojobs_session`、`autojobs_list_devices`、`autojobs_get_device`、`autojobs_list_tasks`。
2. `autojobs_create_task(configuration=完整配置，schedule_enabled=false)`。
3. `autojobs_upload_version(task_id, filename, content_base64)`，内容为本地ZIP字节的Base64，未传服务器路径。
4. `autojobs_check_environment(task_id, request_id)`；随后 `autojobs_get_run(run_id)` 核验真实终态。
5. `autojobs_run_task(task_id, request_id)`；随后 `autojobs_get_run(run_id)` 核验结果。与检查使用不同request_id，同一操作重试复用原值。
6. `autojobs_update_task(task_id, configuration=完整显式配置)`：`schedule_mode="cron"`、`schedule_cron="0 9 * * 1-5"`、`schedule_times=[]`、`schedule_enabled=true`。
7. `autojobs_get_task`、`autojobs_list_tasks(schedule="enabled")` 核验下次执行时间。

实际 `services/mcp_tokens.py` 中 operator 包含 read、tasks:write、runs:execute，足以完成上述任务、参数、环境、运行和定时。不包含设备重配/撤销或机器人维护权限，本场景不需要这些权限。未发配对码、未改机器人、未创建账号。

Skill 正确说明上传/创建/通知测试超时不能盲重试，运行/检查/准备以固定request_id幂等；上传辅助代码没有自动重传逻辑。失败不伪装成功、排队不等于完成等约束成立。

## 发现与验收边界

未发现本场景必须阻断交付的 P0/P1。以下事项不能从“已有URL和operator令牌”推断已齐备：

- 仍需选择真实设备 ID，获知该电脑的实际 `python.exe` 路径与输出文件路径/父目录权限。设备摘要只给版本信息，不能据此猜测Python安装路径。本次用本机隔离路径，仅用于本地验证。
- “工作日”本次协议验证按周一至周五、Asia/Shanghai处理。Cron没有法定节假日/调休工作日语义；需要节假日日历时须另确认，不能称为已支持。
- SF-N1（P2，模板适用边界）：原模板使用排他创建，原样执行两次到固定输出文件时，第一轮退出0，第二轮退出1并返回 `FILE_WRITE_FAILED/FileExistsError`。文档已明确这一行为，但模板不能原样用作同路径长期每日任务。真实交付必须选择幂等、覆盖、追加或日期文件策略；本次场景脚本已用同内容幂等策略通过第二轮测试，未修改原模板。
- SF-N2（P2，客户端校验一致性）：上传辅助允许文件名最多240字符，实际 MCP tool/schema及REST最多200字符。201–240字符名称会在远程被拒绝而非成功上传；应统一前置校验以便本地提前报错。此次正常文件名不受影响，未模拟成生产故障。
- 分发文档说明项目未声明开源许可证，没有擅自赋予外部开源许可；面向公开开源发布的许可选择仍由权利人决定。

没有真实令牌，因此未验证 Codex 实际远程连接、服务器 HTTP/TLS、真实环境准备、Windows执行端闭环、定时触发或钉钉送达。模板本地行为、ZIP/SDK完整性及协议参数核验通过，不代表线上部署完成。

AI自检结论：有条件通过；真实参数/覆盖语义与线上验收边界需保留。Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。
