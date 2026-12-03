# 2.1.1 r2 服务器更新包与 GitHub 交付

## 一、任务闭环

2026-12-03，用户明确授权打包服务器更新并同步GitHub。模式：开发后自检；L2（现有发行流程、前后端离线产物及配置兼容验证，不新增迁移或改变升级保护协议）。基准`codex/v2.1.1`/`e3c3141`。

| 需求/工作包 | 实现与追踪 | 验证/状态 |
| --- | --- | --- |
| R1 应用与资料存档 | 应用优化提交`a357f4e6c671323f2466fa1e3643300c911ccc22`；前轮349例及独立复核见`../2026-12-03-task-docs-usability/report.md` | 完成，未重置任何运行环境或真实账号 |
| R2 服务器离线包 | 现有Dockerfile、锁定依赖、`build_server_bundle.py`；最终候选r2来源干净提交`0b8818d51693e237be23164c16a34c9adb7c33c4` | 40负载+manifest、21静态文件、镜像平台/运行版本、全部归档路径和摘要核对通过 |
| R3 兼容/恢复演练 | `tests/integration/verify_v211_upgrade.py`继承既有独占夹具；真实2.1.0→2.1.1同schema升级 | r4退出0，8项候选断言全部通过，真实备份恢复、清理完成 |
| R4 独立复核 | `review-tests.xml`、`independent-review.md`、`package-independent-audit.json` | 240专项测试通过，r2实际镜像13项运行配置与旧镜像一致；主线独立复核演练原始结果与公开摘要一致 |
| R5 GitHub与交付 | 官方远端`https://github.com/tyfcdy-blip/autojobs.git`，分支`codex/v2.1.1`；通过动态系统代理脚本推送 | 应用与harness提交`e063dcf`已推送退出0；本发布记录独立提交/推送并在最终回复核对HEAD |

最终交付：

- `data/tmp/v211-release/AutoJobs-Upgrade-2.1.1-20261203-r2.tar.gz`，**64,136,009字节**。
- 同目录`AutoJobs-Upgrade-2.1.1-20261203-r2.SHA256SUMS.txt`，108字节，LF换行。
- 包SHA256：`f3c738b193bf3f20a150c8dd29f02b51d7b8cde763a5575b52626c29a5c13d22`。
- 镜像`autojobs-server:2.1.1-20261203-r2`，`linux/amd64`，ID`sha256:bd91f78d7425c528abd3ce0a4e5c60434398b94217563a26d086d73fe5078d7e`。
- 实际运行包：server2.1.1、MCP2.0.1、protocol0.2.0。静态前端/文档版本2.1.1，部署前缀`/autojobs/`。
- 实际服务器命令见[保留配置更新指南](../../runbooks/v2.1.1-production-upgrade.md)。r1为已拒绝候选，不能用于生产。

## 二、测试证据

所有列明成功命令退出0；失败轨迹保留在第三部分，不混入成功计数。

| 实际命令/检查 | 结果 |
| --- | --- |
| `$env:PYTHONUTF8='1'; $env:VITE_BASE_PATH='/autojobs/'; pnpm --dir apps/frontend build` | vue-tsc及Vite成功，106模块；源码与实际dist一致 |
| `docker build --platform linux/amd64 -f config/deploy/Dockerfile.backend -t autojobs-server:2.1.1-20261203-r2 .` | 退出0，uv锁定安装，无额外运行label |
| `python scripts/build_server_bundle.py --output data/tmp/v211-release/AutoJobs-Upgrade-2.1.1-20261203-r2 --image autojobs-server:2.1.1-20261203-r2 --frontend-dir apps/frontend/dist` | 退出0，来源Git工作区干净，不读取本机配置 |
| `uv run --project apps/backend --frozen pytest tests/integration/test_upgrade_server.py tests/integration/test_upgrade_probe.py tests/integration/test_upgrade_nginx.py tests/integration/test_upgrade_migration.py tests/integration/test_server_bundle.py -q --junitxml=docs/delivery/2026-12-03-v211-release/review-tests.xml` | **240通过/0失败/0跳过**；配置/状态/迁移/恢复/静态边界；与前轮发行测试有重叠，不重复累加 |
| `uv run --project apps/backend --frozen ruff check --config apps/backend/pyproject.toml tests/integration/verify_v211_upgrade.py` | 退出0 |
| `python -m compileall -q tests/integration/verify_v211_upgrade.py` | 退出0 |
| `python scripts/build_document_center.py --check` | 14个资料工件一致，含内部校验工件；用户可见目录12项 |
| 实际r2目录与tar逐项核验、外层LF checksum | 41文件、40负载的大小/SHA256与manifest全部一致，路径无逃逸/链接，时间戳为当前发行时间；主线和独立agent分别执行通过 |
| 实际Docker image Config比较 | 旧2.1.0与r2的13项运行配置一致；r1/r2文件系统Layers完全相同，仅去除错误额外label，无放宽升级器检查 |
| 真实独占升级完整命令 | 见`rehearsal-report.md`：旧初装→1.1→2.0→2.0.1→2.1.0→2.1.1r2；**最终r4退出0**，全部关键断言通过 |
| 主线独立读取原始r4结果、公开摘要、harness/manifest及Docker标签资源 | 摘要与原始JSON一致；测试确为最终r2包；8项v211断言全真，备份ACL/数据库元数据全真；UUID独占容器/网络/卷无遗留 |
| `python scripts/check_project.py`、`git -c core.safecrlf=false diff --check` | 退出0；模板检查不代替业务测试 |

演练环境：Windows Docker29.6.1；独占Linux runner Python3.6.15、Compose2.29.1、PostgreSQL17.11、Nginx1.31.1。使用合成账号、设备、密钥及参数和可信夹具CA下真实HTTPS；不关闭证书校验。原2.1.0含已签API/MCP令牌、历史API调用、6个合计37,751,520字节的任务历史包、扩展运行配置与内存限制。

真实验证包括：原账号/密码/会话、设备身份、任务/版本/参数/环境/定时及下一计划、签名钉钉配置和离线延迟保留；新旧API/MCP凭据真实调用；0005同结构无DDL；资料/品牌/前缀正确；新写入后重复apply幂等；真实pg_dump/pg_restore至独立库后逐表/序列/ACL元数据比较；共享Nginx/PG不重启，其他项目页面/API和数据库保持；独占资源清理完成。

证据入口：`artifacts.json`、`image-label-fix.json`、`review-tests.xml`、`package-independent-audit.json`、`rehearsal-summary.json`、`rehearsal-invocation.json`、`rehearsal-backup-metadata.json`及两份审查/演练报告。全量夹具现场在忽略目录data/tmp，不提交可能涉及恢复材料的原始日志。

## 三、问题、修复与风险

- **P1已关闭：r1发行镜像额外增加OCI version label。** 真实候选apply被严格运行配置检查拒绝，原2.1.0安全恢复，未覆盖原库。脱敏异常唯一差异`.labels.org.opencontainers.image.version`；主线/独立agent实际读取旧新镜像复核。修复仅删除构建命令额外label并生成新r2包，不修改运行比较、不降低断言。r2全新r4夹具完成全部升级/恢复验证，最终关闭阻断项。原r1工件摘要和静态审查保留为rejected-r1/独立r1记录，不能把其静态核对通过冒充升级成功。
- 首轮演练前置条件错误：原始Installer-v2没有后续install-container引导，exit127，未进入候选升级，cleanup=true；改用历史已验证Container-Test基线。候选r1的r2/r3失败及r4成功均保留，不删失败记录。
- 审计脚本曾误用Path.with_suffix查找checksum，修正命令后核验通过，未改包；详见独立审查记录。
- **适用来源边界**：本轮实际目标2.1.0/0005原部署，无文档中心同名资产。0004迁移仍沿用已验证受保护流程。未来若服务器已有不同内容的固定`documents/*`文件，现有安全门禁会拒绝覆盖，不能手工删除资源绕过；那类来源更新需另行设计受保护的资料版本切换，本包不声称已验证。没有未关闭的当前P0/P1。
- 未连接生产服务器或读取SSH/FinalShell凭据，**服务器实际更新尚未执行**；未运行真实业务/Windows端或发送真实钉钉。生产Compose2.27.1与夹具2.29.1存在版本差异，现场仍以预检、status和验收为准。前轮本地预览仍指向旧后端的问题不通过本次擅自迁移验收库来处理。
- 不重装、不覆盖原安装目录、不中断活动轮次强推更新；维护期间停止提交运行/改配置，使用原`--installed-dir`。原执行端继续使用，无需重装/配对。维护跨定时时点按原排队期限处理，不承诺零漏跑。
- 沿用完整备份、snapshot与恢复门禁；禁止`down -v`、手工降级或用旧备份覆盖新增数据。更新失败保留journal并使用同一包status/resume；生产现场结果须单独登记。

## 四、质量状态

| 项目 | 状态 |
| --- | --- |
| Codex开发完成 | 是，本次应用存档/更新包/脚本指引/验证范围 |
| 测试计划/用例已生成 | 是，plan及复用harness/专项矩阵 |
| 自动化测试已执行 | 是，240专项测试、归档核验及最终r4真实隔离全链演练通过 |
| 人工验证已执行 | 未执行；AI自动测试不等于人工验收 |
| 剩余未验证项 | 实际生产更新与业务/执行端验收、生产Compose差异、未来同名文档资产来源 |
| 独立复核通过 | r2静态工件/运行配置已独立复核，演练由另一agent执行并由主线核对原始证据 |
| CI通过 | 未验证，不据Git push推测 |
| 开发最终确认 | 待用户现场验收 |
| 人工代码评审通过 | 未执行 |
| 允许发布 | 用户已授权交付更新包、GitHub及服务器更新；本次交付已验证r2，生产执行未完成，不代表生产验收通过 |

AI自检：**有条件通过**。当前阻断缺陷已关闭，r2在已知来源和原安全门禁下验证通过；生产及列明边界未验证。下一门禁：用户维护窗口执行原安装目录预检→更新→状态核对，并完成现场验收。

**Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
