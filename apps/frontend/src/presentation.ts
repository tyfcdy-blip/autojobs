import type { Device } from './contracts';

export function connection(device: Device) {
  if (device.revoked_at) return { label: '已撤销', tone: 'neutral' };
  return device.online ? { label: '在线', tone: 'success' } : { label: '离线', tone: 'danger' };
}
export function execution(device: Device) {
  if (!device.online || !device.worker_online || device.revoked_at) return { label: '待确认', tone: 'neutral' };
  const statuses = {
    idle: { label: '空闲', tone: 'success' }, busy: { label: '忙碌', tone: 'busy' },
    reconciling: { label: '待核实', tone: 'warning' }, unknown: { label: '待确认', tone: 'neutral' },
  };
  return statuses[device.availability];
}
export const runState = { starting: '启动中', running: '运行中', stopping: '停止中', reconciling: '待核实' };
export function formatTime(value: string | Date | null) {
  return value ? new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false }).format(new Date(value)) : '尚未收到';
}
