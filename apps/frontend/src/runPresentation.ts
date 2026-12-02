export const runLabels: Record<string, string> = {
  queued: '排队中', starting: '启动中', running: '运行中', stopping: '停止中', reconciling: '待核实',
  succeeded: '成功', failed: '失败', cancelled: '已取消', stopped: '已停止', timed_out: '运行超时',
  queue_expired: '排队超时', missed: '漏跑',
};
export function runTone(state: string) {
  if (state === 'succeeded') return 'success';
  if (['failed', 'timed_out', 'queue_expired', 'missed'].includes(state)) return 'danger';
  if (['reconciling', 'stopping'].includes(state)) return 'warning';
  if (['running', 'starting'].includes(state)) return 'busy';
  return 'neutral';
}
export const operationLabels: Record<string, string> = { run: '脚本运行', check: '环境检查', prepare: '环境准备' };
export const stoppable = ['starting', 'running', 'stopping', 'reconciling'];
export function displayJson(value: unknown): string { return value == null ? '尚无返回内容' : JSON.stringify(value, null, 2); }

export const sourceLabels: Record<string, string> = { manual: '手动触发', schedule: '定时触发', mcp: 'MCP 调用', api: 'API 调用' };
