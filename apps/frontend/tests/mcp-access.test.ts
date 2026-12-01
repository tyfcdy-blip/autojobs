import { flushPromises, mount } from '@vue/test-utils';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { createApi, ApiError, type Api } from '../src/api';
import { parseMcpToken, parseCreatedMcpToken, type McpTokenInput } from '../src/mcpContracts';
import McpTokenEditor from '../src/components/McpTokenEditor.vue';
import McpAccessPage from '../src/components/McpAccessPage.vue';
import { deferred, response, session } from './fixtures';

const token = { data_scope: 'personal', created_by: 'test-admin', created_by_username: 'admin.test', id: 'test-token-id', name: '隔离测试令牌', prefix: 'ajm_fixture', profile: 'operator',
  scopes: ['read', 'tasks:write', 'runs:execute'], created_at: '2026-11-30T01:00:00Z',
  expires_at: '2099-11-30T01:00:00Z', revoked_at: null, last_used_at: null };
const secret = `ajm_${'x'.repeat(43)}`;
beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
});
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); document.body.innerHTML = ''; });

it('令牌列表解析不保留服务器意外附带的秘密，创建响应严格校验', () => {
  expect(parseMcpToken({ ...token, token: secret, token_hash: 'hidden' })).not.toHaveProperty('token');
  expect(parseMcpToken(token)).toMatchObject({ profile: 'operator', last_used_at: null });
  expect(() => parseMcpToken({ ...token, profile: 'root' })).toThrow();
  expect(() => parseMcpToken({ ...token, expires_at: 'invalid' })).toThrow();
  expect(() => parseCreatedMcpToken({ token: 'invalid', record: token })).toThrow();
});

it('令牌接口沿用CSRF/Cookie且不写浏览器存储', async () => {
  const fetch = vi.fn().mockResolvedValueOnce(response(session))
    .mockResolvedValueOnce(response({ token: secret, record: token }))
    .mockResolvedValueOnce(response({ ...token, revoked_at: '2026-11-30T02:00:00Z' }));
  vi.stubGlobal('fetch', fetch);
  const storage = vi.spyOn(Storage.prototype, 'setItem');
  const api = createApi(vi.fn()), signal = new AbortController().signal;
  await api.session(signal);
  await api.createMcpToken({ name: token.name, profile: 'operator', expires_in_days: 90 }, signal);
  await api.revokeMcpToken(token.id, signal);
  expect(fetch.mock.calls[1]![0]).toBe('/api/mcp-tokens');
  expect(fetch.mock.calls[1]![1]).toMatchObject({ method: 'POST', credentials: 'same-origin', headers: { 'X-CSRF-Token': session.csrf_token } });
  expect(fetch.mock.calls[2]![0]).toBe('/api/mcp-tokens/test-token-id/revoke');
  expect(storage).not.toHaveBeenCalled();
});

it('生成中防重复，秘密默认隐藏、关闭清除且重新打开不出现旧令牌', async () => {
  const operation = deferred<{ token: string; record: typeof token }>();
  const createMcpToken = vi.fn((_input: McpTokenInput, _signal: AbortSignal) => operation.promise);
  const api = { createMcpToken } as unknown as Api;
  const wrapper = mount(McpTokenEditor, { props: { api } });
  await wrapper.get('#mcp-token-name').setValue('隔离测试');
  await wrapper.get('form').trigger('submit'); await wrapper.get('form').trigger('submit');
  expect(createMcpToken).toHaveBeenCalledTimes(1);
  expect(createMcpToken.mock.calls[0]![0]).toMatchObject({ profile: 'operator', expires_in_days: 90 });
  operation.resolve({ token: secret, record: token }); await flushPromises();
  expect(wrapper.get('#mcp-secret').attributes('type')).toBe('password');
  expect(wrapper.emitted('created')).toHaveLength(1);
  await wrapper.findAll('button').find(button => button.text() === '已保存，关闭')!.trigger('click');
  expect(wrapper.emitted('close')).toHaveLength(1);
  expect(wrapper.find('#mcp-secret').exists()).toBe(false);
  wrapper.unmount();
  const reopened = mount(McpTokenEditor, { props: { api } });
  expect(reopened.find('#mcp-secret').exists()).toBe(false); reopened.unmount();
});

it('过期天数越界拦截，创建失败不显示令牌', async () => {
  const createMcpToken = vi.fn().mockRejectedValue(new ApiError(403, '请求未通过安全校验'));
  const wrapper = mount(McpTokenEditor, { props: { api: { createMcpToken } as unknown as Api } });
  await wrapper.get('#mcp-token-name').setValue('隔离测试');
  await wrapper.get('#mcp-token-days').setValue(366); await wrapper.get('form').trigger('submit');
  expect(createMcpToken).not.toHaveBeenCalled();
  await wrapper.get('#mcp-token-days').setValue(30); await wrapper.get('form').trigger('submit'); await flushPromises();
  expect(wrapper.text()).toContain('请求未通过安全校验');
  expect(wrapper.find('#mcp-secret').exists()).toBe(false); wrapper.unmount();
});

it('复制失败提供手动提示且不输出原始错误', async () => {
  const clipboard = { writeText: vi.fn().mockRejectedValue(new Error(secret)) };
  vi.stubGlobal('navigator', { clipboard });
  const wrapper = mount(McpTokenEditor, { props: { api: { createMcpToken: vi.fn().mockResolvedValue({ token: secret, record: token }) } as unknown as Api } });
  await wrapper.get('#mcp-token-name').setValue('隔离测试'); await wrapper.get('form').trigger('submit'); await flushPromises();
  await wrapper.findAll('button').find(button => button.text() === '复制令牌')!.trigger('click'); await flushPromises();
  expect(wrapper.text()).toContain('复制失败'); expect(wrapper.text()).not.toContain(secret); wrapper.unmount();
});

it('撤销必须确认，成功后更新列表，页面注册命令不包含凭据', async () => {
  const revokeMcpToken = vi.fn().mockResolvedValue({ ...token, revoked_at: '2026-11-30T02:00:00Z' });
  const mcpTokens = vi.fn().mockResolvedValue({ items: [token], page: 1, page_size: 20, total: 1 });
  const wrapper = mount(McpAccessPage, { props: { api: { mcpTokens, revokeMcpToken } as unknown as Api } });
  await flushPromises();
  expect(wrapper.get('#mcp-endpoint').attributes('value') ?? (wrapper.get('#mcp-endpoint').element as HTMLInputElement).value).toMatch(/\/api\/mcp\/$/);
  expect(wrapper.get('pre').text()).toContain('--bearer-token-env-var AUTOJOBS_MCP_TOKEN');
  expect(wrapper.get('pre').text()).not.toContain(secret);
  await wrapper.findAll('button').find(button => button.text() === '撤销')!.trigger('click');
  expect(revokeMcpToken).not.toHaveBeenCalled();
  expect(wrapper.text()).toContain('已提交的任务和已有定时会继续执行');
  await wrapper.findAll('button').find(button => button.text() === '确认撤销')!.trigger('click'); await flushPromises();
  expect(revokeMcpToken).toHaveBeenCalledTimes(1); expect(wrapper.text()).toContain('已撤销'); wrapper.unmount();
});
