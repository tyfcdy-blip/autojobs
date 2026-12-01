import { flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createApi } from '../src/api';
import ChannelEditor from '../src/components/ChannelEditor.vue';
import NotificationsPage from '../src/components/NotificationsPage.vue';
import { parseChannel } from '../src/platformContracts';
import { channel, paged } from './platform-fixtures';
import { deferred, response, session } from './fixtures';

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
});
afterEach(() => { vi.unstubAllGlobals(); document.body.innerHTML = ''; });
function button(wrapper: VueWrapper, text: string) { return wrapper.findAll('button').find(entry => entry.text() === text)!; }

describe('2.0.1 离线提醒等待设置', () => {
  it('兼容旧渠道响应，默认等待5分钟；拒绝非法响应', () => {
    const { offline_delay_seconds: _delay, ...legacy } = channel;
    expect(parseChannel(legacy).offline_delay_seconds).toBe(300);
    for (const value of [null, '300', 0, 59, 86401, 60.1, true]) {
      expect(() => parseChannel({ ...channel, offline_delay_seconds: value })).toThrow();
    }
  });
  it('新渠道默认5分钟，编辑保留已配等待时间并转换成秒', async () => {
    const fetch = vi.fn().mockResolvedValue(response(channel)); vi.stubGlobal('fetch', fetch);
    const fresh = mount(ChannelEditor, { props: { api: createApi(vi.fn()) } });
    expect((fresh.get('#channel-offline-delay').element as HTMLInputElement).value).toBe('5'); fresh.unmount();
    const wrapper = mount(ChannelEditor, { props: { api: createApi(vi.fn()), channel: { ...channel, offline_delay_seconds: 600 } } });
    expect((wrapper.get('#channel-offline-delay').element as HTMLInputElement).value).toBe('10');
    await wrapper.get('#channel-offline-delay').setValue('15');
    await wrapper.get('form').trigger('submit'); await flushPromises();
    expect(JSON.parse(fetch.mock.calls[0]![1].body)).toEqual({ name: channel.name, enabled: true, offline_delay_seconds: 900 });
    expect(wrapper.emitted('saved')).toHaveLength(1); wrapper.unmount();
  });
  it.each(['', '0', '1441', '1.001'])('等待分钟输入%s时不提交', async value => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    const wrapper = mount(ChannelEditor, { props: { api: createApi(vi.fn()), channel } });
    await wrapper.get('#channel-offline-delay').setValue(value); await wrapper.get('form').trigger('submit');
    expect(fetch).not.toHaveBeenCalled(); expect(wrapper.text()).toContain('1–1440'); wrapper.unmount();
  });
  it.each([[1, 60], [1.5, 90], [1440, 86400]])('等待%d分钟按整数秒提交', async (minutes, seconds) => {
    const fetch = vi.fn().mockResolvedValue(response(channel)); vi.stubGlobal('fetch', fetch);
    const wrapper = mount(ChannelEditor, { props: { api: createApi(vi.fn()), channel } });
    await wrapper.get('#channel-offline-delay').setValue(minutes); await wrapper.get('form').trigger('submit'); await flushPromises();
    expect(JSON.parse(fetch.mock.calls[0]![1].body).offline_delay_seconds).toBe(seconds); wrapper.unmount();
  });
  it('编辑61秒配置不更改等待字段也保留原秒数', async () => {
    const fetch = vi.fn().mockResolvedValue(response({ ...channel, offline_delay_seconds: 61 })); vi.stubGlobal('fetch', fetch);
    const wrapper = mount(ChannelEditor, { props: { api: createApi(vi.fn()), channel: { ...channel, offline_delay_seconds: 61 } } });
    expect(Number((wrapper.get('#channel-offline-delay').element as HTMLInputElement).value) * 60).toBe(61);
    await wrapper.get('#channel-name').setValue('更名机器人'); await wrapper.get('form').trigger('submit'); await flushPromises();
    expect(JSON.parse(fetch.mock.calls[0]![1].body)).toMatchObject({ name: '更名机器人', offline_delay_seconds: 61 });
    wrapper.unmount();
  });
});

describe('2.0.1 删除通知渠道', () => {
  it('打开确认和取消均不删除，失败保留弹窗，重试成功后更新列表', async () => {
    let removed = false, attempts = 0;
    const fetch = vi.fn(async (url: string, options?: RequestInit) => {
      if (options?.method === 'DELETE') {
        if (++attempts === 1) return response({ error: { code: 'UNKNOWN' } }, 503);
        removed = true; return response({ id: channel.id, deleted: true });
      }
      return response(url.includes('/notifications/channels') ? { items: removed ? [] : [channel] } : paged([]));
    }); vi.stubGlobal('fetch', fetch);
    const wrapper = mount(NotificationsPage, { attachTo: document.body, props: { api: createApi(vi.fn()), canManage: true } }); await flushPromises();
    expect(wrapper.text()).toContain('持续掉线 5 分钟后提醒');
    await button(wrapper, '删除').trigger('click'); expect(attempts).toBe(0);
    expect(wrapper.get('dialog').text()).toContain('历史发送记录仍保留');
    await button(wrapper, '取消').trigger('click'); expect(wrapper.find('dialog').exists()).toBe(false); expect(attempts).toBe(0);
    await button(wrapper, '删除').trigger('click'); await button(wrapper, '确认删除').trigger('click'); await flushPromises();
    expect(wrapper.find('dialog').exists()).toBe(true); expect(wrapper.get('dialog [role="alert"]').text()).toContain('暂时');
    await button(wrapper, '确认删除').trigger('click'); await flushPromises();
    expect(attempts).toBe(2); expect(wrapper.find('dialog').exists()).toBe(false);
    expect(wrapper.text()).toContain('历史发送记录保留'); expect(wrapper.text()).toContain('尚未配置机器人'); wrapper.unmount();
  });
  it('提交期间防重复删除和关闭，DELETE携带CSRF且接口路径转义', async () => {
    const deletion = deferred<Response>();
    const fetch = vi.fn((url: string, options?: RequestInit) => {
      if (url.endsWith('/auth/session')) return Promise.resolve(response(session));
      if (options?.method === 'DELETE') return deletion.promise;
      return Promise.resolve(response(url.includes('/notifications/channels') ? { items: [channel] } : paged([])));
    }); vi.stubGlobal('fetch', fetch);
    const api = createApi(vi.fn()); await api.session(new AbortController().signal);
    const wrapper = mount(NotificationsPage, { attachTo: document.body, props: { api, canManage: true } }); await flushPromises();
    await button(wrapper, '删除').trigger('click'); await button(wrapper, '确认删除').trigger('click');
    await button(wrapper, '正在删除…').trigger('click'); await wrapper.get('dialog').trigger('cancel');
    expect(wrapper.find('dialog').exists()).toBe(true);
    const writes = fetch.mock.calls.filter(call => call[1]?.method === 'DELETE'); expect(writes).toHaveLength(1);
    expect(writes[0]![1]?.headers).toMatchObject({ 'X-CSRF-Token': session.csrf_token });
    deletion.resolve(response(null, 204)); await flushPromises(); wrapper.unmount();
    await api.deleteChannel('a/b', new AbortController().signal);
    expect(fetch.mock.calls.at(-1)![0]).toBe('/api/notifications/channels/a%2Fb');
  });
  it('普通成员只看发送记录，不显示渠道维护或删除', async () => {
    const fetch = vi.fn().mockResolvedValue(response(paged([]))); vi.stubGlobal('fetch', fetch);
    const wrapper = mount(NotificationsPage, { props: { api: createApi(vi.fn()), canManage: false } }); await flushPromises();
    expect(wrapper.text()).not.toContain('删除'); expect(fetch.mock.calls.some(call => call[0].includes('/channels'))).toBe(false); wrapper.unmount();
  });
});
