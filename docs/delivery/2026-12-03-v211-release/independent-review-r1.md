# 2.1.1 更新包独立复核

模式：独立审查，只读实现；未提交、推送、连接生产或修改验收库。复核对象为应用提交`a357f4e`及正式包来源提交`e063dcf2c183df2f8573e2b100627acab7f80963`。版本2.1.1，离线包`AutoJobs-Upgrade-2.1.1-20261203-r1.tar.gz`。

## 审查结论

**当前发布工件与已执行范围有条件通过，未发现未关闭P0/P1。** 复核不代表生产更新成功或人工发布批准，真实升级演练以主线独占夹具报告为准；生产现场、CI与人工验收本次未执行。

## 独立执行证据

1. 在仓库根目录执行：

   ```powershell
   $env:PYTHONUTF8='1'
   uv run --project apps/backend --frozen pytest tests/integration/test_upgrade_server.py tests/integration/test_upgrade_probe.py tests/integration/test_upgrade_nginx.py tests/integration/test_upgrade_migration.py tests/integration/test_server_bundle.py -q --junitxml=docs/delivery/2026-12-03-v211-release/review-tests.xml
   ```

   退出0，**240通过、0失败、0跳过**，5.80秒。原始JUnit为`review-tests.xml`。测试覆盖配置漂移拒绝、旧/新schema、同schema快照保护、迁移身份绑定、未知写入拒绝恢复、恢复/继续升级门禁、代理片段与工件允许列表；这些测试隔离外部边界，不代替真实服务器演练。

2. 用Python标准库只读遍历正式目录和tar成员，逐文件核对manifest长度与SHA256、清单集合完全一致、归档安全路径/普通文件类型/时间戳、外层checksum精确LF格式。退出0：**40个负载文件加manifest共41文件全部一致**。外层包64,135,509字节，SHA256：

   ```text
   358f66c8e69cb2bfa8030ec5dab0b2b65f5b4090d34c78571f3c627c26079474
   ```

   初次审计命令对含点号的目录误用`Path.with_suffix()`导致查找不存在的校验文件，工具退出1；改为拼接完整目录名后复验退出0，未修改发行包，此为审计命令修正。

3. 再核对catalog的13个内部资料工件大小/摘要，前端品牌PNG三份、Marked18.4.0许可页和`/autojobs/`favicon前缀；检查实际Docker镜像平台linux/amd64和不可变ID。结果均通过，详情见`package-independent-audit.json`。

   镜像：`autojobs-server:2.1.1-20261203-r1`，ID：`sha256:a60b221f7340cc8a7028efd6995ba7f9bf44dfd53dc1c61b99735b3f28e83b60`。manifest记录的工作区为干净，来源提交匹配。

4. 对已登记文本负载检查无完整43位API令牌和本地测试密码标记；仅允许`.env.shared.example`，未带入原安装`.env.shared`、私有升级状态或真实凭据。镜像来源Dockerfile只复制锁定构建后的运行虚拟环境；构建排除本地环境、data、logs和文档目录。此项不声称穷尽全部秘密种类，工件来源与允许列表是主要保护。

## 实现与发布边界核对

- `upgrade_server.py`对0005更新不执行迁移；冻结前后及候选验证前使用完整表/列、序列、有效设置和环境摘要比较。仅0004走固定0005迁移，未知版本由预检阻断。
- 冻结本应用API/control后备份独立AutoJobs库与配置；不更换共享PostgreSQL/Nginx容器、不重新创建用户、设备或通知密钥。Compose比较只允许应用镜像差异；原网络、运行约束和环境保留。
- 迁移开始后禁止自动退回旧程序或覆盖整库；开放新版后若快照已有变化则阻断旧版接管；同包继续升级遵循journal与包摘要门禁。不能手工删除升级状态或用旧install规避检查。
- 原有托管代理和共享站点按摘要验证；候选只更新AutoJobs片段，经过`nginx -t`才热加载。静态资料按显式catalog登记；前端源码映射和秘密目录不进入允许列表。
- `docs/runbooks/v2.1.1-production-upgrade.md`使用独立新目录、安全拒绝覆盖解压，原`--installed-dir`仍指向最初安装目录。按check→apply→status执行，失败停止；明确维护窗口、不中断活动轮次、不重装执行端、状态complete后现场核对原配置。
- 面向服务器管理员保留外层传输checksum，与中台用户安装Skill不再需要独立校验文件是两个范围，不冲突。

## 未验证与门禁

本复核未执行生产SSH/实际升级、真实业务脚本或钉钉送达，未验证CI或人工代码评审。主线需整合真实隔离升级及备份恢复演练结果、最终Git回执，再交用户现场更新验收；没有将模拟测试计为生产成功。前端当前任务入口、分页和文档阅读已由此前独立复核覆盖，本审查没有重复累加其测试数量。

**Codex独立复核通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
