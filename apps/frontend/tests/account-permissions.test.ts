import { flushPromises, mount } from '@vue/test-utils';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import App from '../src/App.vue';
import type { Api } from '../src/api';
import { parseMcpToken } from '../src/mcpContracts';
import { parseTask } from '../src/platformContracts';
import McpTokenEditor from '../src/components/McpTokenEditor.vue';
import NotificationsPage from '../src/components/NotificationsPage.vue';
import DeviceDashboard from '../src/components/DeviceDashboard.vue';
import DeviceDetail from '../src/components/DeviceDetail.vue';
import { session, device, page, overview, response } from './fixtures';
import { task, paged } from './platform-fixtures';

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
});
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); document.body.innerHTML = ''; });

it.each(['member', 'admin'] as const)('网页角色%s决定菜单与平台按钮，明确传递给页面', async role => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({ ...session, user: { ...session.user, role } })));
  const wrapper = mount(App, { global: { stubs: { DeviceDashboard: true, TaskOverview: true } } });
  await flushPromises();
  const nav = wrapper.get('[aria-label="主导航"]');
  expect(nav.text().includes('账号管理')).toBe(role === 'admin');
  expect(wrapper.get('.role-label').text()).toBe(role === 'admin' ? '平台管理员' : '普通成员');
  expect(wrapper.findComponent(DeviceDashboard).props('canManage')).toBe(role === 'admin'); wrapper.unmount();
});

it('普通成员令牌只可个人维护或只读，查看范围不能切到全平台', async () => {
  const createMcpToken = vi.fn().mockRejectedValue(new Error('boundary'));
  const wrapper = mount(McpTokenEditor, { props: { api: { createMcpToken } as unknown as Api, user: { ...session.user, role: 'member' } } });
  expect(wrapper.find('#mcp-token-profile option[value="admin"]').exists()).toBe(false);
  expect(wrapper.text()).toContain('通过网页');
  await wrapper.get('#mcp-token-profile').setValue('readonly');
  expect(wrapper.find('#mcp-token-scope').exists()).toBe(false);
  await wrapper.get('#mcp-token-name').setValue('member read'); await wrapper.get('form').trigger('submit'); await flushPromises();
  expect(createMcpToken).toHaveBeenCalledWith(expect.objectContaining({ profile: 'readonly', data_scope: 'personal' }), expect.any(AbortSignal)); wrapper.unmount();
});

it('管理员个人令牌仍为本人范围，只读允许显式选择全平台', async () => {
  const createMcpToken = vi.fn().mockRejectedValue(new Error('boundary'));
  const wrapper = mount(McpTokenEditor, { props: { api: { createMcpToken } as unknown as Api, user: session.user } });
  expect(wrapper.find('#mcp-token-profile option[value="admin"]').exists()).toBe(true);
  await wrapper.get('#mcp-token-name').setValue('admin personal'); await wrapper.get('form').trigger('submit'); await flushPromises();
  expect(createMcpToken).toHaveBeenLastCalledWith(expect.objectContaining({ profile: 'operator', data_scope: 'personal' }), expect.any(AbortSignal));
  await wrapper.get('#mcp-token-profile').setValue('readonly');
  expect((wrapper.get('#mcp-token-scope').element as HTMLSelectElement).value).toBe('personal');
  await wrapper.get('#mcp-token-scope').setValue('platform'); await wrapper.get('form').trigger('submit'); await flushPromises();
  expect(createMcpToken).toHaveBeenLastCalledWith(expect.objectContaining({ profile: 'readonly', data_scope: 'platform' }), expect.any(AbortSignal));
  await wrapper.get('#mcp-token-profile').setValue('admin'); await wrapper.get('form').trigger('submit'); await flushPromises();
  expect(createMcpToken).toHaveBeenLastCalledWith(expect.objectContaining({ profile: 'admin', data_scope: 'platform' }), expect.any(AbortSignal)); wrapper.unmount();
});

it('成员通知页只查自己的发送记录，不调用机器人管理接口', async () => {
  const channels = vi.fn(), notifications = vi.fn().mockResolvedValue(paged([]));
  const wrapper = mount(NotificationsPage, { props: { api: { channels, notifications } as unknown as Api, canManage: false } });
  await flushPromises();
  expect(channels).not.toHaveBeenCalled(); expect(notifications).toHaveBeenCalled();
  expect(wrapper.text()).not.toContain('添加机器人'); expect(wrapper.text()).not.toContain('发送测试通知');
  expect(wrapper.find('.channel-list').exists()).toBe(false); wrapper.unmount();
});

it('成员设备页允许看共享占用但没有配对/撤销按钮，不将隐藏活动误称空闲', async () => {
  const busy = { ...device, availability: 'busy' as const, last_active_run: null };
  const api = { overview: vi.fn().mockResolvedValue(overview), devices: vi.fn().mockResolvedValue({ ...page, items: [busy] }), device: vi.fn().mockResolvedValue(busy) } as unknown as Api;
  const dashboard = mount(DeviceDashboard, { props: { api, section: 'devices', canManage: false } }); await flushPromises();
  expect(dashboard.text()).not.toContain('连接电脑'); expect(dashboard.text()).toContain('其他任务占用中'); dashboard.unmount();
  const detail = mount(DeviceDetail, { props: { api, deviceId: device.id, canManage: false } }); await flushPromises();
  expect(detail.text()).not.toContain('撤销连接'); expect(detail.text()).toContain('无法查看该任务详情'); detail.unmount();
});

it('创建人字段支持历史null，令牌数据范围与持有人严格解析', () => {
  expect(parseTask(task).created_by_username).toBe('admin.test');
  expect(parseTask({ ...task, created_by: null, created_by_username: null }).created_by).toBeNull();
  expect(() => parseTask({ ...task, created_by: { forged: true } })).toThrow();
  const token = { id: 'token', name: 'test', prefix: 'ajm_', profile: 'readonly', data_scope: 'personal', created_by: 'id', created_by_username: 'member', scopes: ['read'], created_at: task.created_at, expires_at: task.created_at, revoked_at: null, last_used_at: null };
  expect(parseMcpToken(token).data_scope).toBe('personal');
  expect(() => parseMcpToken({ ...token, data_scope: 'all' })).toThrow();
  expect(() => parseMcpToken({ ...token, created_by: null })).toThrow();
});
