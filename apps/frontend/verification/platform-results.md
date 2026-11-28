# 完整中台前端验证记录

2026-11-20，Asia/Shanghai。模式：全过程开发。跨模块任务等级 L3；本记录仅覆盖前端实施与验证，不替代完整平台最终报告。基准 `179627cfeeae6d3e405dcf7a22f06689ecebad36`，分支 `feat/m1-device-monitoring`；本轮沿用尚未提交的 M1A，无 commit/push。

## 实现与追踪

| 用例范围 | 实现 | 实际证据 | 状态 |
| --- | --- | --- | --- |
| UI01 / UI04 | TaskEditor、taskForm、TasksPage | 默认24小时/成功通知关闭/排队必填，单位转换，重复提交，时间格式去重，无版本不能开启计划 | 自动化通过 |
| UI02 | TaskDetail、api | 二进制CSRF，编码文件名，扩展名拒绝，不可变版本列表 | 自动化通过 |
| UI03 | RunsPage、RunDetail、TaskDetail | 重试幂等键保留，确认停止，等待实际回执，返回值/日志文本转义 | 自动化通过 |
| UI05 | EnvironmentReport、TaskDetail | 准备前展示解释器/依赖并确认，缺项不假定就绪，报告显示 | 自动化通过 |
| UI06 | NotificationsPage、ChannelEditor | 任意Webhook拒绝，秘密空值保留/明确清除，测试通知只提示入队 | 自动化通过 |
| UI07 | platformContracts、api、useAction、原usePolling | 非法响应拒绝，401/CSRF既有回归，安全错误码，提交互斥及卸载取消 | 自动化通过 |
| UI08 | 全前端 | 类型、Vitest、构建；六页面桌面与窄屏、任务表单和配对键盘交互 | 自动化通过 |

## 本模块实际执行

Windows 11；现有锁定 Node/pnpm/Vue/TypeScript/Vite；浏览器脚本使用现有 Microsoft Edge。所有HTTP响应均为可识别的合成测试边界，未替代数据库/执行端。测试不发送真实钉钉消息。

| 仓库根目录命令 | 退出码 | 结果 |
| --- | --- | --- |
| `pnpm --dir apps/frontend typecheck` | 0 | Vue/TypeScript通过 |
| `pnpm --dir apps/frontend test` | 0 | 5文件，51通过，0失败，0跳过（含原26项回归） |
| `pnpm --dir apps/frontend build` | 0 | 55模块构建成功 |
| `node apps/frontend/scripts/verify-browser.mjs` | 0 | 1440×1000 / 390×844 六页面、表单、弹窗；无console错误/页面横向溢出 |
| `git diff --check -- apps/frontend` | 0 | 已跟踪文件差异检查通过；新增文件还由构建/类型验证 |

截图与结构化浏览器结果保留于本目录。已人工视觉方式检查工具展示的 desktop-tasks.png 和 narrow-notifications.png；此处是 Codex 图像审视，不是用户人工验收。主线真实端到端截图/结果由 `docs/delivery/2026-11-20-platform-completion/` 统一记录。

## 修复与边界

- 初次类型检查发现模板回调对可选task的收窄不保持，改为可选访问后复验通过。
- 新建任务没有脚本版本时后端拒绝开启定时；前端同步禁用开关并说明先上传，组件与真实浏览器校验覆盖。
- 分钟/小时输入的最小时限不使用舍入小数，允许精确的1秒边界；后端统一仍以秒校验。
- 首次浏览器脚本因机器人标题包含状态标签导致exact选择器超时；改为标题角色匹配并重跑通过，不降低页面断言。
- 任务增加可读电脑名；通知历史中的stopped/cancelled/reconciling均显示中文。新增接口只识别白名单错误码，不回显原始错误正文。

本模块已完成开发、计划/用例、自动化执行。真实Win11全链路由主线执行；外部钉钉真实送达、真实业务数据效果、用户最终验收、CI、人工代码评审与发布审批均不能由此记录推定。主agent对真实截图进行了独立视觉检查，完整代码独立复核以主线报告为准。

Codex 自检通过不等于开发自测确认、人工代码评审、CI 验证或发布审批通过。
