import { test, expect } from '@playwright/test';
import { readFile } from 'node:fs/promises';
import { session, overview, page as devices } from '../tests/fixtures';
import { task } from '../tests/platform-fixtures';

const base = process.env.VITE_BASE_PATH || '/';
const taskId = '58e93554-64c5-4361-9df2-80a6fc590159';
const configured = { ...task, id: taskId, parameters: [{ name: 'input_file', kind: 'input_file', value: 'D:\\PRIVATE_DEFAULT\\input.xlsx' }] };
const token = { id: 'existing-token', name: '已有调用方', prefix: 'PRIVATE_PREFIX', created_by: session.user.id, created_by_username: session.user.username, data_scope: 'personal', scopes: ['runs:read', 'runs:execute'], allowed_task_ids: [taskId], created_at: '2026-12-03T00:00:00Z', expires_at: '2099-01-01T00:00:00Z', revoked_at: null, last_used_at: null };

for (const role of ['admin', 'member'] as const) test(`${role}从任务列表与详情选择令牌、创建和下载API文档`, async ({ page }) => {
  let authenticated = false, creationCount = 0;
  const secret = 'ajapi_' + 'S'.repeat(43);
  const tokens = [token, { ...token, id: 'readonly', name: '只读调用方', scopes: ['runs:read'] }, { ...token, id: 'revoked', name: '已撤销调用方', revoked_at: '2026-12-03T00:00:00Z' }, { ...token, id: 'unauthorized', name: '未授权调用方', allowed_task_ids: [] }];
  await page.route('**/api/**', async route => {
    const request = route.request(), path = new URL(request.url()).pathname.slice(base.length - 1);
    if (path === '/api/auth/login') authenticated = true;
    if (!authenticated) return route.fulfill({ status: 401, json: {} });
    const pagination = { items: [], total: 0, page: 1, page_size: 10 };
    if (path === '/api/api-tokens' && request.method() === 'POST') {
      const body = request.postDataJSON();
      expect(body.allowed_task_ids).toEqual([taskId]); expect(body.data_scope).toBe('personal');
      creationCount++;
      const record = { ...token, ...body, id: 'created-token' }; tokens.push(record);
      return route.fulfill({ status: 201, json: { token: secret, record } });
    }
    const routes: Record<string, unknown> = {
      '/api/auth/login': { ...session, user: { ...session.user, role } }, '/api/overview': overview,
      '/api/devices': devices, '/api/tasks': { ...pagination, items: [configured], total: 1 },
      [`/api/tasks/${taskId}`]: configured, [`/api/tasks/${taskId}/versions`]: pagination,
      '/api/api-tokens': { ...pagination, items: tokens, total: tokens.length },
      '/api/task-overview': { tasks_total: 1, schedules_enabled: 0, runs_queued: 0, runs_active: 0, runs_succeeded: 0, runs_failed: 0 },
    };
    if (!(path in routes)) throw new Error('Unexpected synthetic API: ' + path);
    return route.fulfill({ json: routes[path] });
  });
  await page.goto(base); await page.getByLabel('账号', { exact: true }).fill(session.user.username); await page.getByLabel('密码', { exact: true }).fill('synthetic-password-only');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  await page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name: /任务管理/ }).click();
  await page.getByRole('button', { name: `下载 API 文档：${configured.name}`, exact: true }).click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await expect(page.locator('option[value="revoked"]')).toBeDisabled(); await expect(page.locator('option[value="unauthorized"]')).toBeDisabled();
  await page.getByLabel('选择已有令牌').selectOption('existing-token');
  const firstDownload = page.waitForEvent('download'); await page.getByRole('button', { name: '下载当前任务文档', exact: true }).click();
  const downloaded = await firstDownload; const contents = await readFile((await downloaded.path())!, 'utf8');
  expect(contents).toContain(taskId); expect(contents).not.toMatch(/PRIVATE_|ajapi_/); expect(creationCount).toBe(0);
  await page.getByRole('button', { name: '创建新令牌', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('仅授权当前任务');
  await page.getByRole('button', { name: '生成令牌', exact: true }).click();
  await expect(page.getByLabel('认证令牌', { exact: true })).toHaveValue(secret); expect(creationCount).toBe(1);
  const createdDownload = page.waitForEvent('download'); await page.getByRole('button', { name: '下载接入文档', exact: true }).click();
  expect(await readFile((await (await createdDownload).path())!, 'utf8')).not.toContain(secret);
  await page.getByRole('button', { name: '已保存，关闭', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: '关闭弹窗' }).click();
  await page.getByRole('button', { name: `查看任务：${configured.name}`, exact: true }).click();
  await page.getByRole('button', { name: 'API 文档', exact: true }).click();
  await page.getByLabel('选择已有令牌').selectOption('readonly');
  await expect(page.getByRole('dialog')).toContainText('仅查询历史，不能触发执行');
  const readonlyDownload = page.waitForEvent('download'); await page.getByRole('button', { name: '下载当前任务文档', exact: true }).click();
  const readonlyText = await readFile((await (await readonlyDownload).path())!, 'utf8');
  expect(readonlyText).toContain('不能提交运行'); expect(readonlyText).not.toContain(`submit --task-id ${taskId}`);
  expect(creationCount).toBe(1);
});
