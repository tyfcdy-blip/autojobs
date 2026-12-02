import { flushPromises, mount } from '@vue/test-utils';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { ApiError, createApi } from '../src/api';
import { parseApiToken, parseCreatedApiToken } from '../src/apiTokenContracts';
import ApiTokenEditor from '../src/components/ApiTokenEditor.vue';
import ApiAccessPage from '../src/components/ApiAccessPage.vue';
import RunsPage from '../src/components/RunsPage.vue';
import RunDetail from '../src/components/RunDetail.vue';
import { parseRun } from '../src/platformContracts';
import { task, run, paged } from './platform-fixtures';
import { deferred, response, session } from './fixtures';
const token = { id:'api-id', name:'合成调用系统', prefix:'ajapi_fixture', scopes:['runs:read','runs:execute'], data_scope:'personal' as const, allowed_task_ids:[task.id], created_by:task.created_by!, created_by_username:'admin.test', created_at:'2026-12-02T00:00:00Z', expires_at:'2099-12-02T00:00:00Z', revoked_at:null, last_used_at:null };
const secret = `ajapi_${'x'.repeat(43)}`;
const user = { id:task.created_by!, username:'admin.test', role:'admin' as const };
function api(overrides = {}) { return { ...createApi(vi.fn()), tasks:vi.fn().mockResolvedValue(paged([task])), ...overrides }; }
beforeEach(() => { HTMLDialogElement.prototype.showModal = function () { this.open = true; }; HTMLDialogElement.prototype.close = function () { this.open = false; }; });
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); document.body.innerHTML=''; });
it('API令牌响应严格校验且不保存多余秘密', () => {
  expect(parseApiToken({...token, token:secret})).not.toHaveProperty('token');
  expect(parseCreatedApiToken({token:secret,record:token}).token).toBe(secret);
  for (const invalid of [{...token,scopes:['root']},{...token,data_scope:'root'},{...token,allowed_task_ids:null},{...token,expires_at:'bad'}]) expect(() => parseApiToken(invalid)).toThrow();
  expect(() => parseCreatedApiToken({token:'ajm_invalid',record:token})).toThrow();
});
it('API令牌编辑请求沿用CSRF，不发送原令牌', async () => {
  const fetch=vi.fn().mockResolvedValueOnce(response(session)).mockResolvedValueOnce(response(token));vi.stubGlobal('fetch',fetch);
  const client=createApi(vi.fn()), signal=new AbortController().signal;await client.session(signal);
  await client.updateApiToken(token.id,{name:'改名',allowed_task_ids:[],scopes:['runs:read'],data_scope:'personal'},signal);
  const options=fetch.mock.calls[1]![1] as RequestInit;
  expect(options.method).toBe('PUT'); expect(options.headers).toHaveProperty('X-CSRF-Token');expect(options.body).not.toContain('expires_in_days');expect(options.body).not.toContain(secret);
});
it('编辑保留到期日及任务白名单，不生成新秘密', async () => {
  const update=vi.fn().mockResolvedValue({...token,name:'新名称'});const wrapper=mount(ApiTokenEditor,{props:{api:api({updateApiToken:update}),user,token}});await flushPromises();
  await wrapper.get('#api-token-name').setValue('新名称');await wrapper.get('form').trigger('submit');await flushPromises();
  expect(update).toHaveBeenCalledOnce();expect(update.mock.calls[0]![1]).toMatchObject({allowed_task_ids:[task.id],name:'新名称'});expect(update.mock.calls[0]![1]).not.toHaveProperty('expires_in_days');expect(wrapper.emitted('close')).toHaveLength(1);wrapper.unmount();
});
it('完整分页加载任务，个人范围不会暴露其他账号选项，改范围清理选择', async () => {
  const other={...task,id:'other',created_by:'another',name:'其他账号任务'};
  const tasks=vi.fn().mockResolvedValueOnce({items:[task],page:1,page_size:1,total:2}).mockResolvedValueOnce({items:[other],page:2,page_size:1,total:2});
  const wrapper=mount(ApiTokenEditor,{props:{api:api({tasks}),user}});await flushPromises();expect(tasks).toHaveBeenCalledTimes(2);expect(wrapper.text()).not.toContain(other.name);
  await wrapper.get('#api-token-scope').setValue('platform');expect(wrapper.text()).toContain(other.name);await wrapper.get(`input[value="${other.id}"]`).setValue(true);await wrapper.get('#api-token-scope').setValue('personal');expect(wrapper.text()).toContain('已选择0个任务');wrapper.unmount();
});
it('失效授权显示并必须移除，可保存空白名单', async () => {
  const update=vi.fn().mockResolvedValue(token);const wrapper=mount(ApiTokenEditor,{props:{api:api({updateApiToken:update}),user,token:{...token,allowed_task_ids:['missing']}}});await flushPromises();await wrapper.get('form').trigger('submit');expect(update).not.toHaveBeenCalled();
  await wrapper.findAll('button').find(b=>b.text()==='移除')!.trigger('click');await wrapper.get('form').trigger('submit');await flushPromises();expect(update.mock.calls[0]![1].allowed_task_ids).toEqual([]);wrapper.unmount();
});
it('新增令牌只显示一次，权限受普通账号限制，失败保留表单', async () => {
  const create=vi.fn().mockRejectedValueOnce(new ApiError(403,'没有权限')).mockResolvedValueOnce({token:secret,record:token});
  const wrapper=mount(ApiTokenEditor,{props:{api:api({createApiToken:create}),user:{...user,role:'member'}}});await flushPromises();expect(wrapper.findAll('#api-token-scope option')).toHaveLength(1);
  await wrapper.get('#api-token-name').setValue('测试系统');await wrapper.get('form').trigger('submit');await flushPromises();expect(wrapper.text()).toContain('没有权限');await wrapper.get('form').trigger('submit');await flushPromises();expect(wrapper.get('#api-secret').attributes('type')).toBe('password');expect(wrapper.find('form').exists()).toBe(false);expect(wrapper.text()).toContain('仅显示一次');wrapper.unmount();
});
it('重复点击不重发，读取失败阻止签发并可重试', async () => {
  const held=deferred<{token:string;record:typeof token}>();const create=vi.fn().mockReturnValue(held.promise);const tasks=vi.fn().mockRejectedValueOnce(new Error('offline')).mockResolvedValue(paged([task]));
  const wrapper=mount(ApiTokenEditor,{props:{api:api({createApiToken:create,tasks}),user}});await flushPromises();await wrapper.get('#api-token-name').setValue('test');await wrapper.get('form').trigger('submit');expect(create).not.toHaveBeenCalled();await wrapper.findAll('button').find(b=>b.text()==='重试')!.trigger('click');await flushPromises();await wrapper.get('form').trigger('submit');await wrapper.get('form').trigger('submit');expect(create).toHaveBeenCalledOnce();held.resolve({token:secret,record:token});await flushPromises();wrapper.unmount();
});
it('列表支持编辑及撤销确认，失败留窗成功更新', async () => {
  const revoke=vi.fn().mockRejectedValueOnce(new ApiError(503,'暂不可用')).mockResolvedValueOnce({...token,revoked_at:'2026-12-02T01:00:00Z'});
  const wrapper=mount(ApiAccessPage,{props:{api:api({apiTokens:vi.fn().mockResolvedValue(paged([token])),revokeApiToken:revoke}),user}});await flushPromises();expect(wrapper.text()).toContain('API 根地址');await wrapper.findAll('button').find(b=>b.text()==='编辑')!.trigger('click');await flushPromises();expect(wrapper.text()).toContain('编辑 API 令牌');await wrapper.findAll('button').find(b=>b.text()==='取消')!.trigger('click');
  await wrapper.findAll('button').find(b=>b.text()==='撤销')!.trigger('click');await wrapper.findAll('button').find(b=>b.text()==='确认撤销')!.trigger('click');await flushPromises();expect(wrapper.text()).toContain('暂不可用');await wrapper.findAll('button').find(b=>b.text()==='确认撤销')!.trigger('click');await flushPromises();expect(wrapper.text()).toContain('已撤销');wrapper.unmount();
});
it('四种来源兼容旧结果，API详情展示调用方并按来源查询', async () => {
  for (const source of ['manual','schedule','mcp','api']) expect(parseRun({...run,source}).source).toBe(source);
  expect(parseRun(run).api_token_id).toBeNull();expect(()=>parseRun({...run,source:'unknown'})).toThrow();
  const runs=vi.fn().mockResolvedValue(paged([]));const wrapper=mount(RunsPage,{props:{api:api({runs})}});await flushPromises();await wrapper.get('#run-source').setValue('api');await flushPromises();expect(runs.mock.calls.at(-1)![1]).toMatchObject({source:'api'});wrapper.unmount();
  const detail=mount(RunDetail,{props:{runId:run.id,api:api({run:vi.fn().mockResolvedValue({...run,source:'api',api_token_name:'系统A',requested_by_username:'caller',external_request_id:'外部编号'})})}});await flushPromises();expect(detail.text()).toContain('系统A');expect(detail.text()).toContain('外部编号');expect(detail.text()).toContain('API 调用');detail.unmount();
});

it('任务分页数量变化、无进展和超限不允许保存部分授权列表', async () => {
  for (const pages of [
    [{items:[task],page:1,page_size:1,total:2},{items:[task],page:2,page_size:1,total:2}],
    [{items:[task],page:1,page_size:1,total:2},{items:[],page:2,page_size:1,total:1}],
    [{items:[task],page:1,page_size:20,total:10001}],
  ]) {
    const tasks=vi.fn(); for (const page of pages) tasks.mockResolvedValueOnce(page);
    const create=vi.fn(); const wrapper=mount(ApiTokenEditor,{props:{api:api({tasks,createApiToken:create}),user}}); await flushPromises();
    expect(wrapper.text()).toMatch(/变化|进展|上限/); await wrapper.get('#api-token-name').setValue('test');await wrapper.get('form').trigger('submit');expect(create).not.toHaveBeenCalled();wrapper.unmount();
  }
});

it('单个令牌拒绝超过500个授权，避免提交越界', async () => {
 const tasks=Array.from({length:501},(_,index)=>({...task,id:`task-${index}`}));
 const update=vi.fn();const wrapper=mount(ApiTokenEditor,{props:{api:api({tasks:vi.fn().mockImplementation((page:number)=>Promise.resolve({items:tasks.slice((page-1)*20,page*20),page,page_size:20,total:501})),updateApiToken:update}),user,token:{...token,allowed_task_ids:tasks.map(t=>t.id)}}});
 await flushPromises();await wrapper.get('form').trigger('submit');expect(update).not.toHaveBeenCalled();expect(wrapper.text()).toContain('最多授权500');wrapper.unmount();
});
