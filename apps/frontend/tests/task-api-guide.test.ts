import { mount, flushPromises } from '@vue/test-utils';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { buildTaskApiGuide, downloadTaskApiGuide, exampleParameters, taskApiRoot } from '../src/taskApiGuide';
import { validateParameters, parameterKinds } from '../src/parameters';
import { createApi } from '../src/api';
import ApiTokenEditor from '../src/components/ApiTokenEditor.vue';
import ApiAccessPage from '../src/components/ApiAccessPage.vue';
import { task, paged } from './platform-fixtures';
import pythonClient from '../../../docs/user/api-client.py?raw';

const user = { id: task.created_by!, username: 'synthetic', role: 'admin' as const };
const token = { id: 'token-id', name: 'synthetic', prefix: 'NEVER_EXPORT_PREFIX', scopes: ['runs:read', 'runs:execute'], data_scope: 'personal' as const, allowed_task_ids: [task.id], created_by: user.id, created_by_username: user.username, created_at: '2026-12-01T00:00:00Z', expires_at: '2099-12-01T00:00:00Z', revoked_at: null, last_used_at: null };
function api(overrides = {}) { return { ...createApi(vi.fn()), tasks: vi.fn().mockResolvedValue(paged([task])), ...overrides }; }
beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
  vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: vi.fn().mockReturnValue('blob:guide'), revokeObjectURL: vi.fn() }));
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
});
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); document.body.innerHTML = ''; });

it('快照只导出name/kind及安全示范值，完整共享Python源与CLI一致', () => {
  const parameters = parameterKinds.map((kind, index) => ({ name: `parameter_${index}`, kind, value: `PRIVATE_VALUE_${index}` }));
  const configured = { ...task, id: '693f2d58-08bc-4f4c-bb7d-5ce1e8e823e4', name: '真实任务', python: 'PRIVATE_PYTHON', device_name: 'PRIVATE_DEVICE', parameters };
  const doc = buildTaskApiGuide(configured, taskApiRoot('http://console.example:8443', '/platform/'), { execute: true, status: 'draft' });
  expect(validateParameters(exampleParameters(parameters))).toBe('');
  expect(doc).toContain(configured.id); expect(doc).toContain(configured.name);
  expect(doc).toContain('https://console.example:8443/platform/api/open/v1/');
  expect(doc).toContain('整组替换'); expect(doc).toContain('未保存'); expect(doc).toContain('不是锁定');
  expect(doc).toContain(pythonClient.trimEnd()); expect(doc).toContain(`submit --task-id ${configured.id} --request-id`);
  expect(doc).toContain('--parameters-file parameters.json'); expect(doc).toContain('result --run-id');
  expect(doc).not.toMatch(/PRIVATE_|NEVER_EXPORT|csrf|ajapi_/i);
  for (const kind of parameterKinds) expect(doc).toContain(`"kind": "${kind}"`);
});

it('HTTPS根地址保留部署前缀且拒绝站外路径', () => {
  expect(taskApiRoot('https://example.com', '/')).toBe('https://example.com/api/open/v1/');
  expect(taskApiRoot('https://example.com', '/tools/autojobs/')).toBe('https://example.com/tools/autojobs/api/open/v1/');
  expect(() => taskApiRoot('https://example.com', '//other.example/')).toThrow();
});

it('恶意任务名称只出现在自适应围栏代码块内，不能成为Markdown原始HTML', () => {
  const malicious = '<img src=x onerror=alert(1)>```\n</code><script>alert(2)</script>````';
  const doc = buildTaskApiGuide({ ...task, name: malicious }, 'https://example.com/api/open/v1/', { execute: true, status: 'draft' });
  const encodedName = JSON.stringify(malicious);
  expect(doc).toContain(`任务名称（JSON 字符串）：\n\n\`\`\`\`\`json\n${encodedName}\n\`\`\`\`\`\n\n任务 ID：`);
  expect(doc.split(encodedName)).toHaveLength(2);
  expect(doc.split('\n').some(line => line.startsWith('<img') || line.startsWith('</code>') || line.startsWith('<script>'))).toBe(false);
});

it('只读、失效令牌与空参数正确描述，不给只读令牌可执行命令', () => {
  for (const status of ['expired', 'revoked', 'active'] as const) {
    const doc = buildTaskApiGuide(task, 'https://example.com/api/open/v1/', { execute: false, status });
    expect(doc).toContain('仅查询权限'); expect(doc).toContain('不能提交运行');
    expect(doc).not.toContain(`python api-client.py submit --task-id ${task.id}`);
    expect(doc).toContain('[]'); expect(doc).toContain('没有远程文件下载接口');
    if (status !== 'active') expect(doc).toContain(status === 'expired' ? '已过期' : '已撤销');
  }
});

it('下载清理临时元素和URL，点击失败也释放资源', () => {
  vi.useFakeTimers();
  downloadTaskApiGuide(task, { execute: true, status: 'draft' });
  expect(document.querySelector('a')).toBeNull(); expect(URL.createObjectURL).toHaveBeenCalledOnce();
  vi.runAllTimers(); expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:guide');
  vi.mocked(HTMLAnchorElement.prototype.click).mockImplementationOnce(() => { throw new Error('blocked'); });
  expect(() => downloadTaskApiGuide(task, { execute: true, status: 'draft' })).toThrow('blocked');
  expect(document.querySelector('a')).toBeNull(); vi.runAllTimers(); expect(URL.revokeObjectURL).toHaveBeenCalledTimes(2);
});

it('未保存选择可下载，失败有提示；签发后仍可下载且文档不含令牌', async () => {
  const create = vi.fn().mockResolvedValue({ token: 'ajapi_secret', record: token });
  const wrapper = mount(ApiTokenEditor, { props: { api: api({ createApiToken: create }), user } });
  await flushPromises();
  const download = () => wrapper.findAll('button').find(button => button.text() === '下载接入文档')!;
  expect(download().attributes('disabled')).toBeDefined();
  await wrapper.get(`input[value="${task.id}"]`).setValue(true);
  vi.mocked(HTMLAnchorElement.prototype.click).mockImplementationOnce(() => { throw new Error('blocked'); });
  await download().trigger('click'); expect(wrapper.text()).toContain('文档下载失败'); expect(create).not.toHaveBeenCalled();
  await download().trigger('click'); expect(wrapper.text()).toContain('已请求下载');
  await wrapper.get('#api-token-name').setValue('synthetic'); await wrapper.get('form').trigger('submit'); await flushPromises();
  expect(wrapper.find('#api-secret').exists()).toBe(true); expect(download()).toBeDefined();
  await download().trigger('click'); expect(URL.createObjectURL).toHaveBeenCalledTimes(3); wrapper.unmount();
});

it('既有令牌文档独立入口不保存授权，仅展示scope与白名单内的可见任务', async () => {
  const other = { ...task, id: 'not-allowed', name: '不在授权内' };
  const foreign = { ...task, id: 'foreign', name: '他人任务', created_by: 'other' };
  const update = vi.fn();
  const client = api({ apiTokens: vi.fn().mockResolvedValue(paged([{ ...token, scopes: ['runs:read'], revoked_at: '2026-12-02T00:00:00Z', allowed_task_ids: [task.id, foreign.id] }])), tasks: vi.fn().mockResolvedValue(paged([task, other, foreign])), updateApiToken: update });
  const wrapper = mount(ApiAccessPage, { props: { api: client, user } }); await flushPromises();
  await wrapper.findAll('button').find(button => button.text() === '用户文档中心')!.trigger('click'); expect(wrapper.emitted('openDocuments')).toHaveLength(1);
  await wrapper.findAll('button').find(button => button.text() === '下载任务文档')!.trigger('click'); await flushPromises();
  const editor = wrapper.getComponent(ApiTokenEditor);
  expect(editor.find('form').exists()).toBe(false); expect(editor.text()).toContain('已撤销或过期'); expect(editor.text()).toContain('仅查询');
  expect(editor.text()).toContain(task.name); expect(editor.text()).not.toContain(other.name); expect(editor.text()).not.toContain(foreign.name);
  await editor.findAll('button').find(button => button.text() === '下载接入文档')!.trigger('click'); expect(update).not.toHaveBeenCalled(); wrapper.unmount();
});

it('只读文档加载失败可重试，无任务时给出空状态', async () => {
  const tasks = vi.fn().mockRejectedValueOnce(new Error('offline')).mockResolvedValue(paged([]));
  const wrapper = mount(ApiTokenEditor, { props: { api: api({ tasks }), user, token, documentsOnly: true } }); await flushPromises();
  expect(wrapper.findAll('button').some(button => button.text() === '下载接入文档')).toBe(false);
  await wrapper.findAll('button').find(button => button.text() === '重试')!.trigger('click'); await flushPromises();
  expect(wrapper.text()).toContain('暂无当前可见'); expect(tasks).toHaveBeenCalledTimes(2); wrapper.unmount();
});
