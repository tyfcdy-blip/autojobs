import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import TasksPage from '../src/components/TasksPage.vue';
import TaskDetail from '../src/components/TaskDetail.vue';
import { createApi } from '../src/api';
import { paged, run, task, version } from './platform-fixtures';
import { deferred, page as devicePage, response } from './fixtures';

enableAutoUnmount(afterEach);
beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
});
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); document.body.innerHTML = ''; });
const api = () => createApi(vi.fn());
function button(wrapper: VueWrapper, label: string) { const found = wrapper.findAll('button').find(candidate => candidate.text() === label && candidate.isVisible()); if (!found) throw new Error(`未找到可见按钮：${label}`); return found; }

describe('任务写入与轮询交错', () => {
  it('列表暂停后取消旧启用快照，筛选和总数只接受新的服务端分页', async () => {
    const oldRead = deferred<Response>(), freshRead = deferred<Response>(); let reads = 0; let oldSignal: AbortSignal | undefined;
    const enabled = { ...task, schedule_enabled: true, next_scheduled_at: '2026-11-21T01:00:00Z' };
    vi.stubGlobal('fetch', vi.fn(async (_url: string, options?: RequestInit) => {
      if (options?.method === 'PUT') return response(task);
      reads++;
      if (reads === 2) { oldSignal = options?.signal || undefined; return oldRead.promise; }
      if (reads === 3) return freshRead.promise;
      return response(paged([enabled]));
    }));
    const wrapper = mount(TasksPage, { attachTo: document.body, props: { api: api(), initialSchedule: 'enabled' } }); await flushPromises();
    await vi.advanceTimersByTimeAsync(5000); await wrapper.get(`[aria-label="暂停定时：${task.name}"]`).trigger('click'); await flushPromises();
    expect(oldSignal?.aborted).toBe(true); expect(wrapper.find('tbody').exists()).toBe(false);
    oldRead.resolve(response(paged([enabled]))); await flushPromises(); expect(wrapper.find('tbody').exists()).toBe(false);
    freshRead.resolve(response(paged([]))); await flushPromises(); expect(wrapper.text()).toContain('暂无匹配的定时任务'); expect(wrapper.text()).toContain('共 0 条'); expect(reads).toBe(3);
  });

  it('列表编辑保存同样使旧页失效，刷新失败不复活旧启用状态', async () => {
    const oldRead = deferred<Response>(), freshRead = deferred<Response>(); let reads = 0; let oldSignal: AbortSignal | undefined;
    const enabled = { ...task, schedule_enabled: true };
    vi.stubGlobal('fetch', vi.fn(async (url: string, options?: RequestInit) => {
      if (url.includes('/devices')) return response(devicePage);
      if (options?.method === 'PUT') return response(task);
      reads++; if (reads === 2) { oldSignal = options?.signal || undefined; return oldRead.promise; } if (reads === 3) return freshRead.promise;
      return response(paged([enabled]));
    }));
    const wrapper = mount(TasksPage, { attachTo: document.body, props: { api: api(), initialSchedule: 'enabled' } }); await flushPromises(); await vi.advanceTimersByTimeAsync(5000);
    await wrapper.get(`[aria-label="编辑定时：${task.name}"]`).trigger('click'); await flushPromises();
    const scheduleCheckbox = wrapper.findAll('label').find(label => label.text().includes('开启后续定时'))!.get('input'); await scheduleCheckbox.setValue(false); await wrapper.get('form').trigger('submit'); await flushPromises();
    expect(oldSignal?.aborted).toBe(true); freshRead.reject(new Error('offline')); oldRead.resolve(response(paged([enabled]))); await flushPromises();
    expect(wrapper.find('tbody').exists()).toBe(false); expect(wrapper.text()).toContain('暂时无法读取任务'); expect(wrapper.text()).not.toContain('以下保留上次数据');
  });

  it.each(['toggle', 'editor'] as const)('任务详情%s写入先应用确认快照，迟到旧查询不能回退', async operation => {
    const oldRead = deferred<Response>(), freshRead = deferred<Response>(); let reads = 0; let oldSignal: AbortSignal | undefined;
    const enabled = { ...task, schedule_enabled: true }, updated = { ...task, name: operation === 'editor' ? '修改后的任务' : task.name };
    vi.stubGlobal('fetch', vi.fn(async (url: string, options?: RequestInit) => {
      if (url.includes('/devices')) return response(devicePage);
      if (url.includes('/versions')) return response(paged([version]));
      if (options?.method === 'PUT') return response(updated);
      reads++; if (reads === 2) { oldSignal = options?.signal || undefined; return oldRead.promise; } if (reads === 3) return freshRead.promise;
      return response(enabled);
    }));
    const wrapper = mount(TaskDetail, { attachTo: document.body, props: { api: api(), taskId: task.id } }); await flushPromises(); await vi.advanceTimersByTimeAsync(5000);
    if (operation === 'toggle') await button(wrapper, '暂停后续定时').trigger('click');
    else { await button(wrapper, '编辑配置').trigger('click'); await flushPromises(); await wrapper.get('#task-name').setValue(updated.name); await button(wrapper, '定时设置').trigger('click'); await wrapper.findAll('label').find(label => label.text().includes('开启后续定时'))!.get('input').setValue(false); await wrapper.get('form').trigger('submit'); }
    await flushPromises(); expect(oldSignal?.aborted).toBe(true); expect(button(wrapper, '开启后续定时').exists()).toBe(true); expect(wrapper.get('#task-detail-title').text()).toBe(updated.name);
    oldRead.resolve(response(enabled)); await flushPromises(); expect(button(wrapper, '开启后续定时').exists()).toBe(true); expect(wrapper.get('#task-detail-title').text()).toBe(updated.name);
    freshRead.resolve(response(updated)); await flushPromises(); expect(reads).toBe(3);
  });

  it('上传取消旧查询并清空旧环境，直到新版本和环境一起重新读取', async () => {
    const oldRead = deferred<Response>(), freshRead = deferred<Response>(); let reads = 0; let oldSignal: AbortSignal | undefined;
    const oldTask = { ...task, environment: { state: 'ready', report: { checks: [{ component: '旧版本标记', ready: true, message: '旧报告' }] } } };
    const uploaded = { ...version, id: 'next-version', filename: 'next.py' };
    vi.stubGlobal('fetch', vi.fn(async (url: string, options?: RequestInit) => {
      if (options?.method === 'POST') return response(uploaded);
      if (url.includes('/versions')) return response(paged([reads >= 3 ? uploaded : version]));
      reads++; if (reads === 2) { oldSignal = options?.signal || undefined; return oldRead.promise; } if (reads === 3) return freshRead.promise;
      return response(oldTask);
    }));
    const wrapper = mount(TaskDetail, { attachTo: document.body, props: { api: api(), taskId: task.id } }); await flushPromises(); await vi.advanceTimersByTimeAsync(5000); await button(wrapper, '脚本版本').trigger('click');
    const input = wrapper.get('input[type="file"]'); Object.defineProperty(input.element, 'files', { value: [new File(['print(1)'], 'next.py')] }); await input.trigger('change'); await button(wrapper, '上传版本').trigger('click'); await flushPromises();
    expect(oldSignal?.aborted).toBe(true); expect(wrapper.find('.task-detail-content').exists()).toBe(false);
    oldRead.resolve(response(oldTask)); await flushPromises(); expect(wrapper.find('.task-detail-content').exists()).toBe(false);
    freshRead.resolve(response({ ...task, current_version: uploaded, environment: null })); await flushPromises(); expect(wrapper.text()).toContain('next.py'); await button(wrapper, '环境检查').trigger('click'); expect(wrapper.text()).not.toContain('旧版本标记');
  });
});

describe('切换入口后的运行重试', () => {
  it('无参请求回执丢失后改用空参数弹窗，仍重试同键同省略模式', async () => {
    const writes: Record<string, unknown>[] = []; let creates = 0; const accepted = new Map<string, string>();
    vi.stubGlobal('fetch', vi.fn(async (url: string, options?: RequestInit) => {
      if (options?.method === 'POST') {
        const body = JSON.parse(options.body as string); writes.push(body); const key = body.request_id as string, serialized = JSON.stringify(body);
        if (!accepted.has(key)) { accepted.set(key, serialized); creates++; throw new Error('response lost after accepted'); }
        if (accepted.get(key) !== serialized) return response({ error: { code: 'REQUEST_CONFLICT' } }, 409);
        return response(run);
      }
      return response(url.includes('/versions') ? paged([version]) : url.includes('/api/runs/') ? run : task);
    }));
    const wrapper = mount(TaskDetail, { attachTo: document.body, props: { api: api(), taskId: task.id } }); await flushPromises(); await button(wrapper, '立即运行').trigger('click'); await flushPromises();
    await button(wrapper, '调整参数运行').trigger('click'); await button(wrapper, '确认运行').trigger('click'); await flushPromises();
    expect(writes).toHaveLength(2); expect(writes[1]).toEqual(writes[0]); expect(writes[1]).not.toHaveProperty('parameters'); expect(creates).toBe(1); expect(button(wrapper, '返回任务').exists()).toBe(true);
  });
});
