# 新项目 Skill 独立复核

日期：2026-12-01。模式：独立审查。等级：L2（Skill工作流、初始化脚本与分发/测试协同）；未修改服务端、数据库或外部系统。

基准：`codex/v2.0` / `b75e99f44a8f02a2766ffa507a741e2ca8bb1aa2`。工作区存在之前的2.0与账号管理等大量未提交变更；本复核只对本轮指定范围作结论，不把全部工作区判为通过。

## 范围、方法和证据

- 审阅 `skills/autojobs-automation/SKILL.md`、`references/*.md`、`scripts/init_task.py`、`assets/task-template/{main.py,test_task.py,autojobs.json}`、`scripts/build_mcp_bundle.py`、`tests/integration/test_mcp_bundle.py`；辅助只读查看现有打包/上传脚本和agents元数据。
- 将说明与 `packages/protocol`、`apps/agent`、`apps/mcp` 真实模型和执行逻辑交叉比对；必要时只读查看后端任务、运行、权限和调度实现。
- 本复核未重新执行测试套件、未联网、未调用MCP、未连接数据库，也未运行真实业务；仅新增/更新本记录。检查命令为 `git status --short`、`git diff --stat`、`git rev-parse --abbrev-ref HEAD`、`git rev-parse HEAD`、相关文件带行号读取与 `rg` 搜索。搜索中不存在的路径已改为真实文件核实，不计为测试结果。
- 初审读取主线 `bundle-tests.xml`：36项、0失败、0错误、0跳过。修复后再次读取：37项、0失败、0错误、0跳过，testsuite用时3.736秒，时间戳2026-12-01T11:12:44.052339+08:00；新增真实业务子进程环境哨兵测试包含在XML中。这是主线执行证据，不是本审查者重新执行的结果。
- 独立执行一次只读 `python -B -` 校验，使用标准库读取release-02 ZIP并比较内部manifest摘要、长度及当前源码，退出码0，15个文件、32001字节，摘要 `3d2459a7d249741b048a76911fb55e44fee6448c2d498b24f6d5999b70011a5d`，mismatches为空。包路径：`data/tmp/skill-onboarding-release-02/AutoJobs-MCP-Skill-2.0.0.zip`。未解压、未执行包内业务代码。
- 最终文档增量复核：`references/new-project.md:17、20` 补充业务日期来源和工作日口径；`references/deployment.md:44、49` 将例子明确为周一至周五，并说明Cron没有法定节假日/周末调休日历。这与现有数字星期匹配契约一致，没有扩张能力或业务假设。
- 最终只读复验release-03，退出码0：`data/tmp/skill-onboarding-release-03/AutoJobs-MCP-Skill-2.0.0.zip`，15个文件、32228字节，摘要 `867ce45a5923eb1865379beea924ae82c605ae0035d95a91b69939b3cfad583f`。与release-02相比只有上述两份文档及其bundle-manifest变化，代码无变化；所有内部摘要/长度及对应当前源码均匹配，mismatches为空。未重复运行测试或执行包内代码。
- 最终 `bundle-tests.xml` 已读取：37项、0失败/错误/跳过，testsuite用时2.376秒，时间戳2026-12-01T11:22:57.174322+08:00（与命令总墙钟用时不是同一计时口径）。主线另提供独立空项目试用54项通过证据，并记录共享包校验/SDK匹配、真实合成输出与重复输出失败；本复核只读取相关记录，没有重复执行这54项测试。

## 审查结果

未发现本轮范围内P0/P1。以下契约与当前实现一致：上传manifest和任务configuration分离；12字段完整更新且无并发条件更新保护；参数列表/脚本值字典转换及路径属于执行电脑；结果status与进程退出联合裁决；业务run和check/prepare结果结构分离；Cron五段、固定上海时区及日/周OR/交集语义；服务器定时独立于Codex会话；账号/Token数据范围；不将缺失MCP、浏览器登录或真实通知送达假装成已验证。

初始化器在任何目标写入前读取全部模板和SDK，拒绝已存在目录；文件句柄均由with释放，写入中断保留部分文件的行为已经文档化。分发器显式允许清单包含新增文档、模板测试和初始化器，并从执行端唯一源复制SDK。独立新项目测试覆盖解压、内部链接、初始化、3项模板自测和再次打包；未发现必须依赖原仓库才能运行分发包的路径错误。

| 编号 | 级别/状态 | 发现与依据 | 影响与建议 |
| --- | --- | --- | --- |
| R01 | P2 / 已修复并复核关闭 | 初审模板把完整 `os.environ` 传给业务子进程，未提供本轮独立 `AUTOJOBS_CANCEL_PATH`；这与真实执行端的允许清单和每轮变量不一致。修复后 `assets/task-template/test_task.py:26–39` 只继承最小Windows启动环境、设置UTF-8/禁用usersite并使用临时目录cancel路径。 | 已检查新增 `tests/integration/test_mcp_bundle.py:191–219`：向宿主注入合成MCP Token/API Key/PYTHONPATH与已存在取消标记，由真实业务子进程确认这些未透传、未取消且Python环境标记正确；37项XML包含该测试通过。`references/new-project.md:50` 已披露本地与执行端环境及进程监督差异，修复完整。 |
| R02 | P3 / 已补充并复核关闭 | 初审环境步骤未提示执行端参数与共享环境版本条件。修复后 `references/deployment.md:29` 明确非空参数需要正式版≥0.3.0、完整共享环境复用需≥1.1，服务器2.0不代表设备已更新。 | 与 `packages/protocol/src/autojobs_protocol/parameters.py:83–88` 和 `apps/mcp/src/autojobs_mcp/task_tools.py:138` 一致；没有引入自动重配/升级授权。 |

## 验证边界与残余风险

- `test_task.py:36–40` 使用普通 `subprocess.run(timeout=10)`；它不等价于平台Windows Job进程树监督。模板当前不派生子进程，未发现本轮资源泄漏；将其改为浏览器/多进程业务后，超时子孙进程回收必须由具体任务测试另行覆盖，不应凭本地模板测试宣称平台停止/超时能力通过。此边界已补入新项目说明。
- 上传辅助的HTTP边界由测试Fake隔离；MCP真实网络、实际账号权限、真实执行电脑路径/依赖/登录、定时到点运行和群内可见送达未由本轮独立复核执行。
- Codex技能目录/注册命令文档由主线核验；本审查未重复外网查证，也没有在全新Codex会话验证自动发现。
- 未审查或裁决范围外已有服务端/前端/权限变更；未执行CI、人工验收、生产发布或回滚。

## 质量状态

本轮独立复核：已执行；结论为**通过（限本轮Skill及本地分发范围）**。R01/R02均已修复并复核关闭，未留开放P0/P1/P2。已核对最终源码、最新37项自动化执行证据和最终release-03实际内容/摘要；两份最终文档增量没有引入新的契约或授权问题。真实平台部署、全新Codex会话发现、人工验证、CI、开发最终确认、人工代码评审和允许发布仍未由本审查确认。主线整体自检结论应继续披露这些环境边界，不把独立审查通过解释为线上验收通过。

**Codex自检或本独立复核通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
