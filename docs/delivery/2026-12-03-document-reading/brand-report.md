# 品牌与版本信息工作包

## 范围与验收

模式：开发后自检；本工作包 L1，局部展示、图片资产与 favicon，不改接口、权限或登录处理。基准由主任务登记为 `14016de`；开工时已存在其他工作包修改 `package.json`、锁文件和交付目录，未覆盖。

| 用例 | 实现 | 预期 | 已执行结果 |
| --- | --- | --- | --- |
| BR-01 版本及作者 | App.vue、brand.css | 读取 package.json.version，显示开发者 @iexi，无虚构链接 | 浏览器断言通过，当前v2.1.1、@iexi |
| BR-02 品牌一致 | BrandLockup.vue、LoginPage.vue | 登录、侧栏和会话页同一图标及 autojobs 字标 | 登录图片加载断言通过；侧栏截图目视通过 |
| BR-03 部署前缀 | index.html、BrandLockup.vue | favicon、图标遵守 BASE_URL | %BASE_URL% 和 import.meta.env.BASE_URL 接入；实际前缀页面待主任务集成验证 |
| BR-04 窄屏 | brand.css | 390px下仍显示版本作者，无footer横溢出 | 浏览器可见性/边界断言通过；截图目视通过 |
| BR-05 回归 | 原组件/路径/权限用例 | 不影响现有鉴权及组件 | 41/41通过 |

新增图标及提示词来源见 `brand-image-prompt.md`。最终 assets 在 `apps/frontend/public/brand/`。favicon 两个尺寸均来自实际生成原图，无占位图或外部图标依赖。现有青绿色、白底及字标保留。

## 执行证据

Win11/PowerShell，仓库根目录 `D:/codex/autojobs`；前端 Node v24.18.0。以下在 `apps/frontend` 执行：

- `pnpm typecheck`：退出码0。
- `pnpm test -- tests/components.test.ts tests/base-path.test.ts tests/account-permissions.test.ts`：退出码0，3文件、41测试通过，0失败/跳过（10:47:25）。
- 根目录 `git diff --check`：退出码0，Git仅提示LF/CRLF转换。
- Pillow读取：原图 RGBA，1254×1254，四角alpha=0；生成32及192 PNG成功，退出码0。

浏览器核验脚本：`node docs/delivery/2026-12-03-document-reading/brand-preview.mjs`。首次执行退出1：等待登录页超时。定位为主线并行编辑期间 `DocumentCenter.vue` 暂不存在，Vite报import解析失败；未改动主线范围。主线写回后复跑成功：退出0，输出version=2.1.1、author=@iexi、loginLogo=true、mobileFooter=true、favicon=/brand/favicon-32.png。截图 `brand-login.png`、`brand-sidebar.png`、`brand-mobile.png` 已生成，桌面和窄屏已目视检查。随后更正合成接口的overview路径并再次运行退出0，最终截图无合成响应格式错误。截图仅作品牌布局证据，不表示真实后端验证。

## 状态与边界

本工作包无发现未关闭P0/P1。真实后端登录、生产发布、实际浏览器标签显示及CI未验证；浏览器脚本使用合成session和HTTP边界，不调用真实账号或外部系统。人工审美验收未执行。回滚只需回退本工作包列出的展示文件及新增brand资产，未触及数据。

主线集成前AI自检：有条件通过，待主任务完整构建、子路径浏览器集成与独立复核。Codex自检不等于开发自测确认、人工代码评审、CI验证或发布审批通过。
