# 新项目自动化 Skill 交付记录

日期2026-12-01。模式全过程开发；L2，修改Skill跨脚本开发/分发/部署的工作流及本地助手，不修改权限、数据库、服务端或执行端业务协议。基准codex/v2.0、HEAD b75e99f44a8f02a2766ffa507a741e2ca8bb1aa2，叠加已有未提交2.0工作。本轮没有commit、push、生产部署、创建真实平台任务或发送通知。

## 一、任务闭环

用户希望在新Codex项目放入Skill后，直接用自然语言提出业务需求，由Codex编写合规脚本、测试、通过MCP部署并配置自动执行。本轮在现有Skill上补齐这条流程，保留已有授权范围和任务归属规则。

| 工作包/需求 | 实现 | 验收对应 |
| --- | --- | --- |
| S01 平台用途与从需求开始 | SKILL.md、agents/openai.yaml、references/new-project.md | 自包含说明Codex/中台/Windows执行电脑职责，支持空项目直接写脚本 |
| S01 脚本和参数规范 | references/scripts.md | 一次运行一轮、7类参数、执行电脑路径、唯一SDK、真实结果、依赖和浏览器边界 |
| S01 连接与部署 | references/connection.md、deployment.md | 项目级目录、首次地址/Token配置、真实工具schema、12字段更新、环境/运行结果分层、Cron及通知验收 |
| S02 可执行初始化 | scripts/init_task.py、assets/task-template/test_task.py | 新目录初始化、SDK复制、自测、原目录保护、缺来源提前拒绝 |
| S02 完整分发 | scripts/build_mcp_bundle.py | 显式加入新引用/助手/模板测试，仍从执行端唯一SDK源注入，包内15文件 |
| S03 测试与独立试用 | tests/integration/test_mcp_bundle.py及隔离新项目 | S-T01至T06，见下节证据 |
| 使用文档 | docs/runbooks/autojobs-skill-new-project.md、v2.0-mcp.md、v2.0-local-acceptance.md及docs/README.md | 人类安装入口及最新版包导航 |

首次仍需要支持2.0远程MCP的已有中台、本人令牌和已接入执行电脑。放入Skill不会自动产生认证或注册连接。连接缺失时应继续完成本地脚本/测试/任务包，并明确标注未部署。中台生产回执仍为1.1，本轮未把本地2.0能力当作已经生产上线。

## 二、测试证据

Windows本机Python3.12；使用项目既有backend测试虚拟环境及共享协议校验器，没有新增依赖。仅临时文件/合成数据，不访问真实中台或外部业务。原上传网络边界测试使用FakeMCP，不代替真实生产链路证明。

最终主要命令（仓库根目录）：

```powershell
$env:PYTHONUTF8='1'
uv run --project apps/backend --frozen pytest tests/integration/test_mcp_bundle.py -q --tb=short --junitxml=docs/delivery/2026-12-01-skill-onboarding/bundle-tests.xml
uv run --project apps/backend --frozen ruff check scripts/build_mcp_bundle.py skills/autojobs-automation/scripts skills/autojobs-automation/assets/task-template tests/integration/test_mcp_bundle.py
python C:/Users/JIE/.codex/skills/.system/skill-creator/scripts/quick_validate.py skills/autojobs-automation
python -m compileall -q skills/autojobs-automation scripts/build_mcp_bundle.py tests/integration/test_mcp_bundle.py
python scripts/build_mcp_bundle.py --output data/tmp/skill-onboarding-release-03
git -c core.safecrlf=false diff --check
```

以上最终均退出0；[bundle-tests.xml](bundle-tests.xml)为37项通过、0失败/错误/跳过，最终文档修订后复验用时2.59秒。保留原32项，新增5项覆盖独立分发初始化/测试/打包、已有目录保护、缺SDK、链接/缺父目录及真实子进程环境隔离。独立分发测试在与仓库隔离的目录运行模板3项自测，并验证打出的ZIP符合真实服务器协议，只含main.py、autojobs.json、script_sdk.py；这3项嵌套执行不重复计入37。

初轮36项行为测试通过，但Ruff发现4处subprocess缺少显式check参数，门禁退出1；补充check=False并保留returncode断言后复验通过。独立复核提出自测不应继承宿主秘密，修复后增加第37项真实子进程哨兵测试，验证AUTOJOBS_MCP_TOKEN、任意测试API Key、PYTHONPATH不透传，以及宿主取消标记不会污染本轮。

新项目正向试用：在`data/tmp/skill-onboarding-forward`独立目录，仅提供分发Skill、两份合成CSV和业务需求，由独立agent开发“按文件名顺序合并、order_id保留最后一条、非负整数校验、按日期新文件输出、工作日9点计划”。原仓库实现、数据库和网络不在其允许范围。实际使用release-02，SHA256与本轮产物一致。

独立试用完成48项业务测试及6项打包/新版模板验证，共54项通过、0失败/跳过，7.433秒，见[forward-tests.log](forward-tests.log)。首轮48项中一项因Windows测试夹具写入时换行转换失败；用newline=""保留原始CSV样例换行后复验通过，未降低业务断言，原失败见[forward-tests-initial-failure.log](forward-tests-initial-failure.log)。模板内部3项自测不再重复累计。与本轮37项分发回归合计91项，但两类验证范围不同，不表示91项生产场景已验证。

首次样例执行退出0、SDK结果success，2个文件4条输入去重成3条；A001=2、A002=7、A003=5。重复执行退出1、结果failed/OUTPUT_EXISTS，已有输出未覆盖；见[forward-run.json](forward-run.json)、[forward-repeat.json](forward-repeat.json)。主线另外读取实现，并使用真实共享协议validator校验ZIP、核对官方SDK内容和输入/输出/结果，全部通过，见[forward-main-verification.json](forward-main-verification.json)。未伪造线上task_id、version_id或定时已启用；离线部署待办与真实目标参数明确分开。

独立试用主要实际命令（目录为data/tmp/skill-onboarding-forward）：

```powershell
python -B .agents/skills/autojobs-automation/scripts/init_task.py --output tasks/merge-orders
python -B -m unittest discover -s tasks/merge-orders -p 'test_*.py' -v
python -B .agents/skills/autojobs-automation/scripts/build_task.py --source tasks/merge-orders --file main.py --file merge_orders.py --output dist/merge-orders-v1.zip
python -B scripts/run_local.py --parameters docs/sample-parameters.json --result docs/sample-result.json
python -B scripts/run_local.py --parameters docs/sample-parameters.json --result docs/sample-repeat-result.json
python -m compileall -q tasks/merge-orders scripts
```

Python实际解析到C:\Users\JIE\AppData\Local\Programs\Python\Python312\python.exe，版本3.12.7，未使用不可用的py启动器。初始化、最终测试、打包和编译均退出0。样例业务执行由测试/试跑设置临时AUTOJOBS_*变量后启动main.py，成功退出0、同名失败预期退出1。输出ZIP通过中台协议检查不代表已经部署；本轮没有MCP网络调用。完整独立交付见[试用报告](../../../data/tmp/skill-onboarding-forward/docs/merge-orders-delivery.md)。

试用提出“工作日”与法定节假日/调休、业务日期来源不能混同的建议。已在new-project/deployment两个引用文档明确口径，并生成最终release-03；Python代码和其他包文件未改变，因此不重复业务试用54项，而重跑包含完整分发的37项回归。release-02和原试用证据保留，不冒称试用过程使用了尚未生成的release-03。

独立只读复核已完成，见[independent-review.md](independent-review.md)。复核者核对了37项XML、实际脚本/参数/调度契约及分发内容；最终文档增量和release-03另有追加复核。

## 三、问题与验证边界

- P2已关闭：新模板自测最初完整继承os.environ，可能带出Codex令牌或掩盖目标环境缺项。改为最小Windows环境清单、UTF8/禁用用户包、独立取消路径；真实子进程哨兵与独立复核通过。
- P3已关闭：补充中台和执行端版本不同的说明，参数需要正式执行端0.3.0或以上，共享环境复用需要1.1或以上。
- 本地模板测试不提供Windows Job进程树监督。浏览器/子进程测试需清理自己创建的资源；真实停止、登录、环境仍需目标电脑试跑。此处没有新增执行监督器或改生产协议。
- 本轮未验证新包实际接入远程中台、真实外部网页登录/钉钉群、不同用户电脑、全新Codex会话自动发现、生产发布、人工验收或CI。已有前轮真实MCP/Windows任务证据不冒充本轮执行。
- 服务端、账号权限、数据库、前端及依赖没有改动，相关整版回归和数据库恢复不重复执行；金融、库存、事务及生产回滚门禁不适用本轮文件分发变更。旧Skill包保留，新包校验后替换即可回退分发文件，不改线上任务。

## 四、质量状态和交付物

| 状态项 | 实际状态 |
| --- | --- |
| Codex开发完成 | 是，Skill、模板、助手和独立新项目试用均完成 |
| 测试计划/用例已生成 | 是，见plan.md，S-T01至T06 |
| 自动化测试已执行 | 是，37项分发回归及54项独立试用通过，静态/语法/分发构建通过 |
| 人工验证已执行 | 未执行用户人工验收 |
| 剩余未验证项 | 上节真实接入、目标设备、新会话发现、生产和人工/CI边界 |
| 独立复核通过 | 是，源码与本地分发范围AI独立复核 |
| CI通过 | 未执行/未验证 |
| 开发最终确认 | Codex实施与自检完成，用户最终验收待执行 |
| 人工代码评审通过 | 未执行/未验证 |
| 允许发布 | 可交付本地Skill使用验收；没有生产发布批准或执行 |

分发包：[AutoJobs-MCP-Skill-2.0.0.zip](../../../data/tmp/skill-onboarding-release-03/AutoJobs-MCP-Skill-2.0.0.zip)，[SHA256校验文件](../../../data/tmp/skill-onboarding-release-03/AutoJobs-MCP-Skill-2.0.0.SHA256SUMS.txt)。SHA256：`867ce45a5923eb1865379beea924ae82c605ae0035d95a91b69939b3cfad583f`，32228字节，15文件。

AI自检结论：**有条件通过**，无未关闭P0/P1/P2。本地分发与独立试用完成，下一门禁是用户在已接入2.0中台的新项目中验收真实部署。变更范围与唯一SDK来源摘要见[source-sha256.json](source-sha256.json)，本轮保留所有原有未提交修改，Git差异检查通过。

SDK维护源仍为apps/agent/src/autojobs_agent/script_sdk.py；未新增第三方依赖。项目未指定开源许可证，本轮不新增许可承诺。OpenAI目录/注册说明来源于[官方Skill文档](https://learn.chatgpt.com/docs/build-skills)、[官方MCP文档](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)，并核对本机codex-cli 0.171.0-alpha.13.2的mcp add --help；项目业务规则以当前源码为准。

**Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
