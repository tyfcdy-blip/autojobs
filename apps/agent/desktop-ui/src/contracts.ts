export const runStates = [
  'queued', 'starting', 'running', 'stopping', 'reconciling', 'succeeded',
  'failed', 'queue_expired', 'cancelled', 'stopped', 'timed_out',
] as const;

export type RunState = typeof runStates[number];

export interface Run {
  run_id: string;
  task_id: string;
  state: RunState;
  stop_requested: boolean;
  enqueued_at: number;
  deadline: number;
  started_at: number | null;
  finished_at: number | null;
  pid: number | null;
  exit_code: number | null;
  error_code: string | null;
  message: string;
  result: unknown;
}

export interface Snapshot {
  mode: 'local_validation';
  worker: { online: boolean; last_seen_at: number | null; pid: number | null };
  active_run: Run | null;
  runs: Run[];
  pending_event_count: number;
  execution?: { connected: boolean; checked_at: number; error_code: string | null } | null;
  cloud?: {
    status: 'unpaired' | 'paired' | 'connecting' | 'connected' | 'offline' | 'revoked' | 'error';
    device_id: string | null;
    device_name: string | null;
    server_url: string | null;
    last_success_at: number | null;
    updated_at: number;
    offline_after_seconds: number;
    error_code: string | null;
  };
}

declare global {
  interface Window {
    pywebview?: { api: { get_status: () => Promise<unknown> } };
  }
}

const record = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value);
const finite = (value: unknown): value is number =>
  typeof value === 'number' && Number.isFinite(value);
const nullableNumber = (value: unknown) => value === null || finite(value);
const nullableText = (value: unknown) => value === null || typeof value === 'string';

function validRun(value: unknown): value is Run {
  if (!record(value)) return false;
  return typeof value.run_id === 'string' && value.run_id.length > 0
    && typeof value.task_id === 'string' && value.task_id.length > 0
    && runStates.includes(value.state as RunState)
    && typeof value.stop_requested === 'boolean'
    && finite(value.enqueued_at) && finite(value.deadline)
    && nullableNumber(value.started_at) && nullableNumber(value.finished_at)
    && nullableNumber(value.pid) && nullableNumber(value.exit_code)
    && nullableText(value.error_code) && typeof value.message === 'string'
    && Object.hasOwn(value, 'result');
}

export function parseSnapshot(value: unknown): Snapshot {
  if (!record(value) || value.mode !== 'local_validation' || !record(value.worker)
      || typeof value.worker.online !== 'boolean'
      || !nullableNumber(value.worker.last_seen_at) || !nullableNumber(value.worker.pid)
      || (value.active_run !== null && !validRun(value.active_run))
      || !Array.isArray(value.runs) || value.runs.length > 100 || !value.runs.every(validRun)
      || !finite(value.pending_event_count) || !Number.isInteger(value.pending_event_count)
      || value.pending_event_count < 0) {
    throw new Error('INVALID_SNAPSHOT');
  }
  if (value.cloud !== undefined && (!record(value.cloud)
      || !['unpaired', 'paired', 'connecting', 'connected', 'offline', 'revoked', 'error'].includes(value.cloud.status as string)
      || !nullableText(value.cloud.device_id) || !nullableText(value.cloud.device_name)
      || !nullableText(value.cloud.server_url) || !nullableText(value.cloud.error_code)
      || !nullableNumber(value.cloud.last_success_at) || !finite(value.cloud.updated_at)
      || !finite(value.cloud.offline_after_seconds) || value.cloud.offline_after_seconds < 2)) {
    throw new Error('INVALID_CLOUD_SNAPSHOT');
  }
  if (value.execution != null && (!record(value.execution)
      || typeof value.execution.connected !== 'boolean' || !finite(value.execution.checked_at)
      || !nullableText(value.execution.error_code))) throw new Error('INVALID_EXECUTION_SNAPSHOT');
  return value as unknown as Snapshot;
}
