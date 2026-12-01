import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../src/App.vue';
import TasksPage from '../src/components/TasksPage.vue';
import TaskDetail from '../src/components/TaskDetail.vue';
import TaskEditor from '../src/components/TaskEditor.vue';
import RunsPage from '../src/components/RunsPage.vue';
import RunDetail from '../src/components/RunDetail.vue';
import DeviceDashboard from '../src/components/DeviceDashboard.vue';
import NotificationsPage from '../src/components/NotificationsPage.vue';
import { createApi } from '../src/api';
import type { Parameter } from '../src/parameters';
import { channel, paged, run, task, version } from './platform-fixtures';
import { device, overview, page as devicePage, response, session } from './fixtures';

enableAutoUnmount(afterEach);
beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
});
afterEach(() => { vi.unstubAllGlobals(); document.body.innerHTML = ''; document.documentElement.scrollTop = 0; });
const api = () => createApi(vi.fn());
function button(wrapper: VueWrapper, label: string) { const found = wrapper.findAll('button').find(candidate => candidate.text() === label && candidate.isVisible()); if (!found) throw new Error(`未找到可见按钮：${label}`); return found; }
const defaultParameters: Parameter[] = [{ name: 'source', kind: 'input_file', value: 'D:\\业务 数据\\输入.xlsx' }, { name: 'limit', kind: 'number', value: 20 }, { name: 'enabled', kind: 'boolean', value: false }];

describe('列表与详情导航', () => {
  it('任务详情替换列表，返回保留第2页及滚动位置', async () => {
    const fetch = vi.fn(async (url: string) => response(url.includes('/versions') ? paged([version]) : url === '/api/tasks/test-task' ? task : { ...paged([task]), total: 41, page: url.includes('page=2') ? 2 : 1 })); vi.stubGlobal('fetch', fetch);
    const wrapper = mount(TasksPage, { attachTo: document.body, props: { api: api() } }); await flushPromises();
    await button(wrapper, '下一页').trigger('click'); await flushPromises(); vi.stubGlobal('scrollY', 384);
    await button(wrapper, '管理任务').trigger('click'); await flushPromises();
    expect(wrapper.find('[aria-label="任务视图"]').exists()).toBe(false); expect(wrapper.find('h1').exists()).toBe(false);
    await button(wrapper, '返回任务列表').trigger('click'); await flushPromises();
    expect(wrapper.text()).toContain('第 2 / 3 页'); expect(document.documentElement.scrollTop).toBe(384);
    expect(fetch.mock.calls.some(([url]) => url.includes('/tasks?page=2'))).toBe(true);
  });
  it('运行详情返回后保留过滤与页码，详情中仅当前页签可见', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => response(url === '/api/runs/test-run' ? run : { ...paged([run]), total: 41 })));
    const wrapper = mount(RunsPage, { attachTo: document.body, props: { api: api() } }); await flushPromises();
    await wrapper.get('#run-state').setValue('queued'); await flushPromises(); await button(wrapper, '下一页').trigger('click'); await flushPromises();
    await button(wrapper, '查看详情').trigger('click'); await flushPromises(); expect(wrapper.find('#run-state').exists()).toBe(false);
    expect(wrapper.get('[data-testid="run-result"]').isVisible()).toBe(true); expect(wrapper.get('.log-output').isVisible()).toBe(false);
    await button(wrapper, '执行日志').trigger('click'); expect(wrapper.get('.log-output').isVisible()).toBe(true);
    await button(wrapper, '返回运行记录').trigger('click'); await flushPromises(); expect(wrapper.text()).toContain('第 2 / 3 页'); expect((wrapper.get('#run-state').element as HTMLSelectElement).value).toBe('queued');
  });
  it('电脑详情替换表格，返回保留设备页码', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => response(url === '/api/overview' ? overview : url === `/api/devices/${device.id}` ? device : { ...devicePage, total: 41, page_size: 20 })));
    const wrapper = mount(DeviceDashboard, { attachTo: document.body, props: { api: api(), section: 'devices' } }); await flushPromises(); await button(wrapper, '下一页').trigger('click'); await flushPromises();
    await button(wrapper, '查看详情').trigger('click'); await flushPromises(); expect(wrapper.find('table').exists()).toBe(false);
    await button(wrapper, '返回执行电脑').trigger('click'); await flushPromises(); expect(wrapper.text()).toContain('第 2 / 3 页');
  });
  it('通知机器人与发送记录切换显示，发送记录保留页码', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => response(url.endsWith('/channels') ? { items: [channel] } : { ...paged([]), total: 41 })));
    const wrapper = mount(NotificationsPage, { attachTo: document.body, props: { api: api(), canManage: true } }); await flushPromises(); expect(wrapper.find('.channel-list').exists()).toBe(true); expect(wrapper.find('.pagination').exists()).toBe(false);
    await button(wrapper, '发送记录').trigger('click'); await button(wrapper, '下一页').trigger('click'); await flushPromises(); expect(wrapper.find('.channel-list').exists()).toBe(false);
    await button(wrapper, '机器人配置').trigger('click'); await button(wrapper, '发送记录').trigger('click'); expect(wrapper.text()).toContain('第 2 / 3 页');
  });
  it('任务内运行记录使用任务过滤，返回该任务保留运行列表页码', async () => {
    const fetch = vi.fn(async (url: string) => response(url.includes('/versions') ? paged([version]) : url === '/api/tasks/test-task' ? task : url === '/api/runs/test-run' ? run : { ...paged([run]), total: 41 })); vi.stubGlobal('fetch', fetch);
    const wrapper = mount(TaskDetail, { attachTo: document.body, props: { api: api(), taskId: task.id } }); await flushPromises();
    await button(wrapper, '运行记录').trigger('click'); await flushPromises(); await button(wrapper, '下一页').trigger('click'); await flushPromises();
    expect(fetch.mock.calls.some(([url]) => url.includes('page=2') && url.includes('task_id=test-task'))).toBe(true);
    await button(wrapper, '查看详情').trigger('click'); await flushPromises(); await button(wrapper, '返回任务').trigger('click'); await flushPromises();
    expect(wrapper.text()).toContain('第 2 / 3 页'); expect(button(wrapper, '运行记录').attributes('aria-pressed')).toBe('true');
  });
});

describe('定时任务直达', () => {
  it('总览显示开启数量并直接打开已开启定时筛选', async () => {
    const fetch = vi.fn(async (url: string) => response(url === '/api/auth/session' ? session : url === '/api/task-overview' ? { tasks_total: 3, schedules_enabled: 2, runs_queued: 0, runs_active: 0, runs_succeeded: 0, runs_failed: 0 } : url === '/api/overview' ? overview : url.includes('/tasks?') ? paged([task]) : devicePage)); vi.stubGlobal('fetch', fetch);
    const wrapper = mount(App, { attachTo: document.body }); await flushPromises(); await button(wrapper, '已开启定时 2 个 →').trigger('click'); await flushPromises();
    expect((wrapper.get('#schedule-filter').element as HTMLSelectElement).value).toBe('enabled'); expect(fetch.mock.calls.some(([url]) => url.includes('schedule=enabled'))).toBe(true);
  });
  it('三种定时状态不混淆，过滤切换回第1页，并提供列表直接编辑与开启', async () => {
    const noSchedule = { ...task, id: 'none', name: '未配置任务', schedule_times: [] };
    const enabled = { ...task, id: 'enabled', name: '开启任务', schedule_enabled: true, next_scheduled_at: '2026-11-21T01:00:00Z' };
    const fetch = vi.fn(async (url: string, options?: RequestInit) => response(options?.method === 'PUT' ? { ...task, schedule_enabled: true } : url.includes('/devices') ? devicePage : { ...paged([task, enabled, noSchedule]), total: 41 })); vi.stubGlobal('fetch', fetch);
    const wrapper = mount(TasksPage, { attachTo: document.body, props: { api: api() } }); await flushPromises(); expect(wrapper.findAll('.badge').map(badge => badge.text())).toEqual(['已暂停', '已开启', '未配置']);
    await button(wrapper, '下一页').trigger('click'); await flushPromises(); await button(wrapper, '定时任务').trigger('click'); await flushPromises();
    expect(wrapper.text()).toContain('第 1 / 3 页'); expect(fetch.mock.calls.at(-1)![0]).toContain('schedule=configured');
    await wrapper.get('#schedule-filter').setValue('paused'); await flushPromises(); expect(fetch.mock.calls.at(-1)![0]).toContain('schedule=paused');
    await wrapper.get(`[aria-label="编辑定时：${task.name}"]`).trigger('click'); await flushPromises(); expect(wrapper.get('#task-times').isVisible()).toBe(true); expect(wrapper.get('#task-name').isVisible()).toBe(false);
    await button(wrapper, '取消').trigger('click'); await wrapper.get(`[aria-label="开启定时：${task.name}"]`).trigger('click'); await flushPromises();
    const write = (fetch.mock.calls as [string, RequestInit?][]).find(([, options]) => options?.method === 'PUT')!; expect(JSON.parse(write[1]!.body as string)).toMatchObject({ schedule_enabled: true, parameters: [] });
  });
});

describe('默认与单次参数', () => {
  it('表格编辑数字和布尔按真实类型保存，非法参数阻止提交', async () => {
    const fetch = vi.fn(async (_url: string, options?: RequestInit) => response(options?.method === 'PUT' ? task : devicePage)); vi.stubGlobal('fetch', fetch);
    const wrapper = mount(TaskEditor, { attachTo: document.body, props: { api: api(), task: { ...task, parameters: defaultParameters }, initialSection: 'parameters' } }); await flushPromises();
    await wrapper.get('[aria-label="参数 2 值"]').setValue('7.5'); await wrapper.get('[aria-label="参数 3 值"]').setValue('true');
    await wrapper.get('[aria-label="参数 1 值"]').setValue('relative.xlsx'); await wrapper.get('form').trigger('submit'); expect(fetch.mock.calls.filter(([, options]) => options?.method === 'PUT')).toHaveLength(0);
    await wrapper.get('[aria-label="参数 1 值"]').setValue('D:\\业务 数据\\输入.xlsx'); await wrapper.get('form').trigger('submit'); await flushPromises();
    const write = (fetch.mock.calls as [string, RequestInit?][]).find(([, options]) => options?.method === 'PUT')!; expect(JSON.parse(write[1]!.body as string).parameters).toEqual([defaultParameters[0], { name: 'limit', kind: 'number', value: 7.5 }, { name: 'enabled', kind: 'boolean', value: true }]);
  });
  it('单次运行副本不改默认参数，回执丢失重试沿用键且实际参数可查', async () => {
    const writes: Record<string, unknown>[] = []; const configured = { ...task, parameters: defaultParameters };
    const fetch = vi.fn(async (url: string, options?: RequestInit) => {
      if (options?.method === 'POST') { const body = JSON.parse(options.body as string); writes.push(body); if (writes.length === 1) throw new Error('lost'); return response({ ...run, parameters: body.parameters }); }
      return response(url.includes('/versions') ? paged([version]) : url.includes('/api/runs/') ? { ...run, parameters: writes.at(-1)?.parameters || [] } : configured);
    }); vi.stubGlobal('fetch', fetch);
    const wrapper = mount(TaskDetail, { attachTo: document.body, props: { api: api(), taskId: task.id } }); await flushPromises(); await button(wrapper, '立即运行').trigger('click');
    expect(writes).toHaveLength(0); await wrapper.get('[aria-label="参数 2 值"]').setValue('5'); await button(wrapper, '确认运行').trigger('click'); await flushPromises(); await button(wrapper, '确认运行').trigger('click'); await flushPromises();
    expect(writes[0]!.request_id).toBe(writes[1]!.request_id); expect(defaultParameters[1]!.value).toBe(20); expect(writes[1]!.parameters).toEqual([defaultParameters[0], { name: 'limit', kind: 'number', value: 5 }, defaultParameters[2]]);
    expect(wrapper.get('[aria-labelledby="task-detail-title"]').isVisible()).toBe(false); await button(wrapper, '实际运行参数').trigger('click'); expect(wrapper.findComponent(RunDetail).text()).toContain('输入.xlsx');
    await button(wrapper, '返回任务').trigger('click'); expect(wrapper.get('[aria-labelledby="task-detail-title"]').isVisible()).toBe(true);
  });
  it('无默认参数也可选择调整参数运行，删除全部发送显式空数组', async () => {
    const writes: unknown[] = []; vi.stubGlobal('fetch', vi.fn(async (url: string, options?: RequestInit) => { if (options?.method === 'POST') { writes.push(JSON.parse(options.body as string)); return response(run); } return response(url.includes('/versions') ? paged([version]) : url.includes('/api/runs/') ? run : task); }));
    const wrapper = mount(TaskDetail, { attachTo: document.body, props: { api: api(), taskId: task.id } }); await flushPromises(); await button(wrapper, '调整参数运行').trigger('click'); await button(wrapper, '添加参数').trigger('click');
    await wrapper.get('[aria-label="参数 1 名称"]').setValue('sample'); await wrapper.get('[aria-label="参数 1 类型"]').setValue('boolean'); expect((wrapper.get('[aria-label="参数 1 值"]').element as HTMLSelectElement).value).toBe('false');
    await wrapper.get('[aria-label="删除参数 1"]').trigger('click'); await button(wrapper, '确认运行').trigger('click'); await flushPromises(); expect(writes).toHaveLength(1); expect(writes[0]).toMatchObject({ parameters: [] });
  });
});


