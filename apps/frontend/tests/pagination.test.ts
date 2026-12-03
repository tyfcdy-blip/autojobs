import { flushPromises, mount } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { createApi } from '../src/api';
import { usePagination } from '../src/usePagination';
import PagePagination from '../src/components/PagePagination.vue';
import AccountsPage from '../src/components/AccountsPage.vue';
import ApiAccessPage from '../src/components/ApiAccessPage.vue';
import McpAccessPage from '../src/components/McpAccessPage.vue';
import TasksPage from '../src/components/TasksPage.vue';
import RunsPage from '../src/components/RunsPage.vue';
import NotificationsPage from '../src/components/NotificationsPage.vue';
import DeviceDashboard from '../src/components/DeviceDashboard.vue';
import TaskDetail from '../src/components/TaskDetail.vue';
import { deferred, overview, page as devices, response } from './fixtures';
import { task, version } from './platform-fixtures';

afterEach(() => vi.unstubAllGlobals());
describe('共享分页边界', () => {
  it('支持10/20/50，空数据保持1页，首页末页与加载时禁止越界或重复', async () => {
    const wrapper = mount(PagePagination, { props: { page: 1, total: 0, pageSize: 20, pending: false } });
    expect(wrapper.findAll('option').map(option => option.attributes('value'))).toEqual(['10', '20', '50']);
    expect(wrapper.text()).toContain('第 1 / 1 页');
    for (const button of wrapper.findAll('button')) { expect(button.attributes('disabled')).toBeDefined(); await button.trigger('click'); }
    expect(wrapper.emitted('change')).toBeUndefined();
    await wrapper.setProps({ total: 61, page: 2, pending: true });
    expect(wrapper.get('select').attributes('disabled')).toBeDefined();
    await wrapper.get('select').setValue('50');
    expect(wrapper.emitted('pageSizeChange')).toBeUndefined();
    await wrapper.setProps({ pending: false }); await wrapper.get('select').setValue('50');
    expect(wrapper.emitted('pageSizeChange')).toEqual([[50]]);
    wrapper.unmount();
  });
  it.each([1, 0])('总数缩为%s且当前页4时，上一页恢复到有效页，加载时不重复发送', async total => {
    const wrapper = mount(PagePagination, { props: { page: 4, total: 80, pageSize: 20, pending: false } });
    try {
      await wrapper.setProps({ total });
      await wrapper.findAll('button')[0]!.trigger('click');
      expect(wrapper.emitted('change')).toEqual([[1]]);
      await wrapper.setProps({ page: 1, pending: true });
      await wrapper.findAll('button')[0]!.trigger('click');
      expect(wrapper.emitted('change')).toEqual([[1]]);
      await wrapper.setProps({ pending: false });
      expect(wrapper.text()).toContain('第 1 / 1 页');
      expect(wrapper.findAll('button').every(button => button.attributes('disabled') !== undefined)).toBe(true);
    } finally { wrapper.unmount(); }
  });
  it('条数更改只接受候选值，回第一页且不影响其他实例', () => {
    const first = usePagination(), second = usePagination(); first.page.value = 2;
    first.changePageSize(100); expect(first.page.value).toBe(2);
    first.changePageSize(50); expect(first.page.value).toBe(1); expect(first.pageSize.value).toBe(50);
    expect(second.pageSize.value).toBe(10);
  });
});
const cases = [
  { component: AccountsPage, name: '账号', path: '/api/accounts', props: { currentUserId: 'synthetic-admin' } },
  { component: ApiAccessPage, name: 'API令牌', path: '/api/api-tokens', props: {} },
  { component: McpAccessPage, name: 'MCP令牌', path: '/api/mcp-tokens', props: {} },
  { component: TasksPage, name: '任务/环境/定时', path: '/api/tasks', props: { initialSchedule: 'paused' } },
  { component: RunsPage, name: '运行', path: '/api/runs', props: { taskId: task.id } },
  { component: NotificationsPage, name: '通知', path: '/api/notifications', props: {} },
  { component: DeviceDashboard, name: '设备/总览', path: '/api/devices', props: { section: 'devices' } },
  { component: TaskDetail, name: '版本', path: `/api/tasks/${task.id}/versions`, props: { taskId: task.id } },
] as const;
describe('所有列表真实API参数与响应页数', () => {
  it.each(cases)('$name 第2页切50回第一页并保留筛选，切10后空列表仍可选条数', async ({ component, path, props }) => {
    const calls: URL[] = []; let empty = false;
    const fetch = vi.fn(async (input: string) => {
      const url = new URL(input, 'http://synthetic.test');
      if (url.pathname === '/api/overview') return response(overview);
      if (url.pathname === `/api/tasks/${task.id}`) return response(task);
      calls.push(url);
      const size = Number(url.searchParams.get('page_size')), current = Number(url.searchParams.get('page'));
      const items = empty ? [] : path === '/api/tasks' ? [task] : path.endsWith('/versions') ? [version] : [];
      return response({ ...devices, items, total: empty ? 0 : 61, page: current, page_size: size });
    });
    vi.stubGlobal('fetch', fetch);
    // 不同页面的必填props由上方用例表提供，运行时按实际组件校验。
    const wrapper = mount(component as typeof TasksPage, { props: { api: createApi(vi.fn()), ...props } });
    try {
      await flushPromises();
      expect(calls.at(-1)!.searchParams.get('page_size')).toBe('10');
      if (path.endsWith('/versions')) { await wrapper.findAll('button').find(button => button.text() === '脚本版本')!.trigger('click'); }
      if (path === '/api/runs') { await wrapper.get('#run-state').setValue('failed'); await wrapper.get('#run-operation').setValue('prepare'); await wrapper.get('#run-source').setValue('manual'); await flushPromises(); }
      await wrapper.findAll('button').find(button => button.text() === '下一页')!.trigger('click'); await flushPromises();
      expect(calls.at(-1)!.pathname).toBe(path); expect(calls.at(-1)!.searchParams.get('page')).toBe('2');
      const before = calls.length;
      await wrapper.get('select[aria-label="每页条数"]').setValue('50'); await flushPromises();
      expect(calls).toHaveLength(before + 1);
      expect(calls.at(-1)!.searchParams.get('page')).toBe('1'); expect(calls.at(-1)!.searchParams.get('page_size')).toBe('50');
      expect(wrapper.text()).toContain('第 1 / 2 页');
      if (path === '/api/tasks') expect(calls.at(-1)!.searchParams.get('schedule')).toBe('paused');
      if (path === '/api/runs') { for (const [key, value] of Object.entries({ task_id: task.id, state: 'failed', operation: 'prepare', source: 'manual' })) expect(calls.at(-1)!.searchParams.get(key)).toBe(value); }
      empty = true; await wrapper.get('select[aria-label="每页条数"]').setValue('10'); await flushPromises();
      expect(calls.at(-1)!.searchParams.get('page_size')).toBe('10'); expect(wrapper.text()).toContain('共 0 条'); expect(wrapper.text()).toContain('第 1 / 1 页');
      expect(wrapper.get('select[aria-label="每页条数"]').attributes('disabled')).toBeUndefined();
    } finally { wrapper.unmount(); }
  });
  it.each([1, 0])('账号列表第4页总数缩为%s后可单次请求回首页，保留所选条数', async total => {
    const calls: URL[] = []; let shrinking = false;
    const waiting = deferred<Response>();
    vi.stubGlobal('fetch', vi.fn(async (input: string) => {
      const url = new URL(input, 'http://synthetic.test'); calls.push(url);
      if (shrinking && url.searchParams.get('page') === '1') return waiting.promise;
      return response({ items: [], total: shrinking ? total : 40, page: Number(url.searchParams.get('page')), page_size: Number(url.searchParams.get('page_size')) });
    }));
    const wrapper = mount(AccountsPage, { props: { api: createApi(vi.fn()), currentUserId: 'test' } });
    try {
      await flushPromises();
      for (let index = 0; index < 3; index++) { await wrapper.findAll('button').find(button => button.text() === '下一页')!.trigger('click'); await flushPromises(); }
      expect(wrapper.text()).toContain('第 4 / 4 页'); shrinking = true;
      await wrapper.findAll('button').find(button => button.text() === '刷新')!.trigger('click'); await flushPromises();
      expect(wrapper.text()).toContain('第 4 / 1 页');
      const before = calls.length;
      const previous = wrapper.findAll('button').find(button => button.text() === '上一页')!;
      await previous.trigger('click'); await previous.trigger('click'); await flushPromises();
      expect(calls).toHaveLength(before + 1); expect(calls.at(-1)!.searchParams.get('page')).toBe('1'); expect(calls.at(-1)!.searchParams.get('page_size')).toBe('10');
      waiting.resolve(response({ items: [], total, page: 1, page_size: 10 })); await flushPromises();
      expect(wrapper.text()).toContain('第 1 / 1 页'); expect(calls).toHaveLength(before + 1);
    } finally { wrapper.unmount(); }
  });
  it('更改条数等待响应时不重复查询，完成后显示响应页数', async () => {
    const waiting = deferred<Response>(); let count = 0;
    vi.stubGlobal('fetch', vi.fn(async (input: string) => {
      count++; if (count === 2) return waiting.promise;
      const url = new URL(input, 'http://synthetic.test'); return response({ items: [], total: 61, page: Number(url.searchParams.get('page')), page_size: Number(url.searchParams.get('page_size')) });
    }));
    const wrapper = mount(AccountsPage, { props: { api: createApi(vi.fn()), currentUserId: 'test' } });
    try {
      await flushPromises(); await wrapper.get('select').setValue('50'); await flushPromises();
      expect(wrapper.find('select').exists()).toBe(false); expect(count).toBe(2);
      waiting.resolve(response({ items: [], total: 61, page: 1, page_size: 50 })); await flushPromises();
      expect(wrapper.text()).toContain('第 1 / 2 页'); expect(count).toBe(2);
    } finally { wrapper.unmount(); }
  });
});
