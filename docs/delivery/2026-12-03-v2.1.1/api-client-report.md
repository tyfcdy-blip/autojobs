# API 下载示例交付记录

日期：2026-12-03。模式：全过程开发。范围：L2 文档内可执行示例，不修改平台鉴权、运行规则或真实外部系统。父任务指定基线 `b0dd55c`，当前协作分支 `codex/v2.1.1`。只新增 `docs/user/api-client.py`、`tests/unit/test_api_document_client.py` 与本记录；未回退其他协作者差异，未提交、推送、部署。

## 实施与测试计划

编码前已向主 agent 提交计划：先核对 open_routes/open_api/parameters 与 external-api 文档，使用标准库编写唯一共享代码源，再通过实际 main CLI + HTTP 边界替身测试编码、URL、安全与结果判定。以合法虚构 UUID、`.invalid` 域名、临时参数文件和测试 Token 测试，不连接真实系统；文件自动清理。

|任务/用例组|实现|测试与实际结果|
|---|---|---|
|C01 提交和参数语义|submit；省略默认参数，显式空数组保留|POST 路径、请求体全量比较、3类型参数/空数组通过|
|C02 查询和判定|result；HTTP200+finished+state+ScriptOutcome 双重成功|GET、202非成功、各失败终态、成功/失败冲突、reconciling 通过|
|C03 调用方幂等边界|必须传 UUID request-id，不自动重试 POST|异常后仅1次POST，等待/续查仅GET通过|
|C04 地址和凭据保护|HTTPS 完整根地址，拒绝控制符/userinfo/query/fragment/歧义路径|恶意根地址网络前拒绝；响应URL忽略；Token不出现在输出中，通过|
|C05 TLS和跳转|默认验证证书及hostname；NoRedirect|实际构建 opener 后检查 handler/context；5种跳转策略拒绝通过|
|C06 错误与输入|固定安全错误、输入基础shape、2MiB HTTP响应上限|非法参数、缺文件、UUID、等待范围、HTTP 12种状态、TLS/网络/超时/协议异常和坏JSON通过；接近1MiB脚本结果加外层元数据可读取，超2MiB拒绝|
|C07 有限等待|0–300秒轮询期限、每次请求最多15秒socket超时、查询5秒间隔|虚拟时钟验证期限、完成/失败、缺run-id终止通过|
|C08 输出脱敏|输出允许字段（含error_code/message），递归遮蔽秘密字段/原Token/Bearer文本|嵌套列表对象脱敏与正常count保留；超时result=null仍保留诊断且消息秘密遮蔽，通过|

## 实际证据

环境：Windows、Python 3.12.7；工作目录 `D:\codex\autojobs`。

- `python -m unittest discover -s tests/unit -p test_api_document_client.py -v`：最终复验退出码0，24通过、0失败、0跳过（多个用例包含边界子用例）。
- `python -m compileall -q docs/user/api-client.py tests/unit/test_api_document_client.py`：退出码0。
- `python docs/user/api-client.py --help`：退出码0，展示submit/result说明。
- `git diff --check`：退出码0；只提示其他协作文件换行转换，不代表其内容已独立复核。
- `apps/backend/.venv/Scripts/ruff.exe check --config apps/backend/pyproject.toml --select I --fix docs/user/api-client.py tests/unit/test_api_document_client.py`：仅修正两文件导入顺序，退出码0；随后去掉 `--select I --fix` 使用完整后端规则再次检查，退出码0，All checks passed。修正后21项单测再次全部通过。

独立复核两项P2已修复复验：HTTP响应从1MiB调整到2MiB（脚本结果本身1MiB，外层元数据需要额外空间）；输出补充安全处理后的外层error_code/message。新增3个自动化用例，24项回归通过；完整后端Ruff规则与compileall再次退出0。

最终冻结 SHA256：

- `docs/user/api-client.py`：`F538EAD5F41D42F76513DADC2CE2A3CF10664F953BEBEC8CC1C800BF5BF991C3`。
- `tests/unit/test_api_document_client.py`：`3E40133CF82F829431994DD23AF5C75A3552B716861D611668FC8BE39F1CC7BF`。

没有引入第三方运行依赖。HTTP mock仅替代网络边界，真实运行 CLI 解析、配置验证、请求构造、标准库 TLS opener 构造、JSON 编解码、业务判定和脱敏。未验证真实本地TLS握手、真实API、生产网络、服务器幂等数据库事务、浏览器下载/内嵌联动。该部分由主任务集成验证；无数据库变更，不涉及数据恢复/生产回滚；撤回新示例及文档引用可回滚本工作包。

`--wait-seconds` 控制轮询调度期限；标准库 socket timeout 控制阻塞网络操作，不能承诺恶意服务器持续逐字节发送时的绝对墙钟硬截止。示例也不能识别任意业务数据中未知格式的秘密；调用方仍须避免把秘密放进脚本结果。

## 质量状态

- Codex开发完成：是；测试计划/用例已生成：是；自动化已执行：是。
- 人工验证：未执行；独立复核：交主任务审查；CI：未执行。
- 开发最终确认/人工代码评审/允许发布：未提供，不推测通过。
- 未关闭P0/P1：本工作包未发现；真实网络与页面集成仍未验证。
- AI自检：有条件通过；下一门禁：主任务集成验证及独立复核。

Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。
