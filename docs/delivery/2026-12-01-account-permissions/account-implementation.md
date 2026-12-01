# 账号与令牌后端工作包记录

模式：全过程开发；L3（账号权限、凭据撤销、历史归属迁移与并发）。基准为主线 `codex/v2.0` 未提交实现，不访问生产或本地public试用库，不提交/推送。

## 任务闭环

- 新增账号列表、创建、角色/启停修改、重置密码API，默认新建普通成员；原`admin-create`兼容，新增`account-create --role`交互CLI。
- 已有账号迁移为`admin`和启用状态。会话实时检查账号可用性，返回真实角色；账号变化事务撤销对应全部会话和MCP令牌，保留任务和定时。
- `operator`固定本人范围，`admin`固定全平台且仅管理员签发；`readonly`默认本人，管理员可选全平台。令牌列表/撤销普通成员仅本人，平台管理员可管理全部。
- 所有鉴权按用户→令牌顺序持有共享锁至业务事务结束；账号变更使用事务级管理锁串行化并重新验证原会话。双管理员互停最多一个成功，不允许自停用/自降权，保持至少一个可用管理员。
- `0004_account_ownership`只增加账号状态/角色、令牌范围、任务创建人字段。旧任务仅匹配`task_saved`时间精确等于创建时间、且唯一账号时补归属；缺失/冲突保持NULL。旧任务配置、设备、定时和通知数据不改。
- 降级到旧无隔离版本前，如存在普通/停用账号或仍有效令牌则阻断。授权范围收窄与新增归属不可当作无损应用回退；生产应另做备份恢复方案。

资源过滤及所有权实际校验由并行资源工作包实现，前端由UI工作包实现。本记录不代替主线整合结果。

## 测试证据

测试环境：Windows、本机独占PostgreSQL `autojobs_test`，连接只经忽略文件注入子进程，测试使用随机schema。没有真实密钥、真实通知投递或本地试用库写入。

```text
uv run --project apps/backend --frozen pytest apps/backend/tests/test_account_management.py apps/backend/tests/test_account_migration.py apps/backend/tests/test_mcp_tokens.py apps/backend/tests/test_auth.py apps/backend/tests/test_cli.py -q --tb=short --junitxml=docs/delivery/2026-12-01-account-permissions/account-tests.xml
uv run --project apps/backend --frozen mypy --config-file apps/backend/pyproject.toml apps/backend/src
```

首次组合53项通过、0失败、0跳过，19.14秒，退出0；最后补充账号接口白名单拒绝两例后，最终55项通过、0失败、0跳过，20.78秒，退出0，见`account-tests.xml`。MyPy42源码文件通过、退出0；本工作包全部源码和测试Ruff通过、退出0。

覆盖：新增/重复/非法/分页/密码脱敏；member读取及修改账号拒绝；CSRF；self角色保护；禁用/角色修改/重置密码使旧会话和令牌失效；重新启用不复活旧令牌；个人令牌互相不可见/撤销；平台只读不能写；两个管理员并发互停及等待旧授权事务；历史迁移原列和sequence保持、创建人缺失/冲突、token范围、降级阻断。

历史首次失败为测试假设“相同created_at按创建顺序排序”，实际API稳定按created_at/id排序；已改测试按全页真实顺序核对分页，未修改API或降低分页完整性断言。该轮未发现其他P0/P1；随后独立审查发现的P1及修复见下节。

## 独立审查发现的会话竞态修复

审查后另确认P1：密码重置先持有User排他锁时，旧Cookie的`User JOIN LoginSession FOR SHARE OF users`查询可能以旧快照开始并等待；重置提交后PostgreSQL只重新检查User行，旧LoginSession快照仍满足未撤销，从而放行这一个等待请求。原有“业务已鉴权→账号停用等待”测试方向相反，不能覆盖此时序。独立审查实际复现为等待请求被放行、随后新请求401；不能把首次55项通过当作没有此缺陷。

修复只改`services/auth.py`：保留User共享锁和`populate_existing`，取得锁后增加新SQL查询，重验相同token、相同user_id、未撤销及有效期。账号管理初步依赖`lock=False`仍不预持锁，进入独占管理事务后再次完整鉴权，原避免双管理员互改死锁机制保留。普通鉴权增加1次SQL，资源工作包通过任务分页JOIN设备名称抵消；查询预算不放宽。

新增真实API并发回归`test_account_change_already_holds_lock_rejects_waiting_old_cookie`，覆盖password和role两种操作：在会话撤销UPDATE前暂停真实账号变更，此时User已锁定并写入新数据；等待旧Cookie的共享锁查询确实发出且阻塞后允许提交，断言等待请求与新请求均401。原反方向并发用例保留。

```text
uv run --project apps/backend --frozen pytest apps/backend/tests/test_account_management.py -q --tb=short --junitxml=docs/delivery/2026-12-01-account-permissions/account-concurrency-fix.xml
uv run --project apps/backend --frozen ruff check apps/backend/src/autojobs/services/auth.py apps/backend/tests/test_account_management.py
uv run --project apps/backend --frozen mypy --config-file apps/backend/pyproject.toml apps/backend/src
```

结果：17通过、0失败、0跳过，9.56秒；Ruff和MyPy42源码文件通过，全部退出0。实现和针对性复验完成，最终P1关闭以主线整版回归及独立复验记录为准。

## 风险与质量

业务代码完成，测试计划主线统一维护，自动化已执行；人工验证、独立安全复核、整合UI、CI、生产迁移恢复由主线继续，本文不推测通过。账号停用或令牌撤销不停止已提交的任务，也不暂停已有定时；此行为需要用户界面明确说明。

本包自检通过不等同于整体发布通过。Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。
