import pythonClient from '../../../docs/user/api-client.py?raw';
import { validateBasePath } from './basePath';
import type { Parameter, ParameterKind } from './parameters';
import type { Task } from './platformContracts';

export interface GuideAccess { execute: boolean; status: 'draft' | 'active' | 'expired' | 'revoked' }

/** 只挑选参数结构，绝不把配置中的默认值或执行环境带入可分享文档。 */
export function exampleParameters(parameters: readonly Parameter[]): Parameter[] {
  const examples: Record<ParameterKind, string | number | boolean> = {
    string: '示例文本', number: 1, boolean: true,
    input_file: 'D:\\AutoJobsExample\\input.xlsx', input_directory: 'D:\\AutoJobsExample\\input',
    output_file: 'D:\\AutoJobsExample\\output.xlsx', output_directory: 'D:\\AutoJobsExample\\output',
  };
  return parameters.map(({ name, kind }) => ({ name, kind, value: examples[kind] }));
}

export function taskApiRoot(origin: string, basePath: string): string {
  const url = new URL(`${validateBasePath(basePath)}api/open/v1/`, origin);
  url.protocol = 'https:';
  return url.href;
}

function fence(value: string, language = ''): string {
  const longest = Math.max(2, ...(value.match(/`+/g) || []).map(part => part.length));
  const marker = '`'.repeat(longest + 1);
  return `${marker}${language}\n${value}\n${marker}`;
}

export function buildTaskApiGuide(task: Task, root: string, access: GuideAccess, now = new Date()): string {
  const parameters = exampleParameters(task.parameters);
  const requestId = '7e600ef8-45bb-46f1-a898-ec2a30bd6ca7';
  const runId = '5fe1d350-44d0-4397-b288-124770ff5848';
  const permission = access.status === 'draft'
    ? '这是未保存的授权选择；下载不代表签发或保存授权。保存并以服务端实际授权为准。'
    : access.status === 'revoked' ? '该令牌已撤销，不能再调用 API；下载文档不会恢复授权。'
      : access.status === 'expired' ? '该令牌已过期，不能再调用 API；下载文档不会延长有效期。'
        : '下载文档不会增加授权；实际调用受令牌状态、任务白名单与签发账号当前权限限制。';
  return [
    '# 任务 API 接入文档',
    `生成时间：${now.toISOString()}`,
    '任务名称（JSON 字符串）：',
    fence(JSON.stringify(task.name), 'json'),
    `任务 ID：${task.id}`,
    '这是当前任务参数配置快照，不是锁定的脚本版本。任务、参数或脚本更新后请重新下载；提交时由服务端使用当时的任务配置和版本。',
    permission,
    access.execute ? '所选权限包含 runs:execute 和 runs:read。' : '仅查询权限（runs:read）：不能提交运行。下列 POST 仅用于接口说明，不是当前令牌可执行的操作。只能查询本令牌提交过的历史运行，不能查询其他令牌的运行。',
    '## 连接与身份',
    `API 根地址：${root}`,
    '请确认此地址已配置有效 HTTPS 服务；本地 HTTP 站点须由管理员提供对应 HTTPS 入口。根地址保留当前站点部署前缀，不要直接拼接域名根目录。',
    '使用 Authorization: Bearer <API令牌>；JSON 请求使用 Content-Type: application/json。网页登录 Cookie、MCP 身份不能代替 API 令牌。令牌只在签发时显示一次，请从安全配置或环境变量读取。本文不含令牌。',
    '## 当前参数与安全示范',
    '以下 name / kind 来自当前配置，value 均为安全示范值，不是任务默认值。路径是虚构示范，须替换为执行电脑实际可访问的 Windows 完整路径；不会上传本地文件。',
    '保存以下数组为 UTF-8 parameters.json（文件顶层是数组，不是请求对象）：',
    fence(JSON.stringify(parameters, null, 2), 'json'),
    'parameters 不传或为 null：采用任务当前默认参数；传 []：本轮清空参数；传数组：整组替换本轮参数，不按名称合并，也不修改任务配置。参数最多64项，名称唯一且为英文字母或下划线开头的1–64位字母数字下划线；数字须有限，整数限 ±9007199254740991；文本/路径最多2048字符，总量最多32 KiB。路径存在性、读写权限在执行电脑检查。',
    '## 三个接口',
    `### POST ${root}tasks/${task.id}/runs`,
    '需要 runs:execute 以及该任务白名单。任务 ID、运行 ID 和 request_id 均为 UUID。每个新业务请求生成新的 request_id；网络超时重试应保留同一编号和完全相同的请求参数。幂等范围是同一令牌；同一编号更换任务或参数会得到409 REQUEST_CONFLICT，不会再次运行。',
    fence(JSON.stringify({ request_id: requestId, parameters }, null, 2), 'json'),
    'HTTP 202 表示异步受理，不代表脚本成功；读取响应中的 run_id 后查询。source 由服务端设置为 api，不要在请求体添加 source。排队、超时和停止使用任务既有规则。',
    `### GET ${root}runs/${runId}`,
    '需要 runs:read；无请求体。仅能读取本令牌发起的运行。使用返回的 finished 判断是否结束。status_url 和 result_url 是相对 API 根地址的路径。',
    `### GET ${root}runs/${runId}/result`,
    '需要 runs:read；无请求体。未结束时返回202，finished=false，result=null；结束时返回200与最终结果。HTTP 200 不等于任务成功，应检查 state、error_code、message 和 result。终态包括 succeeded、failed、queue_expired、cancelled、stopped、timed_out、missed；只有 succeeded 表示成功。',
    '任务移出白名单后仍可查询本令牌自己的历史运行，但撤销、过期或账号停用会拒绝后续请求。结果是 JSON；没有远程文件下载接口，返回路径仍指向执行电脑，不会自动上传或下载文件。',
    '## 错误与恢复',
    '401 API_TOKEN_INVALID：检查令牌是否有效、过期、撤销或所属账号停用；403 API_SCOPE_DENIED / TASK_NOT_ALLOWED：检查操作权限、任务白名单与账号权限；404 RUN_NOT_FOUND：运行不存在或不属于本令牌。',
    '409 REQUEST_CONFLICT：保持原请求内容重试，新的业务请求改用新 UUID；VERSION_REQUIRED / AGENT_UPGRADE_REQUIRED / DEVICE_REVOKED：先处理任务脚本、执行端版本或电脑状态；422：检查 UUID、参数和请求字段；429 API_RATE_LIMITED / API_QUEUE_LIMIT：降低频率或等待已有运行结束，有限重试；5xx/网络超时：保留 request_id 并有限重试，不要无限提交。',
    '## Python 标准库示例',
    '将下方完整代码保存为 api-client.py。配置环境变量 AUTOJOBS_API_ROOT 为上述 HTTPS 根地址，AUTOJOBS_API_TOKEN 为安全保存的完整令牌；不要将令牌写进代码或文档。',
    access.execute ? `提交（request_id 为示范；新业务请求请重新生成 UUID）：\n${fence(`python api-client.py submit --task-id ${task.id} --request-id ${requestId} --parameters-file parameters.json`, 'text')}` : '当前令牌仅查询：不要执行 submit 子命令。',
    `查询结果（默认仅查询一次；加 --wait-seconds 60 可有限等待，替换为本令牌返回的 run_id）：\n${fence(`python api-client.py result --run-id ${runId}`, 'text')}`,
    fence(pythonClient.trimEnd(), 'python'),
  ].join('\n\n') + '\n';
}

export function downloadTaskApiGuide(task: Task, access: GuideAccess): void {
  const content = buildTaskApiGuide(task, taskApiRoot(location.origin, import.meta.env.BASE_URL), access);
  const link = document.createElement('a');
  const url = URL.createObjectURL(new Blob([content], { type: 'text/markdown;charset=utf-8' }));
  try {
    link.href = url;
    link.download = `autojobs-task-${task.id.replace(/[^A-Za-z0-9_-]/g, '_')}-api.md`;
    document.body.append(link);
    link.click();
  } finally {
    link.remove();
    // 让浏览器先接管下载；无论点击是否失败都释放对象 URL。
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}
