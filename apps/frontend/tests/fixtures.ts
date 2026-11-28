import type { Device, DevicePage, Overview, Session } from '../src/contracts';

// 仅用于组件测试的合成 HTTP 边界；不在业务构建中导入。
export const session: Session = { user: { id: 'test-admin', username: 'admin.test', role: 'admin' }, csrf_token: 'test-csrf-only' };
export const device: Device = {
  id: 'device-test', name: '测试执行电脑', created_at: '2026-11-20T00:00:00Z', last_seen_at: '2026-11-20T01:00:00Z', revoked_at: null,
  online: true, worker_online: true, availability: 'idle',
  machine: { hostname: 'TEST-WIN10', os_version: 'Windows 10', python_version: '3.12.8', agent_version: '0.1.0' },
  last_active_run: null, last_sequence: 10,
};
export const page: DevicePage = { items: [device], total: 1, page: 1, page_size: 20, heartbeat_interval_seconds: 15, offline_after_seconds: 60 };
export const overview: Overview = { devices_total: 1, devices_online: 1, devices_offline: 0, devices_busy: 0, devices_needs_attention: 0 };
export function response(value: unknown, status = 200) { return new Response(status === 204 ? null : JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json' } }); }
export function deferred<T>() {
  let resolve!: (value: T) => void, reject!: (reason: unknown) => void;
  const promise = new Promise<T>((success, failure) => { resolve = success; reject = failure; });
  return { promise, resolve, reject };
}
