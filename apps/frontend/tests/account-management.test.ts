import { flushPromises, mount } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createApi, ApiError, type Api } from '../src/api';
import { parseAccount, type Account } from '../src/accountContracts';
import { parseSession } from '../src/contracts';
import AccountEditor from '../src/components/AccountEditor.vue';
import AccountsPage from '../src/components/AccountsPage.vue';
import PasswordResetDialog from '../src/components/PasswordResetDialog.vue';
import { deferred, response, session } from './fixtures';
import { paged } from './platform-fixtures';

const account: Account = { id: 'member-test', username: 'member.test', role: 'member', is_active: true, created_at: '2026-12-01T00:00:00Z' };
const password = 'isolated-test-password';
beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
});
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); document.body.innerHTML = ''; });

describe('账号边界与接口', () => {
  it('接受成员会话，账号响应只保留公开字段', () => {
    expect(parseSession({ ...session, user: { ...session.user, role: 'member' } }).user.role).toBe('member');
    expect(() => parseSession({ ...session, user: { ...session.user, role: 'owner' } })).toThrow();
    expect(parseAccount({ ...account, password, password_hash: 'secret' })).toEqual(account);
  });
  it.each([{ role: 'owner' }, { is_active: 'false' }, { created_at: 'bad' }, { username: '' }, { id: null }])('拒绝畸形账号响应 %j', change => {
    expect(() => parseAccount({ ...account, ...change })).toThrow();
  });
  it('账号写操作沿用登录CSRF，不将密码写入存储', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response(session)).mockResolvedValueOnce(response(account))
      .mockResolvedValueOnce(response({ ...account, is_active: false })).mockResolvedValueOnce(response(null, 204));
    vi.stubGlobal('fetch', fetch); const storage = vi.spyOn(Storage.prototype, 'setItem');
    const api = createApi(vi.fn()), signal = new AbortController().signal;
    await api.session(signal);
    await api.createAccount({ username: account.username, password, role: 'member' }, signal);
    await api.updateAccount(account.id, { role: 'member', is_active: false }, signal);
    await api.resetAccountPassword(account.id, password, signal);
    expect(fetch.mock.calls[1]![0]).toBe('/api/accounts');
    expect(fetch.mock.calls[2]![1]).toMatchObject({ method: 'PUT', headers: { 'X-CSRF-Token': session.csrf_token } });
    expect(fetch.mock.calls[3]![0]).toBe('/api/accounts/member-test/reset-password');
    expect(storage).not.toHaveBeenCalled();
  });
  it('错误只映射固定码，服务器敏感原文不进入提示', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({ error: { code: 'ACCOUNT_EXISTS', message: password } }, 409)));
    const api = createApi(vi.fn());
    await expect(api.createAccount({ username: account.username, password, role: 'member' }, new AbortController().signal)).rejects.toThrow('账号已存在');
  });
});

describe('账号创建、权限和密码', () => {
  it('新建默认普通成员，校验格式和确认密码，提交防重复且成功清除密码', async () => {
    const result = deferred<Account>(), createAccount = vi.fn(() => result.promise);
    const wrapper = mount(AccountEditor, { props: { api: { createAccount } as unknown as Api, currentUserId: 'admin-test' } });
    expect((wrapper.get('#account-role').element as HTMLSelectElement).value).toBe('member');
    await wrapper.get('#account-username').setValue('INVALID'); await wrapper.get('form').trigger('submit');
    expect(createAccount).not.toHaveBeenCalled(); expect(wrapper.text()).toContain('以小写字母开头');
    await wrapper.get('#account-username').setValue(account.username);
    await wrapper.get('#account-password').setValue(password); await wrapper.get('#account-password-confirmation').setValue('different');
    await wrapper.get('form').trigger('submit'); expect(wrapper.text()).toContain('两次密码不一致');
    await wrapper.get('#account-password-confirmation').setValue(password);
    await wrapper.get('form').trigger('submit'); await wrapper.get('form').trigger('submit');
    expect(createAccount).toHaveBeenCalledTimes(1); expect(wrapper.get('#account-password').attributes('type')).toBe('password');
    result.resolve(account); await flushPromises();
    expect(wrapper.emitted('saved')![0]).toEqual([account]);
    expect((wrapper.get('#account-password').element as HTMLInputElement).value).toBe(''); wrapper.unmount();
  });
  it('自己的角色/状态不可修改，篡改表单仍被本地拦截', async () => {
    const self = { ...account, role: 'admin' as const }, updateAccount = vi.fn();
    const wrapper = mount(AccountEditor, { props: { api: { updateAccount } as unknown as Api, account: self, currentUserId: self.id } });
    expect(wrapper.get('#account-role').attributes('disabled')).toBeDefined();
    expect(wrapper.get('#account-active').attributes('disabled')).toBeDefined();
    (wrapper.get('#account-active').element as HTMLSelectElement).disabled = false;
    await wrapper.get('#account-active').setValue('false'); await wrapper.get('form').trigger('submit');
    expect(updateAccount).not.toHaveBeenCalled(); wrapper.unmount();
  });
  it('编辑他人角色/状态明确提示凭据失效，失败保留表单供重试', async () => {
    const updateAccount = vi.fn().mockRejectedValue(new ApiError(409, '至少保留一个管理员'));
    const wrapper = mount(AccountEditor, { props: { api: { updateAccount } as unknown as Api, account, currentUserId: 'admin-test' } });
    expect(wrapper.text()).toContain('重新生成令牌');
    await wrapper.get('#account-role').setValue('admin'); await wrapper.get('#account-active').setValue('false');
    await wrapper.get('form').trigger('submit'); await flushPromises();
    expect(updateAccount).toHaveBeenCalledWith(account.id, { role: 'admin', is_active: false }, expect.any(AbortSignal));
    expect(wrapper.text()).toContain('至少保留一个管理员'); expect(wrapper.emitted('saved')).toBeUndefined(); wrapper.unmount();
  });
  it('密码重置需明确提交、长度及二次输入，成功不保留秘密', async () => {
    const resetAccountPassword = vi.fn().mockResolvedValue(undefined);
    const wrapper = mount(PasswordResetDialog, { props: { api: { resetAccountPassword } as unknown as Api, account } });
    expect(resetAccountPassword).not.toHaveBeenCalled(); expect(wrapper.text()).toContain('访问令牌都会失效');
    await wrapper.get('#reset-password').setValue('short'); await wrapper.get('form').trigger('submit');
    expect(wrapper.text()).toContain('12–128');
    await wrapper.get('#reset-password').setValue(password); await wrapper.get('#reset-password-confirmation').setValue(password);
    await wrapper.get('form').trigger('submit'); await flushPromises();
    expect(resetAccountPassword).toHaveBeenCalledWith(account.id, password, expect.any(AbortSignal));
    expect(wrapper.emitted('saved')).toHaveLength(1);
    expect((wrapper.get('#reset-password').element as HTMLInputElement).value).toBe(''); wrapper.unmount();
  });
  it('卸载取消请求，迟到的成功不回写已离开的页面', async () => {
    const result = deferred<void>(); let submittedSignal: AbortSignal | undefined;
    const resetAccountPassword = vi.fn((_id: string, _password: string, signal: AbortSignal) => { submittedSignal = signal; return result.promise; });
    const wrapper = mount(PasswordResetDialog, { props: { api: { resetAccountPassword } as unknown as Api, account } });
    await wrapper.get('#reset-password').setValue(password); await wrapper.get('#reset-password-confirmation').setValue(password);
    await wrapper.get('form').trigger('submit'); wrapper.unmount();
    expect(submittedSignal?.aborted).toBe(true); result.resolve(); await flushPromises(); expect(wrapper.emitted('saved')).toBeUndefined();
  });
  it('列表覆盖加载、空、正常、错误，当前账号编辑禁用', async () => {
    const result = deferred<ReturnType<typeof paged<Account>>>(), accounts = vi.fn(() => result.promise);
    const wrapper = mount(AccountsPage, { props: { api: { accounts } as unknown as Api, currentUserId: account.id } });
    expect(wrapper.text()).toContain('正在读取账号'); result.resolve(paged([])); await flushPromises(); expect(wrapper.text()).toContain('暂无账号');
    accounts.mockResolvedValue(paged([account])); await wrapper.findAll('button').find(b => b.text() === '刷新')!.trigger('click'); await flushPromises();
    expect(wrapper.text()).toContain(account.username); expect(wrapper.findAll('button').find(b => b.text() === '编辑权限')!.attributes('disabled')).toBeDefined();
    accounts.mockRejectedValue(new ApiError(403, '当前账号没有权限')); await wrapper.findAll('button').find(b => b.text() === '刷新')!.trigger('click'); await flushPromises();
    expect(wrapper.text()).toContain('当前账号没有权限'); wrapper.unmount();
  });
});
