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
  schedule_mode?: 'daily' | 'cron';
  schedule_cron?: string;
  parameters: Parameter[];
}
export type ScheduleFilter = 'all' | 'configured' | 'enabled' | 'paused';
type ScheduleInput = Pick<TaskInput, 'schedule_times' | 'schedule_enabled' | 'schedule_mode' | 'schedule_cron'>;
export function hasSchedule(task: ScheduleInput): boolean { return task.schedule_mode === 'cron' ? Boolean(task.schedule_cron) : task.schedule_times.length > 0; }
export function scheduleDescription(task: ScheduleInput): string { return task.schedule_mode === 'cron' ? `Cron：${task.schedule_cron || '未填写'}` : task.schedule_times.join('、') || '仅手动运行'; }
export function scheduleLabel(task: ScheduleInput): string { return !hasSchedule(task) ? '未配置' : task.schedule_enabled ? '已开启' : '已暂停'; }
export function taskInput(task: TaskInput): TaskInput {
  const { name, device_id, python, queue_timeout_seconds, timeout_seconds, stop_grace_seconds, notify_success, schedule_times, schedule_enabled, parameters } = task;
  return { name, device_id, python, queue_timeout_seconds, timeout_seconds, stop_grace_seconds, notify_success, schedule_times, schedule_enabled, parameters, schedule_mode: task.schedule_mode || 'daily', schedule_cron: task.schedule_cron || '' };
}

export function validateCron(expression: string): string {
  const fields = expression.trim().split(/\s+/);
  const error = 'Cron 请填写五段“分 时 日 月 周”，使用数字、*、逗号、区间或步长。';
  if (expression.length > 160 || fields.length !== 5) return error;
  const ranges = [[0, 59], [0, 23], [1, 31], [1, 12], [0, 7]] as const;
  for (const [index, field] of fields.entries()) {
    const [low, high] = ranges[index]!;
    for (const segment of field.split(',')) {
      const match = /^(\*|[0-9]{1,2}(?:-[0-9]{1,2})?)(?:\/([0-9]{1,2}))?$/.exec(segment);
      if (!match) return error;
      const base = match[1]!, step = match[2] ? Number(match[2]) : 1;
      if (step < 1 || step > high - low + 1) return error;
      const [start, end] = base === '*' ? [low, high] : base.includes('-') ? base.split('-').map(Number) : [Number(base), Number(base)];
      if (start! < low || end! > high || start! > end!) return error;
    }
  }
  return '';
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
  if (input.schedule_mode === 'cron') {
    const error = validateCron(input.schedule_cron || '');
    if (error) return error;
    if (input.schedule_times.length) return 'Cron 模式不能同时设置每日时间。';
  } else {
    if (input.schedule_cron) return '每日模式不能同时设置 Cron 表达式。';
    if (input.schedule_enabled && !input.schedule_times.length) return '开启定时前至少设置一个每天执行时间。';
  }
  return validateParameters(input.parameters);
}
