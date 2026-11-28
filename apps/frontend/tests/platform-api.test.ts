import { afterEach, describe, expect, it, vi } from 'vitest';
import { createApi } from '../src/api';
import { parseChannel, parseRun, parseTask, parsePage } from '../src/platformContracts';
import { parseDailyTimes, validateTask } from '../src/taskForm';
import { response, session } from './fixtures';
import { channel, paged, run, task, version } from './platform-fixtures';
afterEach(() => vi.unstubAllGlobals());
describe('平台接口与边界', () => {
  it('定时筛选与页码一并交给服务端，不截取当前页过滤', async () => {
    const fetch = vi.fn().mockResolvedValue(response(paged([task]))); vi.stubGlobal('fetch', fetch);
    await createApi(vi.fn()).tasks(3, new AbortController().signal, 'paused');
    expect(fetch.mock.calls[0]![0]).toBe('/api/tasks?page=3&page_size=20&schedule=paused');
  });
  it('运行参数保留省略与显式清空区别，环境操作不发送覆盖', async () => {
    const fetch = vi.fn(async (_url: string, _options: RequestInit) => response(run)); vi.stubGlobal('fetch', fetch);
    const api = createApi(vi.fn()), signal = new AbortController().signal;
    await api.start(task.id, 'run', 'default', signal); await api.start(task.id, 'run', 'empty', signal, []);
    await api.start(task.id, 'check', 'check', signal, [{ name: 'ignored', kind: 'number', value: 1 }]);
    expect(JSON.parse(fetch.mock.calls[0]![1].body as string)).toEqual({ request_id: 'default' });
    expect(JSON.parse(fetch.mock.calls[1]![1].body as string)).toEqual({ request_id: 'empty', parameters: [] });
    expect(JSON.parse(fetch.mock.calls[2]![1].body as string)).toEqual({ request_id: 'check' });
  });
  it('仅将已知错误码转为安全提示，不回显服务端诊断', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({ error: { code: 'INVALID_PACKAGE', message: 'secret=not-for-user' } }, 422)));
    const api = createApi(vi.fn());
    await expect(api.upload(task.id, new File(['x'], 'test.zip'), new AbortController().signal)).rejects.toThrow('脚本包校验未通过');
  });
  it('二进制上传携带CSRF，保持文件内容且编码文件名', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response(session)).mockResolvedValueOnce(response(version)); vi.stubGlobal('fetch', fetch);
    const api = createApi(vi.fn()), signal = new AbortController().signal, file = new File(['print(1)'], '示例.py');
    await api.session(signal); await api.upload(task.id, file, signal);
    expect(fetch.mock.calls[1]![0]).toContain('filename=%E7%A4%BA%E4%BE%8B.py');
    expect(fetch.mock.calls[1]![1]).toMatchObject({ method: 'POST', body: file, credentials: 'same-origin', headers: { 'Content-Type': 'application/octet-stream', 'X-CSRF-Token': session.csrf_token } });
  });
  it('更新任务使用PUT且运行按调用方的幂等键提交', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response(task)).mockResolvedValueOnce(response(run)); vi.stubGlobal('fetch', fetch);
    const api = createApi(vi.fn()), signal = new AbortController().signal;
    await api.saveTask(task.id, task, signal); await api.start(task.id, 'check', 'request-123', signal);
    expect(fetch.mock.calls[0]![1].method).toBe('PUT'); expect(fetch.mock.calls[1]![0]).toBe('/api/tasks/test-task/environment/check'); expect(JSON.parse(fetch.mock.calls[1]![1].body)).toEqual({ request_id: 'request-123' });
  });
  it('运行过滤与分页传至后端', async () => {
    const fetch = vi.fn().mockResolvedValue(response(paged([run]))); vi.stubGlobal('fetch', fetch);
    await createApi(vi.fn()).runs(2, { task_id: 'test task', state: 'failed', operation: 'prepare' }, new AbortController().signal);
    expect(fetch.mock.calls[0]![0]).toBe('/api/runs?page=2&page_size=20&task_id=test+task&state=failed&operation=prepare');
  });
  it('任务与运行非法响应被拒绝，不能把未知状态当成功', () => {
    expect(() => parseRun({ ...run, state: 'done' })).toThrow();
    expect(() => parseRun({ ...run, started_at: 'not-a-date' })).toThrow();
    expect(() => parseTask({ ...task, notify_success: 'false' })).toThrow();
    expect(() => parsePage(parseTask)({ ...paged([task]), page: 0 })).toThrow();
    expect(parseChannel({ ...channel, secret: 'should-never-expose' })).not.toHaveProperty('secret');
  });
  it.each(['25:00', '9:00', '09:00,09:00'])('拒绝无效或重复的每日时间 %s', value => expect(() => parseDailyTimes(value)).toThrow());
  it('规范化多时间点顺序，关闭计划允许空值', () => { expect(parseDailyTimes('15:30，09:00')).toEqual(['09:00', '15:30']); expect(validateTask({ ...task, schedule_times: [] })).toBe(''); expect(validateTask({ ...task, schedule_times: [], schedule_enabled: true })).toContain('至少'); });
  it.each([{ python: 'python.exe' }, { python: 'C:\\cmd.exe' }, { queue_timeout_seconds: 0 }, { timeout_seconds: Infinity }, { stop_grace_seconds: 301 }])('任务边界拒绝非法配置 %j', change => expect(validateTask({ ...task, ...change })).not.toBe(''));
});
