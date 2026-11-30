# AutoJobs 1.1：已有服务器保留配置升级

本包用于已有实例升级。**不要运行 `install.sh install` 或 `install-container.sh install`，不要把新包覆盖到旧目录。** 原库、账号、电脑配对、脚本、参数、定时、环境绑定和钉钉配置全部沿用。

## 升级方式

保留旧安装目录，将本包上传到其旁边并独立解压。历史旧目录为 `/mnt/docker/muyaju/autojobs/AutoJobs-Server-20261123-Installer-v2`；如现场改过，以实际包含 `.autojobs-install/state.json`、`.env.shared` 和 `compose.shared.yml` 的目录为准。不要发送这些秘密文件的内容。

本包提供 `upgrade.sh`，可直接在CentOS7的Python3.6或以上运行，使用标准库，不升级系统Python。它从旧安装状态读取数据库、项目名、Nginx、网络和公网地址，不用新包默认配置覆盖现场值。

在新包解压目录先检查：

```bash
bash upgrade.sh check --installed-dir /mnt/docker/muyaju/autojobs/AutoJobs-Server-20261123-Installer-v2
```

检查通过，在维护窗口执行：

```bash
bash upgrade.sh apply --installed-dir /mnt/docker/muyaju/autojobs/AutoJobs-Server-20261123-Installer-v2
bash upgrade.sh status --installed-dir /mnt/docker/muyaju/autojobs/AutoJobs-Server-20261123-Installer-v2
```

维护时不要提交任务、上传脚本、编辑配置或登录管理操作。保持执行电脑原程序运行即可；中台短暂重启后，原配对身份可继续连接。没有要求重新配对。发现排队、执行中、停止中或待核实轮次时升级会拒绝，不会为了升级强制取消任务。

## 配置保护

- 原 `.env.shared`、完整Compose、安装状态、数据库连接与通知密钥不重建；只通过专用override替换API/control镜像。现场未知环境变量、自定义资源限制等以原配置为准；无法完整核验时拒绝升级。
- 不运行建库、迁移、创建账号、重置密码或保存任务配置。冻结服务后核对所有表及序列摘要，新版再读回比对，并验证原机器人密文能用原密钥解密。
- 定时启用状态、每天时间、参数和 `next_scheduled_at` 原值保留，不通过批量暂停/重新保存计划完成升级。停服跨过计划时点时，按原排队等待时限处理，不承诺维护期间零漏跑。
- 只备份专用AutoJobs库，不碰共享PostgreSQL数据卷，不重启共享数据库或Nginx。原站点、证书和代理配置保持，网页只增加新静态资源并原子更新首页，旧资源保留。
- 自动备份和升级日志保存在旧目录 `.autojobs-upgrade/`，目录700、秘密文件600。不要把整个备份或目录上传聊天/Git；里面含数据库及密钥恢复材料。升级日志输出摘要，不输出密码或Webhook。
- 数据库备份保留AutoJobs库及对象的所有者、授权和注释；不导出共享PostgreSQL全局角色密码，不是其他项目或整个数据库集群的灾备。升级本身不修改角色或授权。
- 原安装shell入口会保留备份并加防误用保护，避免误执行旧start降回旧程序。升级后统一使用本包upgrade入口，不再直接运行旧 `install_server.py` 或手动套用旧Compose启动镜像。Docker正常重启沿用现有容器的已升级镜像。

## 失败与中断

开放新版服务前失败，会在安全条件下恢复旧程序及首页，原数据库不回写。恢复要求备份及归属核对通过；若已经开放新API，先冻结服务核对全表摘要，发现新写入即拒绝自动降级，避免丢失真实数据。

需要检查中断现场时先执行status；仅在脚本说明可以恢复时执行：

```bash
bash upgrade.sh recover --installed-dir /mnt/docker/muyaju/autojobs/AutoJobs-Server-20261123-Installer-v2
```

不要删除升级日志或备份后重跑，不要运行 `docker compose down -v`，不要自动整库覆盖。1.1开始产生Cron、删除任务标记或静默通知状态后，旧程序不能直接兼容这些新状态；成功升级后的业务回退需单独核对，不等于中断恢复。

如果状态为 `recovery_blocked`，可能只是执行端已恢复心跳、产生了新记录。脚本宁可保留新数据，也不会强行降级。修复输出所指的配置、证书或网络问题后，可使用同一完整升级包继续新版：

```bash
bash upgrade.sh resume --installed-dir /mnt/docker/muyaju/autojobs/AutoJobs-Server-20261123-Installer-v2
```

`resume`会重新核对包、配置、镜像和当前数据库兼容性，继续启动新版API及调度，不用旧备份覆盖新数据；不用于把成功升级的实例降回旧版。无法通过核验时保持调度停止，请保留错误输出核查，不要强行删状态。

当前自动流程支持原标准部署及能完整核验的内联自定义配置。如果现场另用了Compose的 `env_file/include/extends/configs/secrets`、额外服务挂载、自动构建或拉取策略等，预检会说明不支持并停止；应先适配这些实际配置的备份与恢复，不能删配置来绕过检查。

## 升级后核对

1. 原账号能登录；任务数量、默认参数、定时启用状态和下一次计划合理。
2. 原执行电脑自动上线，名称/身份保留；不需要重新生成配对码。
3. 机器人仍显示原启用状态/签名配置；升级检查只做解密，不自动向群发送测试消息。
4. 原版本包、历史运行及环境绑定仍能查看；先用合成任务验证再恢复日常操作。
5. 其他服务器项目仍能打开。保留升级输出，核对“成功”后再进行GitHub同步。

仅升级服务器仍可连接旧执行端；要获得执行端心跳容错和完整任务环境复用，需再升级电脑上的执行程序。电脑升级必须保持原电脑、Windows用户、安装目录、bundle-config/CA、state、配对、账本、受管环境及业务文件；不要把新包解压到新目录后重新配对来替代原地升级。
