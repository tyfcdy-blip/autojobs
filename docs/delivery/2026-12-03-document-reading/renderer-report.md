# 安全文档正文组件交付记录

日期：2026-12-03。基准：主线提供 `14016de`。模式：全过程开发；按主线 L2 工作包完成正文组件与单元验证，整体集成与发布结论由主线汇总。

## 范围与接口

- 仅修改 `apps/frontend/package.json`、`apps/frontend/pnpm-lock.yaml`；新增 `src/components/DocumentReader.vue`、`src/markdownDocument.ts`、`tests/document-reader.test.ts` 和本报告。
- `DocumentReader` 接收 `source: string`、`filename: string`、`hideTitle?: boolean`，通过 `outline` 事件输出 `{id,text,level}[]`。父容器依据标题 ID 定位，不由正文操作全局滚动。
- `.md` 以 GFM tokens 渲染标题、段落、表格、嵌套列表、引用、代码与行内语义；其他文件以纯文本代码面板展示。`hideTitle` 仅去掉开头第一个一级标题，后续一级标题保留。
- ID 由标题文本与确定性去重后缀生成，前缀 `document-heading-`，仅包含字母、数字和连字符。表格与代码可横向滚动。样式限定组件作用域。
- 每个代码面板单独复制、显示成功/失败/等待状态；复制过程中禁止重复操作，文档切换后忽略旧复制请求结果。纯文本复制保留原始换行、缩进及实体。
- 加载、错误重试、二级页签、阅读布局、整页复制和右侧目录由主线负责，未修改其文件。

## 安全边界与第三方来源

新增依赖仅 `marked@18.4.0`，精确锁定；来源 npm `marked`，仓库 https://github.com/markedjs/marked ，许可证 MIT（实际核对安装包 `package.json` 和 `LICENSE`）。未升级其他依赖。

官方 https://marked.js.org/using_advanced 明确 GFM 选项，同时说明已移除内建 sanitize。组件只调用 `marked.lexer(..., {gfm: true})`，不使用其 HTML parser/renderer 输出；Vue VNode 创建固定语义元素，未知 token 与 HTML token 均为文本节点，无 `v-html`、`innerHTML` 或外部 HTML 插入路径。

链接仅允许显式 `http://`、`https://`，拒绝空白、控制符、反斜线、相对/协议相对地址、非 HTTP 协议及带认证信息 URL；允许的外链使用 `target=_blank`、`rel=noopener noreferrer`。文档图片仅展示替代文字，不产生远程图片请求。Markdown 页内与相对链接当前作为文字显示；章节导航由父容器目录实现。命名实体仅解码常见六种及数值实体，其他实体文字保留；代码内容不解码实体。不提供代码语法高亮或可执行预览。

## 测试追踪与实际证据

环境：Windows 11，Node `v24.18.0`，pnpm `11.9.0`，Vue `3.5.45`，Vitest `5.1.1`，jsdom。

| 任务/场景 | 实现 | 自动化证据 | 结果 |
| --- | --- | --- | --- |
| 真实文档标题/表格/加粗/代码，首标题去重 | DocumentReader、parseMarkdownDocument | 读取真实 `docs/user/task-settings.md` 渲染断言 | 通过 |
| 嵌套有序无序列表、引用、斜体、行内代码、表格对齐 | renderTokens | 语义标签与内容断言 | 通过 |
| HTML、script、iframe、img 不成为元素；远程图片不加载 | renderTokens 固定标签白名单 | 恶意文档无危险节点、脚本未执行 | 通过 |
| javascript/data/协议相对/编码混淆等 URL 拒绝，安全外链隔离 | safeDocumentLink | 10个 URL 参数化用例及整段恶意文档 | 通过 |
| 重复标题稳定唯一 ID、hideTitle、正文更新目录同步 | parseMarkdownDocument、outline watch | 重复/后缀冲突/HTML标题、更新props | 通过 |
| 代码复制成功/失败/缺失权限接口、逐块独立状态 | copyCode | Clipboard mock，验证原文和反馈 | 通过 |
| py/txt 原样显示复制，首尾CRLF及实体保留 | plain codePanel | 两类文件 textContent、复制实参断言 | 通过 |
| 重复点击与文档切换期间的旧请求 | revision guard | 延迟Promise与禁用按钮断言 | 通过 |
| 实体与非法码点 | documentText | 纯文本结果断言 | 通过 |

最终执行（工作目录 `D:\codex\autojobs\apps\frontend`）：

```text
pnpm typecheck
退出码 0，vue-tsc --noEmit 通过。

pnpm test -- tests/document-reader.test.ts
退出码 0，1文件、21通过、0失败、0跳过（10:48:04执行）。
```

根目录 `git diff --check -- apps/frontend/package.json apps/frontend/pnpm-lock.yaml` 退出码 0。新增文件已人工检查，不覆盖主线及其他 agent 的 App、品牌及页面修改。期间测试夹具读取方式先遭遇Node类型缺失和Vite目录限制，改为测试文件显式Node类型引用并使用相对文件读取后全部复验通过，无降低断言或跳过用例。

Mock仅隔离浏览器剪贴板；Markdown解析、VNode渲染、DOM与安全链接校验均真实执行。浏览器真实剪贴板权限、响应式布局、父组件目录定位、整页复制及整站构建由主线后续验证；本报告不宣称这些已通过。数据库、API写入、外部系统操作不适用，组件无此能力。

## 状态与风险

本工作包开发完成、用例已生成、21项自动化已执行。未发现本范围未关闭 P0/P1。真实浏览器和主线集成未验证，独立复核/CI/开发最终确认/人工评审/发布审批未执行；工作包 AI 自检为有条件通过，下一门禁为主线集成测试与独立复核。回滚可移除新组件接入并恢复依赖清单与锁文件，无数据迁移。

Codex 自检通过不等于开发自测确认、人工代码评审、CI 验证或发布审批通过。
