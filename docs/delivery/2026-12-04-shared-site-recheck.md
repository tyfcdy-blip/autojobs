# 共享Nginx保护范围复验与r3交付

## 一、任务闭环

2026-12-04，用户确认升级器应重点保护AutoJobs自有配置。模式：独立审查（不改实现）；L3影响范围，涉及共享站点承接及升级恢复。只读开工发现当前仓库已由`804a71e`实现并由`5e9cf41`完成交付，工作区干净；本轮复用并核验既有实现，没有重复改造或修改历史记录。

- 自有环境、Compose、设备/账号/任务数据、代理片段、镜像、首页及恢复材料仍按原规则保护。
- 已完成2.1.0现场可用`--accept-site-sha256`承接已核验的当前共享站点；绑定精确摘要和新事务，不手改旧journal或初装状态。
- 承接路径限同schema、相同自有片段：不写共享站点，不写片段，不重载Nginx；共享配置图在事务内仍检查并发漂移。
- 生产已提供的站点摘要为`807d5d6cf4b59353942803f11d96c8577b0ff0d7e0c362b54a63fb10d6066e10`，不动态计算后自动放行其它版本。

实现与完整原测试记录见`2026-12-03-v211-site-recovery/`；本轮没有改码或重建包。交付现有r3，不再使用r2执行本次共享站点承接。

## 二、实际测试证据

从仓库根执行，退出0：

```text
uv run --project apps/backend --frozen pytest tests/integration/test_upgrade_server.py tests/integration/test_upgrade_probe.py tests/integration/test_upgrade_nginx.py tests/integration/test_upgrade_migration.py tests/integration/test_server_bundle.py tests/integration/test_upgrade_site.py tests/integration/test_shared_site_orchestration.py tests/integration/test_install_nginx.py -q
```

实际343通过、0失败、0跳过，14.28秒。环境为当前Windows项目锁定Python依赖。这是本轮实际复验，不重复计入此前演练用例。

主线另用Python标准库逐个核验r3 tar安全路径/普通文件类型、41负载+manifest共42文件的清单集合、长度与SHA，外层LF校验文件一致；三份升级实现与当前源码逐字节一致。归档64,141,483字节，SHA256为`33c4bca0b01033ddb33afbfb4d59b28ea51d23069e3276a14f8f45d35e24ea30`。

已有真实演练的11项shared_site结果及passed/cleanup全部为true，harness和候选manifest摘要与本轮实际文件匹配，确认其测试的是现有r3。此项为对既有原始证据的复核，未谎称本轮重新执行整条Docker演练。既有故障恢复、worker PID保持、pending路由未被顺带发布、备份恢复证据及独立审查继续适用。

GitHub只读检查实际退出0，官方`codex/v2.1.1`在本轮开工时与本地`5e9cf411ff1ce45d0b59f5acc4220fa0ecb87a2d`一致。本复验记录独立提交推送，应用与发行包不变。

## 三、问题与边界

当前没有发现未关闭P0/P1。共享站点采用精确已核验版本，不代表忽略任意外部变更；事务中配置再变化会停止。旧r2没有这一承接入口，必须上传r3独立解压，保留原安装和历史升级目录。

本轮没有访问生产配置或数据库，没有执行服务器更新，也没有更改本地验收账号/数据。实际现场是否仍为提供的摘要由新包预检核对。生产业务/执行端、钉钉、CI和人工验收未验证；原未来同名文档资产冲突限制不在此次范围。

## 四、质量状态

| 项目 | 状态 |
| --- | --- |
| Codex开发完成 | 既有r3已实现，本轮不改码 |
| 测试计划/用例 | 沿用原L3矩阵，按本轮目标复核 |
| 自动化执行 | 343例复验及归档核验通过 |
| 人工验证 | 未执行 |
| 剩余未验证 | 生产实际更新/业务验收、CI、人审 |
| 独立复核 | 既有独立审查通过，本轮主线再次核对源码/工件与证据 |
| CI | 未验证 |
| 开发最终确认 | 待用户现场验收 |
| 人工代码评审 | 未执行 |
| 允许发布 | 用户已确认处理方向并授权原更新包/GitHub交付；不等于生产已更新 |

AI自检有条件通过。下一门禁：依照`docs/runbooks/v2.1.1-shared-site-recovery.md`进行服务器预检/更新/status，保留现场脱敏回执。

Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。
