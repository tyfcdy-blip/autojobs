import { expect, test, type Page } from '@playwright/test';
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import { LiveFixture } from './fixture';

async function request(page: Page, method: string, path: string, body?: unknown) {
  const session = await (await page.request.get('/api/auth/session')).json();
  const response = await page.request.fetch(`/api${path}`, { method,
    headers: { Origin: 'http://127.0.0.1:5173', 'X-CSRF-Token': session.csrf_token },
    ...(body === undefined ? {} : { data: body }) });
  expect(response.ok(), `${method} ${path}: ${response.status()}`).toBe(true);
  return response.json();
}

test('Cron 配置、总览入口、暂停与删除在真实 API 中闭环', async ({ page }) => {
  const fixture = new LiveFixture();
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.name));
  try {
    const account = await fixture.receive();
    await page.goto('/');
    await page.getByLabel('账号', { exact: true }).fill(account.username);
    await page.getByLabel('密码', { exact: true }).fill(account.password);
    await page.getByRole('button', { name: '登录', exact: true }).click();
    await expect(page.getByRole('button', { name: '退出登录', exact: true })).toBeVisible();
    const code = await request(page, 'POST', '/devices/pairing-codes', { name: 'Cron 验证电脑' });
    const registration = await request(page, 'POST', '/agent/register', { pairing_code: code.code,
      machine: { hostname: 'CRON-E2E', os_version: 'Windows 11', python_version: '3.12.7', agent_version: '0.3.0' } });
    const task = await request(page, 'POST', '/tasks', { name: 'Cron 验证任务', device_id: registration.device_id,
      python: 'C:\\Python312\\python.exe', queue_timeout_seconds: 120, schedule_times: ['08:00'] });
    const session = await (await page.request.get('/api/auth/session')).json();
    const uploaded = await page.request.post(`/api/tasks/${task.id}/versions?filename=main.py`, {
      data: Buffer.from('print("Cron 配置验证，不执行脚本")\n'),
      headers: { Origin: 'http://127.0.0.1:5173', 'X-CSRF-Token': session.csrf_token, 'Content-Type': 'application/octet-stream' },
    });
    expect(uploaded.status()).toBe(201);
    await page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name: /任务管理/ }).click();
    await page.getByRole('button', { name: '编辑定时：Cron 验证任务', exact: true }).click();
    await page.getByLabel('定时方式 · 上海时区', { exact: true }).selectOption('cron');
    await page.getByLabel('Cron 表达式 · 分 时 日 月 周', { exact: true }).fill('0 9 * * 1-5');
    await page.getByLabel('开启后续定时', { exact: true }).check();
    const screenshots = resolve(process.env.AUTOJOBS_E2E_EVIDENCE_DIR || resolve(process.cwd(), '../../docs/delivery/2026-11-28-v1.1/screenshots'));
    await mkdir(screenshots, { recursive: true });
    await page.screenshot({ path: resolve(screenshots, 'cron-editor.png'), fullPage: true });
    await page.getByRole('button', { name: '保存任务', exact: true }).click();
    await expect(page.getByRole('dialog')).toHaveCount(0);
    const saved = await request(page, 'GET', `/tasks/${task.id}`);
    expect(saved).toMatchObject({ schedule_mode: 'cron', schedule_cron: '0 9 * * 1-5', schedule_times: [], schedule_enabled: true });
    expect(saved.next_scheduled_at).toBeTruthy();
    await page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name: /总览/ }).click();
    await page.getByRole('button', { name: '已开启定时 1 个 →', exact: true }).click();
    await expect(page.getByLabel('定时状态', { exact: true })).toHaveValue('enabled');
    const row = page.getByRole('row').filter({ hasText: 'Cron 验证任务' });
    await expect(row).toContainText('Cron：0 9 * * 1-5');
    await row.getByRole('button', { name: '暂停定时：Cron 验证任务', exact: true }).click();
    await expect(page.getByText('暂无匹配的定时任务')).toBeVisible();
    await page.getByLabel('定时状态', { exact: true }).selectOption('paused');
    await row.getByRole('button', { name: '查看任务：Cron 验证任务', exact: true }).click();
    await page.getByRole('button', { name: '删除任务', exact: true }).click();
    await expect(page.getByRole('dialog')).toContainText('历史运行记录与脚本版本会保留');
    await page.getByRole('button', { name: '确认删除任务', exact: true }).click();
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await expect(page.getByText('暂无匹配的定时任务')).toBeVisible();
    expect((await request(page, 'GET', '/tasks')).total).toBe(0);
    expect((await page.request.get(`/api/tasks/${task.id}`)).status()).toBe(404);
    expect(errors).toEqual([]);
  } finally {
    await fixture.close();
  }
});
