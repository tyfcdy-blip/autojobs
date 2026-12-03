# 连接远程中台

## 首次接入

已有AutoJobs 2.0或以上中台及接入的Windows执行电脑是前提。使用者登录自己的账号，在“MCP 接入”创建MCP令牌，取得该中台的HTTPS MCP地址，例如`https://automation.example.com/autojobs/api/mcp/`。2.1沿用此入口和原有效MCP令牌；旧1.1服务器不提供这个远程入口。Token不放在聊天、Skill、仓库或命令参数中。

2.1“API 接入”生成的是另一类API令牌，不能填入`AUTOJOBS_MCP_TOKEN`，也不能用它上传脚本、设置定时或准备环境。MCP令牌同样不能用于HTTP运行入口；外部系统需求另读[外部API接入](external-api.md)。

个人维护令牌只操作当前账号通过网页或令牌创建的任务，包括版本、参数、定时、环境、运行和结果；新令牌仍可访问同账号原任务。只有管理员账号可签发全平台管理员令牌，管理全部任务、设备和通知配置。所有账号可创建只读令牌：成员仅本人范围，管理员可选本人或全平台。令牌不能管理账号或生成其他令牌。

管理员代为签发个人令牌时，任务仍归签发账号，不会因令牌名称填了别人姓名而变更身份。需要独立归属时，先由管理员创建成员账号，再由成员登录签发自己的令牌。账号停用、角色变化或重置密码会让已有会话和令牌失效，但不会自动删除任务或暂停定时。

将 Token 通过本机秘密管理方式提供给启动 Codex 的进程环境，变量名为 `AUTOJOBS_MCP_TOKEN`。从中台复制的 Token 应仅由对应使用者保管。注册命令只包含变量名：

```text
codex mcp add autojobs --url https://automation.example.com/autojobs/api/mcp/ --bearer-token-env-var AUTOJOBS_MCP_TOKEN
```

## 放入新项目

将ZIP中的完整`autojobs-automation`文件夹放到项目的`.agents/skills/`下面，最终必须是`.agents/skills/autojobs-automation/SKILL.md`，保留references、scripts和assets，不能只复制一个MD文件。Codex支持这个项目级发现目录；如当前会话未发现技能，重新打开会话或重启Codex。[官方Skill目录说明](https://learn.chatgpt.com/docs/build-skills)

更新旧Skill时，先将旧目录留存在发现目录以外，再用新版完整目录替换；如有本地自定义内容，先比较合并，不盲目覆盖。也可沿用已安装的用户级目录，不同时维护同名的项目级和用户级副本。保留现有MCP配置、秘密提供方式及业务项目，已连通时不重复注册、不重新签发有效令牌、不重新配对执行电脑。替换Skill不会改动中台任务或定时。分发包版本为2.1.1，可从中台文档中心下载完整包，页面自动核对完整性后保存，无需另行下载校验文件。基础MCP流程兼容2.0/2.0.1/2.1，外部HTTP章节适用于中台2.1或以上。

上面的`codex mcp add`用于用户级MCP注册。若要将连接配置随项目保存，可以在可信项目的`.codex/config.toml`合并以下条目，只保存地址与环境变量名；已有配置保留，不整文件覆盖，也不要同时给同一个中台注册重复名称：

```toml
[mcp_servers.autojobs]
url = "https://automation.example.com/autojobs/api/mcp/"
bearer_token_env_var = "AUTOJOBS_MCP_TOKEN"
```

将示例URL换成实际地址。Token须由启动Codex的进程环境提供；仅在另一个终端设置变量不会更新已经运行的桌面应用。用用户现有秘密管理方式注入并重新启动相应进程，不读取或打印Token来“确认连接”。MCP配置与Bearer方式依据[官方MCP说明](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)，命令已核对本机codex mcp add --help。

在新项目中说“使用$autojobs-automation，帮我根据需求写脚本并部署为定时任务”，先实际调用session和list_devices核实可连接，随后进入[新项目流程](new-project.md)。放入Skill与MCP注册是两件事；连接未就绪时可继续本地开发，明确指出部署尚未执行。

## 本地 ZIP 上传

通常的查询、创建、环境检查、试运行、定时等操作直接使用已连接的 MCP 工具。上传任务包时，远程服务器无法读取编写电脑的路径。

使用 Python 3.12 运行下列标准库辅助程序；它只执行 MCP 初始化及 `autojobs_upload_version` 工具调用，不直接调用后台 REST：

```text
python <Skill目录>/scripts/upload_task.py --url https://automation.example.com/autojobs/api/mcp/ --task-id <任务UUID> --file <本地ZIP绝对路径>
```

默认读取 `AUTOJOBS_MCP_TOKEN` 环境变量；`--token-env` 可选择另一个变量名。证书由系统信任链验证；如使用企业 CA，可通过 `--ca-file` 指定公共 CA 文件。没有关闭 TLS 验证选项。辅助程序禁止重定向，不继承系统代理。

输出只含上传工具的结果和包 SHA256。失败时不会自动重复上传；出现结果未知先用 MCP 查询该任务的版本列表核实。Base64 在进程中生成，不写入聊天或临时文件。

## 排查

- 401：Token 失效、过期、被撤销或所属账号不可用；先核对账号状态，再到中台重新生成并更新本机秘密配置。
- 403：当前 Token 没有此项权限；让管理员调整授权，勿使用其它账号绕过。
- 404：记录不存在或不属于当前账号/授权范围；核对账号及任务归属，不盲目重建。
- 网络/TLS：核对地址、MCP 路径、证书和服务器状态；不要关闭校验。
- 超时或连接中断：对于上传等无幂等键的写入，先核查是否已完成。

