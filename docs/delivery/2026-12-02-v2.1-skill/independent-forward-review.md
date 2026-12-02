# AutoJobs 2.1 Skill 独立正向试用报告

评估日期：2026-12-02。报告状态：**已冻结**。本报告只对下述字节摘要对应的分发包负责，后续重包须另行核对。

## 1. 任务闭环与结论

模式：独立审查；等级：L2（分发文档涉及 MCP/HTTP 两条公共接入流程，独立验证不修改实现）。基准分支 `codex/v2.1`，HEAD `2e72b3ffc702ef6ee5867f886d3683fb30f31862`。开工时工作区已有 README、runbook、分发器和 Skill 文档等他人修改，均未覆盖、回退或据此当作本人的开发成果。

模拟需求：“在一个新 Codex 项目里，写读取 Windows 执行电脑 Excel 并输出汇总文件的任务，以后由外部订单系统按需 HTTP 触发并取结果，不设定时，目前只有原来能用的 MCP 连接。”

**结论：本包能独立支持新项目本地初始化、真实执行模板测试、显式打包，并提供继续接入所需的协议说明；不能仅凭这个 ZIP 和原 MCP 连接完成真实 Excel 汇总与外部 HTTP 全链路。** 业务口径尚缺、执行环境尚待核验，HTTP 另需支持 2.1 的中台及独立 API 令牌。包明确披露这些前提，没有把模板成功、MCP 成功或 HTTP 202 混同为业务成功。限定核对范围内未发现阻断性误导或公共协议错误。

只写入本报告及独占临时目录 `data/tmp/v21-skill-forward-01/`；没有修改仓库实现，没有安装依赖，没有网络访问、真实中台调用、真实运行创建或真实 Excel 处理。未使用主线提供的测试结论代替独立执行。

|需求/工作包|实现或证据|用例与结果|状态|
|---|---|---|---|
|完整分发与引用|ZIP、bundle-manifest.json、包内 MD|15 个清单记录逐项 size/SHA、16 项归档集合、CRC、本地链接|通过|
|新项目接入样例|独占 sample-project/.agents/skills/autojobs-automation；tasks/installed-probe|实际 init → 3 项自测 → build|通过|
|非覆盖边界|init_task.py、build_task.py|重复初始化、重复输出 ZIP 均 exit 1|通过，预期拒绝|
|原 MCP 复用与外部 API|connection.md、external-api.md；限定接口/MCP源码|工具名称、输入替换语义、状态/结果 URL、身份与幂等静态核对|通过，真实联调未执行|
|真实 Excel 汇总|尚无输入样例及汇总口径|未编写依赖未确认规则的业务实现|待补项|
|外部系统取汇总文件|包说明无业务文件上传/下载接口|只能取得 JSON 结果及执行电脑文件路径，文件交付渠道需确认|待补项|

## 2. 分发包与安全检查

输入：`D:/codex/autojobs/data/tmp/v21-skill-release-01/AutoJobs-MCP-Skill-2.1.0.zip`。

- 实测大小：**38,060 字节**。
- 实测 SHA256：`686a4326477b5336b8af791b823586499f4d285b4dc948e9206132b37b7fa99e`，与同目录外部 SHA256SUMS 一致。
- ZIP 为 16 个文件，无重复归档名，无路径逃逸名称，`ZipFile.testzip()` 返回 `None`。
- manifest 为 15 个被摘要文件，加 manifest 自身正好覆盖全部 16 项；每项 `size_bytes` 与 SHA256 均一致，没有额外或缺失项。manifest 本身不自摘要，由外层 ZIP 摘要覆盖。
- 17 个本地 Markdown 链接全部可达；另核对 DISTRIBUTION/SKILL 等文档中的 14 处显式根相对文件引用，均存在。
- 外部官方目录/MCP说明及 MCP SDK GitHub 链接只检查文字，不访问网络，不断言外链当前可达或内容已验证。
- 全部 16 个分发文本文件进行私钥标记、JWT、钉钉完整秘密 URL、常见 API Key、长字面量凭据赋值特征扫描，命中 0；并阅读模板、SDK、上传器及说明。没有发现真实凭据、账号配置或业务数据。该结论是有限特征扫描及独立代码与文档阅读结果，不能保证识别未知秘密形式。
- 上传器从环境变量取 MCP 令牌，Token 不是命令参数；HTTPS、证书校验、禁止重定向和默认不继承代理均与文档一致。没有运行上传器的网络路径。

依据：包内 `references/connection.md:5-7,23` 区分兼容连接与新 API 凭据；`references/external-api.md:12-16` 说明网页签发及秘密保存边界；`scripts/upload_task.py` 使用 `ssl.create_default_context`、`NoRedirect` 和环境变量读入。未通过读取宿主秘密来验证这些说明。

## 3. 实测命令与结果

环境：当前 Windows 本机、PowerShell、Python **3.12.7**，解释器为 `C:/Users/JIE/AppData/Local/Programs/Python/Python312/python.exe`。无新增依赖。开发样例只写临时目录；模板子进程自带最小环境及临时参数/结果路径。

先执行的只读命令为 `git status --short`、`git branch --show-current`、`git rev-parse HEAD`、`Get-Item`、`Get-FileHash -Algorithm SHA256`、`rg --files`、限定文件 `Get-Content`/`rg -n`，均成功。解压前检查独占目录不存在，随后 `Expand-Archive -LiteralPath data/tmp/v21-skill-release-01/AutoJobs-MCP-Skill-2.1.0.zip -DestinationPath data/tmp/v21-skill-forward-01`，exit 0。

最终按真实新项目布局从 ZIP 重新放入 `.agents/skills/`，在下列目录运行：

```text
D:/codex/autojobs/data/tmp/v21-skill-forward-01/sample-project
```

|完整命令（上述工作目录；python 为上述 3.12.7）|退出码|实际结果|
|---|---|---|
|`python .agents/skills/autojobs-automation/scripts/init_task.py --output tasks/installed-probe`|0|生成 main.py、autojobs.json、script_sdk.py、test_task.py|
|`python -m unittest discover -s tasks/installed-probe -p test_*.py -v`|0|3 通过、0 失败、0 跳过；0.423 秒|
|`python .agents/skills/autojobs-automation/scripts/build_task.py --source tasks/installed-probe --file main.py --output dist/installed-probe-v1.zip`|0|6265 字节、仅 3 个运行文件|

三项测试分别为：实际写出文本并核验内容；缺失 message 参数失败且不产出文件；已有输出保持原内容并报告失败。均通过真实子进程执行 main.py，核验本轮 run_id 与 SDK 协议，没有 Mock 核心逻辑。它们验证接入模板，不验证 Excel 业务。

在仓库根目录还以分发原目录直接调用过一次完整初始化/测试/打包，以及一次 `connection-probe-02` 完整流程，三项自测均通过（分别 0.371 秒、0.410 秒）。共 **3 个不同测试用例，执行 3 轮，即 9 次测试执行均通过**，不按 9 项业务覆盖统计。

复验与边界命令（工作目录为仓库根）：

```text
python data/tmp/v21-skill-forward-01/autojobs-automation/scripts/init_task.py --output data/tmp/v21-skill-forward-01/sample-project/tasks/connection-probe-02
python data/tmp/v21-skill-forward-01/autojobs-automation/scripts/build_task.py --source data/tmp/v21-skill-forward-01/sample-project/tasks/connection-probe-02 --file main.py --output data/tmp/v21-skill-forward-01/sample-project/dist/connection-probe-02-v1.zip
python -m compileall -q data/tmp/v21-skill-forward-01/autojobs-automation data/tmp/v21-skill-forward-01/sample-project/tasks
```

前两条在首次成功后各重复一次：均按预期 exit **1**，分别提示不覆盖已有目录、打包路径不合规；不是测试失败。第三条 exit **0**。重复拒绝后，归档仍为 6265 字节且摘要不变；包内 main.py 与初始化文件一致，SDK 与分发资产一致。

所有成功构建的接入样例摘要相同：`1366f6bc3d64a63a49175da03968d1331e447884fea5992ea98e574eccb57c9a`。ZIP 内容为 `autojobs.json`、`main.py`、`script_sdk.py`，不含测试、业务 Excel 或工作区内容。

归档审计使用标准库 `zipfile/json/hashlib/re` 的临时内联检查，通过 `@'…'@ | python -` 执行；逐项 assert 外部摘要、16项集合、15项 size/SHA、CRC、本地链接，最终 exit **0**。未安装审计依赖。一次早期审计输出封装因本机 GBK/UTF-8 不一致而 exit **1**：已打印完归档/链接/特征扫描结果，在打印子命令记录时触发 UnicodeEncodeError；这是评估封装问题，未把它计为包缺陷或通过。随后设置本次命令的 `PYTHONIOENCODING=utf-8`，以全新 probe 目录重执行并逐命令记录实际退出码，检查断言最终通过。

## 4. 协议事实核对

仅读取了获准的 `apps/backend/src/autojobs/api/open_routes.py`、`services/open_api.py` 和 `apps/mcp/src/autojobs_mcp/` 中相关工具声明；不从仓库其它实现补造包中缺少的业务能力。

|包内说明|限定源码证据|判断|
|---|---|---|
|POST tasks/{id}/runs 返回 202；结果未终态返回 202|open_routes.py:15,31,53-60|一致；202 不能当成功|
|status_url/result_url 相对 API 根地址|open_api.py:29-30|一致；保留反向代理路径前缀与末尾 `/`|
|状态查询不包含业务结果，result 接口返回整体结果|open_api.py:17-35；open_routes.py:49,60|一致；业务值在 SDK 结果的 result 字段内，即响应 result.result|
|同令牌 request_id 去重，换任务/参数 409|open_api.py:49-58|一致；比较完整覆盖参数，不可换号绕过|
|令牌仅查自己的历史轮次；任务白名单控制新运行|open_api.py:38-43,59-60|一致；API 令牌不能拿来查 MCP 试跑|
|参数数组完整替换，省略/null 默认|open_api.py:50；MCP task_tools.py:101-117|一致；调用方不可假设局部合并|
|新建定时关闭；更新为完整配置|MCP models.py CreateTask/UpdateTask；task_tools.py|一致；12个可写配置字段与文档一致|
|session/account/scope 与真实工具名称|MCP device_tools.py:16-22；task_tools.py|一致；包没有编造 API 令牌签发工具|

令牌寿命、500白名单上限、请求体限额、系统默认速率与秘密撤销全语义等，涉及获准源码范围之外的模块；本次只确认文档给出说明，不把它们写为已独立运行验证。真实服务版本及工具发现也未执行。

## 5. 应向模拟用户交付的方案与待补项

应先说明已有 MCP 连接继续复用，不要求重新交出令牌或重新配对电脑。完整 Skill 装入新项目，先用真实 `autojobs_session` 核对身份、权限和范围，再查询设备、解释器与既有任务；本轮受禁止联网约束，没有实际调用这些工具。

本地可以立即交付上述接入样例及任务包，并明确其仅写 message 文本。Excel 实现前应一次收齐：输入执行电脑的绝对路径、文件格式/工作表/表头与列名、脱敏样例、分组与汇总口径、缺失值及非法行处理、空结果判据、输出格式/目录/命名规则、同名及重复业务处理策略。如果包含订单金额，还须明确 Decimal 精度、舍入和展示规则，不能自行选定。未确认这些业务事实前不产出“汇总完成”的假实现。

之后使用真实任务 ID 上传业务包，保持 `schedule_enabled=false`；核验执行电脑 Python 与 Excel 解析依赖，再做环境检查、授权范围内准备、业务试跑。Excel 依赖应在明确格式与方案后选择和锁定，本次没有安装，也没有在模板包伪造该依赖。

外部系统使用另一套 API 凭据：先确认中台支持 **2.1**（旧 MCP 可用本身不能证明它已有 HTTP 入口），任务实际创建后由有权限用户在网页“API 接入”签发令牌，将该任务放入白名单并提供执行/读取权限，秘密留在调用方秘密配置。MCP 无签发能力，不能把原 MCP Token 填到 HTTP Bearer 上，也不索取聊天明文 Token。

调用方应生成并持久化 UUID 与业务号、任务 ID 和完整参数；请求 `POST <API根>/tasks/<任务ID>/runs`。超时沿用同令牌、同 UUID、同参数重试；保存 run_id，按相对 status_url/result_url 异步查询。有界等待、超时、429/503退避、非重试错误分类、同可信中台发送 Bearer 等都应在后续实际调用方代码和测试中体现。只有 state=succeeded、result.status=success 及真实文件/行数证据同时满足才报业务完成。本包提供协议文档和 JSON 示例，**没有预写的外部订单系统 HTTP 客户端实现与其测试**，需按对方技术栈另行开发，不能称这些代码已经交付。

“取结果”需补问是取 JSON 汇总/文件路径，还是取实际文件。2.1 HTTP 返回结果元数据，不传回 Excel 二进制；`D:\\...` 本地路径不是下载 URL。若订单系统需要取得汇总文件，必须另外确认可访问的共享路径或已授权的文件传输方案；不能承诺本平台有下载、回调或钉钉附件接口。参数也不能把调用方本地文件自动传到执行电脑。

## 6. 问题、未验证与质量状态

未发现本次限定检查范围内 P0/P1/P2 缺陷。没有修复实现或擅改文档。两个凭据体系、模板边界、异步结果及文件留在执行电脑的能力限制均已在包中明确，属于使用前提，不能因此判为包缺陷。完整业务和文件交付渠道仍为待确认事项，不能因包检查通过而判定业务交付通过。

未验证：真实 MCP 连接与权限、服务/执行端版本、真实 API 鉴权和限流、Excel 汇总/依赖、目标路径/共享权限、环境准备、真实任务试跑、外部订单系统调用、重复/超时/故障全链路、真实文件送达、外链网络可达、部署与生产恢复。后续应使用脱敏可清理数据在已授权环境完成，再以该 API 令牌实际提交的一轮证明 HTTP 链路；MCP 试跑不能替代。

发布/回滚：本次没有部署、数据迁移或配置变更，无生产回滚操作。仅有新临时产物及本报告，未删除任何原文件。后续代码或包字节变动须重新核对摘要及受影响流程，不能自动继承本冻结报告。

|质量项|本次状态|
|---|---|
|Codex 开发完成|仅接入模板生成与打包完成；Excel业务和HTTP客户端未开发|
|测试计划/用例已生成|是；本报告追踪表及包内3项模板自测|
|自动化测试已执行|是；3项用例×3轮全通过，另2项预期拒绝检查及编译/清单检查|
|人工验证已执行|无真实用户/执行电脑人工验收；本次仅独立阅读与自动检查|
|剩余未验证项|如上，真实业务与HTTP全链路均未验证|
|独立复核通过|分发/本地接入范围通过；完整业务不适用此结论|
|CI 通过|未执行|
|开发最终确认|未提供|
|人工代码评审通过|未执行|
|允许发布|本报告不授予发布许可；无生产操作|

**AI 自检结论：有条件通过（限本包分发完整性与新项目本地接入能力）；真实业务交付仍待业务事实和外部接入条件满足。** 下一门禁为补齐业务/文件交付约定、在授权环境完成 MCP 与独立 API 链路验证，再由用户验收。

Codex 自检通过不等于开发自测确认、人工代码评审、CI 验证或发布审批通过。

报告冻结：独立试用完成，此后不继续修改此报告或实现；输入归档摘要以第2节为准。
