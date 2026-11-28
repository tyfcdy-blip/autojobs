import { afterEach, describe, expect, it, vi } from 'vitest';
import { validateBasePath } from '../src/basePath';
import { createApi } from '../src/api';
import { response, session } from './fixtures';
import { paged, run, task, version } from './platform-fixtures';

afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

describe('站内部署前缀', () => {
  it('未指定配置时保持根路径', () => {
    expect(validateBasePath(undefined)).toBe('/');
  });
  it.each(['/', '/autojobs/', '/tools/autojobs-v1_2/'])('接受受控站内路径 %s', base => {
    expect(validateBasePath(base)).toBe(base);
  });
  it.each([
    '', 'autojobs/', '/autojobs', '//other.example/', 'https://other.example/',
    '/autojobs//', '/autojobs/../', '/./', '/%2e%2e/', '/autojobs/?x=1',
    '/autojobs/#part', '/auto jobs/', '/autojobs\\/', '/自动化/', '/autojobs/\n',
    `/${'a'.repeat(256)}/`,
  ])('拒绝外部来源、逃逸或含歧义的配置 %s', base => {
    expect(() => validateBasePath(base)).toThrow('VITE_BASE_PATH');
  });
  it.each(['/', '/autojobs/'])('前缀 %s 下的查询、上传及运行仍保持同源和 CSRF', async base => {
    vi.stubEnv('BASE_URL', base);
    const fetch = vi.fn()
      .mockResolvedValueOnce(response(session))
      .mockResolvedValueOnce(response(paged([task])))
      .mockResolvedValueOnce(response(version))
      .mockResolvedValueOnce(response(run));
    vi.stubGlobal('fetch', fetch);
    const api = createApi(vi.fn()), signal = new AbortController().signal;
    const file = new File(['print(1)'], '示例.py');
    await api.session(signal);
    await api.tasks(2, signal, 'enabled');
    await api.upload('task/id', file, signal);
    await api.start('task/id', 'run', 'prefix-run-request', signal);
    expect(fetch.mock.calls.map(call => call[0])).toEqual([
      `${base}api/auth/session`,
      `${base}api/tasks?page=2&page_size=20&schedule=enabled`,
      `${base}api/tasks/task%2Fid/versions?filename=%E7%A4%BA%E4%BE%8B.py`,
      `${base}api/tasks/task%2Fid/runs`,
    ]);
    expect(fetch.mock.calls[2]![1]).toMatchObject({ method: 'POST', body: file,
      credentials: 'same-origin', redirect: 'error', headers: { 'X-CSRF-Token': session.csrf_token } });
    expect(fetch.mock.calls[3]![1]).toMatchObject({ method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': session.csrf_token },
      body: '{"request_id":"prefix-run-request"}' });
  });
  it('非法运行时前缀在发出网络请求前拒绝', () => {
    vi.stubEnv('BASE_URL', '//other.example/');
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    expect(() => createApi(vi.fn())).toThrow('VITE_BASE_PATH');
    expect(fetch).not.toHaveBeenCalled();
  });
});
