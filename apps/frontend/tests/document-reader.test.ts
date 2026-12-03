/// <reference types="node" />
import { readFileSync } from 'node:fs';
import { flushPromises, mount } from '@vue/test-utils';
import { afterEach, expect, it, vi } from 'vitest';
import DocumentReader from '../src/components/DocumentReader.vue';
import { documentText, parseMarkdownDocument, safeDocumentLink } from '../src/markdownDocument';

afterEach(() => vi.unstubAllGlobals());

it('阅读实际参数文档的标题、表格、内联加粗和代码，移除重复首标题', () => {
  const source = readFileSync('../../docs/user/task-settings.md', 'utf8');
  const wrapper = mount(DocumentReader, { props: { source, filename: 'task-settings.md', hideTitle: true } });
  expect(wrapper.find('h1').exists()).toBe(false);
  expect(wrapper.get('h2').text()).toBe('任务绑定');
  expect(wrapper.findAll('table')).toHaveLength(2);
  expect(wrapper.get('table th').text()).toBe('kind');
  expect(wrapper.get('strong').text()).toBe('整组替换本轮参数');
  expect(wrapper.get('pre code').text()).toContain('"name":"input_file"');
  expect(wrapper.emitted('outline')?.[0]?.[0]).toEqual(expect.arrayContaining([{ id: 'document-heading-参数', text: '参数', level: 2 }]));
});

it('渲染嵌套有序无序列表、引用、内联语义和表格对齐', () => {
  const source = '## **语义** 标题\n\n3. 一级\n   - 二级 *斜体*\n   - `x < 2 &amp;`\n\n> 引用 **重点**\n\n|左|右|\n|:--|--:|\n|A|B|\n\n---\n';
  const wrapper = mount(DocumentReader, { props: { source, filename: 'test.md' } });
  expect(wrapper.get('ol').attributes('start')).toBe('3');
  expect(wrapper.findAll('ol ul li')).toHaveLength(2);
  expect(wrapper.get('em').text()).toBe('斜体');
  expect(wrapper.get('li code').text()).toBe('x < 2 &amp;');
  expect(wrapper.get('blockquote strong').text()).toBe('重点');
  expect(wrapper.findAll('th')[1]?.attributes('style')).toContain('right');
  expect(wrapper.find('hr').exists()).toBe(true);
  expect(wrapper.emitted('outline')?.[0]?.[0]).toEqual([{ id: 'document-heading-语义-标题', text: '语义 标题', level: 2 }]);
});

it('HTML和危险链接仅为文字，图片不发起远程加载，安全外链带隔离属性', () => {
  const source = '<script>window.__readerAttack = true</script>\n\n<img src=x onerror="window.__readerAttack=true">\n\n[脚本](javascript:alert%281%29) [数据](data:text/html;base64,eA==) [相对](//evil.test/a) [编码](jav&#x61;script:alert%281%29) [百分号](java%73cript:alert%281%29) [安全](https://example.com/a?q=1) ![外部图](https://evil.test/tracker.png)\n\n<iframe src="https://evil.test"></iframe>';
  const wrapper = mount(DocumentReader, { props: { source, filename: 'unsafe.md' } });
  expect(wrapper.findAll('script,img,iframe,svg')).toHaveLength(0);
  expect(wrapper.text()).toContain('<script>window.__readerAttack = true</script>');
  expect(wrapper.text()).toContain('[图片：外部图]');
  expect(wrapper.findAll('a')).toHaveLength(1);
  expect(wrapper.get('a').attributes()).toMatchObject({ href: 'https://example.com/a?q=1', target: '_blank', rel: 'noopener noreferrer' });
  expect((window as unknown as Record<string, unknown>).__readerAttack).toBeUndefined();
});

it.each(['javascript:alert(1)', 'data:text/html,x', '//evil.test', 'https:\\evil.test', 'https://a.test\n/x', ' https://a.test', 'https://user:pass@a.test', 'https://', 'jav%61script:x', 'javascript&#58;x'])('拒绝非明确安全URL：%s', href => {
  expect(safeDocumentLink(href)).toBeUndefined();
});

it('重复标题、与后缀同名标题生成稳定唯一ID，正文更新同步目录', async () => {
  const source = '# 文档\n\n## 配置\n\n## 配置\n\n## 配置-2\n\n## <svg onload=x>\n';
  const first = parseMarkdownDocument(source);
  expect(new Set(first.outline.map(heading => heading.id)).size).toBe(5);
  expect(parseMarkdownDocument(source).outline).toEqual(first.outline);
  expect(first.outline.every(heading => !/[<>"=]/.test(heading.id))).toBe(true);
  const wrapper = mount(DocumentReader, { props: { source, filename: 'test.md' } });
  expect(wrapper.get('h1').text()).toBe('文档');
  await wrapper.setProps({ source: '## 下一页' });
  expect(wrapper.findAll('h2')).toHaveLength(1);
  expect(wrapper.emitted('outline')?.at(-1)?.[0]).toEqual([{ id: 'document-heading-下一页', text: '下一页', level: 2 }]);
});

it('hideTitle只删除开头一级标题，保留正文后续一级标题和非首标题', () => {
  expect(parseMarkdownDocument('\n# 首标题\n\n## 二级\n\n# 后续', true).outline.map(heading => heading.text)).toEqual(['二级', '后续']);
  expect(parseMarkdownDocument('说明\n\n# 正文标题', true).outline.map(heading => heading.text)).toEqual(['正文标题']);
  expect(parseMarkdownDocument('', true).outline).toEqual([]);
});

it('逐块复制保留代码原样且状态互不混淆，失败时提供反馈', async () => {
  const writeText = vi.fn().mockResolvedValueOnce(undefined).mockRejectedValueOnce(new Error('denied'));
  vi.stubGlobal('navigator', { clipboard: { writeText } });
  const wrapper = mount(DocumentReader, { props: { source: '```python\nprint("<b>&amp;")\n  # 缩进\n```\n\n```json\n{"a":1}\n```', filename: 'codes.md' } });
  expect(wrapper.findAll('pre code')[0]?.text()).toBe('print("<b>&amp;")\n  # 缩进');
  await wrapper.findAll('button')[0]!.trigger('click'); await flushPromises();
  expect(writeText).toHaveBeenNthCalledWith(1, 'print("<b>&amp;")\n  # 缩进');
  expect(wrapper.findAll('[role="status"]')[0]?.text()).toBe('已复制');
  expect(wrapper.findAll('[role="status"]')[1]?.text()).toBe('');
  await wrapper.findAll('button')[1]!.trigger('click'); await flushPromises();
  expect(wrapper.findAll('[role="status"]')[1]?.text()).toBe('复制失败，请手动选择代码');
});

it.each(['raw.py', 'raw.txt'])('纯文本 %s 不解析Markdown或HTML，复制保留首尾换行与CRLF', async filename => {
  const source = '\r\n# title\r\n<script>alert(1)</script>\r\n  x = "&lt;"\r\n';
  const writeText = vi.fn().mockResolvedValue(undefined);
  vi.stubGlobal('navigator', { clipboard: { writeText } });
  const wrapper = mount(DocumentReader, { props: { source, filename } });
  expect(wrapper.get('pre code').element.textContent).toBe(source);
  expect(wrapper.find('h1,script').exists()).toBe(false);
  expect(wrapper.emitted('outline')?.[0]?.[0]).toEqual([]);
  await wrapper.get('button').trigger('click'); await flushPromises();
  expect(writeText).toHaveBeenCalledWith(source);
});

it('缺失剪贴板也提供失败反馈，切换文档清理旧状态', async () => {
  vi.stubGlobal('navigator', {});
  const wrapper = mount(DocumentReader, { props: { source: 'x', filename: 'a.txt' } });
  await wrapper.get('button').trigger('click'); await flushPromises();
  expect(wrapper.get('[role="status"]').text()).toContain('复制失败');
  await wrapper.setProps({ source: 'y', filename: 'b.txt' });
  expect(wrapper.get('[role="status"]').text()).toBe('');
});

it('复制等待时禁用重复点击，文档切换后忽略旧复制结果', async () => {
  let finishCopy: (() => void) | undefined;
  const writeText = vi.fn(() => new Promise<void>(resolve => { finishCopy = resolve; }));
  vi.stubGlobal('navigator', { clipboard: { writeText } });
  const wrapper = mount(DocumentReader, { props: { source: '旧内容', filename: 'a.txt' } });
  await wrapper.get('button').trigger('click');
  expect(wrapper.get('button').attributes('disabled')).toBeDefined();
  await wrapper.get('button').trigger('click');
  expect(writeText).toHaveBeenCalledTimes(1);
  await wrapper.setProps({ source: '新内容', filename: 'b.txt' });
  finishCopy?.(); await flushPromises();
  expect(wrapper.get('[role="status"]').text()).toBe('');
  expect(wrapper.get('pre code').text()).toBe('新内容');
});

it('普通实体转义、非法码点和未知实体不引入DOM', () => {
  expect(documentText('&lt;b&gt;&amp;&#65;&#x1F600;&unknown;&#0;')).toBe('<b>&A😀&unknown;�');
});
