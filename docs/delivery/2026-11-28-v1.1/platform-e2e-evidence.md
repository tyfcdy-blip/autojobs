# 1.1 最终平台与参数全链路回归

执行日期：2026-11-28。模式：修复与复验，沿用主任务 L3 门禁。本轮仅为现有两个 E2E 文件增加可覆盖的截图目录，测试断言、等待条件和业务代码均未改动。

## 范围与环境

- `apps/frontend/e2e/platform.spec.ts`：完整 Win11 试点；中台中断补传、control 重启和 worker 强停后不重跑。
- `apps/frontend/e2e/usability-parameters.spec.ts`：跨页筛选、详情导航、默认/单轮参数、指定中文和空格路径的真实 CSV 合并、每日计划、缺失输入路径失败。
- 现有 `LiveFixture`、真实 FastAPI/API、独立 control、Win11 worker、Edge、PostgreSQL 17.12；单 worker 串行。脚本、文件与账号全部为隔离合成数据，无真实业务执行和钉钉群发。
- 测试前确认 5173、8000、54329 无监听，并取得主线 agent 全量测试结束、机器锁释放的通知后才启动。
- 独占临时 PostgreSQL 容器仅绑定本机 54329；随机密码通过进程环境和临时配置传递，不输出秘密。使用新的临时数据卷，不接触原开发数据库卷。

## 命令与实际结果

进程环境：`AUTOJOBS_E2E_BROWSER_CHANNEL=msedge`，`AUTOJOBS_E2E_DATABASE_CONFIG` 指向本轮随机配置，`AUTOJOBS_E2E_EVIDENCE_DIR=D:/codex/autojobs/docs/delivery/2026-11-28-v1.1/screenshots/platform-regression`。

```text
pnpm --dir apps/frontend test:e2e e2e/platform.spec.ts e2e/usability-parameters.spec.ts
```

退出码 **0**，**3 passed / 0 failed / 0 skipped**，总耗时 **3.9 分钟**。

| 用例 | 结果 | 用例耗时 |
| --- | --- | --- |
| 完整 Win11：上传、环境准备/检查、成功/失败、串行队列、取消、停止、排队/运行超时、每日定时、通知记录 | 通过 | 1.8 分钟 |
| 真实故障恢复：中台中断时本地完成后补传，control 重启，worker 强停后保留待核实占用且不重跑 | 通过 | 51.6 秒 |
| 跨页筛选、默认和单轮参数、实际 CSV 产出、每日定时默认参数、缺失路径失败 | 通过 | 1.2 分钟 |

日志：[evidence/platform-e2e.log](evidence/platform-e2e.log)。其中短暂 `ECONNREFUSED` 出现在故障恢复用例主动关闭 API 的时间段（15:50:23—15:50:28），随后服务恢复并通过补传和不重跑断言。其余为终端颜色环境警告，未屏蔽日志或重试失败用例。

新截图仅写入 [screenshots/platform-regression/](screenshots/platform-regression/)，历史交付截图未覆盖。已查看参数弹窗和窄屏定时页，表单和状态可用；现有用例同时断言参数表无横向溢出、窄屏文档宽度不超视口。

## 清理与质量状态

夹具正常结束并清理本轮服务/worker/schema；核对容器归属标签后删除自有 PostgreSQL 容器及匿名卷。后续只读检查：5173/8000/54329 监听数为 **0**，本轮测试容器剩余 **0**，`platform_fixture.py` 进程剩余 **0**。证据：[evidence/platform-e2e-cleanup.json](evidence/platform-e2e-cleanup.json)。`git diff --check` 对两个改动 spec 退出码 0，仅现有换行转换提示。

本轮自动化回归通过，无新发现 P0/P1；未执行真实钉钉群送达、两台现场电脑/锁屏重启、云端生产升级。独立代码复核、全后端/agent/Vue、镜像构建由主线分别记录；人工验收、CI、人工代码评审和发布审批不由本回归替代。

Codex 自检通过不等于开发自测确认、人工代码评审、CI 验证或发布审批通过。
