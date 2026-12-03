import { marked } from 'marked';
import type { Token, Tokens } from 'marked';

export interface DocumentHeading { id: string; text: string; level: number }

// 只解释字符实体，不借助 HTML DOM 解析，所有结果仍由 Vue 文本节点输出。
export function documentText(text: string): string {
  const named: Record<string, string> = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: '\u00a0' };
  return text.replace(/&(#x[\da-f]+|#\d+|amp|lt|gt|quot|apos|nbsp);/gi, (original, entity: string) => {
    if (!entity.startsWith('#')) return named[entity.toLowerCase()] ?? original;
    const value = entity[1]?.toLowerCase() === 'x' ? Number.parseInt(entity.slice(2), 16) : Number(entity.slice(1));
    return value > 0 && value <= 0x10ffff && !(value >= 0xd800 && value <= 0xdfff) ? String.fromCodePoint(value) : '\ufffd';
  });
}

export function safeDocumentLink(href: string): string | undefined {
  // 链接仅允许显式 HTTP(S)，不解析实体或百分号混淆的协议。
  if (!/^https?:\/\//i.test(href) || /[\s\u0000-\u001f\u007f\\]/u.test(href)) return undefined;
  try {
    const url = new URL(href);
    return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password ? url.href : undefined;
  } catch { return undefined; }
}

function inlineText(tokens: Token[]): string {
  return tokens.map(token => token.type === 'html' ? token.raw : 'tokens' in token && token.tokens ? inlineText(token.tokens) : documentText(String('text' in token ? token.text : token.raw))).join('');
}

export function parseMarkdownDocument(source: string, hideTitle = false): { tokens: Token[]; outline: DocumentHeading[]; headings: Map<Token, string> } {
  const tokens: Token[] = marked.lexer(source, { gfm: true });
  const first = tokens.findIndex(token => token.type !== 'space');
  if (hideTitle && tokens[first]?.type === 'heading' && tokens[first]?.depth === 1) tokens.splice(first, 1);
  const outline: DocumentHeading[] = [];
  const headings = new Map<Token, string>();
  const used = new Set<string>();
  function walk(children: Token[]): void {
    for (const token of children) {
      if (token.type === 'heading') {
        const heading = token as Tokens.Heading;
        const text = inlineText(heading.tokens);
        const base = `document-heading-${text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '-').replace(/^-|-$/g, '') || 'section'}`;
        let id = base;
        let suffix = 2;
        while (used.has(id)) id = `${base}-${suffix++}`;
        used.add(id); headings.set(token, id); outline.push({ id, text, level: heading.depth });
      } else if (token.type === 'list') walk((token as Tokens.List).items);
      else if ('tokens' in token && token.tokens) walk(token.tokens);
    }
  }
  walk(tokens);
  return { tokens, outline, headings };
}
