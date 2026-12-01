# 2.0 远程 MCP 独立安全与兼容审查

审查日期：2026-11-30（Asia/Shanghai），18:34开始，18:54完成最终证据复核。模式：独立审查；等级：L3。基准为 `codex/v2.0` / `b75e99f44a8f02a2766ffa507a741e2ca8bb1aa2`。审查对象为未提交工作树；主线在最终216项回归后声明不再修改业务实现，本报告不替代后续发布包的源码指纹校验。

本审查不修改实现、不连接生产、不启动业务、不执行迁移或 Git 写操作；仅写本报告。除只读源码/证据检查外，独立运行过一次无数据库、无网络的真实 MCP SDK HTTP 输入脱敏探针，见下文。其他测试结果均明确来自主线或对应工作包的证据复核，不冒充本审查执行。

## 当前结论

最终复核结论：**本次本地源码安全与兼容审查有条件通过，无未关闭P0/P1。** Nginx限额P1和上传解码P2均已核对修复及复验证据；后端216项、MCP工具96项最终结果均为0失败、0错误、0跳过。新增令牌页面、响应解析及旧鉴权差异未发现新的P0/P1。

条件与边界：生产2.0迁移、配置切换及恢复演练尚未执行；真实Windows Agent接收并监督本次MCP任务、真实钉钉群送达、CI、人工专项代码评审及用户最终验收均未验证。不能据此将2.0标为已允许生产发布，也不能把协议接收端测试称为真实Agent派发验收。

## 审查发现与关闭条件

| 编号/等级 | 位置、触发及影响 | 建议/修复情况 | 状态 |
| --- | --- | --- | --- |
| SEC-01 / P1 | 原 `config/deploy/nginx.shared.conf.template:9` 对全部API限制20m；20MiB原包经过Base64约26.67MiB，加JSON后在现有反向代理先收到413，后端28MiB限制无法弥补。根路径Nginx模板存在同样问题。 | 已在 `nginx.shared.conf.template:8` 和 `nginx.conf:10` 新增MCP精确location，单独28m，普通REST仍20m。真实Docker Nginx验证含16MiB文件的合法ZIP（JSON大于20MiB）成功上传、28MiB+1请求413、原REST20MiB+1请求413及前缀路由。测试采用独占命名网络、随机容器和标签核验清理；源码和实际断言见 `apps/backend/tests/test_mcp_proxy.py:31` 起。已有生产Nginx不会仅因应用镜像更新自动获得此配置，必须纳入2.0部署适配。 | 代码、单项1通过及最终216项回归证据已复核关闭 |
| SEC-02 / P2 | 原 `apps/mcp/src/autojobs_mcp/task_tools.py:82` 在async上传工具直接执行Base64/ZIP解压校验，阻塞共享API事件循环；只读令牌也先消耗校验资源再由REST拒绝。 | 当前 `task_tools.py:85` 起先 `client.authorize`，再用 `anyio.to_thread.run_sync`、每实例2并发限制；写入仍走REST事务内鉴权。`mcp_bridge.py:93` 起预检查使用数据库实际令牌。已核对拒绝前不解码、解码期间其他工具可响应、解码后重新鉴权三项断言及 `mcp-tools-final.xml`。 | 代码和工作包复验证据已复核关闭 |

未发现P0。不把未运行的生产、并发负载或真实群通知列为通过。

## 核验结果与代码依据

### 令牌权限与撤销

- `services/mcp_tokens.py:17` 定义readonly/operator/admin三档固定权限，create不接受自定义scopes；令牌使用32字节随机值，数据库仅存SHA256摘要和前缀。完整令牌只在首次创建响应返回，列表不回传摘要或明文；生命周期审计不保存原文。
- `mcp_bridge.py:45` 每次HTTP请求重新查询撤销/过期状态；`services/mcp_tokens.py:101` 起在实际业务Session再次校验token ID、摘要、创建者及scope，并以 `FOR SHARE` 持有至业务事务结束。撤销使用 `FOR UPDATE`，不能在已有授权写事务尚未结束时先宣布撤销完成。声明范围是“撤销成功返回后新请求不能继续授权”，不承诺已授权业务进程被终止。
- `services/mcp_tokens.py:74` 起为method/path白名单，没有登录、执行端注册/领任务、令牌管理；`RestBridge` 不提供任意URL/HTTP头转发。MCP管理员令牌也不能给自己铸造新令牌。
- `_PrincipalApp` 仅在进程内部写入类型确定的 `McpPrincipal`；`api/routes.py:44` 检查精确类型，并向DB重验身份。HTTP头字符串不会转换为该对象。外部Bearer不能替代旧REST Cookie或CSRF。
- `api/mcp_token_routes.py` 复用原Admin/WriteAdmin依赖；严格模型校验有效期1–365天、三档枚举、名称长度和未知字段；分页上限100。现有用户均为管理员，没有引入或虚构用户角色/租户隔离。

### HTTP、SDK及上传

- `api/middleware.py:21` 只为规范MCP入口豁免旧REST JSON/Origin读取逻辑；有Origin时仍必须在原白名单。其余旧REST路径保留原写入来源、Content-Type、CSRF和大小限制。
- `build_mcp_app` 显式配置SDK Host/Origin白名单、无状态HTTP、JSON响应、28MiB有界读取；Cookie不会被转成MCP身份。MCP生命周期对象改为每lifespan创建，并通过ASGI `scope.state`分发，避免跨事件循环复用单次SDK manager。该调整是工作包修复，不冒充本审查发现。
- `apps/mcp/src/autojobs_mcp/server.py` 包装工具参数错误及意外异常，固定消息不带原始输入；通知秘密使用 `SecretStr`。本次实际SDK采用现代HTTP路径，不能仅根据兼容旧模块中的 `str(ValidationError)` 推断当前远程路径存在泄漏。
- 上传仅接受文件名和标准Base64内容；没有服务器本地路径参数，没有打开任意服务器文件、执行或导入上传代码。`packages.py` 复用协议校验20MiB原包、ZIP路径/链接/文件数量/展开大小等限制；检查敏感文件名不等于可以识别所有被伪装的秘密内容。
- 工具读写风险注解、request_id重用、异步任务queued与最终成功的区分明确。完整PUT沿用旧接口，没有乐观并发条件保护，文档已披露；本次没有偷偷改为PATCH或覆盖既有行为。

### 令牌界面与旧API边界

- `apps/frontend/src/api.ts:98` 起只新增三个令牌API方法，沿用原 `credentials: same-origin`、CSRF头、无缓存和固定错误映射；未改旧登录、配对、任务或钉钉请求语义。`api/routes.py:44` 的内部typed身份分支之外仍走原Cookie鉴权，写入仍校验原CSRF。
- `apps/frontend/src/mcpContracts.ts:33` 起显式拣选列表字段，校验权限枚举、时间和新令牌格式，不保留服务器意外附加的token/token_hash。解析错误经既有API封装变为固定提示，不把响应原文写入界面。
- `McpTokenEditor.vue:11` 起用已有 `useAction` 防重复和卸载后回写；完整令牌只存组件内存，默认password显示，关闭/卸载清除，不写localStorage/sessionStorage。复制失败仅固定提示。列表撤销有确认，`snapshot.replace` 取消旧轮询响应，避免旧状态覆盖撤销结果。
- 实际Edge测试覆盖生成、默认隐藏、关闭后移除、浏览器存储不落完整令牌、撤销并刷新保持，以及390px宽度无横向溢出；截图在秘密弹窗关闭后生成。该测试不是人工UI验收，也没有验证操作系统剪贴板策略。

### 数据与回退

- `migrations/versions/0003_mcp_tokens.py` upgrade仅新增令牌表、其索引和FK，Alembic版本记录相应推进；没有修改旧业务列或数据。downgrade仅删除新令牌表，**会丢失2.0令牌**，不能称为无损回退。
- 服务启动不隐式迁移。1.1升级器要求 `0002_platform` 且本来不执行DDL，不能直接套用到2.0。生产升级必须另完成备份、显式迁移、切换及失败恢复演练；旧执行端协议、本机状态和通知密钥没有在本次源码差异中改动。
- `apps/backend/tests/test_mcp_tokens.py:187` 起在真实隔离PostgreSQL中填入任务/版本、每日定时、排队运行、加密机器人和待发通知，快照全部已登记旧业务表及运行序列，执行downgrade/upgrade后逐表比较相等并复验解密；该用例已包含在最终216项通过证据。它证明合成数据迁移兼容，不是旧1.1镜像恢复启动验证，也不覆盖生产全部部署文件和历史数据。
- 锁文件比较显示已有第三方包版本未改变；应用版本由1.1.0变2.0.0，新增MCP SDK及其依赖。该检查不等于漏洞扫描、许可证法律审核或生产依赖兼容证明。

## 测试及证据边界

### 本审查实际执行

仓库根目录，通过 `apps/backend/.venv/Scripts/python.exe -B -` 输入内存脚本，退出0；没有写入测试文件、数据库或网络请求。脚本创建真实 `create_server(Bridge())` 和 `streamable_http_app(stateless_http=True, json_response=True)`，使用Starlette TestClient，Bridge一旦被业务调用即抛错；以日志捕获器检查合成秘密标记。

| 输入 | HTTP结果 | 原文回显/日志泄漏 |
| --- | --- | --- |
| JSON-RPC id错误地为含合成秘密的对象 | 202，空响应 | 均无 |
| tools/call.arguments错误地为合成秘密字符串 | 200，固定Invalid request parameters | 均无 |
| webhook错误地为含合成秘密的对象 | 200，固定INVALID_ARGUMENTS工具错误 | 均无 |

这三个探针只证明上述实际SDK输入路径脱敏，不替代真实鉴权/PostgreSQL/网络边界测试。

另以标准库解析旧/新 `apps/backend/uv.lock`：已有第三方版本无变化。读取相关SQL、事务边界、全部新增模块和受影响路由调用方，没有执行SQL。

### 复核他方证据

- `mcp-tools-tests.xml`：93通过，历史初轮。
- `mcp-tools-final.xml`：96项、0失败/0错误/0跳过；与上传权限前置和线程卸载新增3例对应。执行命令及mock边界见 `mcp-upload-review-fix.md`。
- `backend-tests-initial.xml`：200项中11失败，历史SDK生命周期问题；保留失败证据。18:40曾读取的中间回归为214项中1失败，已由下述最终216项结果取代；不把中间失败改写为当时通过。
- `mcp-e2e-initial.xml`、`mcp-e2e-fixture-network-failure.xml`：历史代理fixture网络失败。原Docker默认bridge缺少该测试所需的 `127.0.0.11` DNS；最终fixture改用独占命名网络，与模板依赖的Docker网络形态一致。真实后端/代理业务逻辑未mock掉；断言未删除或降低。
- `mcp-proxy-tests.xml`：2026-11-30 18:46:02开始，1项、0失败/0错误/0跳过，6.327秒；覆盖SEC-01的真实代理复验。
- `backend-tests.xml`：2026-11-30 18:46:39开始，216项、0失败/0错误/0跳过，75.728秒。已逐项核对MCP令牌权限、过期/撤销、白名单、伪造内部身份、真实PostgreSQL迁移和并发锁，以及HTTPS/浏览器/代理用例均在最终列表中。
- `mcp-http-tests.xml`：1项通过；同场景也包含在216项最终回归。使用真实本地TLS、信任指定临时CA的Skill上传helper、真实任务包下载，以及Python子进程读参数并写文件、结果回传、control生成Cron轮次。执行端协议接收和环境检查结果由隔离测试代码提供；**没有启动真实Windows Agent进程监督，不能据此声明真实执行电脑整链路验收通过**。control以 `deliver=False` 运行，不向真实钉钉群投递。
- `data/tmp/v2-ui-evidence/mcp-ui.json` 已读取：headless Edge、token_lifecycle、secret_not_persisted、mobile_no_overflow均为true；同时核对 `tests/integration/mcp_browser.cjs` 断言和216项中的浏览器用例。UI测试仅对临时自签证书忽略证书错误；独立HTTPS/上传测试正常验证指定CA，不将该测试例外带入产品配置。
- `container-build.json` 已读取：本地镜像标识 `sha256:59fd526c5bd194f850afb3d1ec84c78e1572b33bf9dcd3aeab704b70f79d78f7`，主线记录47个安装后Python源码文件归一换行比对、mismatches为空、exit_code为0；本审查未重建镜像。这不是生产容器运行证据。

主线提供的最终实际命令如下，本审查只核对对应XML及测试代码，没有重复运行数据库测试：

```text
uv run --project apps/backend --frozen pytest apps/backend/tests -q --tb=short --junitxml=docs/delivery/2026-11-30-v2.0/backend-tests.xml
```

环境：Windows本机、独占PostgreSQL 17.11、每用例随机schema；主线私密文件仅向子进程提供 `AUTOJOBS_TEST_DATABASE_URL`，本报告不读取/展示连接串；`AUTOJOBS_TEST_DOCKER_MCP=1`、`AUTOJOBS_MCP_UI_EVIDENCE=D:/codex/autojobs/data/tmp/v2-ui-evidence`、`PYTHONUTF8=1`。主线工具执行记录退出0、216 passed；XML本身不包含shell退出码，本审查不将退出码误称为独立重跑结果。

本次读取的最终证据SHA256：

| 文件 | SHA256 |
| --- | --- |
| backend-tests.xml | `b38e3c51ba356e6cab44668ebf199099a33963afded820733e32590a1dd2e39e` |
| mcp-proxy-tests.xml | `d9749b360040c3237b668da3d945e2f76cfef050a33752398e501d12c4079f99` |
| mcp-tools-final.xml | `ee72df8a2fcd174584806967700d4627df55e70d65974fc5f55d41816f1bdb18` |

## 质量状态

| 状态项 | 本审查结论 |
| --- | --- |
| Codex开发完成 | 本独立审查工作已完成；整版开发状态由主线交付报告负责 |
| 测试计划/用例已生成 | 已复核相关计划、权限/安全/迁移/并发/HTTPS/代理/UI用例 |
| 自动化测试已执行 | 本审查执行3类SDK输入探针；复核主线216项及工具96项等证据，不重复计数或冒充执行 |
| 人工验证已执行 | 未执行，headless浏览器自动化不等于人工验证 |
| 剩余未验证项 | 生产2.0升级与恢复、真实Agent派发和监督、真实群通知、性能负载及用户最终业务验收 |
| 独立复核通过 | 本报告范围有条件通过；SEC-01/P1、SEC-02/P2均关闭，无新增P0/P1 |
| CI通过 | 未验证 |
| 开发最终确认 | 未代表开发人员作出确认 |
| 人工代码评审通过 | 未执行/未验证 |
| 允许发布 | 本报告不构成批准；生产迁移、部署配置及恢复门禁仍须另完成 |

**Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
