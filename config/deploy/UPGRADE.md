# AutoJobs 2.1：已有2.0/2.0.1保留配置升级

本包支持数据库版本`0004_account_ownership`到`0005_external_api`的显式迁移，或已在0005的同结构更新。**不要运行install/install-container的install，不覆盖旧安装目录，不重建账号或执行电脑配对。**

## 已确认的共享站点变更

仅对上次已完成的0005现场，可在check/apply显式提供`--accept-site-sha256 <事先核对并批准的64位小写SHA256>`。默认仍拒绝配置漂移；不得动态计算当前SHA后自动接受。除共享site外的原配置、备份、身份、原首页必须一致，AutoJobs代理片段须完全不变。本路径不写片段、不重载Nginx，保留当前其它项目配置。新事务保存独立私密接纳回执与原journal原文，历史状态不回写。

批准后全配置图在本次切换窗口内持续核验，未知变化会阻断。已安全恢复的同包重试沿用原批准材料，不放宽其它门禁；未完成阶段不能借新批准覆盖现场。原始备份与回执必须保留。没有shared-site漂移时无需提供该参数。

## 执行方式

将包上传并独立解压到原安装目录旁边。原目录通常为`/mnt/docker/muyaju/autojobs/AutoJobs-Server-20261123-Installer-v2`，以实际含`.autojobs-install/state.json`、`.env.shared`和`compose.shared.yml`的最早安装目录为准；不能填写上一次升级包目录。

本入口兼容CentOS7的Python3.6及以上标准库，不升级宿主Python。从新包解压目录运行：

```bash
installed_dir=/mnt/docker/muyaju/autojobs/AutoJobs-Server-20261123-Installer-v2
bash upgrade.sh check --installed-dir "$installed_dir"
bash upgrade.sh apply --installed-dir "$installed_dir"
bash upgrade.sh status --installed-dir "$installed_dir"
```

只有check通过才apply。运行、排队、停止中或待核实轮次会阻断，不为升级强制取消任务。维护窗口内不要登录修改配置、上传脚本或提交新任务，执行电脑保留原程序即可。停服跨过计划时点仍按原排队期限处理，不承诺零漏跑。

0002/0003旧源或其他未知版本不由本包直接处理。仍在1.1时先使用已验证2.0.1包完成更新并确认complete；上次迁移中断则先用上次同包resume处理。不要删除current.json或改写alembic_version绕过检查。

## 数据与配置保护

- 原完整Compose、环境变量、数据库URL、通知密钥、网络、安装状态及历史升级记录保持。专用override只更换本应用API/control镜像，不重启共享PostgreSQL/Nginx容器，不改变其他项目。
- 冻结API及control后备份专用AutoJobs库、程序/静态首页及配置。备份保留所有者、授权和注释材料，不导出共享集群全局角色密码；不触碰共享数据库数据卷。
- 同一数据库连接内核验安装身份、设置及环境摘要，然后执行固定0005迁移。新增api_tokens表、runs的api_token_id/external_request_id及唯一关联、audit_events的可空details；不创建API令牌或修改原任务。
- 迁移后逐表比较全部原列（含未知扩展列）、原序列及有效设置，检查新增表为空、新增列为NULL。已有成员/停用账号、MCP令牌、任务归属均为原数据保留，不要求重置为迁移初态。通知配置必须能用原密钥解密。
- 新增两个API策略默认设置单独核验，不把原版本没有这些设置误认为配置丢失；除这两个已知新设置外原设置摘要不放宽，全部AUTOJOBS环境变量仍完整比较。
- 任务包、参数、默认目录、环境绑定、定时启用/每天或Cron及下一次计划、账号密码、会话、设备令牌全部沿用；不批量暂停或重新保存计划。执行电脑不需要重装或重新配对。
- 原MCP路由沿用已验证上一完成记录的摘要；不以初次安装旧片段覆盖新版。仅切换本应用静态资源和首页，保留旧资源、共享站点及证书；nginx配置通过检查才热重载。
- 备份和私密状态在旧目录`.autojobs-upgrade/<本轮标识>/`，目录700/文件600；不要公开上传、发聊天或提交Git。脚本只输出脱敏摘要。
- 原安装入口加防误用保护，避免误运行旧start降级；更新后统一使用本包upgrade入口，不手动套用旧Compose启动旧镜像。

## 失败和恢复

迁移开始前失败且满足安全校验时可恢复原程序。**迁移一旦开始，无论命令是否超时，都禁止自动换回旧程序或整库覆盖。** 中断现场保留备份和journal，先查看status。状态migration_blocked表示服务冻结，修复错误所指的原因后使用同一完整包继续：

```bash
bash upgrade.sh status --installed-dir "$installed_dir"
bash upgrade.sh resume --installed-dir "$installed_dir"
bash upgrade.sh status --installed-dir "$installed_dir"
```

resume重新核对身份、配置、包和当前schema，继续同一2.1版本，不覆盖原数据库。新API已开放时合法API令牌/调用、MCP和设备心跳等新写入全部保留。未知变化或核验失败仍保持冻结，不能删除状态强行重装。

不要运行`docker compose down -v`，不要自动恢复备份覆盖现库。灾难恢复先停写，将备份恢复到隔离库核验；有新令牌/调用时恢复旧备份会丢数据，业务恢复必须单独分析。0005迁移本身也会在API凭据或新API/MCP来源记录存在时拒绝破坏性降级；不能只换旧镜像冒充安全回退。

## 更新后确认

1. status为complete，强制刷新网页，原账号能登录、成员权限及MCP令牌保持。
2. 原电脑自动上线，原任务、版本包、环境、参数、定时及下一计划合理，不重新配对。
3. 通知渠道原启用/签名/离线等待配置保留；更新不向真实群发送测试通知。
4. 新增“API接入”，可配置任务白名单、创建/编辑/撤销API令牌，执行记录有四类来源。用合成任务测试新API，API根地址从页面复制并保留部署前缀与末尾斜杠。
5. 其他服务器项目能正常访问。保留脱敏更新输出供生产回执，自动化本地演练不代替现场与人工验收。
