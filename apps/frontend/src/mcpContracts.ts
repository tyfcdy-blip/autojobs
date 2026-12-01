export type McpProfile = 'readonly' | 'operator' | 'admin';
export type McpDataScope = 'personal' | 'platform';
export interface McpToken {
  id: string;
  name: string;
  prefix: string;
  profile: McpProfile;
  scopes: string[];
  data_scope: McpDataScope;
  created_by: string;
  created_by_username: string;
  created_at: string;
  expires_at: string;
  revoked_at: string | null;
  last_used_at: string | null;
}
export interface McpTokenInput { name: string; profile: McpProfile; expires_in_days: number; data_scope?: McpDataScope }
export const mcpProfileLabels: Record<McpProfile, string> = { readonly: '只读', operator: '个人维护', admin: '平台管理员' };
export const mcpProfileDescriptions: Record<McpProfile, string> = {
  readonly: '只能查询所选范围内的任务、版本、运行结果和通知记录，不能修改或运行任务。',
  operator: '维护本人账号通过网页或任意令牌创建的任务；可上传、修改、删除、设置定时、检查或准备环境、运行与停止。',
  admin: '管理全平台任务、执行电脑和通知配置；仅平台管理员账号可创建。',
};
function record(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('INVALID_RESPONSE');
  return value as Record<string, unknown>;
}
function text(value: unknown): string {
  if (typeof value !== 'string' || !value) throw new Error('INVALID_RESPONSE');
  return value;
}
function date(value: unknown): string {
  const result = text(value);
  if (!Number.isFinite(Date.parse(result))) throw new Error('INVALID_RESPONSE');
  return result;
}
export function parseMcpToken(value: unknown): McpToken {
  const token = record(value);
  if (!['readonly', 'operator', 'admin'].includes(token.profile as string)
      || !Array.isArray(token.scopes) || !['personal', 'platform'].includes(token.data_scope as string)) throw new Error('INVALID_RESPONSE');
  return { id: text(token.id), name: text(token.name), prefix: text(token.prefix), profile: token.profile as McpProfile,
    data_scope: token.data_scope as McpDataScope, created_by: text(token.created_by), created_by_username: text(token.created_by_username),
    scopes: token.scopes.map(text), created_at: date(token.created_at), expires_at: date(token.expires_at),
    revoked_at: token.revoked_at === null ? null : date(token.revoked_at),
    last_used_at: token.last_used_at === null ? null : date(token.last_used_at) };
}
export function parseCreatedMcpToken(value: unknown): { token: string; record: McpToken } {
  const result = record(value), token = text(result.token);
  if (!/^ajm_[A-Za-z0-9_-]{43}$/.test(token)) throw new Error('INVALID_RESPONSE');
  return { token, record: parseMcpToken(result.record) };
}
