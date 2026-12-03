import { parseApiToken, parseCreatedApiToken, type ApiTokenInput } from './apiTokenContracts';
import { parseDevice, parseDevicePage, parseOverview, parsePairingCode, parseSession } from './contracts';
import { parseTask, parsePage, parseVersion, parseRun, parseTaskOverview, parseChannels, parseChannel, parseNotification, parseTestDelivery } from './platformContracts';
import type { ChannelInput } from './platformContracts';
import type { ScheduleFilter, TaskInput } from './taskForm';
import type { Parameter } from './parameters';
import { validateBasePath } from './basePath';
import { parseMcpToken, parseCreatedMcpToken, type McpTokenInput } from './mcpContracts';
import { parseAccount, type AccountInput, type AccountUpdate } from './accountContracts';

export class ApiError extends Error {
  constructor(public readonly status: number, message: string) { super(message); }
}
export function errorMessage(error: unknown): string {
  return error instanceof ApiError ? error.message : '暂时无法连接中台，请检查网络后重试。';
}
export function createApi(onUnauthorized: () => void) {
  const prefix = `${validateBasePath(import.meta.env.BASE_URL)}api`;
  let csrfToken: string | null = null;
  async function request<T>(path: string, parser: (value: unknown) => T, options: { signal: AbortSignal; body?: object; login?: boolean; method?: 'POST' | 'PUT' | 'DELETE'; file?: File }): Promise<T> {
    const headers: Record<string, string> = { Accept: 'application/json' };
    if (options.body || options.file || options.method === 'DELETE') {
      headers['Content-Type'] = options.file ? (options.file.name.toLowerCase().endsWith('.zip') ? 'application/zip' : 'application/octet-stream') : 'application/json';
      if (!options.login && csrfToken) headers['X-CSRF-Token'] = csrfToken;
    }
    const response = await fetch(`${prefix}${path}`, {
      method: options.method || (options.body || options.file ? 'POST' : 'GET'), credentials: 'same-origin', redirect: 'error', cache: 'no-store',
      headers, signal: AbortSignal.any([options.signal, AbortSignal.timeout(options.file ? 60000 : 12000)]),
      ...(options.file ? { body: options.file } : options.body ? { body: JSON.stringify(options.body) } : {}),
    });
    if (!response.ok) {
      if (response.status === 401 && !options.login) { csrfToken = null; onUnauthorized(); }
      const messages: Record<number, string> = {
        401: options.login ? '账号或密码不正确，请重试。' : '登录已失效，请重新登录。',
        403: '当前账号或令牌没有此操作权限，或请求未通过安全校验。', 404: '记录不存在或已无法访问。',
        409: '当前状态已变化，或尚未上传脚本版本。请刷新后检查再操作。', 413: '文件过大，请将上传包控制在 20 MiB 以内。',
        422: '填写内容不符合要求，请检查后重试。', 429: '尝试次数过多，请稍后再试。',
      };
      const knownErrors: Record<string, string> = {
        ACCOUNT_EXISTS: '账号已存在，请更换账号名称。',
        INVALID_ACCOUNT: '账号或密码格式无效，请检查填写内容。',
        LAST_ADMIN_REQUIRED: '至少需要保留一个已启用的平台管理员。',
        SELF_ACCOUNT_CHANGE_FORBIDDEN: '不能停用自己或修改自己的角色。',
        PLATFORM_ACCESS_REQUIRED: '此操作仅限平台管理员。',
        MCP_SCOPE_DENIED: '当前令牌没有此操作权限。',
        INVALID_SCHEDULE: '定时设置无效，请检查五段 Cron 表达式、日期和模式。',
        TASK_HAS_ACTIVE_RUNS: '此任务仍有排队、执行中或待核实的轮次，请先处理完成再删除。',
        VERSION_REQUIRED: '请先上传脚本版本，再运行或开启定时。',
        AGENT_UPGRADE_REQUIRED: '该任务使用运行参数，请先将执行端升级至 0.3.0 或以上。',
        DEVICE_REVOKED: '执行电脑的连接已撤销，请编辑任务重新选择电脑。',
        INVALID_PACKAGE: '脚本包校验未通过，请检查 autojobs.json、Python 入口和压缩包路径。',
        INVALID_WEBHOOK: '钉钉 Webhook 格式不正确，请从群机器人设置中重新复制。',
        ALREADY_AUTHORIZED: '本轮已进入启动流程，请刷新状态后使用停止操作。',
        NOTIFICATION_KEY_REQUIRED: '通知服务尚未配置加密密钥，请检查中台部署配置。',
        NOTIFICATION_KEY_INVALID: '机器人配置暂时无法解密，请核对中台通知加密密钥。',
        CHANNEL_DISABLED: '请先启用这个机器人，再发送测试通知。',
      };
      // 仅识别固定错误码；代理诊断和输入原文不能直接进入页面。
      let code: unknown;
      try { code = (await response.json())?.error?.code; } catch { code = null; }
      throw new ApiError(response.status, (typeof code === 'string' && knownErrors[code]) || messages[response.status] || '中台暂时无法完成请求，请稍后重试。');
    }
    try { return parser(response.status === 204 ? null : await response.json()); }
    catch { throw new ApiError(502, '中台返回的数据格式异常，请稍后重试。'); }
  }
  return {
    accounts: (page: number, signal: AbortSignal, pageSize = 20) => request(`/accounts?page=${page}&page_size=${pageSize}`, parsePage(parseAccount), { signal }),
    createAccount: (body: AccountInput, signal: AbortSignal) => request('/accounts', parseAccount, { signal, body }),
    updateAccount: (id: string, body: AccountUpdate, signal: AbortSignal) => request(`/accounts/${encodeURIComponent(id)}`, parseAccount, { signal, body, method: 'PUT' }),
    resetAccountPassword: (id: string, password: string, signal: AbortSignal) => request(`/accounts/${encodeURIComponent(id)}/reset-password`, () => undefined, { signal, body: { password } }),
    clearSession() { csrfToken = null; },
    async session(signal: AbortSignal) {
      const session = await request('/auth/session', parseSession, { signal });
      csrfToken = session.csrf_token;
      return session.user;
    },
    async login(username: string, password: string, signal: AbortSignal) {
      const session = await request('/auth/login', parseSession, { signal, body: { username, password }, login: true });
      csrfToken = session.csrf_token;
      return session.user;
    },
    async logout(signal: AbortSignal) {
      await request('/auth/logout', () => undefined, { signal, body: {} });
      csrfToken = null;
    },
    overview: (signal: AbortSignal) => request('/overview', parseOverview, { signal }),
    devices: (page: number, signal: AbortSignal, pageSize = 20) => request(`/devices?page=${page}&page_size=${pageSize}`, parseDevicePage, { signal }),
    device: (id: string, signal: AbortSignal) => request(`/devices/${encodeURIComponent(id)}`, parseDevice, { signal }),
    pairingCode: (name: string, signal: AbortSignal) => request('/devices/pairing-codes', parsePairingCode, { signal, body: { name } }),
    revoke: (id: string, signal: AbortSignal) => request(`/devices/${encodeURIComponent(id)}/revoke`, parseDevice, { signal, body: {} }),
    tasks: (page: number, signal: AbortSignal, schedule: ScheduleFilter = 'all', pageSize = 20) => request(`/tasks?page=${page}&page_size=${pageSize}&schedule=${schedule}`, parsePage(parseTask), { signal }),
    task: (id: string, signal: AbortSignal) => request(`/tasks/${encodeURIComponent(id)}`, parseTask, { signal }),
    deleteTask: (id: string, signal: AbortSignal) => request(`/tasks/${encodeURIComponent(id)}`, () => undefined, { signal, method: 'DELETE' }),
    saveTask: (id: string | null, body: TaskInput, signal: AbortSignal) => request(id ? `/tasks/${encodeURIComponent(id)}` : '/tasks', parseTask, { signal, body, method: id ? 'PUT' : 'POST' }),
    upload: (id: string, file: File, signal: AbortSignal) => request(`/tasks/${encodeURIComponent(id)}/versions?filename=${encodeURIComponent(file.name)}`, parseVersion, { signal, file }),
    versions: (id: string, page: number, signal: AbortSignal, pageSize = 20) => request(`/tasks/${encodeURIComponent(id)}/versions?page=${page}&page_size=${pageSize}`, parsePage(parseVersion), { signal }),
    start: (id: string, operation: 'run' | 'check' | 'prepare', requestId: string, signal: AbortSignal, parameters?: Parameter[]) => request(`/tasks/${encodeURIComponent(id)}/${operation === 'run' ? 'runs' : `environment/${operation}`}`, parseRun, { signal, body: { request_id: requestId, ...(operation === 'run' && parameters !== undefined ? { parameters } : {}) } }),
    runs: (page: number, filters: { task_id?: string; state?: string; operation?: string; source?: string }, signal: AbortSignal, pageSize = 20) => {
      const query = new URLSearchParams({ page: String(page), page_size: String(pageSize) });
      for (const [key, value] of Object.entries(filters)) if (value) query.set(key, value);
      return request(`/runs?${query}`, parsePage(parseRun), { signal });
    },
    run: (id: string, signal: AbortSignal) => request(`/runs/${encodeURIComponent(id)}`, parseRun, { signal }),
    controlRun: (id: string, action: 'cancel' | 'stop', signal: AbortSignal) => request(`/runs/${encodeURIComponent(id)}/${action}`, parseRun, { signal, body: {} }),
    taskOverview: (signal: AbortSignal) => request('/task-overview', parseTaskOverview, { signal }),
    channels: (signal: AbortSignal) => request('/notifications/channels', parseChannels, { signal }),
    saveChannel: (id: string | null, body: ChannelInput, signal: AbortSignal) => request(id ? `/notifications/channels/${encodeURIComponent(id)}` : '/notifications/channels', parseChannel, { signal, body, method: id ? 'PUT' : 'POST' }),
    deleteChannel: (id: string, signal: AbortSignal) => request(`/notifications/channels/${encodeURIComponent(id)}`, () => undefined, { signal, method: 'DELETE' }),
    testChannel: (id: string, signal: AbortSignal) => request(`/notifications/channels/${encodeURIComponent(id)}/test`, parseTestDelivery, { signal, body: {} }),
    notifications: (page: number, signal: AbortSignal, pageSize = 20) => request(`/notifications?page=${page}&page_size=${pageSize}`, parsePage(parseNotification), { signal }),
    apiTokens: (page: number, signal: AbortSignal, pageSize = 20) => request(`/api-tokens?page=${page}&page_size=${pageSize}`, parsePage(parseApiToken), { signal }),
    createApiToken: (body: ApiTokenInput, signal: AbortSignal) => request('/api-tokens', parseCreatedApiToken, { signal, body }),
    updateApiToken: (id: string, body: ApiTokenInput, signal: AbortSignal) => request(`/api-tokens/${encodeURIComponent(id)}`, parseApiToken, { signal, body, method: 'PUT' }),
    revokeApiToken: (id: string, signal: AbortSignal) => request(`/api-tokens/${encodeURIComponent(id)}/revoke`, parseApiToken, { signal, body: {} }),
    mcpTokens: (page: number, signal: AbortSignal, pageSize = 20) => request(`/mcp-tokens?page=${page}&page_size=${pageSize}`, parsePage(parseMcpToken), { signal }),
    createMcpToken: (body: McpTokenInput, signal: AbortSignal) => request('/mcp-tokens', parseCreatedMcpToken, { signal, body }),
    revokeMcpToken: (id: string, signal: AbortSignal) => request(`/mcp-tokens/${encodeURIComponent(id)}/revoke`, parseMcpToken, { signal, body: {} }),
  };
}
export type Api = ReturnType<typeof createApi>;
