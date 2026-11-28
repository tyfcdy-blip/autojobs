# 第三方来源记录

核验日期：2026-11-19（Asia/Shanghai）。模板 Python 工具仅用标准库，没有下载或复制第三方业务代码，没有新增 Python/Java/Node 依赖。

GitHub 工作流引用的 Action 固定为完整提交摘要，使用只读 contents 权限，不保留 checkout 凭据。它们仅在远程 CI 执行时下载：

| 组件 | 固定摘要（v6 标签核验值） | 来源 / 许可证 |
| --- | --- | --- |
| actions/checkout | `d23441a48e516b6c34aea4fa41551a30e30af803` | [官方仓库](https://github.com/actions/checkout) / MIT |
| actions/setup-python | `ece7cb06caefa5fff74198d8649806c4678c61a1` | [官方仓库](https://github.com/actions/setup-python) / MIT |

摘要通过 `git ls-remote <对应官方仓库.git> refs/tags/v6` 只读核验。固定 v6 不表示它是最新版本；升级时核验官方发布、兼容性与摘要后再更新。参考 [setup-python 官方说明](https://github.com/actions/setup-python)：v6 的自托管 runner 需要 v2.327.1 或以上版本。本工作流选用 GitHub 托管 runner，尚未执行远程 CI。

项目自身许可证由所有者另行决定，此记录不替代第三方许可条款或项目授权。

## 2026-11-20 M1A 增量

业务应用依赖已按各应用锁文件落地，不能继续用上文“模板无依赖”概括产品。后端版本/许可证见 [后端验证记录](../../apps/backend/VERIFICATION.md)，HTTPX及执行端传递依赖见 [执行端说明](../../apps/agent/README.md)，Vue及Playwright来源见 [前端说明](../../apps/frontend/README.md)。共享协议的Pydantic与开发工具由 `packages/protocol/uv.lock` 固定来源和哈希，Pydantic采用MIT许可。

PostgreSQL17.12镜像来源、实际摘要和使用边界见 [本机数据库配置](../../config/deploy/README.md)。新增实现未复制开源业务代码；psycopg及其binary包为LGPL-3.0-only，外部分发前应核对对应义务。没有为消除弃用提示擅自升级核心路线；全仓库外部漏洞库扫描未完成，不宣称全面安全认证。旧GitHub Action摘要保持不变，本轮未触发CI。

## 2026-11-20 完整平台增量

机器人加密新增 `cryptography==47.0.0`（Apache-2.0 OR BSD-3-Clause）；已有 `httpx==0.28.1`（BSD-3-Clause）移至运行依赖；共享包校验复用 `packaging==26.3`（Apache-2.0 OR BSD-2-Clause）。版本/哈希由各应用uv.lock固定，发行元数据见后端验证记录。没有新增编排平台或升级核心技术栈。

Docker来源为官方Python、Node、nginx、PostgreSQL及Astral uv。实际基础镜像摘要：Python3.12-slim-bookworm `sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df`；uv0.11.15 `sha256:e590846f4776907b254ac0f44b5b380347af5d90d668138ca7938d1b0c2f98d3`；Node24-bookworm-slim `sha256:6f7b03f7c2c8e2e784dcf9295400527b9b1270fd37b7e9a7285cf83b6951452d`；nginx stable-alpine `sha256:caf4e1e032a20f9c3c5e28fc7f25ffd768ad8677b4975c54193075997b3a97e3`。系列标签未来可变，重新发布须重新构建验证；应用许可证表不代替系统包许可清单或漏洞审计。
