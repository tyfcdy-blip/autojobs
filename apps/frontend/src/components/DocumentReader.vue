<script setup lang="ts">
import { computed, defineComponent, h, reactive, watch } from 'vue';
import type { VNodeChild } from 'vue';
import type { Token, Tokens } from 'marked';
import { documentText, parseMarkdownDocument, safeDocumentLink } from '../markdownDocument';
import type { DocumentHeading } from '../markdownDocument';

const props = defineProps<{ source: string; filename: string; hideTitle?: boolean }>();
const emit = defineEmits<{ outline: [headings: DocumentHeading[]] }>();
const plain = computed(() => !/\.md$/i.test(props.filename));
const parsed = computed(() => parseMarkdownDocument(plain.value ? '' : props.source, props.hideTitle));
const copyStates = reactive<Record<string, string>>({});
let revision = 0;
watch(() => [props.source, props.filename], () => { revision++; for (const key of Object.keys(copyStates)) delete copyStates[key]; });
watch(() => parsed.value.outline, outline => emit('outline', outline), { immediate: true });

async function copyCode(key: string, text: string): Promise<void> {
  if (copyStates[key] === '复制中…') return;
  const startedAt = revision;
  copyStates[key] = '复制中…';
  try {
    await navigator.clipboard.writeText(text);
    if (startedAt === revision) copyStates[key] = '已复制';
  } catch {
    if (startedAt === revision) copyStates[key] = '复制失败，请手动选择代码';
  }
}

function codePanel(text: string, language: string, key: string): VNodeChild {
  return h('section', { class: 'document-code' }, [
    h('div', { class: 'document-code-header' }, [h('span', language || 'text'),
      h('button', { type: 'button', disabled: copyStates[key] === '复制中…', 'aria-label': `复制 ${language || 'text'} 代码`, onClick: () => void copyCode(key, text) }, '复制代码')]),
    h('pre', [h('code', text)]),
    h('p', { class: 'document-copy-status', role: 'status', 'aria-live': 'polite' }, copyStates[key] || ''),
  ]);
}

function renderTokens(tokens: Token[], path = 'root'): VNodeChild[] {
  return tokens.map((token, index) => {
    const key = `${path}-${index}`;
    const children = () => renderTokens('tokens' in token ? token.tokens ?? [] : [], key);
    switch (token.type) {
      case 'space': case 'def': return null;
      case 'heading': return h(`h${(token as Tokens.Heading).depth}`, { id: parsed.value.headings.get(token), tabindex: -1 }, children());
      case 'paragraph': return h('p', children());
      case 'text': return token.tokens ? children() : documentText(String(token.text));
      case 'escape': return documentText(String(token.text));
      case 'strong': return h('strong', children());
      case 'em': return h('em', children());
      case 'del': return h('del', children());
      case 'codespan': return h('code', String(token.text));
      case 'br': return h('br');
      case 'hr': return h('hr');
      case 'blockquote': return h('blockquote', children());
      case 'code': return codePanel(String(token.text), String(token.lang || '').split(/\s/)[0] || 'text', key);
      case 'list': {
        const list = token as Tokens.List;
        return h(list.ordered ? 'ol' : 'ul', list.ordered ? { start: Number(list.start) } : {}, list.items.map((item, itemIndex) =>
          h('li', [item.task ? h('input', { type: 'checkbox', checked: item.checked, disabled: true, 'aria-label': item.checked ? '已完成' : '未完成' }) : null, ...renderTokens(item.tokens, `${key}-${itemIndex}`)])));
      }
      case 'table': {
        const table = token as Tokens.Table;
        const cells = (row: Tokens.TableCell[], tag: 'td' | 'th', rowKey: string) => row.map((cell, cellIndex) => h(tag, { style: { textAlign: cell.align || undefined } }, renderTokens(cell.tokens, `${rowKey}-${cellIndex}`)));
        return h('div', { class: 'document-table' }, [h('table', [h('thead', [h('tr', cells(table.header, 'th', `${key}-head`))]), h('tbody', table.rows.map((row, rowIndex) => h('tr', cells(row, 'td', `${key}-${rowIndex}`))))])]);
      }
      case 'link': {
        const href = safeDocumentLink(String(token.href));
        return href ? h('a', { href, target: '_blank', rel: 'noopener noreferrer' }, children()) : h('span', children());
      }
      case 'image': return h('span', { class: 'document-image-description' }, `[图片：${documentText(String(token.text || '未命名'))}]`);
      // 原始 HTML 和扩展 token 均保留为文本，绝不创建它们声明的元素或属性。
      default: return token.raw;
    }
  });
}

const DocumentBody = defineComponent({ setup: () => () => h('div', { class: 'document-reader-body' }, plain.value
  ? [codePanel(props.source, /\.py$/i.test(props.filename) ? 'python' : 'text', 'plain')]
  : renderTokens(parsed.value.tokens)) });
</script>

<template><article class="document-reader"><DocumentBody /></article></template>

<style scoped>
.document-reader { color: #263b40; font-size: 16px; line-height: 1.8; min-width: 0; overflow-wrap: anywhere; }
.document-reader :deep(h1), .document-reader :deep(h2), .document-reader :deep(h3), .document-reader :deep(h4), .document-reader :deep(h5), .document-reader :deep(h6) { color: #153b39; line-height: 1.4; margin: 1.8em 0 .75em; scroll-margin-top: 24px; }
.document-reader :deep(h1) { font-size: 30px; } .document-reader :deep(h2) { font-size: 24px; } .document-reader :deep(h3) { font-size: 20px; }
.document-reader :deep(p) { margin: 0 0 1.1em; }
.document-reader :deep(a) { color: #087f72; text-decoration: underline; text-underline-offset: 3px; }
.document-reader :deep(ul), .document-reader :deep(ol) { padding-left: 1.6em; margin: .8em 0; }
.document-reader :deep(li) { padding-left: .2em; margin: .3em 0; }
.document-reader :deep(li p) { margin: .3em 0; }
.document-reader :deep(blockquote) { margin: 1.4em 0; padding: .7em 1.2em; border-left: 3px solid #69b8aa; background: #f2f8f6; }
.document-reader :deep(blockquote p:last-child) { margin-bottom: 0; }
.document-reader :deep(code) { font-family: Consolas, 'Courier New', monospace; font-size: .88em; padding: .15em .35em; border-radius: 4px; background: #eef2f3; }
.document-reader :deep(.document-code) { margin: 1.3em 0; border: 1px solid #dce5e4; border-radius: 8px; overflow: hidden; background: #f6f8f9; }
.document-reader :deep(.document-code-header) { display: flex; justify-content: space-between; align-items: center; padding: 8px 14px; font-size: 12px; color: #526a6d; border-bottom: 1px solid #e1e8e8; }
.document-reader :deep(.document-code-header button) { border: 1px solid #c8dad6; border-radius: 5px; color: #126c61; padding: 3px 10px; background: #fff; cursor: pointer; font: inherit; }
.document-reader :deep(pre) { margin: 0; padding: 16px; overflow-x: auto; line-height: 1.65; white-space: pre; overflow-wrap: normal; }
.document-reader :deep(pre code) { padding: 0; background: transparent; }
.document-reader :deep(.document-copy-status) { padding: 0 14px; margin: 0; color: #466b62; font-size: 12px; }
.document-reader :deep(.document-copy-status:empty) { display: none; }
.document-reader :deep(.document-table) { overflow-x: auto; margin: 1.4em 0; }
.document-reader :deep(table) { width: 100%; border-collapse: collapse; font-size: 14px; }
.document-reader :deep(th), .document-reader :deep(td) { border: 1px solid #dce5e4; padding: 10px 14px; text-align: left; min-width: 90px; }
.document-reader :deep(th) { background: #f2f7f5; color: #254a42; font-weight: 600; }
.document-reader :deep(hr) { border: 0; border-top: 1px solid #e0e8e5; margin: 2em 0; }
.document-reader :deep(.document-image-description) { color: #687c7b; }
</style>
