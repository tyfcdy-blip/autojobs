import { validateBasePath } from './basePath';

export interface LibraryDocument {
  id: string; title: string; category: string; description: string;
  filename: string; size_bytes: number; sha256: string;
}
export interface DocumentLibrary { version: string; items: LibraryDocument[] }

export function documentUrl(filename: string): string {
  if (!/^[A-Za-z0-9][A-Za-z0-9._-]*\.(?:md|py|txt|zip|json)$/.test(filename)) throw new Error('文档文件名无效');
  return validateBasePath(import.meta.env.BASE_URL) + 'documents/' + filename;
}

export function parseDocumentLibrary(value: unknown): DocumentLibrary {
  const library = value as Partial<DocumentLibrary> | null;
  if (!library || typeof library.version !== 'string' || !/^\d+\.\d+\.\d+$/.test(library.version)
    || !Array.isArray(library.items) || library.items.length > 50) throw new Error('文档目录格式异常');
  const names = new Set<string>(), identifiers = new Set<string>();
  for (const entry of library.items) {
    if (!entry || !['id', 'title', 'category', 'description', 'filename', 'sha256'].every(key =>
      typeof entry[key as keyof LibraryDocument] === 'string' && (entry[key as keyof LibraryDocument] as string).length > 0
      && (entry[key as keyof LibraryDocument] as string).length <= 300)
      || !Number.isSafeInteger(entry.size_bytes) || entry.size_bytes < 1 || entry.size_bytes > 5 * 1024 * 1024
      || !/^[a-f0-9]{64}$/.test(entry.sha256) || names.has(entry.filename) || identifiers.has(entry.id)) {
      throw new Error('文档条目格式异常');
    }
    documentUrl(entry.filename);
    names.add(entry.filename); identifiers.add(entry.id);
  }
  return library as DocumentLibrary;
}
