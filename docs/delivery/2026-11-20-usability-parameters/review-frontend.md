# 前端独立复核

日期：2026-11-20。模式：独立审查。主任务等级 L3；本复核范围为 Vue 交互与参数边界。复核者未参与这些组件的实现，未修改被审产品代码或测试，未启动 API、执行端或浏览器 E2E，不占用主线端口和 Windows 互斥锁。

## 范围与追踪

分支 `feat/m1-device-monitoring`，主任务基准 `179627cfeeae6d3e405dcf7a22f06689ecebad36`。工作区前端大部分为已有未追踪文件，因此不能仅凭 `git diff` 判定本轮差异；按计划、责任范围和实际实现逐文件核查。

| 需求 | 实现范围 | 证据 |
| --- | --- | --- |
| U01 层级与返回 | TasksPage、TaskDetail、RunsPage、RunDetail、DeviceDashboard、NotificationsPage、useDetailNavigation | 组件验证列表与详情替换、页签、返回保留页码/筛选/滚动、任务内运行返回链；独立检查原轮询卸载清理 |
| U02 快速查看定时 | TaskOverview、App、TasksPage、taskForm、api | 统计按钮直接进入 enabled，服务端 schedule 查询，configured/enabled/paused 三态、跨筛选重置页码、直接编辑/启停；检查定时列表截图 |
| U03/U04 参数 | parameters、ParameterEditor、TaskEditor、ParameterSummary、platformContracts、TaskDetail | 七种类型、默认值副本、明确单轮覆盖、实际参数展示、旧响应字段缺省为空、无参数快捷运行；严格边界测试 |
| U05 旧端提示 | api 固定错误码映射 | AGENT_UPGRADE_REQUIRED 有明确升级提示；不回显服务端未经信任的诊断 |
| U08 重试与异常 | TaskDetail、useAction、usePolling | 相同参数回执丢失重试保留请求键；提交期间防重复；源切换取消旧读取，卸载清理；401 和非法响应由原封装处理 |
| U10 UI 与集成覆盖 | usability-components、parameters、platform-components、usability-parameters.spec.ts | 已独立执行组件测试；只读核查 E2E，真实浏览器执行由主线负责 |

## 独立执行

环境：本机 Windows 11，现有 Node/pnpm/Vue/TypeScript 锁定依赖，不安装新依赖。

1. 在 `apps/frontend` 执行 `pnpm typecheck`：退出 0。
2. 同目录执行 `pnpm test`：首轮退出 0，7 个测试文件、85 通过、0 失败、0 跳过；补充交错/重试修复后独立再次执行 `pnpm typecheck` 与 `pnpm test`，均退出 0，最终 8 个测试文件、91 通过、0 失败、0 跳过，1.21 秒。涵盖原会话、设备、任务、通知与本轮导航/参数回归。测试使用模拟 fetch 隔离 HTTP，不冒充真实 API 或 Windows 业务执行。
3. 用 Node 原生 TypeScript 模块加载实际 `parameters.ts`，同一 34 组 Windows 路径分别交给前端 `validateParameters` 和 Python `TaskParameter/validate_parameters`：退出 0，34 组接受/拒绝结果一致。覆盖盘符根、正斜杠、UNC 共享根与子路径、设备名、ADS、控制字符、歧义段和相对路径。首次探针未指定 Python 子进程文本编码，Windows 默认 GBK 无法解码 Node UTF-8 诊断，退出 1；补充 `encoding='utf-8'` 后通过，未改产品代码。
4. 在 `apps/frontend` 执行 `pnpm build`：首轮退出 0；最终交错/重试修复后独立复建退出 0，61 模块，生成 `index-1YAk8xQk.css` 与 `index-AR3eH3cl.js`。最终构建已包含弹窗选择器及交错/重试修复。

已核查 `scheduled-tasks.png`：定时入口、状态筛选、每日时间、下一次计划、执行电脑和快捷操作同屏可见，不再在表格底部追加详情。E2E 代码确实创建超过一页的任务，并验证目标任务在定时筛选中出现、返回保留第二页；也验证本轮输出文件与定时默认输出不同、缺路径失败。

## 问题与验证边界

- 本次独立检查未确认新的 P0/P1。
- F01 / P2，已关闭：主线视觉检查发现 `.wide-modal` 被后导入的基础 `.modal` 同权重规则覆盖，参数弹窗只有 540px。原作者改为 `.modal.wide-modal`，宽度 860px；移动端只提高对应 padding 选择器权重，保留原 `max-width/max-height` 约束。已独立核对 CSS 导入顺序和特异性，并查看 18:14:35 更新的 `parameter-editor.png`：860px 弹窗、参数各列完整，没有原来的右侧截断。浏览器宽度大于 800px、桌面表格不横滚的自动断言由主线执行，未将其冒充本人的浏览器运行。
- F02 / P2，已关闭：快捷启停成功后只调用 `refresh()`，而已有轮询进行时 `usePolling.refresh()` 会直接返回；迟到 GET 可能暂时恢复旧启停显示。本次局部修复后，TasksPage 保存/启停/子项变更通过 `refreshKey` 触发原轮询源失效、取消旧请求并重新向服务器计算筛选和总数；TaskDetail 确认 PUT 回包先 `replace()` 取消旧请求，再展示已确认配置及刷新；上传时旧版本和旧环境整体失效。没有改动公共 usePolling 的行为。独立读码及 91 项复验包含固定交错：旧 GET 故意忽略 abort 并迟到，也不能回退新状态；刷新失败不复活旧页；编辑、上传同样覆盖。
- F03 / P2，已关闭：无参立即运行省略 parameters，回执丢失后改从参数弹窗发送显式 []，原实现因有效参数签名相同会复用键，但服务端将两种原始覆盖模式视为不同请求，产生冲突。修复保留首次发送的原始 override；有效值相同的重试既复用键，也复用省略/显式模式，不因换入口额外创建任务。独立检查 `attemptedOverride` 和新增测试，断言两次 payload 完全相同、parameters 仍省略、模拟服务端只创建一次；通过。该 HTTP 模拟只验证浏览器请求语义，不冒充真实服务端执行。
- 浏览器“编辑定时”及默认参数编辑的保存覆盖建议已由主线采纳；已只读核对更新后的 E2E 含保存及回读。实际 E2E 运行状态以主线报告为准。
- 34 组路径一致性是有限样本，不能推出全部 Windows 路径和所有数值字节边界完全等价。真实 Win10、企业共享盘权限、浏览器键盘/读屏全流程、人工最终验收、CI 与发布审批不在本次执行证据中。

最终前端独立 AI 复核结论：有条件通过。上述 F01–F03 已关闭，本复核范围无未关闭 P0/P1/P2；真实浏览器最后一轮回归由主线汇总，Win10 和人工验收仍未验证。未改被审产品代码、未提交 Git、未执行部署。独立 AI 复核不等于开发自测确认、人工代码评审、CI 验证或发布审批通过。
