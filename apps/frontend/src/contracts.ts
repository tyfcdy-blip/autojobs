export interface Session {
  user: { id: string; username: string; role: 'admin' | 'member' };
  csrf_token: string;
}
export interface Device {
  id: string;
  name: string;
  created_at: string;
  last_seen_at: string | null;
  revoked_at: string | null;
  online: boolean;
  worker_online: boolean;
  availability: 'idle' | 'busy' | 'reconciling' | 'unknown';
  machine: { hostname: string; os_version: string; python_version: string; agent_version: string };
  last_active_run: { run_id: string; task_id: string; state: 'starting' | 'running' | 'stopping' | 'reconciling' } | null;
  last_sequence: number;
}
export interface DevicePage {
  items: Device[];
  total: number;
  page: number;
  page_size: number;
  heartbeat_interval_seconds: number;
  offline_after_seconds: number;
}
export interface Overview {
  devices_total: number;
  devices_online: number;
  devices_offline: number;
  devices_busy: number;
  devices_needs_attention: number;
}
export interface PairingCode { code: string; expires_at: string; device_name: string }

function record(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('INVALID_RESPONSE');
  return value as Record<string, unknown>;
}
function string(value: unknown): string {
  if (typeof value !== 'string' || !value.length) throw new Error('INVALID_RESPONSE');
  return value;
}
function integer(value: unknown, minimum = 0): number {
  if (typeof value !== 'number' || !Number.isSafeInteger(value) || value < minimum) throw new Error('INVALID_RESPONSE');
  return value;
}
function boolean(value: unknown): boolean {
  if (typeof value !== 'boolean') throw new Error('INVALID_RESPONSE');
  return value;
}
function date(value: unknown): string {
  const parsed = string(value);
  if (!Number.isFinite(Date.parse(parsed))) throw new Error('INVALID_RESPONSE');
  return parsed;
}
function nullableDate(value: unknown): string | null { return value === null ? null : date(value); }
function member<T extends string>(value: unknown, allowed: readonly T[]): T {
  if (!allowed.includes(value as T)) throw new Error('INVALID_RESPONSE');
  return value as T;
}
export function parseSession(value: unknown): Session {
  const response = record(value), user = record(response.user);
  return { user: { id: string(user.id), username: string(user.username), role: member(user.role, ['admin', 'member']) }, csrf_token: string(response.csrf_token) };
}
export function parseDevice(value: unknown): Device {
  const device = record(value), machine = record(device.machine);
  const run = device.last_active_run === null ? null : record(device.last_active_run);
  return {
    id: string(device.id), name: string(device.name), created_at: date(device.created_at),
    last_seen_at: nullableDate(device.last_seen_at), revoked_at: nullableDate(device.revoked_at),
    online: boolean(device.online), worker_online: boolean(device.worker_online),
    availability: member(device.availability, ['idle', 'busy', 'reconciling', 'unknown']),
    machine: { hostname: string(machine.hostname), os_version: string(machine.os_version), python_version: string(machine.python_version), agent_version: string(machine.agent_version) },
    last_active_run: run ? { run_id: string(run.run_id), task_id: string(run.task_id), state: member(run.state, ['starting', 'running', 'stopping', 'reconciling']) } : null,
    last_sequence: integer(device.last_sequence),
  };
}
export function parseDevicePage(value: unknown): DevicePage {
  const page = record(value);
  if (!Array.isArray(page.items)) throw new Error('INVALID_RESPONSE');
  return { items: page.items.map(parseDevice), total: integer(page.total), page: integer(page.page, 1), page_size: integer(page.page_size, 1), heartbeat_interval_seconds: integer(page.heartbeat_interval_seconds, 1), offline_after_seconds: integer(page.offline_after_seconds, 1) };
}
export function parseOverview(value: unknown): Overview {
  const counts = record(value);
  return { devices_total: integer(counts.devices_total), devices_online: integer(counts.devices_online), devices_offline: integer(counts.devices_offline), devices_busy: integer(counts.devices_busy), devices_needs_attention: integer(counts.devices_needs_attention) };
}
export function parsePairingCode(value: unknown): PairingCode {
  const pairing = record(value);
  return { code: string(pairing.code), expires_at: date(pairing.expires_at), device_name: string(pairing.device_name) };
}
