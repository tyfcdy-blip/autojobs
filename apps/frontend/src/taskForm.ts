import { validateParameters, type Parameter } from './parameters';
export interface TaskInput {
  name: string;
  device_id: string;
  python: string;
  queue_timeout_seconds: number;
  timeout_seconds: number;
  stop_grace_seconds: number;
  notify_success: boolean;
  schedule_times: string[];
  schedule_enabled: boolean;
  parameters: Parameter[];
}
export type ScheduleFilter = 'all' | 'configured' | 'enabled' | 'paused';
export function scheduleLabel(task: Pick<TaskInput, 'schedule_times' | 'schedule_enabled'>): string { return !task.schedule_times.length ? '未配置' : task.schedule_enabled ? '已开启' : '已暂停'; }
export function taskInput(task: TaskInput): TaskInput {
  const { name, device_id, python, queue_timeout_seconds, timeout_seconds, stop_grace_seconds, notify_success, schedule_times, schedule_enabled, parameters } = task;
  return { name, device_id, python, queue_timeout_seconds, timeout_seconds, stop_grace_seconds, notify_success, schedule_times, schedule_enabled, parameters };
}

export function parseDailyTimes(text: string): string[] {
  const times = text.split(/[,，\s]+/).filter(Boolean);
  if (times.some(time => !/^([01]\d|2[0-3]):[0-5]\d$/.test(time))) throw new Error('每天执行时间请填写 HH:MM，例如 09:00, 15:30。');
  if (times.length > 24) throw new Error('每天最多设置 24 个执行时间。');
  if (new Set(times).size !== times.length) throw new Error('执行时间不能重复。');
  return times.sort();
}

export function validateTask(input: TaskInput): string {
  if (!input.name.trim() || input.name.length > 80) return '任务名称请填写 1–80 个字符。';
  if (!input.device_id) return '请选择固定执行电脑。';
  const path = input.python.replaceAll('/', '\\');
  const absolute = /^[A-Za-z]:\\/.test(path) || /^\\\\[^\\]+\\[^\\]+\\/.test(path);
  if (!absolute || path.split('\\').at(-1)?.toLowerCase() !== 'python.exe' || /[\x00-\x1f]/.test(path) || path.length > 2048) return '请填写执行电脑上的 Python 完整路径，文件名为 python.exe。';
  if (!Number.isFinite(input.queue_timeout_seconds) || input.queue_timeout_seconds < 1 || input.queue_timeout_seconds > 31536000) return '最长排队时间须至少 1 秒且不超过 365 天。';
  if (!Number.isFinite(input.timeout_seconds) || input.timeout_seconds < 1 || input.timeout_seconds > 31536000) return '最长运行时间须至少 1 秒且不超过 365 天。';
  if (!Number.isFinite(input.stop_grace_seconds) || input.stop_grace_seconds < 0 || input.stop_grace_seconds > 300) return '停止清理宽限须为 0–300 秒。';
  if (input.schedule_enabled && !input.schedule_times.length) return '开启定时前至少设置一个每天执行时间。';
  return validateParameters(input.parameters);
}
