# 1.1 保留全部配置升级：验证与交付记录

后续状态：2026-11-30用户提供生产升级及`status=complete`回执，公网只读检查也通过，见 [生产回执](../2026-11-30-v1.1-production/README.md)。本文保留2026-11-28打包时的测试、风险和质量状态，不回写历史验证结果。

日期：2026-11-28。模式：全过程开发。等级：L3，涉及存量数据、部署切换、共享基础设施和恢复边界。本记录仅描述本地开发及隔离演练；生产现场结果另行登记。

## 任务闭环

用户授权打包更新生产，要求所有配置兼容。基准为 `codex/v1.1`、`d8c2458b6cec7db0acf929cb0848c3a900fb58a1`；工作树已包含前一阶段开发并本地验证的六项优化，本次不覆盖这些改动。原部署使用共享Nginx/PostgreSQL、CentOS7/Python3.6，不能套用全新安装流程。

实施与用例矩阵见 [production-upgrade-plan.md](production-upgrade-plan.md)。本次修改范围：`config/deploy/upgrade*`、`UPGRADE.md`、服务器打包入口、升级探针及升级测试、旧安装夹具的可选验证钩子、相关运维说明。未改变业务数据库结构，未访问生产库、修改真实账号、重配执行电脑或向真实钉钉群发消息。Git未提交或推送，按用户原约定在生产升级结果确认后再同步。

升级采用原Compose和原环境文件，仅叠加程序镜像；原安装身份、密钥、网络、资源设置、账号/会话、设备token、任务整个配置、参数、全部历史版本包、每日计划及下一次时间、环境绑定、机器人加密配置均进入保护范围。不能完整核验的现场扩展配置直接拒绝，不替换为默认值。

## 测试证据

最终故障场景 `data/tmp/v11-upgrade-check-09/` 和正常场景 `data/tmp/v11-upgrade-check-10/` 均完整通过，退出0，`passed=true`、`cleanup=true`、无清理失败。两次使用同一固定r5包从真实旧版安装升级，测试数据均合成，未访问生产或本机验收库。正常场景首次apply到达complete，未调用resume。脱敏结果归档为 [upgrade-fault-final.json](upgrade-fault-final.json)、[upgrade-normal-final.json](upgrade-normal-final.json)、[upgrade-normal-completion.json](upgrade-normal-completion.json)。

01至08失败证据完整保留，不能作为通过记录：01/02为Python与Compose兼容缺陷；03为测试包装器CRLF；04后期故障范围过宽；05为Docker传输大归档时连接重置；06为外部网络名称/ID表示；07为夹具比较环境变量枚举顺序；08为备份目录展示默认隐藏数据库元数据。分别定位与修复后才继续，未跳过断言或忽略真实数据差异。

| 验证 | 实际命令/证据 | 结果 |
| --- | --- | --- |
| 升级、探针、打包及安装回归 | `apps/backend/.venv/Scripts/python.exe -m pytest tests/integration/test_upgrade_server.py tests/integration/test_upgrade_probe.py tests/integration/test_server_bundle.py tests/integration/test_install_container.py tests/integration/test_install_server.py -q --junitxml=docs/delivery/2026-11-28-v1.1/upgrade-unit-final.xml` | r5退出0；226通过、0失败、0跳过，3.59秒 |
| Python静态与格式 | `apps/backend/.venv/Scripts/python.exe -m ruff check`及`-m ruff format --check`，范围为升级器3文件、打包脚本、测试2文件及集成夹具2文件 | 两项均退出0；8文件格式通过 |
| 编译与差异 | `apps/backend/.venv/Scripts/python.exe -m compileall -q config/deploy/upgrade_server.py config/deploy/upgrade_support.py config/deploy/upgrade_probe.py scripts/build_server_bundle.py tests/integration/test_upgrade_server.py tests/integration/test_upgrade_probe.py tests/integration/verify_server_upgrade.py tests/integration/verify_server_installer.py`；`git -c core.autocrlf=false diff --check` | 无编译错误；差异检查退出0，仅已有行尾规范化提示，未变更全局Git配置 |
| 旧Compose真实探针 | `data/tmp/v11-upgrade-check-02/probe-contract-fixed.json`，Python3.6.15/Compose2.29.1，真实调用当前helper | 退出0，未访问生产 |
| 实际备份helper及损坏归档 | `data/tmp/v11-upgrade-check-05/backup-helper-fixed.json`，真实Python3.6.15/Docker26/PG17.11，约22MB归档 | 3次有效归档通过；损坏归档拒绝 |
| 创建态/运行态默认配置 | `data/tmp/v11-upgrade-check-05/runtime-created-fixed.json`，Compose自建网络 | 两服务配置比较通过；真实外部网络表示差异另由06发现 |
| 模板结构 | `python scripts/check_project.py` | 退出0，仅验证模板，不替代业务验证 |
| 完整故障恢复与配置兼容 | `apps/backend/.venv/Scripts/python.exe tests/integration/verify_server_upgrade.py --old-bundle-dir data/tmp/AutoJobs-Server-20261123-Container-Test --bundle-dir data/tmp/v11-delivery/AutoJobs-Upgrade-1.1.0-20261128-r5 --evidence-dir data/tmp/v11-upgrade-check-09` | 退出0，全部断言通过，资源清理完成 |
| 连续无故障升级与配置兼容 | `apps/backend/.venv/Scripts/python.exe tests/integration/verify_server_upgrade.py --old-bundle-dir data/tmp/AutoJobs-Server-20261123-Container-Test --bundle-dir data/tmp/v11-delivery/AutoJobs-Upgrade-1.1.0-20261128-r5 --evidence-dir data/tmp/v11-upgrade-check-10 --normal-upgrade` | 退出0；首次apply到complete、resumed=false；全部断言通过，资源清理完成 |
| 归档逐文件与冻结源码校验 | Python标准库逐项核对tar内22个文件、清单、归档SHA256、5份升级源文件；见 [upgrade-artifact-verification.json](upgrade-artifact-verification.json) | 退出0；文件及源码一致；校验文件无BOM、仅LF |

所有Windows命令使用 `PYTHONUTF8=1`。本机Python3.12.7/Docker Compose5.3.0负责驱动；真实旧宿主夹具使用Python3.6.15、Docker CLI26/Compose2.29.1、PostgreSQL17.11、HTTPS Nginx1.31.1。不能把该环境称为已经在生产CentOS7/Python3.6.8/Compose2.27.1上执行。

真实数据规模：6个历史脚本包合计37,751,520字节，两服务各192MiB内存限制；两个管理员、原账号会话与设备token、2个开启每日定时的任务、参数/超时/通知开关、旧环境绑定、未知JSON元数据、加签机器人密文（禁用）、自定义环境变量/资源/标签、原表授权与其他项目标记。API/control各16条环境变量完整条目相等，未只比较数量。未调用真实钉钉，未运行真实业务脚本。

| 用例 | 实现与验证 | 当前结果 |
| --- | --- | --- |
| UP-01 | `upgrade_probe.py`只读事务、完整业务表/序列摘要、新版模型校验 | 09通过，未知任务字段保留 |
| UP-02 | 原密码/会话、旧token的真实API请求、机器人解密 | 09通过，无重配对或群发送 |
| UP-03 | 原参数、每日定时开关/时间/下一次计划、环境及版本 | 09通过，原配置及读取值保持 |
| UP-04 | 原部署文件、全部Env、资源与标签、网络身份 | 09通过，原文件哈希和配置保持 |
| UP-05 | 有排队轮次时拒绝升级 | 09通过，不强制取消业务 |
| UP-06 | 错误身份/镜像/路径/配置/网络、损坏归档 | 单元及最小真实负例通过 |
| UP-07 | 旧宿主上正常连续升级到complete | 10通过；09故障后的新版启动也通过 |
| UP-08 | 开放新版前注入失败，校验故障实际消费及recovered | 09通过，旧程序和首页恢复 |
| UP-09 | 新API真实接收旧token心跳后中断、拒绝降级、resume | 09通过，确认的新序号保留 |
| UP-10 | 备份恢复到独立库，全表及序列比对 | 09通过；原库未恢复/覆盖 |
| UP-11 | 同包重复apply与status | 09通过，不重复切换 |
| UP-12 | 原Nginx配置、证书路径、其他项目页面与数据库标记 | 09通过；共享服务未重建 |
| UP-13 | 最终归档与清单、源文件、Linux路径、校验文本格式 | r5校验通过 |

原环境变量证据见 [upgrade-environment-final.json](upgrade-environment-final.json)，备份元数据见 [upgrade-backup-metadata-final.json](upgrade-backup-metadata-final.json)，11份相关源文件摘要见 [upgrade-source-sha256.json](upgrade-source-sha256.json)。这些文件不含生产密码、Webhook、通知密钥或完整运行环境原文。原始升级私密日志只存于隔离夹具内，随自有资源清理，未复制为公共交付材料。

本次未改应用程序实现，不重复宣称前一阶段测试为本轮新执行；1.1应用、执行端、Vue及真实HTTPS链路的历史证据见 [report.md](report.md)。

## 问题与风险

- P1：Python3.6对同时传递`input`和`stdin=None`的兼容差异使预检停止。已按需传参，真实Python3.6容器输入与导入验证通过，加入回归。
- P1：候选镜像和恢复镜像身份应在启动前验证。已使用不可变镜像ID，创建后先核验实际镜像及运行设置，再启动；独立复核已关闭此项。
- P1已关闭：第二轮真实预检的Docker子命令退出16；真实最小复现确认旧Compose的`run`不支持`--pull`。已改为显式核验原`pull_policy: never`并用临时不可变镜像ID叠加配置；继续禁止构建/额外依赖。当前helper及09完整演练通过。
- P2测试夹具：Windows输送故障包装器源码时转换CRLF，Linux shebang尾部含回车，包装器不能启动。已规范为LF、安装后执行版本检查，并加入故障标记被消费及`recovered`状态断言；最小真实Python3.6修复验证通过。03整体失败未被记录为通过，也没有据未触发故障的旧服务正常状态宣称恢复通过。
- P1：`pg_restore --list`提前退出时，Docker26仍传输大归档stdin，间歇报connection reset。固定shell保留原校验退出码并排空剩余输入；有效与损坏归档均完成真实复验。此检查只验证目录/格式，不能替代实际全量恢复演练。
- P2：`OomKillDisable`在创建态与运行态以null/false表示同一默认值。已只规范化这一字段，保留true变化拒绝与原记录不变；两服务真实指纹复验通过。默认语义参考[Moby v26.1.4源码](https://raw.githubusercontent.com/moby/moby/v26.1.4/daemon/daemon_unix.go)，不把其展开方向冒充本机观察结果。
- P1已关闭：外部Docker网络在创建态可能以网络ID为字典键，运行态以名称为键。现通过Docker实际网络身份统一比较，仍拒绝同名重建、未知ID、重复绑定及别名/IPAM等变更；外部网络最小复验和09全链路通过。
- P2测试夹具已关闭：环境变量按完整条目排序比较并拒绝重复名字；`pg_restore --list --create`仅用于展示归档中已有数据库元数据，实际独立库恢复没有`--create`。两项均保留全部值/数据断言，09全链路通过。
- P2已修复：大脚本包查询改为单行读取；序列摘要增加类型、起点、递增、范围、缓存和循环属性；专用数据库备份保留owner/ACL/comment。
- 保留边界：数据库结构摘要只涵盖列类型、非空和主键，不涵盖所有索引、默认值、外键、触发器或ACL定义。升级不执行DDL，完整dump为恢复依据；不声称验证了全部数据库对象结构。
- 恢复验证边界：隔离库还原使用`--no-owner --no-acl`，验证全表数据/序列恢复；原库ACL保持和备份含ACL元数据另有验证。没有声称跨库所有者/授权重建已实测，生产升级流程也不会自动还原数据库。
- 开放新版前失败可恢复旧程序及首页。开放后如果已有心跳或业务写入，阻止自动降级，使用同包`resume`继续新版，绝不用旧备份覆盖新数据。成功后产生Cron/软删除/静默通知状态，不支持直接降回旧镜像。
- 本次仅更新服务器。旧执行端身份继续兼容，执行端自身的心跳修复和完整共享环境准备仍需单独更新；本次不会覆盖执行电脑配置、CA、state、账本、虚拟环境或业务文件。

## 交付产物

仅以最终验证的 `AutoJobs-Upgrade-1.1.0-20261128-r5.tar.gz` 为本次交付；较早候选包不用于生产。目录为仓库 `data/tmp/v11-delivery/`，归档62,412,002字节。

- SHA256：`bea05d674862afd327489b7f59f55934ff15e9590fb858ff898ce0eda0de3af6`。
- 清单SHA256：`e7a431645f8ab253ec225b6b788fbbeeffbe0416c306129016c801b64d79a63b`。
- Linux amd64镜像：`autojobs-server:1.1.0-20261128-r4`，不可变ID为`sha256:27c183c35f9e9a52d1a3c79eb4a053fbce1128e2bfbcc5467b45b4f51cb0fb28`。
- 构建命令：`apps/backend/.venv/Scripts/python.exe scripts/build_server_bundle.py --output data/tmp/v11-delivery/AutoJobs-Upgrade-1.1.0-20261128-r5 --image autojobs-server:1.1.0-20261128-r4 --frontend-dir data/tmp/v11-delivery/AutoJobs-Server-1.1.0-20261128-r4/frontend`，退出0。
- 操作说明：[config/deploy/UPGRADE.md](../../../config/deploy/UPGRADE.md)。新包独立解压，先check、再apply、最后status；不执行首次安装。不覆盖或删除原目录，维护时不人工提交任务/修改配置。

生产现场尚未连接或操作。后续需现场check确认实际配置与入口，完成维护窗口升级后核对账号、设备、定时和钉钉配置；只有真实输出通过才登记生产完成，再按约定推送GitHub。

## 质量状态

| 项目 | 状态 |
| --- | --- |
| Codex开发完成 | 服务器升级器完成，固定r5；未实施现场执行端更新 |
| 测试计划/用例已生成 | 是，UP-01至UP-13及自动化用例 |
| 自动化测试已执行 | 是；226项通过，09完整故障场景与10正常场景均通过 |
| 人工验证已执行 | 本轮未执行；用户打包授权不作为人工测试或生产验收证据 |
| 剩余未验证项 | 生产实际配置/版本/网络与负载、真实群/业务、现场执行端更新；宿主OOM禁止设置true无法实测生效，真实变化拒绝用合成字段负例验证 |
| 独立复核通过 | 是；r5代码、09/10证据及22个归档文件经独立AI只读复核与重新计算摘要，无未关闭P0/P1；不冒充独立重跑测试或人工评审 |
| CI通过 | 未执行，不推测 |
| 开发最终确认 | 用户未确认本轮生产结果 |
| 人工代码评审通过 | 未执行，不以AI复核替代 |
| 允许发布 | 用户已授权更新；本地门禁完成后可交付保留配置升级包，现场须先check，不宣称生产已发布 |

AI自检结论：**有条件通过**；无未关闭P0/P1，关键本地门禁通过，保留现场未验证范围。下一门禁为现场预检、维护窗口执行及用户生产验收。不把历史失败算作通过，也不把隔离演练当作生产验收。**Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
