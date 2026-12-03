# 使用 Codex 从需求到任务部署

从文档中心下载完整AutoJobs Skill ZIP与SHA256文件，先校验压缩包摘要，再解压完整autojobs-automation目录到项目的.agents/skills/。保留scripts、assets和references，不能只复制SKILL.md。旧版先备份到发现目录之外，比较保留自定义内容后替换。

```powershell
Get-FileHash -Algorithm SHA256 .\AutoJobs-MCP-Skill-2.1.1.zip
```

## 首次连接

在中台“MCP 接入”由本人签发用途匹配的MCP令牌，复制实际HTTPS MCP地址。个人令牌只管理本人账号的任务；只读令牌不能部署或运行。管理员可按需签发平台权限令牌。通过批准的本机秘密方式将AUTOJOBS_MCP_TOKEN提供给启动Codex的进程，不把令牌放进聊天或仓库。

注册时只写地址和环境变量名称：

```text
codex mcp add autojobs --url https://automation.example.com/autojobs/api/mcp/ --bearer-token-env-var AUTOJOBS_MCP_TOKEN
```

将示例URL替换为本中台“MCP 接入”显示的地址，保留子路径。重新打开会话，先调用autojobs_session核对账号/权限，再查询设备。已有可用MCP连接和有效令牌可继续使用，不因更换Skill重新注册或配对电脑。安装Skill与连接MCP是两件事。

## 直接描述业务需求

例如：“使用$autojobs-automation，合并执行电脑指定目录中的CSV，按订单号去重，保存到指定输出目录。先用合成数据测试，再部署到我选择的电脑试跑，通过后每天9点执行。”

说明输入路径/表头/工作表、处理规则、输出/覆盖策略、业务日期、执行电脑、时间及成功判据。Codex按Skill编写Python脚本、测试、显式打包、通过MCP上传、检查环境并试跑；确认结果后再开启指定计划。中台执行文件路径属于执行电脑，开发项目本地路径不会自动上传为业务输入。

外部系统要HTTP触发时另外在“API 接入”签API令牌并授权任务；它不能替代MCP令牌上传或维护脚本。MCP没有签发API令牌工具。普通定时任务无需API令牌。验证码、文件传输与真实系统写入需按业务授权处理。

连接缺失时可先完成本地开发和打包，不能声称已部署。后续维护记录真实任务/设备/版本/运行编号、摘要和定时，不保存秘密；继续更新同一任务，不为排错创建重复任务。
