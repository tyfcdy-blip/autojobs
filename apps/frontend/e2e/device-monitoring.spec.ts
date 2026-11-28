import { test, expect } from '@playwright/test';
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import { LiveFixture } from './fixture';

test('真实登录、配对、任务占用、断网恢复与撤销闭环', async ({ page }) => {
  test.setTimeout(180_000);
  const fixture = new LiveFixture();
  const runtimeErrors: string[] = [];
  page.on('pageerror', (error) => runtimeErrors.push(error.name));
  const screenshots = resolve(process.cwd(), '../../docs/delivery/2026-11-20-m1a-device-monitoring/screenshots');
  await mkdir(screenshots, { recursive: true });
  try {
    const account = await fixture.receive();
    expect(account.ready).toBe(true);
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.goto('/');
    await expect(page.getByRole('button', { name: '登录', exact: true })).toBeVisible();
    await page.screenshot({ path: resolve(screenshots, 'login.png'), fullPage: true });
    await page.getByLabel('账号', { exact: true }).fill(account.username);
    await page.getByLabel('密码', { exact: true }).fill('incorrect-test-password');
    await page.getByRole('button', { name: '登录', exact: true }).click();
    await expect(page.getByRole('alert')).toContainText('账号或密码不正确');
    await page.getByLabel('密码', { exact: true }).fill(account.password);
    await page.getByRole('button', { name: '登录', exact: true }).click();
    await expect(page.getByRole('heading', { name: '设备总览', exact: true })).toBeVisible();
    await expect(page.getByText('还没有接入的执行电脑')).toBeVisible();

    await page.getByRole('button', { name: '连接电脑', exact: true }).click();
    await page.getByLabel('电脑名称', { exact: true }).fill('联调验证电脑');
    await page.getByRole('button', { name: '生成配对码', exact: true }).click();
    const code = await page.getByLabel('一次性配对码', { exact: true }).innerText();
    expect(/^[A-Za-z0-9_-]{43}$/.test(code)).toBe(true);
    await fixture.command('pair', { code });
    await page.getByRole('button', { name: '完成', exact: true }).click();
    await expect(page.getByLabel('一次性配对码', { exact: true })).toHaveCount(0);
    const device = page.getByRole('row').filter({ has: page.getByText('联调验证电脑', { exact: true }) });
    await expect(device.getByText('离线', { exact: true })).toBeVisible();
    await expect(device.getByText('待确认', { exact: true })).toBeVisible();
    await fixture.command('worker_start');
    await expect.poll(async () => (await fixture.command('status')).cloud.status).toBe('connected');
    await expect(device.getByText('在线', { exact: true })).toBeVisible();
    await expect(device.getByText('空闲', { exact: true })).toBeVisible();
    await page.screenshot({ path: resolve(screenshots, 'overview.png'), fullPage: true,
      mask: [page.locator('.cell-secondary')], maskColor: '#d9e3e5' });

    await fixture.command('submit');
    await expect(device.getByText('忙碌', { exact: true })).toBeVisible();
    await page.getByRole('button', { name: '查看详情：联调验证电脑', exact: true }).click();
    const detail = page.getByRole('region', { name: '联调验证电脑', exact: true });
    await expect(detail.getByText('e2e-isolated-task', { exact: true })).toBeVisible();
    await page.screenshot({ path: resolve(screenshots, 'device-busy.png'), fullPage: true,
      mask: [page.locator('.cell-secondary'), detail.locator('.facts dd').first()], maskColor: '#d9e3e5' });
    await fixture.command('server_stop');
    await expect(page.getByRole('alert').first()).toContainText('中台');
    await expect.poll(async () => (await fixture.command('status')).runs[0]?.state,
      { timeout: 30_000, intervals: [500, 1000] }).toBe('succeeded');
    await fixture.command('server_start');
    await page.getByRole('button', { name: '返回执行电脑', exact: true }).click();
    await expect(device.getByText('空闲', { exact: true })).toBeVisible();
    await expect(page.getByRole('alert')).toHaveCount(0);
    expect((await fixture.command('status')).runs).toHaveLength(1);

    await fixture.command('submit');
    await expect(device.getByText('忙碌', { exact: true })).toBeVisible();
    await fixture.command('worker_stop');
    await expect(device.getByText('离线', { exact: true })).toBeVisible();
    await expect(device.getByText('待确认', { exact: true })).toBeVisible();
    await expect(device.getByText('e2e-isolated-task', { exact: true })).toBeVisible();
    await fixture.command('worker_start');
    await expect(device.getByText('待核实', { exact: true })).toBeVisible();

    await page.getByRole('button', { name: '查看详情：联调验证电脑', exact: true }).click();

    await page.setViewportSize({ width: 390, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await page.screenshot({ path: resolve(screenshots, 'device-mobile.png'), fullPage: true,
      mask: [page.locator('.cell-secondary'), detail.locator('.facts dd').first()], maskColor: '#d9e3e5' });
    await detail.getByRole('button', { name: '撤销连接', exact: true }).click();
    await page.getByRole('button', { name: '确认撤销', exact: true }).click();
    await expect(detail.getByText('已撤销', { exact: true })).toBeVisible();
    await expect.poll(async () => (await fixture.command('status')).cloud.status).toBe('revoked');
    await page.getByRole('button', { name: '返回执行电脑', exact: true }).click();
    await expect(page.getByText('还没有接入的执行电脑')).toBeVisible();
    await page.getByRole('button', { name: '退出登录', exact: true }).click();
    await expect(page.getByRole('button', { name: '登录', exact: true })).toBeVisible();
    await page.reload();
    await expect(page.getByRole('button', { name: '登录', exact: true })).toBeVisible();
    expect(runtimeErrors).toEqual([]);
  } catch (error) {
    const state = await fixture.command('status').catch(() => null);
    const diagnostics = await fixture.command('diagnostics').catch(() => null);
    const description = JSON.stringify({
      workerOnline: state?.worker?.online, cloudStatus: state?.cloud?.status,
      cloudError: state?.cloud?.error_code, workerExit: diagnostics?.worker_exit,
      workerPid: state?.worker?.pid, workerSeenAt: state?.worker?.last_seen_at,
      processes: diagnostics?.processes,
    });
    test.info().annotations.push({ type: '执行端诊断', description });
    process.stderr.write(`执行端故障摘要：${description}\n`);
    throw error;
  } finally {
    await fixture.close();
  }
});
