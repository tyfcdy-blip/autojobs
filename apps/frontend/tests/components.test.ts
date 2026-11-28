import { flushPromises, mount } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../src/App.vue';
import LoginPage from '../src/components/LoginPage.vue';
import PairingDialog from '../src/components/PairingDialog.vue';
import RevokeDialog from '../src/components/RevokeDialog.vue';
import DeviceDetail from '../src/components/DeviceDetail.vue';
import DeviceDashboard from '../src/components/DeviceDashboard.vue';
import { createApi } from '../src/api';
import { deferred, device, overview, page, response, session } from './fixtures';

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
});
afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); document.body.innerHTML = ''; });
function api() { return createApi(vi.fn()); }

describe('登录与会话', () => {
  it('未登录进入登录页，登录恢复身份，再退出登录', async () => {
    let authenticated = false;
    vi.stubGlobal('fetch', vi.fn(async (path: string) => {
      if (path === '/api/auth/session') return response({}, 401);
      if (path === '/api/auth/login') { authenticated = true; return response(session); }
      if (path === '/api/auth/logout') { authenticated = false; return response(null, 204); }
      if (path === '/api/overview') return response(overview);
      return response(page);
    }));
    const wrapper = mount(App); await flushPromises(); expect(wrapper.find('h1').text()).toBe('登录中台');
    await wrapper.get('#username').setValue('admin.test'); await wrapper.get('#password').setValue('test-password');
    await wrapper.get('form').trigger('submit'); await flushPromises();
    expect(authenticated).toBe(true); expect(wrapper.text()).toContain('admin.test'); expect(wrapper.text()).toContain(device.name);
    await wrapper.findAll('button').find(button => button.text() === '退出登录')!.trigger('click'); await flushPromises();
    expect(authenticated).toBe(false); expect(wrapper.find('h1').text()).toBe('登录中台'); expect(wrapper.text()).not.toContain(device.name); wrapper.unmount();
  });
  it('恢复已有会话，读取失败显示重连而非伪装已退出', async () => {
    const fetch = vi.fn().mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce(response(session)).mockImplementation(async (path: string) => response(path === '/api/overview' ? overview : page));
    vi.stubGlobal('fetch', fetch); const wrapper = mount(App); await flushPromises();
    expect(wrapper.text()).toContain('重新连接'); expect(wrapper.find('#password').exists()).toBe(false);
    await wrapper.get('button').trigger('click'); await flushPromises(); expect(wrapper.text()).toContain('admin.test'); wrapper.unmount();
  });
  it('登录约束与后端一致；重复提交只发一次，失败清空密码', async () => {
    const pending = deferred<Response>(), fetch = vi.fn(() => pending.promise); vi.stubGlobal('fetch', fetch);
    const wrapper = mount(LoginPage, { props: { api: api(), notice: '' } });
    expect(wrapper.get('#username').attributes('maxlength')).toBe('32'); expect(wrapper.get('#password').attributes('maxlength')).toBe('128');
    const browserPattern = new RegExp(`^(?:${wrapper.get('#username').attributes('pattern')})$`, 'v');
    expect(browserPattern.test('admin-test')).toBe(true); expect(browserPattern.test('A-invalid')).toBe(false);
    await wrapper.get('#username').setValue('A-invalid'); await wrapper.get('#password').setValue('secret'); await wrapper.get('form').trigger('submit'); expect(fetch).not.toHaveBeenCalled();
    await wrapper.get('#username').setValue('admin.test'); await wrapper.get('form').trigger('submit'); await wrapper.get('form').trigger('submit'); expect(fetch).toHaveBeenCalledOnce();
    pending.resolve(response({}, 401)); await flushPromises(); expect((wrapper.get('#password').element as HTMLInputElement).value).toBe(''); expect(wrapper.text()).toContain('账号或密码不正确'); wrapper.unmount();
  });
});

describe('配对与撤销', () => {
  it('配对码只保留在当前弹窗，关闭后重开不回显', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({ code: 'component-secret', expires_at: new Date(Date.now() + 600000).toISOString(), device_name: '测试电脑' })));
    let wrapper = mount(PairingDialog, { props: { api: api() } }); await wrapper.get('#device-name').setValue('测试电脑'); await wrapper.get('form').trigger('submit'); await flushPromises();
    expect(wrapper.get('[aria-label="一次性配对码"]').text()).toBe('component-secret'); expect(wrapper.text()).toContain('仅显示本次'); wrapper.unmount();
    wrapper = mount(PairingDialog, { props: { api: api() } }); expect(wrapper.text()).not.toContain('component-secret'); wrapper.unmount();
  });
  it('配对码过期后清除秘密，可重新生成', async () => {
    vi.useFakeTimers(); vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({ code: 'expiry-secret', expires_at: new Date(Date.now() + 1000).toISOString(), device_name: '测试' })));
    const wrapper = mount(PairingDialog, { props: { api: api() } }); await wrapper.get('#device-name').setValue('测试'); await wrapper.get('form').trigger('submit'); await flushPromises();
    await vi.advanceTimersByTimeAsync(1000); expect(wrapper.text()).toContain('已过期并清除'); expect(wrapper.text()).not.toContain('expiry-secret'); wrapper.unmount();
  });
  it('复制失败提供手工复制说明；取消未完成请求会中止', async () => {
    const pending = deferred<Response>(); const fetch = vi.fn().mockResolvedValueOnce(response({ code: 'copy-secret', expires_at: new Date(Date.now() + 600000).toISOString(), device_name: '测试' })).mockReturnValueOnce(pending.promise);
    vi.stubGlobal('fetch', fetch); vi.stubGlobal('navigator', { clipboard: { writeText: vi.fn().mockRejectedValue(new Error('denied')) } });
    let wrapper = mount(PairingDialog, { props: { api: api() } }); await wrapper.get('#device-name').setValue('测试'); await wrapper.get('form').trigger('submit'); await flushPromises();
    await wrapper.findAll('button').find(button => button.text() === '复制配对码')!.trigger('click'); await flushPromises(); expect(wrapper.text()).toContain('手动选择并复制'); wrapper.unmount();
    wrapper = mount(PairingDialog, { props: { api: api() } }); await wrapper.get('#device-name').setValue('测试'); await wrapper.get('form').trigger('submit'); wrapper.unmount();
    expect(fetch.mock.calls[1]![1].signal.aborted).toBe(true);
  });
  it('撤销必须明确确认，提示本机脚本与旧凭据边界，失败可重试', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response({}, 500)).mockResolvedValueOnce(response({ ...device, online: false, revoked_at: '2026-11-20T02:00:00Z', availability: 'unknown' })); vi.stubGlobal('fetch', fetch);
    const wrapper = mount(RevokeDialog, { props: { api: api(), device } }); expect(fetch).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain('不会远程停止'); expect(wrapper.text()).toContain('保留旧凭据和诊断信息');
    const confirm = wrapper.findAll('button').find(button => button.text() === '确认撤销')!;
    await confirm.trigger('click'); await flushPromises(); expect(wrapper.text()).toContain('稍后重试'); expect(wrapper.emitted('revoked')).toBeUndefined();
    await confirm.trigger('click'); await flushPromises(); expect(wrapper.emitted('revoked')).toHaveLength(1); wrapper.unmount();
  });
});

describe('设备观测', () => {
  it('空列表有接入入口且没有演示电脑', async () => {
    vi.stubGlobal('fetch', vi.fn(async (path: string) => response(path === '/api/overview' ? { ...overview, devices_total: 0, devices_online: 0 } : { ...page, items: [], total: 0 })));
    const wrapper = mount(DeviceDashboard, { props: { api: api(), section: 'overview' } }); await flushPromises();
    expect(wrapper.text()).toContain('还没有接入'); expect(wrapper.text()).not.toContain(device.name); wrapper.unmount();
  });
  it('真实页码发往 API，下一页加载时不显示上一页电脑', async () => {
    const second = deferred<Response>();
    const fetch = vi.fn(async (path: string) => path.includes('page=2') ? second.promise : response(path === '/api/overview' ? overview : { ...page, total: 21 })); vi.stubGlobal('fetch', fetch);
    const wrapper = mount(DeviceDashboard, { props: { api: api(), section: 'devices' } }); await flushPromises();
    await wrapper.findAll('button').find(button => button.text() === '下一页')!.trigger('click'); await flushPromises(); expect(wrapper.text()).not.toContain(device.name);
    second.resolve(response({ ...page, items: [{ ...device, name: '第二页电脑' }], page: 2, total: 21 })); await flushPromises(); expect(wrapper.text()).toContain('第二页电脑'); expect(wrapper.text()).toContain('第 2 / 2 页'); wrapper.unmount();
  });
  it('离线详情保留最近活动，但不显示空闲或业务成功', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({ ...device, online: false, worker_online: false, last_active_run: { run_id: 'last-run', task_id: '保留的任务', state: 'running' } })));
    const wrapper = mount(DeviceDetail, { props: { api: api(), deviceId: device.id } }); await flushPromises();
    expect(wrapper.text()).toContain('保留的任务'); expect(wrapper.find('.badge.neutral').text()).toBe('待确认'); expect(wrapper.text()).toContain('不能证明脚本业务执行成功'); wrapper.unmount();
  });
  it('轮询失败保留旧数据，并明确标示上次观测', async () => {
    vi.useFakeTimers(); vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(response(device)).mockRejectedValueOnce(new Error('offline')));
    const wrapper = mount(DeviceDetail, { props: { api: api(), deviceId: device.id } }); await flushPromises(); await vi.advanceTimersByTimeAsync(5000); await flushPromises();
    expect(wrapper.text()).toContain(device.name); expect(wrapper.text()).toContain('不能代表当前状态'); wrapper.unmount();
  });
});
