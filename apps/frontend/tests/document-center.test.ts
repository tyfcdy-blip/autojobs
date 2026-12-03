import { webcrypto, createHash } from 'node:crypto';
import { flushPromises, mount } from '@vue/test-utils';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import DocumentCenter from '../src/components/DocumentCenter.vue';
import { documentUrl, parseDocumentLibrary, type LibraryDocument } from '../src/documentLibrary';
import { isUserDocument, readDocument, readVerifiedResource } from '../src/documentReading';

const sources: Record<string, string> = {
  'start.md': '# 快速开始\n\n## 准备\n\n阅读**真实正文**，按指南操作。\n\n## 执行\n\n确认结果。\n\n#### 深层章节\n\n层级导航。\n',
  'settings.md': '# 参数规则\n\n## 配置\n\n```json\n{"count": 1}\n```\n',
  'api.md': '# HTTP API\n\n## 接口\n\n|方法|用途|\n|---|---|\n|POST|触发|\n',
  'changelog.md': '# 更新日志\n\n## 2.1.1\n\n在线浏览。\n',
  'skill.zip': 'PK synthetic resource',
  'skill.SHA256SUMS.txt': 'synthetic checksum',
};
function documentEntry(id: string, title: string, category: string, filename: string): LibraryDocument {
  const body = sources[filename] || 'synthetic resource';
  return { id, title, category, filename, description: '说明', size_bytes: Buffer.byteLength(body), sha256: createHash('sha256').update(body).digest('hex') };
}
const entries = [documentEntry('start', '快速开始', '使用入门', 'start.md'), documentEntry('settings', '参数规则', '任务开发', 'settings.md'), documentEntry('api', 'HTTP API', '系统集成', 'api.md'), documentEntry('skill', 'Skill完整包', '任务开发', 'skill.zip'), documentEntry('changes', '系统更新日志', '平台维护', 'changelog.md')];
const library = { version: '2.1.1', items: entries };
function responseFor(url: string) {
  return url.endsWith('catalog.json') ? new Response(JSON.stringify(library)) : new Response(sources[url.split('/').pop()!] || '', { status: sources[url.split('/').pop()!] ? 200 : 404 });
}
async function waitForText(wrapper: ReturnType<typeof mount>, text: string) {
  await vi.waitFor(() => expect(wrapper.find('.document-reader').text()).toContain(text));
}
beforeEach(() => {
  vi.stubGlobal('crypto', webcrypto);
  vi.stubGlobal('matchMedia', vi.fn(() => ({ matches: false })));
  vi.stubGlobal('fetch', vi.fn(async url => responseFor(String(url))));
});
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

it('资料链接保留前缀，拒绝非法路径、重复与异常清单', () => {
  vi.stubEnv('BASE_URL', '/autojobs/');
  expect(documentUrl('settings.md')).toBe('/autojobs/documents/settings.md');
  for (const filename of ['../private.md', 'https://external.invalid', 'dir/source.py', '.env']) expect(() => documentUrl(filename)).toThrow();
  expect(parseDocumentLibrary(library).items).toHaveLength(5);
  for (const input of [null, {}, { ...library, items: [entries[0], entries[0]] }, { ...library, items: [{ ...entries[0], filename: '../config.md' }] }]) expect(() => parseDocumentLibrary(input)).toThrow();
});

it('正文读取核对实际大小和SHA，拒绝损坏副本、非文本与过大内容', async () => {
  const signal = new AbortController().signal;
  expect(await readDocument(entries[0]!, signal)).toBe(sources['start.md']);
  await expect(readDocument({ ...entries[0]!, sha256: '0'.repeat(64) }, signal)).rejects.toThrow();
  await expect(readDocument({ ...entries[0]!, size_bytes: 1 }, signal)).rejects.toThrow();
  await expect(readDocument(entries[3]!, signal)).rejects.toThrow();
  await expect(readDocument({ ...entries[0]!, size_bytes: 1024 * 1024 }, signal)).rejects.toThrow();
});

it('默认在线阅读，二级页签/目录切换和检索保留全部入口', async () => {
  const wrapper = mount(DocumentCenter);
  await waitForText(wrapper, '真实正文');
  expect(wrapper.findAll('[role="tab"]')).toHaveLength(4);
  expect(wrapper.findAll('h1')).toHaveLength(2);
  await wrapper.get('nav[aria-label="选择文档"] button:nth-child(2)').trigger('click');
  await waitForText(wrapper, '"count": 1');
  await wrapper.get('#document-tab-api').trigger('click');
  await waitForText(wrapper, '触发');
  expect(wrapper.find('.document-reader table').exists()).toBe(true);
  await wrapper.get('#document-tab-guides').trigger('click');
  await waitForText(wrapper, '"count": 1');
  await wrapper.get('#document-search').setValue('没有的文档');
  expect(wrapper.text()).toContain('没有符合条件');
  await wrapper.get('#document-search').setValue('开始');
  await waitForText(wrapper, '真实正文');
  await wrapper.get('#document-tab-versions').trigger('click');
  await waitForText(wrapper, '在线浏览');
  await wrapper.get('.reading-heading button').trigger('click');
  expect(wrapper.emitted('openApi')).toHaveLength(1);
  wrapper.unmount();
});

it('ZIP展示下载资料而不读取二进制正文，切换页签可用键盘', async () => {
  const wrapper = mount(DocumentCenter); await waitForText(wrapper, '真实正文');
  await wrapper.get('#document-tab-guides').trigger('keydown', { key: 'ArrowRight' });
  await waitForText(wrapper, '触发');
  await wrapper.get('#document-tab-resources').trigger('click'); await flushPromises();
  expect(wrapper.text()).toContain('完整安装包');
  expect(wrapper.find('.document-reader').exists()).toBe(false);
  expect(wrapper.findAll('button').some(button => button.text() === '下载完整 Skill')).toBe(true);
  expect(vi.mocked(fetch).mock.calls.some(([url]) => String(url).endsWith('skill.zip'))).toBe(false);
  wrapper.unmount();
});

it('校验文件保留清单兼容但不展示为用户资料', async () => {
  const checksum = documentEntry('sha', 'Skill SHA256校验文件', '任务开发', 'skill.SHA256SUMS.txt');
  vi.mocked(fetch).mockImplementation(async url => String(url).endsWith('catalog.json')
    ? new Response(JSON.stringify({ ...library, items: [...entries, checksum] })) : responseFor(String(url)));
  expect(isUserDocument(checksum)).toBe(false);
  expect(isUserDocument({ ...checksum, id: 'legacy-checksum' })).toBe(false);
  const wrapper = mount(DocumentCenter); await waitForText(wrapper, '真实正文');
  await wrapper.get('#document-tab-resources').trigger('click'); await flushPromises();
  expect(wrapper.get('nav[aria-label="选择文档"]').text()).not.toContain('SHA256');
  expect(wrapper.get('.directory-count').text()).toContain('1 份资料');
  wrapper.unmount();
});

it('安装包校验长度、摘要、失败响应、超限和取消，拒绝损坏内容', async () => {
  const entry = entries[3]!, signal = new AbortController().signal;
  expect(new TextDecoder().decode(await readVerifiedResource(entry, signal))).toBe(sources['skill.zip']);
  for (const modified of [{ ...entry, sha256: '0'.repeat(64) }, { ...entry, size_bytes: 1 }, { ...entry, size_bytes: entry.size_bytes + 1 }, { ...entry, size_bytes: 6 * 1024 * 1024 }]) {
    await expect(readVerifiedResource(modified, signal)).rejects.toThrow();
  }
  const cancelled = new AbortController(); cancelled.abort();
  await expect(readVerifiedResource(entry, cancelled.signal)).rejects.toThrow();
  vi.mocked(fetch).mockResolvedValueOnce(new Response('error', { status: 503 }));
  await expect(readVerifiedResource(entry, signal)).rejects.toThrow();
});

it('下载失败不保存，重试校验通过后仅保存一次且回收链接', async () => {
  const create = vi.fn(() => 'blob:verified-package'), revoke = vi.fn();
  vi.stubGlobal('URL', class extends URL { static createObjectURL = create; static revokeObjectURL = revoke; });
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
  let damaged = true;
  vi.mocked(fetch).mockImplementation(async url => String(url).endsWith('skill.zip') && damaged
    ? new Response('damaged') : responseFor(String(url)));
  const wrapper = mount(DocumentCenter); await waitForText(wrapper, '真实正文');
  await wrapper.get('#document-tab-resources').trigger('click'); await flushPromises();
  const download = wrapper.findAll('button').find(button => button.text() === '下载完整 Skill')!;
  await download.trigger('click');
  await vi.waitFor(() => expect(wrapper.text()).toContain('未保存文件'));
  expect(create).not.toHaveBeenCalled(); expect(click).not.toHaveBeenCalled();
  damaged = false;
  await download.trigger('click');
  await vi.waitFor(() => expect(wrapper.text()).toContain('安装包校验通过'));
  expect(create).toHaveBeenCalledTimes(1); expect(click).toHaveBeenCalledTimes(1);
  expect(document.querySelector('a[download="skill.zip"]')).toBeNull();
  await vi.waitFor(() => expect(revoke).toHaveBeenCalledWith('blob:verified-package'), { timeout: 2000 });
  wrapper.unmount();
});

it('安装包请求遇超时中止，切换资料后晚到包不能触发保存', async () => {
  const deadline = new AbortController();
  const timeout = vi.spyOn(AbortSignal, 'timeout').mockReturnValue(deadline.signal);
  const create = vi.fn();
  vi.stubGlobal('URL', class extends URL { static createObjectURL = create; });
  let release!: (response: Response) => void;
  let packageSignal: AbortSignal | undefined;
  vi.mocked(fetch).mockImplementation((url, options) => {
    if (String(url).endsWith('skill.zip')) {
      packageSignal = options?.signal as AbortSignal;
      return new Promise(resolve => { release = resolve; });
    }
    return Promise.resolve(responseFor(String(url)));
  });
  const wrapper = mount(DocumentCenter); await waitForText(wrapper, '真实正文');
  await wrapper.get('#document-tab-resources').trigger('click'); await flushPromises();
  await wrapper.findAll('button').find(button => button.text() === '下载完整 Skill')!.trigger('click');
  expect(timeout).toHaveBeenCalledWith(12000);
  deadline.abort(); expect(packageSignal?.aborted).toBe(true);
  await wrapper.get('#document-tab-guides').trigger('click');
  release(responseFor('skill.zip')); await flushPromises();
  expect(create).not.toHaveBeenCalled(); wrapper.unmount();
});

it('目录和正文分别支持失败重试，不把失败响应显示成文章', async () => {
  let catalogFails = true, bodyFails = true;
  vi.mocked(fetch).mockImplementation(async url => {
    if (String(url).endsWith('catalog.json') && catalogFails) return new Response('', { status: 503 });
    if (String(url).endsWith('start.md') && bodyFails) return new Response('<html>SPA</html>', { status: 500 });
    return responseFor(String(url));
  });
  const wrapper = mount(DocumentCenter); await flushPromises();
  expect(wrapper.text()).toContain('无法读取文档目录');
  catalogFails = false;
  await wrapper.findAll('button').find(button => button.text() === '重新加载')!.trigger('click'); await flushPromises();
  expect(wrapper.text()).toContain('正文暂时无法打开');
  expect(wrapper.text()).not.toContain('<html>');
  bodyFails = false;
  await wrapper.findAll('button').find(button => button.text() === '重新打开')!.trigger('click');
  await waitForText(wrapper, '真实正文'); wrapper.unmount();
});

it('快速切换取消旧请求，晚到正文不能覆盖新文章', async () => {
  let release!: (response: Response) => void;
  let oldSignal: AbortSignal | undefined;
  vi.mocked(fetch).mockImplementation((url, options) => {
    if (String(url).endsWith('start.md')) { oldSignal = options?.signal as AbortSignal; return new Promise(resolve => { release = resolve; }); }
    return Promise.resolve(responseFor(String(url)));
  });
  const wrapper = mount(DocumentCenter); await flushPromises();
  await wrapper.get('nav[aria-label="选择文档"] button:nth-child(2)').trigger('click');
  await waitForText(wrapper, '"count": 1'); expect(oldSignal?.aborted).toBe(true);
  release(responseFor('start.md')); await flushPromises();
  expect(wrapper.find('.document-reader').text()).toContain('"count": 1');
  expect(wrapper.text()).not.toContain('真实正文'); wrapper.unmount();
});

it('全文复制保留原文，失败提示后仍能下载', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } });
  const wrapper = mount(DocumentCenter); await waitForText(wrapper, '真实正文');
  const copy = wrapper.findAll('button').find(button => button.text() === '复制全文')!;
  await copy.trigger('click'); await flushPromises();
  expect(writeText).toHaveBeenCalledWith(sources['start.md']); expect(wrapper.text()).toContain('已复制全文');
  writeText.mockRejectedValueOnce(new Error('blocked'));
  await copy.trigger('click'); await flushPromises();
  expect(wrapper.text()).toContain('复制失败'); expect(wrapper.find('a[download="start.md"]').exists()).toBe(true);
  wrapper.unmount();
});

it('章节按钮只滚动正文区域，离开页面取消请求', async () => {
  const wrapper = mount(DocumentCenter); await waitForText(wrapper, '真实正文');
  const pane = wrapper.get('.document-scroll').element as HTMLElement;
  pane.scrollTo = vi.fn();
  await wrapper.get('.document-outline nav button').trigger('click');
  expect(pane.scrollTo).toHaveBeenCalled();
  await wrapper.get('.document-scroll').trigger('scroll');
  expect(wrapper.get('.document-outline button.current').text()).toBe('深层章节');
  wrapper.unmount();
  let signal: AbortSignal | undefined;
  vi.mocked(fetch).mockImplementation((_url, options) => { signal = options?.signal as AbortSignal; return new Promise(() => {}); });
  const waiting = mount(DocumentCenter); await waiting.vm.$nextTick();
  expect(waiting.text()).toContain('正在读取'); waiting.unmount(); expect(signal?.aborted).toBe(true);
});
