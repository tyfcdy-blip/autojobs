# 2.1 升级编排与交付边界独立复核

日期2026-12-02；模式独立审查，等级L3。审查者实现了本轮probe及其测试，因此**不自审probe**；本报告只独立复核其他代理实施的server/support状态机及测试、包材料、公开Git候选和真实演练证据。未改被审查实现、未访问生产、未执行Git写操作。

## 当前结论

编排源码与独立单测未发现未关闭P0/P1；候选r2三组真实演练及最终Git暂存清单已核证，当前本地技术门禁有条件通过。不能以单测或压缩包可解压替代实际迁移/恢复验证。

## 编排与数据边界

- `supported_source`明确只接受0004/0005并调用精确数据库身份检查；0002/0003旧现场拒绝并提示先使用2.0.1包。迁移源/目标为0004/0005，resume同样不接受其他中间版本。
- 首先核对上一complete记录、当前容器镜像及Compose来源。使用真实active override，父journal存入本轮previous.json；proxy只从已核验的上一轮after摘要承接，recovered则另检查protected与旧首页后承接before摘要，不修改原安装状态。
- 活动轮次使预检拒绝；冻结后再次检查并备份。候选镜像以不可变ID固定，迁移前还比较原数据库及有效配置快照；所有旧配置、环境、runtime及历史恢复材料持续受摘要保护。
- `migration_started`先落盘再调用固定镜像内迁移入口；support把冻结的identity/settings/environment摘要传入显式guard接口，不创建或接受任意外部数据库命令。事务容器按唯一operation_id命名/标记，清理前核验image和事务归属，超时不能被解释为数据库未执行。
- 迁移开始后recover永不直接启动旧程序，保持migration_blocked；resume先校验同包、安装身份、文件和现有旧/候选容器归属及runtime，再停止/继续。尚未开放时核对旧数据投影和API初态；已经开放时只允许目标0005，保留合法新写入，不恢复备份覆盖数据库。
- 同schema0005更新分支保留原严格whole snapshot规则，不执行DDL，也不把已有API令牌当作“应为空”而错误删除。重复同包complete提前核验并返回，不重复迁移或重建配置。
- 迁移guard本身由本报告审查者实现，本报告不对其作独立结论；这里仅核对server/support确实传入冻结预期、固定镜像并消费投影/初态合同。该模块应由主线或其他作者复核。

## 实际独立验证

在当前Windows工作区执行：

```powershell
$env:PYTHONUTF8='1'
uv run --project apps/backend --frozen pytest tests/integration/test_upgrade_server.py tests/integration/test_upgrade_nginx.py tests/integration/test_server_bundle.py tests/integration/test_install_nginx.py -q --junitxml=docs/delivery/2026-12-02-v2.1-release/flow-review-tests.xml
uv run --project apps/backend --frozen ruff check config/deploy/upgrade_server.py config/deploy/upgrade_support.py config/deploy/upgrade_nginx.py
```

实际221通过、0失败、0跳过，2.78秒，退出0；Ruff退出0。这些用例的Docker/数据库/网络是隔离边界，不能冒充真实外部环境通过。没有重复执行本人probe用例作为独立证据。

只读流式核对`data/tmp/v21-release/AutoJobs-Upgrade-2.1.0-20261202-r2`：22份负载的大小与SHA全部一致，归档23文件（含manifest），无重复/链接/绝对路径或父路径穿越，归档逐份内容与清单一致。server/support/nginx三文件与当前源码逐字一致，宿主Python3.6语法解析通过；外层校验文件为UTF8/LF且与压缩包匹配。

- 压缩包63,607,979字节。
- SHA256：`053d1a351edf52eddff3dc63a70b035421cf8d24f76b1d25bd40d7542e70f0c7`。
- manifest SHA256：`6026f45602bfe067a8828c9e2a91d607ef4052308f4a6283edd8f83005c98e33`。

公开modified/untracked候选71个文件经只读强特征扫描，实际API/MCP令牌格式、私钥、GitHub令牌未发现命中。带口令数据库URL/完整机器人URL特征仅在5份测试或夹具文件的7行中出现，每行都有synthetic/fixture/invalid等合成标记，未回显其内容。此为公开候选检查，不读取忽略的私有运行配置；最终暂存后仍需核对名单，不能据此保证未来新增材料没有秘密。

另只读核对实际演练程序设计：先真实旧版→1.1→2.0→2.0.1，再由2.0.1创建普通成员及平台/个人MCP令牌、带420秒等待与签名的禁用机器人，随后升级2.1。程序比较账号/任务/通知/MCP列表旧值、完整数据投影/序列/runtime/ACL/历史备份，并实际调用原MCP令牌及新增API（幂等、编辑白名单、查询和取消终态）。本段为代码设计复核，尚不代表执行结果。

## 三组真实演练证据核验

本审查者实读`rehearsal/summary.json`、三个r2目录的results/invocation、专项故障/错库回执及演练程序的实际断言；未自行重跑完整Docker夹具，不把主线证据核验称为独立执行。

- 三份summary均exit0，results均passed=true、cleanup=true、cleanup_failures空。三份invocation的harness SHA都等于当前脚本实算`8290bc725eabfd91cfdbd2b7a1dcf0f15d22dec9a704185305b0236616ed51e0`，候选manifest均等于本报告r2摘要；没有用r1回执代替r2。
- normal实际从旧安装依次升到2.0.1，再由2.0.1创建成员/个人及平台MCP令牌、归属任务、420秒等待的禁用签名机器人；2.1迁移后保存的legacy投影与冻结原全表/列/序列/配置摘要一致，API新增初态检查通过。旧密码/会话/设备身份、MCP令牌、机器人密文与签名、历史备份及原配置保留，原库ACL及共享服务ID/StartedAt不变。
- failure实际在schema0005提交后命中候选验证故障，回执明确migration_blocked、服务冻结、recover拒绝降级，随后同包resume complete并保留原备份。
- target-change在真实迁移子进程启动边界变更夹具连接；真实guard拒绝，源仍0004，错误目标public表/序列数0，原环境字节恢复，冻结后同包resume完成。没有误迁移另一库后再靠清理伪造通过。
- 每场景备份实际恢复到隔离新库并核对旧表/序列；恢复使用no-owner/no-acl，原库ACL未变和TOC材料保持独立核对，不能声称跨主机角色/授权已完整恢复。
- 实际HTTPS验证原MCP身份及新MCP来源，API令牌触发source=api、同号幂等、编辑空白名单后保留旧结果查询且拒新触发、取消后返回终态200；本部署演练结果为cancelled/null，不伪称额外执行业务脚本。脚本成功结果链路来自先前开发期真实HTTPS子进程测试，另有303项完整回归证据。

## 未验证及责任边界

最终Git暂存247文件已通过`git show :path`/`git cat-file --batch`直接读取blob核证，与主线暂存名单一致；不依赖工作区文本替代暂存内容。全部166份rehearsal路径JSON（164场景文件及summary/static记录）可解析；完整API/MCP令牌、GitHub令牌、私钥、Fernet敏感密文特征、原始秘密JSON字段和私有路径检查无命中。7行URL凭据特征仍仅为上列5个测试/夹具的synthetic标记，未回显内容。当前源码/配置/脚本/测试的限定cached差异检查退出0。开发轮backend-initial.xml的原始失败SQL/异常堆栈有两处尾空格，完整cached空白检查不为0；实读检查确认仅原始证据格式问题，可作不阻断P3保留，不能因此修改失败事实或宣称全仓空白检查无告警。此后如主线新增文件，仍应核对新增范围。

Git推送、实际CentOS7服务器、生产资料/群通知、人工代码评审、用户验收和CI尚未由本报告核证。原数据备份恢复使用no-owner/no-acl，只能证明内容/序列恢复及原库ACL未变，不扩大为跨主机权限恢复已验证。源码、独立单测、候选包和主线三组真实迁移/恢复证据已核证，无已知未关闭P0/P1；生产仍需现场check和实际执行回执。

Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。
