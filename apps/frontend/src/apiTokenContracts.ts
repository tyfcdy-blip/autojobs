export type ApiDataScope = 'personal' | 'platform';
export interface ApiToken { id: string; name: string; prefix: string; scopes: string[]; data_scope: ApiDataScope; allowed_task_ids: string[]; created_by: string; created_by_username: string; created_at: string; expires_at: string; revoked_at: string | null; last_used_at: string | null }
export interface ApiTokenInput { name: string; scopes: string[]; data_scope: ApiDataScope; allowed_task_ids: string[]; expires_in_days?: number }
function record(value: unknown): Record<string, unknown> { if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('INVALID_RESPONSE'); return value as Record<string, unknown>; }
function text(value: unknown): string { if (typeof value !== 'string' || !value) throw new Error('INVALID_RESPONSE'); return value; }
function date(value: unknown): string { const result = text(value); if (!Number.isFinite(Date.parse(result))) throw new Error('INVALID_RESPONSE'); return result; }
export function parseApiToken(value: unknown): ApiToken {
  const token = record(value);
  if (!['personal','platform'].includes(token.data_scope as string) || !Array.isArray(token.scopes) || !token.scopes.includes('runs:read') || token.scopes.some(scope => !['runs:read','runs:execute'].includes(scope)) || !Array.isArray(token.allowed_task_ids)) throw new Error('INVALID_RESPONSE');
  return { id: text(token.id), name: text(token.name), prefix: text(token.prefix), scopes: token.scopes.map(text), data_scope: token.data_scope as ApiDataScope, allowed_task_ids: token.allowed_task_ids.map(text), created_by: text(token.created_by), created_by_username: text(token.created_by_username), created_at: date(token.created_at), expires_at: date(token.expires_at), revoked_at: token.revoked_at === null ? null : date(token.revoked_at), last_used_at: token.last_used_at === null ? null : date(token.last_used_at) };
}
export function parseCreatedApiToken(value: unknown): { token: string; record: ApiToken } { const result = record(value); const token = text(result.token); if (!/^ajapi_[A-Za-z0-9_-]{43}$/.test(token)) throw new Error('INVALID_RESPONSE'); return { token, record: parseApiToken(result.record) }; }
