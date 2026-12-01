import { flushPromises, mount } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createApi } from '../src/api';
import TaskEditor from '../src/components/TaskEditor.vue';
import TaskDetail from '../src/components/TaskDetail.vue';
import RunDetail from '../src/components/RunDetail.vue';
import ChannelEditor from '../src/components/ChannelEditor.vue';
import EnvironmentReport from '../src/components/EnvironmentReport.vue';
import NotificationsPage from '../src/components/NotificationsPage.vue';
import { channel, paged, run, task, version } from './platform-fixtures';
import { deferred, device, page, response } from './fixtures';
beforeEach(() => { HTMLDialogElement.prototype.showModal = function () { this.open = true; }; HTMLDialogElement.prototype.close = function () { this.open = false; }; });
afterEach(() => { vi.unstubAllGlobals(); document.body.innerHTML = ''; });
const api = () => createApi(vi.fn());
describe('任务设置与提交', () => {
  it('新任务默认24小时、成功通知关、排队时限必须填写', async () => {
    const fetch = vi.fn().mockResolvedValue(response(page)); vi.stubGlobal('fetch', fetch);
    const wrapper = mount(TaskEditor, { props: { api: api() } }); await flushPromises();
    expect((wrapper.get('#task-timeout').element as HTMLInputElement).value).toBe('24');
    expect((wrapper.get('#task-queue').element as HTMLInputElement).value).toBe('');
    expect(wrapper.findAll('input[type="checkbox"]').every(input => !(input.element as HTMLInputElement).checked)).toBe(true);
    expect(wrapper.findAll('label').find(label => label.text().includes('开启后续定时'))!.get('input').attributes('disabled')).toBeDefined();
    expect(wrapper.text()).toContain('上传脚本后可开启');
    await wrapper.get('#task-name').setValue('新任务'); await wrapper.get('#task-device').setValue(device.id); await wrapper.get('#task-python').setValue(task.python);
    await wrapper.get('form').trigger('submit'); expect(wrapper.text()).toContain('至少 1 秒'); expect(fetch).toHaveBeenCalledOnce(); wrapper.unmount();
  });
  it('单位转换、每日计划提交；保存中阻止重复', async () => {
    const saved = deferred<Response>(); const fetch = vi.fn((url: string) => url.includes('/devices') ? Promise.resolve(response(page)) : saved.promise); vi.stubGlobal('fetch', fetch);
    const wrapper = mount(TaskEditor, { props: { api: api(), task } }); await flushPromises();
    await wrapper.get('#task-times').setValue('16:00,08:00'); await wrapper.get('#task-queue').setValue(15);
    await wrapper.get('form').trigger('submit'); await wrapper.get('form').trigger('submit');
    const writes = fetch.mock.calls.filter(call => call[0] === '/api/tasks/test-task'); expect(writes).toHaveLength(1);
    const options = (fetch.mock.calls as unknown as [string, RequestInit][]).find(call => call[0] === '/api/tasks/test-task')![1];
    expect(JSON.parse(options.body as string)).toMatchObject({ queue_timeout_seconds: 900, timeout_seconds: 86400, schedule_times: ['08:00','16:00'], notify_success: false });
    saved.resolve(response(task)); await flushPromises(); expect(wrapper.emitted('saved')).toHaveLength(1); wrapper.unmount();
  });
  it('上传拒绝不支持的扩展名，不发送请求', async () => {
    const fetch = vi.fn((url: string) => Promise.resolve(response(url.includes('/versions') ? paged([version]) : task))); vi.stubGlobal('fetch', fetch);
    const wrapper = mount(TaskDetail, { attachTo: document.body, props: { api: api(), taskId: task.id } }); await flushPromises();
    await wrapper.findAll('button').find(button => button.text() === '脚本版本')!.trigger('click');
    const input = wrapper.get('input[type="file"]'); Object.defineProperty(input.element, 'files', { value: [new File(['x'], 'bad.exe')] }); await input.trigger('change');
    expect(wrapper.text()).toContain('请选择 .py'); expect(fetch.mock.calls).toHaveLength(2); wrapper.unmount();
  });
  it('运行响应丢失后重试沿用同一幂等键，确认后才生成新键', async () => {
    const writes: string[] = []; const fetch = vi.fn(async (url: string, options?: RequestInit) => {
      if (url.endsWith('/runs') && options?.method === 'POST') { writes.push(JSON.parse(options.body as string).request_id); if (writes.length === 1) throw new Error('lost response'); return response(run); }
      if (url.includes('/versions')) return response(paged([version])); if (url.includes('/api/runs/')) return response(run); return response(task);
    }); vi.stubGlobal('fetch', fetch);
    const wrapper = mount(TaskDetail, { attachTo: document.body, props: { api: api(), taskId: task.id } }); await flushPromises();
    const start = () => wrapper.findAll('button').find(button => button.text() === '立即运行')!;
    await start().trigger('click'); await flushPromises(); await start().trigger('click'); await flushPromises(); expect(writes).toHaveLength(2); expect(writes[0]).toBe(writes[1]);
    expect(start().isVisible()).toBe(false);
    await wrapper.findAll('button').find(button => button.text() === '返回任务')!.trigger('click');
    await start().trigger('click'); await flushPromises(); expect(writes[2]).not.toBe(writes[1]); wrapper.unmount();
  });
  it('环境准备需要显式确认，打开弹窗不发送准备请求', async () => {
    const fetch = vi.fn(async (url: string, options?: RequestInit) => response(options?.method === 'POST' || url.includes('/api/runs/') ? { ...run, operation: 'prepare' } : url.includes('/versions') ? paged([version]) : task)); vi.stubGlobal('fetch', fetch);
    const wrapper = mount(TaskDetail, { attachTo: document.body, props: { api: api(), taskId: task.id } }); await flushPromises();
    await wrapper.findAll('button').find(button => button.text() === '准备独立环境')!.trigger('click'); expect(fetch.mock.calls.some(call => call[0].endsWith('/prepare'))).toBe(false);
    expect(wrapper.text()).toContain('packaging==26.0'); await wrapper.findAll('button').find(button => button.text() === '确认准备')!.trigger('click'); await flushPromises();
    expect(fetch.mock.calls.filter(call => call[0].endsWith('/prepare'))).toHaveLength(1); wrapper.unmount();
  });
});
describe('运行与通知', () => {
  it('排队可取消；运行中先确认停止，回执前不显示已停止', async () => {
    const active = { ...run, state: 'running', started_at: run.requested_at };
    const fetch = vi.fn(async (_url: string, options?: RequestInit) => response(options?.method === 'POST' ? { ...active, state: 'stopping', stop_requested: true } : active)); vi.stubGlobal('fetch', fetch);
    const wrapper = mount(RunDetail, { props: { api: api(), runId: run.id } }); await flushPromises();
    expect(wrapper.text()).not.toContain('取消排队'); await wrapper.findAll('button').find(button => button.text() === '停止运行')!.trigger('click'); expect(fetch).toHaveBeenCalledOnce();
    await wrapper.findAll('button').find(button => button.text() === '确认停止')!.trigger('click'); await flushPromises(); expect(wrapper.text()).toContain('等待回执'); expect(wrapper.text()).toContain('停止中'); expect(wrapper.text()).not.toContain('已停止'); wrapper.unmount();
  });
  it('结果日志按文本显示，不执行HTML；保留失败返回值', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({ ...run, state: 'failed', result: { reason: '<img src=x onerror=alert(1)>' }, logs: '<script>alert(1)</script>' })));
    const wrapper = mount(RunDetail, { props: { api: api(), runId: run.id } }); await flushPromises(); expect(wrapper.find('img').exists()).toBe(false); expect(wrapper.find('script').exists()).toBe(false); expect(wrapper.get('[data-testid="run-result"]').text()).toContain('reason'); wrapper.unmount();
  });
  it('编辑机器人不回显秘密，留空字段省略保留；可显式清除密钥', async () => {
    const fetch = vi.fn().mockResolvedValue(response(channel)); vi.stubGlobal('fetch', fetch);
    const wrapper = mount(ChannelEditor, { props: { api: api(), channel } });
    expect((wrapper.get('#channel-webhook').element as HTMLInputElement).value).toBe(''); expect(wrapper.get('#channel-webhook').attributes('type')).toBe('password');
    await wrapper.get('form').trigger('submit'); await flushPromises(); expect(JSON.parse(fetch.mock.calls[0]![1].body)).toEqual({ name: channel.name, enabled: true, offline_delay_seconds: 300 });
    await wrapper.findAll('input[type="checkbox"]')[0]!.setValue(true); await wrapper.get('form').trigger('submit'); await flushPromises(); expect(JSON.parse(fetch.mock.calls[1]![1].body).secret).toBe(''); wrapper.unmount();
  });
  it('新机器人拒绝任意地址且不提交', async () => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch); const wrapper = mount(ChannelEditor, { props: { api: api() } });
    await wrapper.get('#channel-name').setValue('机器人'); await wrapper.get('#channel-webhook').setValue('http://127.0.0.1/internal'); await wrapper.get('form').trigger('submit'); expect(wrapper.text()).toContain('有效 HTTPS'); expect(fetch).not.toHaveBeenCalled(); wrapper.unmount();
  });
  it('测试通知只显示加入队列，不冒充已送达', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => response(url.endsWith('/test') ? { id: 'delivery', state: 'pending' } : url.endsWith('/channels') ? { items: [channel] } : paged([]))));
    const wrapper = mount(NotificationsPage, { props: { api: api(), canManage: true } }); await flushPromises(); await wrapper.findAll('button').find(button => button.text() === '发送测试通知')!.trigger('click'); await flushPromises(); expect(wrapper.get('[role="status"]').text()).toContain('加入发送队列'); wrapper.unmount();
  });
  it('环境检查展示缺项及实际解释器，未知缺项不假定就绪', () => {
    const wrapper = mount(EnvironmentReport, { props: { environment: { state: 'failed', prepared_python: null, report: { checks: [{ component: 'package:missing', ready: false, message: '缺少声明的包' }] } } } });
    expect(wrapper.text()).toContain('缺项'); expect(wrapper.text()).toContain('缺少声明的包'); expect(wrapper.find('.badge.success').exists()).toBe(false); wrapper.unmount();
  });
});

