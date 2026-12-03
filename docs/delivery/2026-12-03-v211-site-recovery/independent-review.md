# 共享站点基线修复：独立审查

模式：独立审查，只读实现。基准`776228c`，本轮L3，用户已明确选择保留当前共享Nginx配置。未修改应用、配置、数据库或真实账号，未提交/推送。

## 当前结论

**列明范围独立复核有条件通过，未发现未关闭P0/P1。** 源码、343项专项测试、正式r3工件及真实隔离升级/恢复演练原始证据已核对；仍存在下文明确的生产、人工评审及CI未验证项，不能以AI复核替代发布审批。

## 实际独立执行

```powershell
$env:PYTHONUTF8='1'
uv run --project apps/backend --frozen pytest tests/integration/test_upgrade_site.py tests/integration/test_shared_site_orchestration.py tests/integration/test_upgrade_server.py tests/integration/test_upgrade_probe.py tests/integration/test_upgrade_nginx.py tests/integration/test_upgrade_migration.py tests/integration/test_server_bundle.py tests/integration/test_install_nginx.py -q --junitxml=docs/delivery/2026-12-03-v211-site-recovery/independent-tests.xml
```

退出0：**343通过，0失败、0跳过，9.68秒**。原始回执`independent-tests.xml`。先前6组285例、7组298例不重复累加；最终增加原Nginx图解析回归共8组。`git -c core.safecrlf=false diff --check`退出0。Windows环境下新site测试隔离POSIX权限边界；本次独立执行不能证明Linux700/600权限已验证，真实Linux和Docker演练由对应证据另行核对。

额外只读独立核对`data/tmp/shared-site-linux-unit/receipt.json`及`linux-unit.xml`：31例、0失败/错误/跳过，退出0，XML摘要和两份当前源码摘要全部一致。该真实Linux执行由另一agent发起，本审查核验证据但不重复累计为新用例。

## 正式r3工件核验

独立Python标准库遍历目录和tar、实际Docker image inspect及操作文档检查全部退出0，结果`package-audit.json`：

- `AutoJobs-Upgrade-2.1.1-20261203-r3.tar.gz`，64,141,483字节，SHA256 `33c4bca0b01033ddb33afbfb4d59b28ea51d23069e3276a14f8f45d35e24ea30`。
- 41个负载加manifest共42文件逐项长度/摘要一致，路径无逃逸、类型普通、权限644/755、时间戳正确；外层checksum为精确LF格式。
- 来源干净提交`804a71ec352e5712746c702a6e2cb1619d5c35b8`。新增upgrade_site.py及本次编排/代理代码、UPGRADE.md与工作区维护源逐字节一致；全部13项登记资料与catalog摘要/长度一致。
- r3与已验证r2使用同一不可变镜像`sha256:bd91f78d7425c528abd3ce0a4e5c60434398b94217563a26d086d73fe5078d7e`，平台linux/amd64。13项运行配置与旧2.1.0一致，无额外运行标签。
- 文档保留用户已确认的字面量站点摘要`807d5d6cf4b59353942803f11d96c8577b0ff0d7e0c362b54a63fb10d6066e10`，check/apply显式传参；没有将动态算出的任意新SHA当作批准。原安装目录、独立新包目录及status无批准参数的调用正确。
- 负载路径允许列表及文本标记检查未发现完整API令牌、私钥或真实安装配置/升级状态。标记扫描不声称穷尽全部秘密类型，工件来源与显式文件集是主要保护。

## 已复核实现

- 默认`check`仍先验证旧完成记录并拒绝站点漂移；显式摘要仅在用户选择后承接精确当前site，其余保护项、原镜像/运行约束与数据库身份检查不移除。
- `build_site_context`核对原journal字节、安装归属、旧manifest/备份/片段恢复材料、原首页、全部其它配置与完整Nginx图。配置正文仅在受限、断网、只读临时容器内解析；Docker失败原始响应不输出。临时资源按不可变镜像与UUID标签确认归属才清理。
- `accepted_previous`只生成内存副本，调整site的两处期望，不重写初装状态或历史journal。新事务批准回执绑定当前站点私密备份、候选manifest及原历史字节。
- 在途检查绑定site和完整`nginx -T`图；已完成/恢复态仍核验不可变材料，避免长期锁住其他项目后续include文件内容。主site原保护仍保留。
- 批准路径限制0005同结构及代理片段不变。proxy apply/restore只有在原材料/现场均匹配且before==after时才返回，不写片段、不做Nginx检查/重载；有真实变更的旧路径和失败恢复仍保留。
- 新批准前未完成阶段拒绝；带批准记录的recovered重试要求同包，沿用批准材料并重新冻结/备份。resume/恢复仍禁止数据库旧备份覆盖或无条件降级。
- 在冻结前、候选替换前、开放API前及开启control前后检查批准材料，异常保持原阻断与恢复边界。

## 最终真实演练的独立证据复核

在演练完成后独立执行Python标准库核对及Docker UUID标签查询，退出0：公开`rehearsal-summary.json`与私有原始`data/tmp/v211-site-rehearsal-r1/results.json`完全相同，passed/cleanup均true、cleanup_failures为空，11项shared_site断言全部true。harness与候选manifest摘要与实际文件匹配；备份元数据全部true；容器、网络及卷按该UUID标签查无遗留。没有将本次读取核对计为另一轮完整演练。

检查`rehearsal-report.md`与`rehearsal-fault-recovery.json`：实际从旧安装经已发布版本建立真实2.1.0，新增/重排已发布include并增加未reload的pending include；新包默认拒绝、错pin拒绝、批准不能放宽.env保护。批准后的开放前create故障使apply按预期exit1并恢复原程序；随后同包无flag check/apply成功，repeat/status/check均exit0。

原journal原始字节、当前站点/所有include、worker PID、pending路由仍404、原凭据/任务/定时/通知以及其它共享服务保持由真实断言核验。新旧会话/设备/API/MCP凭据可用，真实备份恢复到独立库及ACL/数据库元数据比较通过。源码单测覆盖的额外TOCTOU/回执污染场景没有被冒称为逐一真实进程故障注入。

## 尚未验证的边界

- 实际生产更新、真实业务/Windows执行电脑及钉钉送达未执行。
- 生产Compose2.27.1与夹具2.29.1的现场差异、CI、人工代码专项评审与用户最终验收未验证。
- 同版未来固定文档资产内容变化的来源仍存在原有安全拒绝边界，本修复仅解决用户已确认的共享site漂移，不扩大为任意资源覆盖。
- 用户批准处理方向不等同于人工代码评审或生产验收。下一门禁为主线最终Git/工件交付及用户维护窗口现场预检/更新/验收。

## 复核疑点：预检后代理计划是否可能变成需要重载

主线提出疑点：check中的no-op检查之后，apply会再次生成计划；是否存在模板并行变化，使第二次计划改成有变更并先触发reload。只读代码推导及真实文件实验后，**没有发现当前实现中的可达P1**，未因此修改产品或重打r3包。

当前首计划before==after，意味着原片段与规范化后的完整rendered模板相等，含唯一MCP_LOCATION。第二次模板若改变，则完整rendered不能匹配原片段；其legacy分支会移除唯一MCP块，不再包含该标记，不能匹配仍含标记的原片段，因此plan_proxy会先拒绝。片段本身变化也会被原摘要及接纳上下文拒绝。

独立复用`proxy_files`真实普通文件，建立完整片段的首次no-op，再分别修改超时、添加注释、移动/移除/复制MCP块：5例第二次计划均拒绝，片段原字节未动；CRLF等价变更仍返回原字节no-op；修改片段本身被拒绝。7项结果在`review-plan-boundary.json`，命令最终退出0。本实验未Mock计划算法或材料核对。

审查命令最初误用Bash here-doc于PowerShell而解析失败，随后临时目录未canonical导致路径归属保护拒绝；改为PowerShell here-string并resolve临时路径后复验全部通过，未改产品。上述是审查命令/夹具修正，不计为产品通过或失败用例。

P3维护建议：未来若扩大plan_proxy可接受模板结构，应同步加入紧邻副作用的统一审批no-op不变量及计划变化回归。当前结构已阻断该路径，此建议不阻断本轮已验证版本。

**Codex独立复核不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
