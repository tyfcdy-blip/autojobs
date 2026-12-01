export type AccountRole = 'admin' | 'member';
export interface Account { id: string; username: string; role: AccountRole; is_active: boolean; created_at: string }
export interface AccountInput { username: string; password: string; role: AccountRole }
export interface AccountUpdate { role: AccountRole; is_active: boolean }
export const accountRoleLabels: Record<AccountRole, string> = { admin: '平台管理员', member: '普通成员' };
export function validPassword(password: string): boolean { return Array.from(password).length >= 12 && Array.from(password).length <= 128; }
export function parseAccount(value: unknown): Account {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('INVALID_RESPONSE');
  const account = value as Record<string, unknown>;
  if (typeof account.id !== 'string' || !account.id || typeof account.username !== 'string' || !account.username
      || !['admin', 'member'].includes(account.role as string) || typeof account.is_active !== 'boolean'
      || typeof account.created_at !== 'string' || !Number.isFinite(Date.parse(account.created_at))) throw new Error('INVALID_RESPONSE');
  return { id: account.id, username: account.username, role: account.role as AccountRole,
    is_active: account.is_active, created_at: account.created_at };
}
