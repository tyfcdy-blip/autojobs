import { flushPromises, mount } from '@vue/test-utils';
import { afterEach, expect, it, vi } from 'vitest';
import DocumentCenter from '../src/components/DocumentCenter.vue';
import { documentUrl, parseDocumentLibrary } from '../src/documentLibrary';

const entry = { id: 'sample', title: '参数规则', category: '任务开发', description: '配置输入与输出', filename: 'settings.md', size_bytes: 100, sha256: 'a'.repeat(64) };
const library = { version: '2.1.1', items: [entry, { ...entry, id: 'changes', title: '系统更新日志', category: '平台维护', filename: 'changelog.md' }] };
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

it('资料链接保留部署前缀，拒绝逃逸路径和重复清单', () => {
  vi.stubEnv('BASE_URL', '/autojobs/');
  expect(documentUrl('settings.md')).toBe('/autojobs/documents/settings.md');
  for (const filename of ['../private.md', 'https://external.invalid', 'dir/source.py', '.env']) expect(() => documentUrl(filename)).toThrow();
  expect(parseDocumentLibrary(library).items).toHaveLength(2);
  for (const input of [null, {}, { ...library, items: [entry, entry] }, { ...library, items: [{ ...entry, filename: '../config.md' }] }, { ...library, items: [{ ...entry, size_bytes: -1 }] }]) expect(() => parseDocumentLibrary(input)).toThrow();
});

it('按分类与关键词查找资料，链接按原名下载，空结果可恢复', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => library }));
  const wrapper = mount(DocumentCenter);
  await flushPromises();
  expect(wrapper.findAll('a[download]')).toHaveLength(2);
  expect(wrapper.get('a[download="settings.md"]').attributes('href')).toContain('/documents/settings.md');
  await wrapper.get('#document-category').setValue('平台维护');
  expect(wrapper.findAll('a[download]')).toHaveLength(1);
  await wrapper.get('#document-search').setValue('没有的资料');
  expect(wrapper.text()).toContain('没有符合条件');
  await wrapper.get('#document-search').setValue('更新');
  expect(wrapper.get('a[download]').attributes('download')).toBe('changelog.md');
  await wrapper.get('button').trigger('click');
  expect(wrapper.emitted('openApi')).toHaveLength(1);
  wrapper.unmount();
});

it('HTTP失败可重试，格式异常不展示不安全文件地址', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce({ ok: false }).mockResolvedValueOnce({ ok: true, json: async () => ({ ...library, items: [{ ...entry, filename: '../private.md' }] }) }).mockResolvedValue({ ok: true, json: async () => library }));
  const wrapper = mount(DocumentCenter);
  await flushPromises();
  expect(wrapper.find('[role="alert"]').exists()).toBe(true);
  const retry = () => wrapper.findAll('button').find(button => button.text() === '重新加载')!;
  await retry().trigger('click'); await flushPromises();
  expect(wrapper.find('a').exists()).toBe(false);
  await retry().trigger('click'); await flushPromises();
  expect(wrapper.findAll('a[download]')).toHaveLength(2);
  wrapper.unmount();
});

it('退出页面取消目录请求，不把晚到的响应写入已卸载页面', async () => {
  let signal: AbortSignal | undefined;
  vi.stubGlobal('fetch', vi.fn((_url, options) => { signal = options.signal; return new Promise(() => {}); }));
  const wrapper = mount(DocumentCenter);
  await wrapper.vm.$nextTick();
  expect(wrapper.text()).toContain('正在读取');
  wrapper.unmount();
  expect(signal?.aborted).toBe(true);
});
