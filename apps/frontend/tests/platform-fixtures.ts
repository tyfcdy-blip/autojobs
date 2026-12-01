import type { Channel, Run, Task, Version } from '../src/platformContracts';
import { device } from './fixtures';
export const version: Version = { id: 'test-version', task_id: 'test-task', filename: 'example.py', sha256: 'b'.repeat(64), size_bytes: 500, manifest: { entrypoint: 'example.py', requirements: ['packaging==26.0'] }, created_at: '2026-11-20T00:00:00Z' };
export const task: Task = {
  created_by: 'test-admin', created_by_username: 'admin.test', id: 'test-task', device_name: device.name, name: '合成测试任务', device_id: device.id, python: 'C:\\Python312\\python.exe', queue_timeout_seconds: 600, timeout_seconds: 86400, stop_grace_seconds: 10, notify_success: false, schedule_times: ['09:00', '15:30'], schedule_enabled: false, created_at: '2026-11-20T00:00:00Z', updated_at: '2026-11-20T00:00:00Z', current_version: version, environment: null, next_scheduled_at: null, parameters: [] };
export const run: Run = { id: 'test-run', task_id: task.id, task_name: task.name, device_id: device.id, version_id: version.id, operation: 'run', state: 'queued', source: 'manual', requested_at: '2026-11-20T00:00:00Z', scheduled_for: null, queue_deadline_at: '2026-11-20T00:10:00Z', started_at: null, finished_at: null, stop_requested: false, message: '', error_code: null, result: null, logs: '', parameters: [] };
export const channel: Channel = { id: 'test-channel', name: '合成测试机器人', enabled: true, webhook_configured: true, secret_configured: true, offline_delay_seconds: 300, created_at: '2026-11-20T00:00:00Z' };
export function paged<T>(items: T[]) { return { items, total: items.length, page: 1, page_size: 20 }; }

