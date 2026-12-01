# MCP 上传独立审查问题修复与复验

模式：修复与复验。范围：`apps/mcp/` 上传工具与客户端接口，后端 `RestBridge.authorize` 由对应工作包实现。该修复不访问生产、不改变任务包协议或既有任务配置。

## 缺陷及修改

独立审查发现P2：异步工具内同步执行 Base64/ZIP 校验会占用事件循环；只读令牌也会先做昂贵的解码，随后才被后端权限拒绝。

修复顺序为：

1. `AutoJobsClient.authorize("POST", version_path)` 在处理包之前检查实时令牌和作用域；失败以安全 ToolError 返回，不接触解码器。
2. 使用 `anyio.to_thread.run_sync` 执行既有 `decode_package`，每个MCP实例限制同时两项校验，避免占满线程。
3. 实际版本写入仍调用桥接 `request`，业务事务再次校验令牌，不能凭解码前的结果跳过撤销/过期检查。

AnyIO 已是 SDK 依赖；因代码直接使用，显式登记 `anyio>=4.9,<5` 并刷新独立锁文件，没有新增第二套线程或依赖运行体系。

其他工具同步处理主要为最大32KiB/64项参数和小型配置转换；未发现与上传解压同级的无界本地处理。SDK负责结果序列化，桥接层已有4MiB响应上限，此次未扩大到无关框架重构。

## 用例与实际证据

新增的3项测试使用真实 SDK Client/工具协议，隔离HTTP桥边界与人为延迟的解码器；不把mock结果当作生产授权通过：

| 用例 | 输入/过程 | 结果 |
| --- | --- | --- |
| `test_upload_rejects_scope_before_decoding` | authorize拒绝、解码器一旦调用即报断言失败 | 返回MCP_SCOPE_DENIED，未调用解码器或实际写入 |
| `test_upload_decode_does_not_block_other_tools` | 解码线程等待释放，期间并发读取任务 | GET在上传未完成时返回；校验线程不是事件循环线程 |
| `test_upload_rechecks_authorization_after_decode` | 前置鉴权成功，解码期间撤销身份 | 实际request返回MCP_TOKEN_INVALID，工具isError=true |

实际命令（仓库根目录，Windows/Python3.12）：

```text
uv run --project apps/mcp --frozen pytest apps/mcp/tests -q --junitxml=docs/delivery/2026-11-30-v2.0/mcp-tools-final.xml
uv run --project apps/mcp --frozen ruff check apps/mcp/src apps/mcp/tests
uv run --project apps/mcp --frozen mypy --config-file apps/mcp/pyproject.toml apps/mcp/src
uv build --project apps/mcp --out-dir data/tmp/v2-mcp-build-final
```

全部退出0。pytest 96通过、0失败、0跳过，2.44秒；ruff通过；mypy检查9个源码文件通过；wheel和sdist构建通过。最终XML见本目录`mcp-tools-final.xml`。早期93项结果保留于`mcp-tools-tests.xml`，不覆盖旧证据。

真实HTTP/PostgreSQL桥接权限、事务锁与撤销竞态由后端集成工作包复验，不能仅以本测试替代；生产数据/通知未验证。Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。
