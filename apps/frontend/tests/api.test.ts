import { afterEach, describe, expect, it, vi } from 'vitest';
import { createApi } from '../src/api';
import { parseDevicePage, parseSession } from '../src/contracts';
import { execution } from '../src/presentation';
import { parseNotification } from '../src/platformContracts';
import { device, page, response, session } from './fixtures';

afterEach(() => vi.unstubAllGlobals());
describe('浏览器接口边界', () => {
  it('升级前检查通知可显示静默终态且不冒充送达', () => {
    const notice = parseNotification({ id: 'n', channel_id: null, run_id: 'r', kind: 'failed',
      state: 'suppressed', attempts: 0, message: '旧通知', last_error: '检查静默',
      created_at: '2026-11-28T00:00:00Z', sent_at: null, next_attempt_at: null });
    expect(notice.state).toBe('suppressed');
    expect(notice.sent_at).toBeNull();
  });
  it('删除任务通过DELETE携带CSRF并接受204空响应', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response(session)).mockResolvedValueOnce(response(null, 204));
    vi.stubGlobal('fetch', fetch);
    const api = createApi(vi.fn()), signal = new AbortController().signal;
    await api.session(signal); await api.deleteTask('task-id', signal);
    expect(fetch.mock.calls[1]![1]).toMatchObject({ method: 'DELETE', headers: { 'X-CSRF-Token': session.csrf_token } });
    expect(fetch.mock.calls[1]![1]).not.toHaveProperty('body');
  });
  it('恢复会话后写请求同源带 Cookie、JSON 与内存 CSRF，不持久化凭据', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response(session)).mockResolvedValueOnce(response({ code: 'one-use', expires_at: '2026-11-20T08:00:00Z', device_name: '测试' }));
    vi.stubGlobal('fetch', fetch);
    const storage = vi.spyOn(Storage.prototype, 'setItem');
    const api = createApi(vi.fn()), signal = new AbortController().signal;
    await api.session(signal); await api.pairingCode('测试', signal);
    expect(fetch.mock.calls[1]![0]).toBe('/api/devices/pairing-codes');
    expect(fetch.mock.calls[1]![1]).toMatchObject({ method: 'POST', credentials: 'same-origin', redirect: 'error', cache: 'no-store', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': session.csrf_token }, body: '{"name":"测试"}' });
    expect(storage).not.toHaveBeenCalled();
  });
  it('登录不发送 CSRF，错误密码不冒充会话过期', async () => {
    const fetch = vi.fn().mockResolvedValue(response({ password: 'sensitive' }, 401)); vi.stubGlobal('fetch', fetch);
    const unauthorized = vi.fn(), api = createApi(unauthorized);
    await expect(api.login('admin', 'secret', new AbortController().signal)).rejects.toThrow('账号或密码不正确');
    expect(fetch.mock.calls[0]![1].headers).not.toHaveProperty('X-CSRF-Token'); expect(unauthorized).not.toHaveBeenCalled();
  });
  it('401 清除 CSRF 并通知会话失效', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response(session)).mockResolvedValueOnce(response({}, 401)).mockResolvedValueOnce(response({}, 403)); vi.stubGlobal('fetch', fetch);
    const unauthorized = vi.fn(), api = createApi(unauthorized), signal = new AbortController().signal;
    await api.session(signal); await expect(api.overview(signal)).rejects.toThrow('登录已失效');
    await expect(api.revoke(device.id, signal)).rejects.toThrow('安全校验');
    expect(unauthorized).toHaveBeenCalledOnce(); expect(fetch.mock.calls[2]![1].headers).not.toHaveProperty('X-CSRF-Token');
  });
  it.each([422, 500])('错误 %i 不回显服务端诊断或输入原文', async status => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({ error: { message: 'password=secret <script>' } }, status)));
    await expect(createApi(vi.fn()).overview(new AbortController().signal)).rejects.not.toThrow('secret');
  });
  it('204 退出无需解析 JSON 并移除会话 CSRF', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response(session)).mockResolvedValueOnce(response(null, 204)).mockResolvedValueOnce(response({}, 403)); vi.stubGlobal('fetch', fetch);
    const api = createApi(vi.fn()), signal = new AbortController().signal;
    await api.session(signal); await api.logout(signal); await expect(api.revoke('id', signal)).rejects.toThrow();
    expect(fetch.mock.calls[2]![1].headers).not.toHaveProperty('X-CSRF-Token');
  });
  it('非法响应字段拒绝进入页面', async () => {
    expect(() => parseSession({ ...session, user: { ...session.user, role: 'reader' } })).toThrow();
    expect(() => parseDevicePage({ ...page, items: [{ ...device, online: 'true' }] })).toThrow();
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({ devices_total: -1 })));
    await expect(createApi(vi.fn()).overview(new AbortController().signal)).rejects.toThrow('数据格式异常');
  });
  it.each([{ ...device, online: false }, { ...device, worker_online: false }, { ...device, revoked_at: '2026-11-20T09:00:00Z' }])('失联、执行程序离线或撤销不能显示空闲', value => {
    expect(execution(value).label).toBe('待确认');
  });
});
