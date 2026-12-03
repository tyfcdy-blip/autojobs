# 在新Codex项目里，从需求到AutoJobs自动执行

这份2.1 Skill让Codex了解AutoJobs的用途和脚本接入规范。连接完成后，你可以直接提业务需求，由Codex编写Python脚本、测试打包、上传中台、检查执行环境、试跑，再设置每日或Cron定时并核验结果。需要外部系统HTTP触发时，也可生成调用代码并对接异步结果查询。

AutoJobs中台负责保存任务、调度、记录结果和通知；真正的浏览器、文件和Python操作发生在任务绑定的Windows执行电脑上。Codex负责开发和交付，定时开启后不需要一直开着Codex。

## 首次准备

1. 使用支持远程MCP的AutoJobs 2.0或以上中台，执行电脑已经接入。2.1 Skill的基础MCP流程继续兼容2.0/2.0.1；新增HTTP调用需要中台2.1。以实际部署版本为准，Skill安装不会升级服务器。
2. 登录自己的中台账号，在“MCP 接入”创建“个人维护”令牌；已有任务归该账号管理。管理员可另选平台权限，只读令牌不能部署和运行。“API 接入”生成的令牌用于外部系统，不能用于Codex的MCP连接。
3. 将完整Skill包中的`autojobs-automation`目录放进新项目的`.agents/skills/`，保留所有子文件。项目目录应是下面这样：

```text
我的自动化项目/
  .agents/
    skills/
      autojobs-automation/
        SKILL.md
        agents/
        references/
        scripts/
        assets/
```

这是Codex支持的项目级Skill位置；未显示时重新打开会话或重启Codex。参见[官方Skill目录说明](https://learn.chatgpt.com/docs/build-skills)。

同事已有旧版时，从2.1.1文档中心下载`AutoJobs-MCP-Skill-2.1.1.zip`及同名SHA256文件先校验，再备份旧目录至发现目录以外，比较保留自定义内容后替换整个`autojobs-automation`目录，不只替换SKILL.md。已配置好的MCP地址与有效令牌继续沿用，无需重新签发、重复注册或重新配对电脑；重新打开会话即可检查新版。已有业务目录、任务和定时不受更换Skill影响。回退只需恢复旧Skill目录，不回滚中台。入口和资料发布规则见[文档中心说明](document-center.md)。

4. 配置中台MCP地址和Token。地址形式为`https://你的域名/中台路径/api/mcp/`，Token通过`AUTOJOBS_MCP_TOKEN`环境变量提供给启动Codex的进程，不放进聊天或项目文件。CLI注册命令如下，替换示例地址：

```text
codex mcp add autojobs --url https://automation.example.com/autojobs/api/mcp/ --bearer-token-env-var AUTOJOBS_MCP_TOKEN
```

只在另一个终端设置变量不会改变已运行的桌面应用。项目级配置及完整步骤已包含在包内`references/connection.md`；连接方式参见[官方MCP说明](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)。Skill本身不会生成凭据或替你自动注册MCP，也不需要在使用者电脑部署一个本地MCP服务器。

## 然后直接提需求

例如：

> 使用$autojobs-automation，帮我写一个脚本：读取执行电脑D:\\业务数据\\关键词.xlsx，没有表头，用B列；逐个访问百度搜索并截图，保存到D:\\业务数据\\截图，每次运行一个新子目录。绑定我指定的执行电脑，每个工作日9点执行，成功也通过中台钉钉通知。先做测试，试跑通过后开启定时。其他影响结果的信息缺失时再问我。

你不需要自行创建manifest、编写结果协议或手动编码ZIP。Codex会按Skill完成这些工作，必要时补问工作表、空行/失败项处理、浏览器登录状态和目标电脑Python路径。文件路径指向执行电脑；上传的是脚本包，业务Excel和截图不会自动复制到服务器或Codex电脑。

已连通MCP且需求完整时，预期交付包含：

- 业务代码、参数说明和本地自动化测试。
- 可重复打包的ZIP及文件摘要。
- 中台真实任务ID、脚本版本、环境检查和试跑结果。
- 已保存的每日/Cron计划、上海时区及下一次运行时间。
- 失败或未验证项的具体说明。

连接尚未配置时，Codex可以先完成本地脚本、测试和打包；这时不会声称已上传或已开启定时。验证码、人工扫码、缺少系统浏览器等也会明确交接，不能通过“环境准备成功”推断真实网页可操作。

## 外部系统调用场景

可以说：“把这个任务提供给外部系统通过HTTP触发，接收执行电脑输入文件和输出目录参数，查询实际运行结果；不要开定时。”Codex先通过MCP完成任务开发部署，再按包内`references/external-api.md`实现调用方代码。需要使用者另在中台“API 接入”创建API令牌、授权对应任务，凭据只保存在调用方秘密配置中，不发给聊天。现有MCP没有签发API令牌工具。

触发返回202只代表已受理，调用方随后查状态和结果，网络超时用原request_id重试，不能换号重跑。参数数组整组覆盖本轮参数；输出路径仍属于执行电脑。运行记录区分手动、定时、MCP、API；外部API只能查同一令牌发起的轮次。完整服务端约定见[外部API说明](external-api.md)。

## 包内新增内容

| 文件 | 用途 |
| --- | --- |
| SKILL.md | 平台用途、角色分工及需求到交付流程 |
| references/new-project.md | 新项目目录、需求梳理、测试与续作 |
| references/scripts.md | 参数/路径、SDK结果、依赖、浏览器、接口和脚本规范 |
| references/deployment.md | 实际MCP工具、完整配置更新、环境、运行、定时及通知验收 |
| references/connection.md | 新项目安装、Token和MCP注册 |
| references/external-api.md | 2.1 API令牌授权、HTTP触发、幂等、参数覆盖与异步结果验收 |
| scripts/init_task.py | 新目录初始化可运行脚本、SDK和自测 |
| scripts/build_task.py、upload_task.py | 显式打包和通过MCP上传本地文件 |

新增模板用临时文件完成3项自测，不访问外部系统；它是接入起点，Codex会按真实业务替换实现和测试。参数/结果仍使用执行端唯一SDK维护源，没有新增第二套协议。

源码见[Skill入口](../../skills/autojobs-automation/SKILL.md)。2.1分发包与测试、独立试用证据见[本轮交付](../delivery/2026-12-02-v2.1-skill/report.md)；[首次新项目试用记录](../delivery/2026-12-01-skill-onboarding/report.md)保留当时状态。
