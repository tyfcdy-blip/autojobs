# 2.1.1 r2 更新包独立复核

模式：独立审查，只读实现与发行负载，不提交、推送或连接生产。此次复验对象为`AutoJobs-Upgrade-2.1.1-20261203-r2`，来源`0b8818d51693e237be23164c16a34c9adb7c33c4`，manifest标记工作区干净。r1旧记录单独留存，**r1不能交付**。

## 发现与修复复验

**P1：r1发行镜像额外OCI version标签与旧2.1.0运行元数据不一致，被升级保护阻断。** 根agent的真实隔离演练发现该问题并安全恢复。此前独立审查只验证平台、镜像ID、Dockerfile和工件摘要，未比较实际镜像Config，覆盖不足，先前r1报告不能作为最终放行证据。

r2按相同Dockerfile、相同锁定依赖重新构建，移除构建命令额外标签，不修改升级器或降低配置保护。独立通过`docker image inspect`比较`autojobs-server:2.1.0-20261202`与r2的实际Config：Env、Labels、Cmd、User、WorkingDir、Entrypoint、ExposedPorts、Volumes、Healthcheck、StopSignal、ArgsEscaped、OnBuild、Shell全部一致；Labels均为空或不存在。新旧镜像ID合理不同。**该构建元数据缺陷在r2静态复验已修复，完整真实升级仍须以新演练结果确认。**

初次r2审计命令以`Config['Labels']`访问不存在字段而退出1；按Docker JSON合法缺省语义改用`.get()`，完整审计重跑退出0。未修改正式负载。

## 实际证据

- 已执行的升级/发行专项测试：240通过、0失败、0跳过、退出0；`review-tests.xml`。由于升级器实现未变，此次不重复计数。命令：

  ```powershell
  $env:PYTHONUTF8='1'
  uv run --project apps/backend --frozen pytest tests/integration/test_upgrade_server.py tests/integration/test_upgrade_probe.py tests/integration/test_upgrade_nginx.py tests/integration/test_upgrade_migration.py tests/integration/test_server_bundle.py -q --junitxml=docs/delivery/2026-12-03-v211-release/review-tests.xml
  ```

- Python标准库独立遍历r2目录与tar，核验40个负载及manifest共41文件，集合/长度/SHA256全部一致；拒绝绝对路径、`..`、重复成员、符号/硬链接和异常时间戳，外层checksum精确LF格式，退出0。
- 归档64,136,009字节，SHA256为`f3c738b193bf3f20a150c8dd29f02b51d7b8cde763a5575b52626c29a5c13d22`。
- 镜像`autojobs-server:2.1.1-20261203-r2`，ID`sha256:bd91f78d7425c528abd3ce0a4e5c60434398b94217563a26d086d73fe5078d7e`，linux/amd64，实际与manifest一致。
- 13个内部资料工件的catalog大小/摘要一致，3个品牌PNG、Marked18.4.0许可页、`/autojobs/`favicon前缀一致。文本负载没有完整API令牌或本地测试密码标记；仅包含环境示例，无真实安装配置或升级恢复材料。标记扫描不是穷尽性秘密检测，显式工件来源与允许列表是主要保护。
- 结构化结果：`package-independent-audit.json`，含实际运行元数据比较每字段结果。r1原始证据留在`independent-review-r1.md`、`package-independent-audit-r1.json`及`rejected-r1-artifacts.json`。

## 升级边界复核

0005采用同schema路径，冻结及验证阶段完整比较表/原列、序列、设置、环境，不迁移；0004才执行固定0005迁移，未知schema阻断。Compose仅允许应用镜像改变，保留原运行配置。冻结后备份本应用库与配置，不重建共享PostgreSQL/Nginx和其他项目。不重建账号、配对或密钥。

迁移开始后不自动退旧程序；新版开放后出现新写入则阻断无条件恢复。原托管代理与共享站点按摘要检查，配置校验后才热加载。服务器使用独立r2目录、原最早安装目录的`--installed-dir`、check→apply→status；不运行install，不覆盖现库，不删除历史升级状态。

服务器管理员外层传输checksum与文档中心用户免手工校验的Skill下载属于不同范围，无冲突。

明确适用边界：本轮真实演练以2.1.0来源为目标，原版本没有新文档中心目录。`prepare_assets`会拒绝同名不同内容静态文件，防止覆盖未知资产；未来若服务器已安装某版文档中心，再用固定`documents/*.md`文件名发布内容变化，可能被该安全门禁阻断。该行为不能绕过或自动覆盖，本包不声称验证了这类来源；后续需单独设计受保护的文档资产版本更新。本轮不修改升级器。

## 结论与未验证项

### r2真实隔离演练的独立证据复核

演练完成后再次只读复核，退出0：`rehearsal-summary.json`与私有原始`data/tmp/v211-release-rehearsal-r4/results.json`解析后完全相同，passed/cleanup均true、cleanup_failures为空，8项`v211_*`结果全部true。公开invocation中的harness和r2候选manifest摘要与实际文件SHA256一致；备份metadata的acl/database/database_comment全部true。以本轮UUID标签独立查询Docker容器、网络和卷，均无遗留。

核对`rehearsal-report.md`的完整命令与失败轨迹：全新隔离环境从原安装经各已发布基线到2.1.0再更新r2，候选0005同schema无迁移；原账号/会话/设备、任务完整配置、渠道、MCP/API授权保留，旧API/MCP凭据真实HTTPS可用；资料与品牌/前缀、重复apply、真实备份恢复到隔离库及共享服务不重启均由真实断言完成。r1失败后恢复原2.1.0的诊断保留，r2没有降低保护规则。

**r1构建标签P1经r2静态修复及真实完整演练复验关闭；本轮列明范围独立复核通过，未发现未关闭P0/P1。** 固定文档同名更新的未来来源限制继续保留。生产SSH/升级、真实业务及钉钉、CI、人工验收与人审均未执行；实际生产是否更新仍需现场回执，Git推送结果由主线独立记录。

**Codex复核通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
