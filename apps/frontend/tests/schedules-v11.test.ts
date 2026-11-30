import { enableAutoUnmount, flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createApi } from '../src/api';
import TaskEditor from '../src/components/TaskEditor.vue';
import TasksPage from '../src/components/TasksPage.vue';
import { hasSchedule, scheduleDescription, taskInput, validateCron } from '../src/taskForm';
import { parseTask } from '../src/platformContracts';
import { paged, task, version } from './platform-fixtures';
import { page as devicePage, response } from './fixtures';

enableAutoUnmount(afterEach);
beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
});
afterEach(() => { vi.unstubAllGlobals(); document.body.innerHTML = ''; });
function button(wrapper: VueWrapper, label: string) {
  const found = wrapper.findAll('button').find(candidate => candidate.text() === label && candidate.isVisible());
  if (!found) throw new Error(`未找到按钮 ${label}`);
  return found;
}
const cronTask = { ...task, schedule_mode: 'cron' as const, schedule_cron: '0 9 * * 1-5', schedule_times: [] };

describe('Cron 输入与兼容', () => {
  it.each(['0 9 * * 1-5', '*/30 * * * *', '0 9 1 * *', '5/20 9-17 * * 0,7'])('允许五段表达式 %s', expression => {
    expect(validateCron(expression)).toBe('');
  });
  it.each(['* * * * * *', '60 0 * * *', '*/0 * * * *', '0 0 * * MON', '0 0 L * *', '0 0 * * 8', '0,,2 0 * * *'])('拒绝无效表达式 %s', expression => {
    expect(validateCron(expression)).not.toBe('');
  });
  it('旧任务补默认字段，Cron 不被当作未配置，保存副本保留表达式', () => {
    expect(parseTask(task)).toMatchObject({ schedule_mode: 'daily', schedule_cron: '' });
    expect(hasSchedule(cronTask)).toBe(true);
    expect(scheduleDescription(cronTask)).toBe('Cron：0 9 * * 1-5');
    expect(taskInput(cronTask)).toMatchObject({ schedule_mode: 'cron', schedule_cron: '0 9 * * 1-5' });
    expect(() => parseTask({ ...task, schedule_mode: 'weekly' })).toThrow();
  });
  it('每日切换 Cron 后保存清空每日列表，切回每日清空表达式', async () => {
    const writes: Record<string, unknown>[] = [];
    vi.stubGlobal('fetch', vi.fn(async (_url: string, options?: RequestInit) => {
      if (options?.method === 'PUT') { writes.push(JSON.parse(options.body as string)); return response(cronTask); }
      return response(devicePage);
    }));
    const wrapper = mount(TaskEditor, { attachTo: document.body, props: { api: createApi(vi.fn()), task, initialSection: 'schedule' } });
    await flushPromises(); await wrapper.get('#task-schedule-mode').setValue('cron');
    expect(wrapper.find('#task-times').exists()).toBe(false);
    await wrapper.get('#task-cron').setValue('0 9 * * 1-5'); await wrapper.get('form').trigger('submit'); await flushPromises();
    expect(writes[0]).toMatchObject({ schedule_mode: 'cron', schedule_cron: '0 9 * * 1-5', schedule_times: [] });
    await wrapper.get('#task-schedule-mode').setValue('daily'); await wrapper.get('form').trigger('submit'); await flushPromises();
    expect(writes[1]).toMatchObject({ schedule_mode: 'daily', schedule_cron: '', schedule_times: task.schedule_times });
  });
  it('无效表达式阻止提交；已存在 Cron 任务默认打开正确字段', async () => {
    const fetch = vi.fn(async () => response(devicePage)); vi.stubGlobal('fetch', fetch);
    const wrapper = mount(TaskEditor, { attachTo: document.body, props: { api: createApi(vi.fn()), task: cronTask, initialSection: 'schedule' } });
    await flushPromises(); expect((wrapper.get('#task-cron').element as HTMLInputElement).value).toBe('0 9 * * 1-5');
    await wrapper.get('#task-cron').setValue('0 0 * * * *'); await wrapper.get('form').trigger('submit'); await flushPromises();
    expect(wrapper.get('[role="alert"]').text()).toContain('五段'); expect(fetch).toHaveBeenCalledTimes(1);
  });
  it('定时列表显示 Cron 并提供直接开启按钮', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => response(paged([cronTask]))));
    const wrapper = mount(TasksPage, { attachTo: document.body, props: { api: createApi(vi.fn()), initialSchedule: 'configured' } });
    await flushPromises(); expect(wrapper.text()).toContain('Cron：0 9 * * 1-5');
    expect(button(wrapper, '开启定时').exists()).toBe(true); expect(button(wrapper, '编辑定时').exists()).toBe(true);
  });
  it('任务删除确认后返回列表并刷新，历史保留说明可见', async () => {
    let removed = false;
    vi.stubGlobal('fetch', vi.fn(async (url: string, options?: RequestInit) => {
      if (options?.method === 'DELETE') { removed = true; return new Response(null, { status: 204 }); }
      return response(url.includes('/versions') ? paged([version]) : url === `/api/tasks/${task.id}` ? task : paged(removed ? [] : [task]));
    }));
    const wrapper = mount(TasksPage, { attachTo: document.body, props: { api: createApi(vi.fn()) } });
    await flushPromises(); await button(wrapper, '管理任务').trigger('click'); await flushPromises();
    await button(wrapper, '删除任务').trigger('click'); expect(wrapper.text()).toContain('历史运行记录与脚本版本会保留');
    await button(wrapper, '确认删除任务').trigger('click'); await flushPromises();
    expect(removed).toBe(true); expect(wrapper.find('h1').text()).toBe('任务管理'); expect(wrapper.text()).toContain('暂无任务');
  });
});
