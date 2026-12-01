# 1.1 任务—实现—用例追踪

模式全过程开发，L3。测试使用合成任务、临时目录、独立 PostgreSQL 与本机 Win11；未使用生产业务数据或真实钉钉机器人。框架正常、空值、错误输入、权限及状态回归沿用全量测试，不用 Mock 替代数据库、Windows Job 或核心状态判断。

| 编号/任务 | 前置与输入、步骤 | 预期 | 实现 / 自动化用例 | 结果与证据 |
| --- | --- | --- | --- | --- |
| H01 掉线 | 已配对合成端；损坏旁路连接/旧结果后心跳 | 心跳仍到达，忽略无关诊断 | agent status/reporter；test_heartbeat_resilience | 最终 agent XML 通过 |
| H02 占用未知 | 损坏worker/活动账本、超大时间戳、深层JSON | 不报告可运行空闲；记录LOCAL_STATUS_UNAVAILABLE | 同上，critical_status_damage参数用例 | 包含独立复核新增2例 |
| H03 恢复 | 初始化/网络暂时失败再恢复，序号同步和撤销 | 有恢复记录；撤销不自动重配，原占用保护保持 | reporter/history；cloud_reporter/tls/status回归 | agent全量＋独立复核 |
| H04 诊断边界 | 重复错误、超长字段、文件轮转/写入失败 | 两份有界文件，无原始地址/凭据；写诊断失败不阻断心跳 | connection_history；heartbeat_resilience | 通过；现场真实根因未验证 |
| D01 正常删除 | 有终态历史、已开启定时的合成任务；确认删除 | 列表/统计隐藏，未来计划停，历史/版本保留 | task_deletion/API；test_task_deletion | PG回归与Cron浏览器流程 |
| D02 在途拒绝 | queued/starting/running/stopping/reconciling分别删除 | 409，任务仍存在，不能释放真实占用 | 同上5个参数用例 | PG通过 |
| D03 权限/重复 | 无Cookie/无CSRF、两并发删除、重复请求 | 401/403；合法重复204且只有一次审计 | 同上鉴权/并发测试；DELETE客户端测试 | PG＋Vue通过 |
| E01 环境复用 | 真实venv准备后仅改代码，声明已装pip的确切版本 | Python路径不变，检查/准备不重新安装 | agent runtime/task_environments；test_environment_operations | 真实venv通过，未调用外部包源 |
| E02 缺项与冲突 | 新增未装依赖；旧快照要求不兼容版本 | 只列实际缺项；旧版本不能直接执行 | 同上new_code_reuses_same_task_environment | agent通过 |
| E03 归属边界 | 历史准备、错误任务/路径、junction、损坏登记 | 合法旧venv原位复用，错误归属拒绝 | test_task_environments | agent全量；独立11例通过 |
| E04 报告与队列 | 版本/参数变动、电脑/Python变动、迟到报告、排队期间准备 | 保留或解除绑定符合身份，旧报告不覆盖新结果，命令重领冻结 | backend task_environments/dispatch/tasks；test_environment_reuse/reports | 真实PG＋纯规则通过 |
| N01 检查静默 | check成功/失败/超时/待核实等，含旧pending消息 | 不投递；旧消息suppressed且未送达，无未来重试展示 | notifications/control/dispatch；test_notifications_v11 | 真实PG；接收网络仅Mock |
| N02 格式与安全 | 业务异常、嵌套结果、伪链接、敏感标记、超长中文 | Markdown字段摘要，转义/脱敏，UTF-8限长，不重复协议JSON | notification_format；test_notifications_v11 | 纯规则＋PG发送器通过；真实钉钉排版未验证 |
| C01 常用计划 | 每日、多时点、Cron步长、跨日、0/7周日、日周OR | 上海时间下一时点正确、每日兼容 | schedules；test_schedules | 最终40纯用例覆盖 |
| C02 星号交集 | */1工作日、*/2日与周一、每月1日与*/1周 | 星号开头时AND；无周末误跑 | 同上新增3例 | 主线＋独立复验通过 |
| C03 长周期/非法 | 2038/2060后继、深跨世纪闰日、2月30等 | 完整公历周期内合法后继，非法拒绝且计算有界 | 同上；独立日历414组、1000次非法探针 | 40纯用例、414组独立核对；非生产压测 |
| C04 保存/恢复/UI | Cron创建启停、旧客户端、漏跑/重启/并发及删除 | 统计/筛选、队列幂等、快照、暂停符合规则 | test_schedule_v11；schedule-v11.spec.ts | 真实PG＋Edge通过 |
| G01 Git网络 | 系统代理端口不同；URL改写/关闭TLS/自动标签配置 | 读取当前代理，实际目标严格限定官方仓库；危险环境拒绝 | github_sync.ps1；独立只读探针 | 6探针＋真实check通过；无新push |
| R01 原有全链路 | 合成脚本/参数/中文文件路径、断API/control/worker | 成功失败、队列、停止、超时、定时、补传及不重跑保持 | platform.spec.ts、usability-parameters.spec.ts | 3例真实Win11/Edge/PG通过 |
| P01 交付包 | 合成wheel/证书、带点版本名、越界/私钥输入、离线安装 | 白名单与哈希正确、完整文件名、依赖可离线安装 | test_lan_bundle/test_server_bundle；实际新venv安装 | 55例通过；实际安装pip check通过 |

Mock边界：钉钉接收使用 HTTPX MockTransport；故障注入使用合成损坏状态和本机进程；外部业务站点、真实依赖下载源、真实群消息和两台现场电脑均未代替为通过。金额/库存/业务SQL不是本轮变更，未对未知业务作测试结论。数据库无DDL，但新JSON与通知状态影响降级，见升级手册。
