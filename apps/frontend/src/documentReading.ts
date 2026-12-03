import { documentUrl, type LibraryDocument } from './documentLibrary';

export const documentTabs = [
  { id: 'guides', title: '使用指南', description: '从电脑接入到任务运行' },
  { id: 'api', title: 'API 参考', description: '外部系统调用与结果查询' },
  { id: 'resources', title: '资源与 Skill', description: '开发规范、SDK 与安装包' },
  { id: 'versions', title: '版本记录', description: '新增、修改与兼容事项' },
] as const;
export type DocumentTab = typeof documentTabs[number]['id'];
export function documentTab(entry: LibraryDocument): DocumentTab {
  if (entry.id === 'changes') return 'versions';
  if (entry.category === '系统集成') return 'api';
  if (['skill-guide', 'full-standard', 'sdk', 'skill', 'sha'].includes(entry.id)) return 'resources';
  return 'guides';
}
export function canReadDocument(entry: LibraryDocument): boolean {
  return /\.(?:md|py|txt)$/.test(entry.filename);
}

/** 只读取清单登记的文本，并核对发布摘要，避免把SPA兜底页或旧副本显示成正文。 */
export async function readDocument(entry: LibraryDocument, signal: AbortSignal): Promise<string> {
  const limit = 512 * 1024;
  if (!canReadDocument(entry) || entry.size_bytes > limit) throw new Error('此资源请下载查看');
  const response = await fetch(documentUrl(entry.filename), {
    signal: AbortSignal.any([signal, AbortSignal.timeout(12000)]), redirect: 'error', cache: 'no-store', credentials: 'omit',
  });
  if (!response.ok || !response.body) throw new Error('正文不可用');
  const reader = response.body.getReader();
  const chunks: Uint8Array[] = [];
  let length = 0;
  try {
    while (true) {
      const part = await reader.read();
      if (part.done) break;
      length += part.value.byteLength;
      if (length > limit || length > entry.size_bytes) {
        await reader.cancel(); throw new Error('正文大小不符合发布清单');
      }
      chunks.push(part.value);
    }
  } finally { reader.releaseLock(); }
  if (length !== entry.size_bytes || signal.aborted) throw new Error('正文不完整');
  const bytes = new Uint8Array(length);
  let offset = 0;
  for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
  const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  const digest = Array.from(hash, value => value.toString(16).padStart(2, '0')).join('');
  if (digest !== entry.sha256) throw new Error('正文摘要不一致，请刷新资料');
  return new TextDecoder('utf-8', { fatal: true }).decode(bytes);
}
