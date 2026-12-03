import { mount, flushPromises } from '@vue/test-utils';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { createApi } from '../src/api';
import type { ApiToken } from '../src/apiTokenContracts';
import { taskTokenAccess } from '../src/taskApiAccess';
import { downloadTaskApiGuide } from '../src/taskApiGuide';
import TaskApiDocumentDialog from '../src/components/TaskApiDocumentDialog.vue';
import ApiTokenEditor from '../src/components/ApiTokenEditor.vue';
import TasksPage from '../src/components/TasksPage.vue';
import TaskDetail from '../src/components/TaskDetail.vue';
import { paged, task } from './platform-fixtures';

vi.mock('../src/taskApiGuide', () => ({ downloadTaskApiGuide: vi.fn() }));
const user = { id: task.created_by!, username: 'synthetic', role: 'admin' as const };
const token: ApiToken = { id: 'synthetic-token', name: '合成令牌', prefix: 'hidden', scopes: ['runs:read', 'runs:execute'], data_scope: 'personal', allowed_task_ids: [task.id], created_by: user.id, created_by_username: user.username, created_at: '2026-12-01T00:00:00Z', expires_at: '2099-01-01T00:00:00Z', revoked_at: null, last_used_at: null };
const client = (overrides = {}) => ({ ...createApi(vi.fn()), tasks: vi.fn().mockResolvedValue(paged([task])), apiTokens: vi.fn().mockResolvedValue(paged([token])), ...overrides });
beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
});
afterEach(() => { vi.clearAllMocks(); });

it('既有令牌逐项区分过期、撤销、白名单、所有权和只读，不修改授权', async () => {
  const variants = [token, { ...token, id: 'expired', expires_at: '2000-01-01T00:00:00Z' }, { ...token, id: 'revoked', revoked_at: '2026-12-01T00:00:00Z' }, { ...token, id: 'other-task', allowed_task_ids: [] }, { ...token, id: 'wrong-owner', created_by: 'other-owner' }, { ...token, id: 'readonly', scopes: ['runs:read'] }];
  const api = client({ apiTokens: vi.fn().mockResolvedValue(paged(variants)) });
  const wrapper = mount(TaskApiDocumentDialog, { props: { api, task, user } }); await flushPromises();
  const options = wrapper.findAll('option');
  for (const id of ['expired', 'revoked', 'other-task', 'wrong-owner']) expect(wrapper.get(`option[value="${id}"]`).attributes('disabled')).toBeDefined();
  expect(options.map(option => option.text()).join()).toContain('仅查询历史');
  await wrapper.get('select').setValue(token.id);
  await wrapper.get('button.primary').trigger('click');
  expect(downloadTaskApiGuide).toHaveBeenCalledWith(task, { execute: true, status: 'active' });
  await wrapper.get('select').setValue('readonly'); await wrapper.get('button.primary').trigger('click');
  expect(downloadTaskApiGuide).toHaveBeenLastCalledWith(task, { execute: false, status: 'active' });
  expect(wrapper.findComponent(ApiTokenEditor).exists()).toBe(false); wrapper.unmount();
});

it('令牌分页、空状态、失败重试和加载禁用均有效', async () => {
  const apiTokens = vi.fn().mockRejectedValueOnce(new Error('offline'))
    .mockResolvedValueOnce({ items: [token], total: 2, page: 1, page_size: 1 })
    .mockResolvedValueOnce({ items: [{ ...token, id: 'next' }], total: 2, page: 2, page_size: 1 });
  const wrapper = mount(TaskApiDocumentDialog, { props: { api: client({ apiTokens }), task, user } }); await flushPromises();
  expect(wrapper.get('button.primary').attributes('disabled')).toBeDefined();
  await wrapper.findAll('button').find(button => button.text() === '重试')!.trigger('click'); await flushPromises();
  expect(wrapper.findAll('option')).toHaveLength(3); expect(apiTokens).toHaveBeenCalledTimes(3); wrapper.unmount();
  const empty = mount(TaskApiDocumentDialog, { props: { api: client({ apiTokens: vi.fn().mockResolvedValue(paged([])) }), task, user } }); await flushPromises();
  expect(empty.text()).toContain('暂无可见'); empty.unmount();
});

it('重复分页响应阻断下载，卸载取消读取', async () => {
  const apiTokens = vi.fn().mockResolvedValue({ items: [token], total: 2, page: 1, page_size: 1 });
  const wrapper = mount(TaskApiDocumentDialog, { props: { api: client({ apiTokens }), task, user } }); await flushPromises();
  expect(wrapper.find('[role="alert"]').exists()).toBe(true); expect(wrapper.find('select').exists()).toBe(false);
  const signal = apiTokens.mock.calls[0]![1] as AbortSignal; wrapper.unmount(); expect(signal.aborted).toBe(true);
});

it('成员创建默认个人令牌、仅当前任务，成功仅一次展示原文并保留下载', async () => {
  const createApiToken = vi.fn().mockResolvedValue({ token: 'ajapi_synthetic_secret', record: token });
  const wrapper = mount(TaskApiDocumentDialog, { props: { api: client({ createApiToken, tasks: vi.fn().mockResolvedValue(paged([task, { ...task, id: 'unselected', name: '非目标任务' }])) }), task, user: { ...user, role: 'member' } } }); await flushPromises();
  await wrapper.findAll('button').find(button => button.text() === '创建新令牌')!.trigger('click'); await flushPromises();
  const editor = wrapper.getComponent(ApiTokenEditor);
  expect(editor.get('#api-token-scope').attributes('disabled')).toBeDefined();
  expect(editor.findAll('input[type="checkbox"][value]')).toHaveLength(1);
  expect(editor.get(`input[value="${task.id}"]`).attributes('disabled')).toBeDefined();
  await editor.get('form').trigger('submit'); await flushPromises();
  expect(createApiToken.mock.calls[0]![0]).toMatchObject({ data_scope: 'personal', allowed_task_ids: [task.id], scopes: ['runs:read','runs:execute'] });
  expect(editor.get('#api-secret').element).toHaveProperty('value', 'ajapi_synthetic_secret');
  await editor.findAll('button').find(button => button.text() === '下载接入文档')!.trigger('click');
  expect(downloadTaskApiGuide).toHaveBeenLastCalledWith(task, { execute: true, status: 'active' });
  await editor.findAll('button').find(button => button.text() === '已保存，关闭')!.trigger('click'); await flushPromises();
  expect(wrapper.find('#api-secret').exists()).toBe(false); wrapper.unmount();
});

it('管理员为他人任务签发必须显式切平台范围，成员不能扩权', async () => {
  const foreign = { ...task, created_by: 'foreign-user' }, createApiToken = vi.fn().mockResolvedValue({ token: 'synthetic', record: token });
  for (const role of ['admin', 'member'] as const) {
    const wrapper = mount(ApiTokenEditor, { props: { api: client({ createApiToken, tasks: vi.fn().mockResolvedValue(paged([foreign])) }), fixedTask: foreign, user: { ...user, role } } }); await flushPromises();
    await wrapper.get('form').trigger('submit'); await flushPromises(); expect(createApiToken).not.toHaveBeenCalled();
    if (role === 'admin') {
      await wrapper.get('#api-token-scope').setValue('platform'); await wrapper.get('form').trigger('submit'); await flushPromises();
      expect(createApiToken.mock.calls[0]![0]).toMatchObject({ data_scope: 'platform', allowed_task_ids: [foreign.id] }); createApiToken.mockClear();
    } else expect(wrapper.get('#api-token-scope').findAll('option')).toHaveLength(1);
    wrapper.unmount();
  }
});

it('任务列表和任务详情均提供上下文一致的入口', async () => {
  const api = client({ task: vi.fn().mockResolvedValue(task), versions: vi.fn().mockResolvedValue(paged([])) });
  const list = mount(TasksPage, { props: { api, user } }); await flushPromises();
  await list.get(`button[aria-label="下载 API 文档：${task.name}"]`).trigger('click'); await flushPromises();
  expect(list.getComponent(TaskApiDocumentDialog).props('task')).toEqual(task); list.unmount();
  const detail = mount(TaskDetail, { props: { api, user, taskId: task.id } }); await flushPromises();
  await detail.findAll('button').find(button => button.text() === 'API 文档')!.trigger('click'); await flushPromises();
  expect(detail.getComponent(TaskApiDocumentDialog).props('task')).toEqual(task); detail.unmount();
});

it('过期边界严格，平台令牌只放宽所有权，仍需要白名单', () => {
  expect(taskTokenAccess({ ...token, expires_at: '2026-12-03T00:00:00Z' }, task, Date.parse('2026-12-03T00:00:00Z')).available).toBe(false);
  expect(taskTokenAccess({ ...token, data_scope: 'platform', created_by: 'other' }, task).available).toBe(true);
  expect(taskTokenAccess({ ...token, data_scope: 'platform', allowed_task_ids: [] }, task).available).toBe(false);
});
