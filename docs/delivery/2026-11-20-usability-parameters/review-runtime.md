# 执行端、共享协议与参数示例独立复核

日期：2026-11-20。复核者为后端实现子agent，仅对未参与实现的共享协议、执行端与示例进行独立审查；不把后端自检算作独立复核。模式独立审查；未修改被审产品代码。

范围：`packages/protocol/src/autojobs_protocol/parameters.py`、RunCommand；`apps/agent` 参数接收、请求快照、环境预检、parameter_paths、runtime及标准库SDK；`scripts/build_parameter_example.py`、`examples/parameters/`、`tests/integration/verify_parameter_upgrade.py`、`test_parameter_example.py`。未启动服务、不占8000/5173、不取得执行端全局Mutex。

## 复核结论

未确认上述范围的P0/P1。类型/数量/字节数和路径边界由共享协议校验；参数不进入shell或改变cwd。文件路径探测使用独立Windows Job进程，10秒超时后确认清理；输出权限探测只创建随机排他临时文件，已有输出文件只以非截断写句柄探测。参数SDK有大小、重复名称、有限数字/安全整数和路径重解析点边界。CSV示例按行处理，Windows rename在目标已存在时失败，不覆盖业务输出。

P2容量问题已关闭：初版`examples/parameters/merge_csv.py`先把全部匹配文件排序后再检查1000项；第一次改为`islice(Path.glob(...),1001)`仍受Python3.12标准库`entries = list(scandir_it)`影响。最终源码已只读核验为`with os.scandir(input_directory)`，使用`fnmatch`匹配并在生成器外`islice(...,1001)`，之后才排序；不再经过Path.glob的全目录列表。主agent报告包含1001文件场景的示例10项通过（1.95秒），相关ruff通过，并已重新生成`data/tmp/parameter-delivery-v2`。本次只核验最终源码，不重复执行测试、不把主agent执行冒充本人运行。未做百万文件实测，但导致无界列表的实现已消除；当前审查范围无未关闭P0/P1/P2。

## 已执行证据

- `apps/agent/.venv/Scripts/pytest.exe apps/agent/tests/test_parameters.py -m 'not integration' apps/agent/tests/test_remote_execution.py -q`：退出0，32通过、5因显式层级筛选未执行。覆盖SDK坏JSON/大小/重名、路径探测不覆盖、只读输出、超时/清理异常注入、重复远程命令与旧账本命令归一化。
- `apps/agent/.venv/Scripts/python.exe -m pytest -c apps/agent/pyproject.toml packages/protocol/tests/test_parameters.py tests/integration/test_parameter_example.py -q`：退出0，58通过。覆盖严格参数类型、安全整数、UNC/驱动器根目录、ADS/设备路径/歧义段拒绝，以及真实示例子进程的中文输入输出、列/表头错误、空文件、无匹配、已有输出保护。
- 独立临时目录中把路径探测入口替换为真实睡眠60秒的Python进程，仍使用原WindowsJobProcess和原`_probe_parameter_paths`，不使用Worker/Mutex。实际10.12秒返回路径超时，确认受控进程PID已退出；退出0。这验证真实进程终止，不等同真实企业UNC网络故障实测。
- 首次将协议目录与根集成测试直接合并调用pytest.exe，因选取协议pytest根目录导致`ModuleNotFoundError: scripts.build_parameter_example`，退出1；改用仓库根`python -m pytest`并显式配置后58项通过。未改代码、未降低断言。
- 只读核对 `data/tmp/parameter-upgrade-evidence-v3/results.json`：两组U05/U06/U09记录passed；核对04日志实际安装agent0.3.0/protocol0.2.0、依赖检查无错误并连接成功，06日志实际回退agent0.2.0/protocol0.1.0并连接成功。结合升级脚本的稳定身份摘要断言、实际CSV行数及缺路径断言，可支持空闲/终态账本的升级回退结论。该全链路由主agent执行，本审查做证据复核，没有重复运行。
- 曾尝试在隔离临时目录构建拒绝创建文件的NTFS DACL；在应用任何ACL前，测试辅助代码因`PyACL`没有`AddAce`方法退出1，临时目录自动清理，未修改业务目录。真实目录DACL验证仍未完成，不作为权限通过证据。

## 回退与待核实边界

- 旧0.2命令没有parameters，新模型补默认值后比较，升级重领不会错误冲突；任务包manifest未混入运行参数。
- 新0.3本地排队请求会保存parameters字段，旧0.2严格模型不能直接解释；只能在无活跃/排队任务时回退。现有`stop.ps1`明确拒绝仍有活跃/排队任务的正常停止，不能绕过该门禁后宣称有参队列可无损降级。
- 已复核真实TLS离线升级/回退证据，范围为旧端拒绝有参、原身份升级后执行、缺项阻断及空闲回退后无参任务。没有证据证明新版本非空排队请求可被旧0.2端直接执行；该能力未承诺。
- 尚未执行真实NTFS目录DACL拒绝写入、企业UNC/映射盘断连、进程强制终止途中临时探针文件清理的现场测试；只读文件属性已有自动化证据。路径检查不保证脚本执行期间权限/目录不再变化，业务脚本仍须处理IO失败。
- 后端两项P1由另一个独立agent提出并复验；不在本文的独立结论范围。本文完成后停止写入，后续总门禁和用户最终验收由主任务整合。

质量状态：独立审查已完成上述范围，所提P2已关闭；人工专项评审未执行、CI未执行、生产发布未批准。AI结论为有条件通过，未验证边界如上。Codex自检或独立AI复核不等于开发自测确认、人工代码评审、CI验证或发布审批通过。
