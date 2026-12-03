# 共享站点基线修复：独立审查

模式：独立审查，只读实现。基准`776228c`，本轮L3，用户已明确选择保留当前共享Nginx配置。未修改应用、配置、数据库或真实账号，未提交/推送。

## 当前结论

已复核的源码及专项测试范围暂未发现可确认的P0/P1。**待主线编排测试、最终候选包核验及真实隔离升级/恢复演练整合后再给出最终结论**，不能将本记录初步静态检查当作允许生产升级。

## 实际独立执行

```powershell
$env:PYTHONUTF8='1'
uv run --project apps/backend --frozen pytest tests/integration/test_upgrade_site.py tests/integration/test_shared_site_orchestration.py tests/integration/test_upgrade_server.py tests/integration/test_upgrade_probe.py tests/integration/test_upgrade_nginx.py tests/integration/test_upgrade_migration.py tests/integration/test_server_bundle.py -q --junitxml=docs/delivery/2026-12-03-v211-site-recovery/independent-tests.xml
```

退出0：**298通过，0失败、0跳过，6.48秒**。原始回执`independent-tests.xml`。先前未纳入新编排文件的6组为285通过，不重复累加。`git -c core.safecrlf=false diff --check`退出0。Windows环境下新site测试隔离POSIX权限边界；本次独立执行不能证明Linux700/600权限已验证，真实Linux和Docker演练由对应证据另行核对。

## 已复核实现

- 默认`check`仍先验证旧完成记录并拒绝站点漂移；显式摘要仅在用户选择后承接精确当前site，其余保护项、原镜像/运行约束与数据库身份检查不移除。
- `build_site_context`核对原journal字节、安装归属、旧manifest/备份/片段恢复材料、原首页、全部其它配置与完整Nginx图。配置正文仅在受限、断网、只读临时容器内解析；Docker失败原始响应不输出。临时资源按不可变镜像与UUID标签确认归属才清理。
- `accepted_previous`只生成内存副本，调整site的两处期望，不重写初装状态或历史journal。新事务批准回执绑定当前站点私密备份、候选manifest及原历史字节。
- 在途检查绑定site和完整`nginx -T`图；已完成/恢复态仍核验不可变材料，避免长期锁住其他项目后续include文件内容。主site原保护仍保留。
- 批准路径限制0005同结构及代理片段不变。proxy apply/restore只有在原材料/现场均匹配且before==after时才返回，不写片段、不做Nginx检查/重载；有真实变更的旧路径和失败恢复仍保留。
- 新批准前未完成阶段拒绝；带批准记录的recovered重试要求同包，沿用批准材料并重新冻结/备份。resume/恢复仍禁止数据库旧备份覆盖或无条件降级。
- 在冻结前、候选替换前、开放API前及开启control前后检查批准材料，异常保持原阻断与恢复边界。

## 仍待验证

- 新编排专属单测已覆盖默认拒绝/状态副本不改历史、拒绝更改代理/0004/活动轮次、探针后图变化、恢复同包/不同包限制及阶段性配置图保护。原previous.json字节保存、真实故障恢复和调用顺序仍需完整演练确认。
- 真实共享站点include新增/重排、pending未重载路由、worker PID不变、原会话/令牌/任务/定时/通知保持、故障恢复再重试、独立库备份恢复。
- 最终r3归档与manifest/源提交一致；新增helper完整进入离线包；旧接口及后续基线承接。
- 实际生产、真实业务/执行电脑、钉钉、CI及人工代码评审未执行。用户批准处理方向不等同于人工代码评审或生产验收。

**Codex独立复核不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
