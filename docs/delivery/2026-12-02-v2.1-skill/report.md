# 2.1 Skill 分发交付

日期2026-12-02；规则1.0.0；全过程开发，L2（分发协议说明和多文件引用），不改认证、数据库、MCP运行时或生产配置。基准`codex/v2.1` / `2e72b3ffc702ef6ee5867f886d3683fb30f31862`，开工干净。用户反馈服务器已更新，本轮未访问生产验证该反馈。

## 一、任务闭环

旧Skill的MCP上传、试跑和定时入口兼容2.1，有效连接/令牌不需要重建。本轮交付新的完整2.1.0 Skill；基础流程继续兼容2.0/2.0.1，新增外部HTTP章节要求服务器2.1。不自动覆盖用户级已安装副本或同事本地自定义Skill。

|追踪|实现|用例与证据|状态|
|---|---|---|---|
|SK21-01 协议事实|SKILL.md、connection/deployment/external-api参考|对照真实MCP工具和HTTP路由/服务；两类令牌隔离、无虚构签发工具、202不作成功|主线核对完成|
|SK21-02 参数恢复|references/external-api.md|默认/null/空数组/整组替换、原UUID重试、结果两层、API根地址、凭据/历史结果范围|主线与独立试用核对完成|
|SK21-03 分发回归|build_mcp_bundle.py版本与白名单；现有辅助程序/SDK不改|既有37项集成全过；真实2.1包清单、源码、SDK、链接、秘密特征、LF校验|完成|
|SK21-04 同事更换/新项目|新项目指南及包内连接说明|完整目录替换、保留配置，独立解压初始化/子进程测试/打包|完成，限定本地接入范围通过|

包内补充1.1共享环境与2.0.1离线等待/渠道删除的实际维护说明，运行来源区分manual/schedule/mcp/api。MCP工具版本和数量没有因本次文档更新而改变；不宣称有API令牌MCP工具。没有新增HTTP客户端实现或第二套脚本协议，调用方按实际业务编写代码。

## 二、测试证据

Windows本地Python3.12.7、uv0.11.15；全部为合成/临时目录数据，无生产Token或业务文件。相关命令与结果：

```powershell
$env:PYTHONUTF8='1'
uv run --project apps/backend --frozen pytest tests/integration/test_mcp_bundle.py -q --junitxml=docs/delivery/2026-12-02-v2.1-skill/bundle-tests.xml
python C:/Users/JIE/.codex/skills/.system/skill-creator/scripts/quick_validate.py skills/autojobs-automation
python -m compileall -q scripts/build_mcp_bundle.py skills/autojobs-automation
uv run --project apps/backend --frozen ruff check scripts/build_mcp_bundle.py
python scripts/check_project.py
git -c core.safecrlf=false diff --check
python scripts/build_mcp_bundle.py --output data/tmp/v21-skill-release-01
```

以上退出0；测试37通过、0失败、0跳过（4.16秒），见[bundle-tests.xml](bundle-tests.xml)。Skill结构校验输出Skill is valid。集成测试实际解压Skill至新项目、初始化、启动子进程执行模板3项自测和构造服务器共享校验器接受的任务ZIP；MCP上传网络边界使用FakeMCP，未模拟掉打包/SDK/业务子进程。模板只验证接入与文件写入，不把它称为Excel业务实现。无新增运行时逻辑，不新增逐字匹配文档的测试。

正式ZIP逐个核对15负载与1清单文件（共16）：清单SHA/长度、当前Skill源字节、唯一SDK源、Markdown相对链接及LF校验文件，均通过。公开秘密特征扫描无完整API/MCP/GitHub令牌或私钥命中，显式白名单不包含本地配置。见[artifacts.json](artifacts.json)；该扫描不是所有任意格式秘密的通用证明。

Ruff退出0、All checks passed；模板检查退出0（38必要文件、13目录、配置有效，仅模板检查，不冒称全站链接/业务验证）。真实API/MCP权限和结果协议沿用上一轮2.1证据，本轮只修改分发说明，不重复声明生产真实调用已通过。

[独立正向试用](independent-forward-review.md)已冻结，绑定同一正式包摘要。评估者仅获得包、合成业务请求和限定核对源码；未给期望答案，也未用主线测试冒充独立执行。实际安装至独占新项目`.agents/skills/`、初始化、3项真实子进程自测和打包均退出0；重复3轮仍是3个不同用例，不计为9项覆盖。重复初始化/同路径打包各预期拒绝一次exit1，编译及归档核验exit0。17个Markdown相对链接与14处显式引用核对通过；无P0/P1/P2。原审计封装曾因GBK输出异常exit1，已以UTF8及新目录重跑通过，该封装失败未计作测试通过。评估没有开发真实Excel业务或外部HTTP客户端，模板成功不代表这些业务已实现。

## 三、交付与风险

产物：`data/tmp/v21-skill-release-01/AutoJobs-MCP-Skill-2.1.0.zip`，38060字节，SHA256 `686a4326477b5336b8af791b823586499f4d285b4dc948e9206132b37b7fa99e`；同目录`AutoJobs-MCP-Skill-2.1.0.SHA256SUMS.txt`。包只含公开Skill、模板、SDK和原有标准库辅助程序，不含中台账号、令牌、Webhook、设备身份或环境。源码分发器读取唯一SDK源，无额外依赖、第三方运行代码或许可变更。

同事先校验包，旧目录备份到发现目录以外，再比较自定义内容后替换完整`autojobs-automation`目录，重新打开会话。原MCP配置与有效令牌沿用；用户级安装与项目级安装沿用既有一种路径，避免同名双份。可恢复旧Skill目录回退说明；中台任务/定时/配对不会因此更改。不把此操作当成服务器更新或执行端升级。

草稿核对中发现离线等待下限与结束状态拼写不符真实实现，已在正式包生成前改为60至86400秒及queue_expired/stopped/missed等实际枚举；未发布错误草稿。当前无已知未关闭P0/P1。实际同事机器发现/环境变量注入、真实服务器API授权联调和实际业务执行未验证；本轮未请求、打印或更换真实秘密。

Git回执：15份公开文件提交为`39bcf128ee047dd49cfeb8efa35c71e2ac7bec76`（`docs: update AutoJobs skill distribution for 2.1 HTTP workflows`）。2026-12-02通过`pwsh -NoProfile -File scripts/github_sync.ps1 -Action push`推送官方远端`https://github.com/tyfcdy-blip/autojobs.git`的`codex/v2.1`，退出0；随后`-Action check`退出0，远端摘要与本地HEAD一致，`git status --porcelain`为空。15份暂存内容再次扫描，完整秘密特征及私有配置路径命中均0，`git diff --cached --check`退出0。此段回执单独补充文档提交，不改变已验证ZIP或应用镜像；未合并main、未创建tag或GitHub Release。

## 四、质量状态

|项目|状态|
|---|---|
|Codex开发完成|是，Skill与正式ZIP已生成|
|测试计划/用例生成|是，见[plan.md](plan.md)|
|自动化测试执行|是，37项集成与结构/编译/包核对通过|
|人工验证执行|未执行；用户仅反馈服务端已更新|
|剩余未验证|同事真实客户端、生产API联调、真实业务与CI|
|独立复核通过|是，独立分发/本地接入范围有条件通过；真实业务/外部联调未验证|
|CI通过|本轮未验证|
|开发最终确认|待用户/同事验收|
|人工代码评审通过|未执行人工评审|
|允许发布|本地分发门禁通过，可交付此包；不包含生产操作或人工批准|

AI自检有条件通过，无已知未关闭P0/P1。下一门禁：同事更换Skill后在新会话确认连接并按真实需求试用。

**Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
