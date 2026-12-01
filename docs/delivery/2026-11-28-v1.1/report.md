# AutoJobs 1.1 本地交付报告

本文件保留本地功能开发阶段的范围和验证状态。后续已有实例升级器、配置保留及正常/故障两套完整演练见 [生产升级交付记录](production-upgrade-report.md)，最终升级包以该记录为准。

2026-11-28（上海）。模式：全过程开发。等级：L3，涉及调度、共享环境、并发状态、历史可见性和外部通知。规则：AGENTS.md 1.0.0。范围为本地实现、隔离测试和候选包，未部署服务器、未更新现场电脑、未真实群发。

## 1. 任务闭环

旧版已先提交为 `d8c2458b6cec7db0acf929cb0848c3a900fb58a1` 并原子推送至 GitHub `main` 和 `codex/v1.0-baseline-20261128`，随后远端核对一致。该基准包含旧版实现及后续文档/示例，不冒充服务器逐文件镜像；旧发布包的校验值见 [旧版存档](../2026-11-28-v1.0-baseline/README.md)。

1.1 位于本地 `codex/v1.1` 工作树，尚未提交或推送。`git diff --check` 退出0，新增源码行尾检查通过；57个变更源文件的哈希保存在 [source-sha256.json](source-sha256.json)，Git状态见 [git-status.txt](git-status.txt)。候选服务器清单如实记录 `working_tree_dirty=true`；其 base_commit 指旧版基准，不代表 1.1 已入 GitHub。未更改全局或系统代理配置。

| 需求/工作包 | 最终行为 | 实现范围 | 状态 |
| --- | --- | --- | --- |
| V11-01 掉线 | 心跳与旁路状态/历史结果隔离，关键状态未知保守上报；暂时初始化失败重试；有界连接历史 | agent status、reporter、connection_history | 已实现并本地验证；现场根因未确认 |
| V11-02 删除 | 详情确认删除，隐藏列表并暂停定时，保留历史/版本；在途拒绝，鉴权与重复/并发保护 | task_deletion服务/API、任务查询、Vue弹窗/详情/列表 | 完成 |
| V11-03 环境 | 同任务跨版本复用环境，代码/参数更新不丢绑定；缺项才准备；设备/Python隔离，旧环境原位认领 | agent runtime/prepare/journal/task_environments；backend任务/派发/报告绑定 | 完成 |
| V11-04 检查静默 | check所有结果不生成告警；旧pending检查消息抑制，不冒充送达 | notifications、control、dispatch、通知状态解析 | 完成 |
| V11-05 Markdown | 标题、任务/电脑/时间/触发/运行编号、错误与业务摘要；脱敏、转义、限长 | notification_format、发送器 | 本地协议验证完成；真实群排版待验收 |
| V11-06 Cron | 五段数字Cron＋每日模式，上海时区、列表/统计兼容，完整公历周期后继计算 | schedules、任务输入/服务/control、Vue表单和列表 | 完成；星号交集与长周期问题已修复 |
| V11-07 Git网络 | 每次读取当前系统代理；核验实际官方远端/TLS，不附带推送标签/子模块 | github_sync.ps1、README、AGENTS操作说明 | 只读真实check与配置探针通过 |

需求—实现—用例细节见 [测试矩阵](test-matrix.md)，计划见 [plan.md](plan.md)。文档同步：中文操作手册、API_CONTRACT、升级/回退说明、README导航。组件版本统一1.1.0，协议包仍0.2.0；锁文件只更新本项目版本，没有升级第三方依赖或新增运行依赖，无DDL迁移。

## 2. 测试证据

环境：当前 Win11、Python3.12、既有锁定依赖、Edge；数据库主回归为独立 PostgreSQL17.11，浏览器夹具为独立PG17.12；容器链路使用Nginx1.31.1。测试使用临时目录/库和合成数据，真实 Windows Job、SQLite、PostgreSQL、API、Vue和浏览器均参与。钉钉接收边界仅用 MockTransport，未向真实机器人发送。

下列命令从仓库根运行（Python命令使用 `PYTHONUTF8=1`）。结果均据实际执行；过程失败记录见下节。

| 层级 | 实际命令 | 最终结果 |
| --- | --- | --- |
| 后端静态 | `apps/backend/.venv/Scripts/ruff.exe check apps/backend/src apps/backend/tests`；同工具 `format --check apps/backend/src apps/backend/tests` | 退出0；50文件格式通过 |
| 后端类型 | `apps/backend/.venv/Scripts/mypy.exe --config-file apps/backend/pyproject.toml apps/backend/src` | 退出0；33源文件通过 |
| 执行端静态/类型 | `apps/agent/.venv/Scripts/ruff.exe check apps/agent/src apps/agent/tests`；`apps/agent/.venv/Scripts/mypy.exe --config-file apps/agent/pyproject.toml apps/agent/src` | 退出0；31源文件类型通过 |
| 执行端全量 | `apps/agent/.venv/Scripts/python.exe -m pytest apps/agent/tests -q --junitxml=docs/delivery/2026-11-28-v1.1/agent-final-02.xml` | 退出0；310通过/0失败/0跳过，78.57秒 |
| 真实PG全量 | `apps/backend/.venv/Scripts/python.exe tests/integration/verify_postgres_compatibility.py --evidence-dir data/tmp/v11-postgres-final-04` | 退出0；184通过/0失败/0跳过，59.21秒；普通角色、无关数据库哨兵保留、自有资源清理通过 |
| 前端 | `pnpm --dir apps/frontend test`；设置 `VITE_BASE_PATH=/autojobs/` 后 `pnpm --dir apps/frontend build` | 均退出0；11文件135通过，类型及生产构建通过 |
| 浏览器全链路 | `pnpm --dir apps/frontend test:e2e e2e/platform.spec.ts e2e/usability-parameters.spec.ts`，`AUTOJOBS_E2E_BROWSER_CHANNEL=msedge`，独立PG及本轮证据目录 | 退出0；3通过/0失败/0跳过，3.9分钟；真实脚本、队列/停止/超时/每日计划、断线补传、强停占用、中文文件参数CSV产出 |
| Cron浏览器 | `pnpm --dir apps/frontend test:e2e e2e/schedule-v11.spec.ts`，同独立环境方式 | 最终退出0；1通过，9.4秒；创建/启停/统计/删除流程；最终帮助文案截图已查看 |
| 共享协议回归 | `uv run --project packages/protocol --frozen --offline pytest packages/protocol/tests -q` | 退出0；103通过/0失败/0跳过 |
| 交付边界 | `apps/backend/.venv/Scripts/python.exe -m pytest tests/integration/test_lan_bundle.py tests/integration/test_server_bundle.py -q` | 退出0；55通过/0失败/0跳过，含带点版本文件名回归 |
| 模板检查 | `python scripts/check_project.py`；`python -m unittest discover -s tests/unit -v` | 均退出0；38必要文件/13目录；27例中24通过，3项Windows符号链接权限跳过（原有边界） |
| 离线执行端 | 在新venv中 `python.exe -m pip --isolated install --disable-pip-version-check --no-index --require-hashes --only-binary=:all: -r requirements-offline.txt`，随后 `pip --isolated check` 和版本/关键模块导入 | 退出0；16个运行发行包离线安装，无破损依赖，agent1.1.0导入通过 |
| 构建 | `uv build --offline --wheel --out-dir data/tmp/v11-wheel-build apps/agent`（及protocol/backend）；`docker build --platform linux/amd64 -f config/deploy/Dockerfile.backend -t autojobs-server:1.1.0-20261128-r4 .` | wheel构建与最终Linux镜像退出0；最终服务器以r4镜像为准，不以早期wheel作服务器交付 |

证据入口：[agent XML](agent-final-02.xml)、[PG结果](postgres-final.json)、[原有全链路报告](platform-e2e-evidence.md)、[Cron报告](schedule-evidence.md)、[环境专项](environment-evidence.md)。首次与中间结果保留各自当时基准，不与最终数量相加。

独立复核：[心跳/Git/互斥测试](heartbeat-independent-review.md)、[共享环境](environment-independent-review.md)、[删除/Cron/通知](platform-independent-review.md)。主线核对代码与证据，并执行最终整合回归。Cron另以独立日历比对414组日期（含40年间隔），1000次不可能日期请求均拒绝，本机合计约0.25秒；这是纯函数边界观察，不是生产并发或性能承诺。

最终 Linux/HTTPS 共享部署链路 [shared-stack-final.json](shared-stack-final.json) 已通过并清理：执行 `apps/backend/.venv/Scripts/python.exe tests/integration/verify_shared_stack.py --frontend-dir apps/frontend/dist --evidence-dir data/tmp/v11-shared-stack-final --image autojobs-server:1.1.0-20261128-r4 --agent-python data/tmp/v11-agent-install/.venv/Scripts/python.exe`，退出0。覆盖HTTPS证书、/autojobs/路径与Cookie、真实配对/心跳/领取、较大上传、API换IP后代理恢复、control出站路由、浏览器六页、无关库与原路由保留。本机Compose5.3.0；不代表用户服务器Compose2.27.1和定制数据库镜像原地升级已验证。

## 3. 问题、修复与风险

| 等级 | 发现/修复 | 复验 |
| --- | --- | --- |
| P1 | 历史检查通知静默时试图清空非空 `next_attempt_at`；改为保留存储时间，终态响应不展示重试 | 真实PG最终通过，未改数据库结构 |
| P1 | Git全局push改写、URL级关闭TLS/旧代理、自动标签及GIT_SSL_NO_VERIFY可逃逸；精确配置＋实际URL检查＋拒绝危险环境 | 6只读配置探针、拒绝TLS绕过和真实check通过；Git配置哈希前后一致 |
| P1 | Cron `*/n` 日/周误用OR；改为cronie星号标记AND语义 | 新增3例及独立40例通过 |
| P1 | 八年窗口错拒绝合法11/28/40年日周交集，可能中断control；改为按候选年月日查完整400年公历周期 | 40纯用例、414组独立日历对照、最终184PG通过 |
| P2 | 心跳保守回退漏OverflowError/RecursionError；补异常边界与真实损坏状态用例 | 独立2新增用例及最终310全量通过 |
| P2 | 旧互斥测试的Python join早于Windows内核线程退出，首次全量309通过1失败；只调整测试等待真实线程句柄，生产锁不变 | 模块6例＋连续100轮＋独立复核＋310全量通过，原abandoned断言保留 |
| P2 | 交付工具with_suffix截短带点版本文件名；改为追加.zip | 55交付测试及产物校验通过 |

初期删除测试的Content-Type/UUID数据错误、测试导入排序/类型问题和一次收集NameError均已修正后复验；未跳过失败用例。首次Cron E2E因原本地PG未启动而超时，改用自有隔离PG后通过。一次静态命令误将PowerShell交给Python Ruff，纠正为按文件语言校验，没有据该错误判断源码失败；后端4文件格式修正前后AST相同。原有FastAPI测试客户端弃用提示保留，未为消除提示升级核心依赖。

未关闭P0/P1：无（本次本地审查范围）。未验证与限制：

- 两台现场电脑的真实掉线根因、休眠/重启/登录态及现场网络。命令线程初始化、凭据读取/线程创建失败的自动恢复未扩充，不宣称所有掉线问题已消失。
- 真实钉钉群送达与视觉排版、真实业务效果、外部包源故障的完整现场链路。环境准备发生部分依赖变更时不保证自动回滚。
- 现有生产实例原地升级与降级/数据恢复、现场Compose2.27.1、定制PG镜像和负载；本版无DDL，但软删除、Cron、suppressed数据不支持盲目降级旧服务。候选包的install入口仍只用于全新安装。
- 一轮独立审查探针留下仅合成SQLite的临时目录 `C:\WINDOWS\TEMP\autojobs-review-1qvmzqyy`；自动审批拒绝其清理，未绕过，非生产数据或运行进程。其他隔离服务清理结果见各报告。

升级和回退要求见 [v1.1-upgrade.md](../../runbooks/v1.1-upgrade.md)。未访问生产数据库或修改真实账号/通知配置。

## 4. 质量与交付状态

| 状态项 | 实际状态 |
| --- | --- |
| Codex开发完成 | 是，六项优化和Git同步工具本地完成 |
| 测试计划/用例已生成 | 是，plan与test-matrix及自动化用例 |
| 自动化测试已执行 | 是，以上分层及最终回归 |
| 人工验证已执行 | 否，本版现场人工验收未执行 |
| 剩余未验证项 | 真实现场、钉钉、业务、生产原地升级/回退等，已单列 |
| 独立复核通过 | 是，三个独立范围，发现的本轮P1/P2已关闭；不替代现场验证 |
| CI通过 | 未验证；1.1尚未提交/推送，不声称远端CI通过 |
| 开发最终确认 | 待用户最终验收 |
| 人工代码评审通过 | 未执行 |
| 允许发布 | 未授予生产发布结论；仅交付本地候选包，现有实例升级需完成相应门禁 |

AI自检结论：**有条件通过**，可进入用户本地/试点验收。下一门禁为用户验收、人工评审及现有服务器升级/回退验证。**Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**

最终候选文件（同目录早期构建不作为本次交付）：

- 执行端：`data/tmp/v11-delivery/AutoJobs-Agent-1.1.0-20261128.zip`，SHA256 `6cbacd15ee04a4d76e25118dabf32ec66a2d56cc932fb614a7fb7a9f64321a99`。
- 服务器：`data/tmp/v11-delivery/AutoJobs-Server-1.1.0-20261128-r4.tar.gz`，SHA256 `689dda385e5a3a751450cb07d7e81fca9cff91158ae13801dd81dfde8511c7da`。
- 每个包旁有LF格式 `SHA256SUMS.txt`；压缩包与内部清单均已核对，tar无1970时间戳、包无本机state/.venv/身份秘密。明细见 [artifacts.json](artifacts.json)。
- 维护手册：[autojobs中台完整操作手册.md](../../runbooks/autojobs中台完整操作手册.md)。
