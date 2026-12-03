# 外部系统 HTTP API 接入

中台2.1起提供异步HTTP接口，调度已部署任务到绑定的执行电脑运行。首先在“API 接入”签发独立API令牌，配置可执行任务及是否允许触发。普通成员只能授权本人任务；管理员可选平台范围，编辑他人令牌仍受原持有人权限上限约束。

MCP令牌、执行端身份、网页Cookie不能替代API令牌。API令牌不能上传脚本、改定时、准备环境或再签令牌。完整值仅首次显示，保存在调用方秘密配置，不写进聊天、URL、普通参数或Git。

## 地址与三个接口

从API接入页面复制完整HTTPS API根地址，例如 https://automation.example.com/autojobs/api/open/v1/，保留子路径和末尾斜杠。以下路径相对于该根地址：

|方法/路径|用途/返回|
|---|---|
|POST tasks/{任务UUID}/runs|提交一轮，HTTP202及run_id表示已受理，不表示成功|
|GET runs/{运行UUID}|HTTP200查询state、finished等状态|
|GET runs/{运行UUID}/result|未结束HTTP202且result=null；结束HTTP200，需检查业务结果|

请求头：Authorization: Bearer <API令牌>；POST使用Content-Type: application/json。机器请求无需Cookie、Origin或CSRF；主动携带Origin仍会被校验。HTTP客户端保持TLS验证并拒绝转发凭据到跳转目标。

```json
{
  "request_id":"30067c4e-f3b3-4cae-b916-40695b51ee81",
  "parameters":[
    {"name":"input_file","kind":"input_file","value":"D:\\Automation\\input\\orders.xlsx"},
    {"name":"output_dir","kind":"output_directory","value":"D:\\Automation\\output"}
  ]
}
```

参数沿用平台TaskParameter列表，最多64项、总参数JSON32 KiB、请求体64 KiB。省略或null使用任务默认值；数组整组覆盖本轮参数，不局部合并；[]表示无参数。路径属于执行电脑，不会上传调用方文件。脚本需验证业务字段与可读写目录，任务白名单不是目录/参数沙箱。

首次POST前生成UUID，将它与业务记录、任务和完整参数持久保存。超时用同一令牌、同一编号、同一任务/参数重试，返回原轮次；同令牌同编号换任务或参数返回409。不能超时就换编号/令牌/MCP入口重跑。业务写入仍需自己的幂等规则。

## 结果、失败和续查

响应status_url/result_url相对于API根地址，不能拼到域名根部丢失部署前缀。可根据校验后的run_id构造同根地址的查询路径。

成功需state=succeeded且result.status=success，并核验业务回执；业务值在result.result。脚本失败也可正常返回HTTP200，不能把HTTP成功当业务成功。超时/取消等轮次可能result=null；reconciling表示待核实且finished=false，不能据此重跑。截图/Excel路径不是下载URL，本版没有文件下载、完成回调或同步等待执行接口。

建议5至10秒查询，设置有界HTTP超时、等待上限及429/503退避。调用方等待结束不自动取消脚本，保留run_id继续查。默认每令牌每分钟120请求、20个未结束运行，部署可调整。

401核对令牌/账号，403核对权限/任务白名单，404核对同一令牌的运行编号；409诊断请求冲突或任务状态，413/415/422修正请求，429/503退避。不得把原始响应和授权头打印到公共日志。

已签发令牌可在网页编辑，默认有效期90天、可设1至365天、最多500任务。移除任务不取消旧运行，仍有效的原令牌可查自己的历史；不同令牌不能互查。撤销/过期和持有人失效会阻止后续查询，但已受理任务不自动取消。

## 下载示例

文档中心提供api-client.py（Python3.12标准库），设置调用进程的AUTOJOBS_API_ROOT、AUTOJOBS_API_TOKEN，秘密不写进命令参数。先生成并保存请求UUID：

```text
python -c "import uuid; print(uuid.uuid4())"
python api-client.py submit --task-id <任务UUID> --request-id <已保存UUID>
python api-client.py submit --task-id <任务UUID> --request-id <已保存UUID> --parameters-file parameters.json
python api-client.py result --run-id <运行UUID>
```

parameters.json是上例parameters列表本身，不含request_id。同一业务重试沿用原文件内容；续查使用result命令，不重新提交。默认参数示例无法代替业务样本验收。在API接入选择任务下载专属MD，可获得当前参数模式和安全演示值；文档不含令牌或真实默认值，下载本身不签发授权，也不锁定后续任务版本。

示例默认只请求一次；submit的202受理返回退出码2，表示尚未确认业务成功。result可加--wait-seconds 60进行有限等待；退出码0是已确认成功，1是终态失败，2是尚未完成/请求结果未知/输入不合法。等待结束不会取消脚本，继续按原run_id查询。实际socket超时不能当作恶意慢速服务器的绝对墙钟截止。
