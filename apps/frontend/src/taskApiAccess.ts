import type { ApiToken } from './apiTokenContracts';
import type { Task } from './platformContracts';

/** 文档下载只读取既有授权；个人令牌不能因白名单残留而越过任务所有权。 */
export function taskTokenAccess(token: ApiToken, task: Task, now = Date.now()): { available: boolean; label: string } {
  if (token.revoked_at) return { available: false, label: '已撤销' };
  if (Date.parse(token.expires_at) <= now) return { available: false, label: '已过期' };
  if (!token.allowed_task_ids.includes(task.id)) return { available: false, label: '未授权此任务' };
  if (token.data_scope === 'personal' && token.created_by !== task.created_by) return { available: false, label: '超出签发人任务范围' };
  return { available: true, label: token.scopes.includes('runs:execute') ? '可执行此任务' : '仅查询历史，不能触发执行' };
}
