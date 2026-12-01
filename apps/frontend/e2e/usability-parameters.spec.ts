import { test, expect, type Page } from '@playwright/test';
import { randomUUID } from 'node:crypto';
import { readFile, mkdir } from 'node:fs/promises';
import { resolve, join } from 'node:path';
import { LiveFixture } from './fixture';

async function api(page: Page, method: string, path: string, body?: unknown) {
  const session = await (await page.request.get('/api/auth/session')).json();
  const response = await page.request.fetch(`/api${path}`, { method,
    headers: { Origin: 'http://127.0.0.1:5173', 'X-CSRF-Token': session.csrf_token },
    ...(body === undefined ? {} : { data: body }) });
  expect(response.ok(), `${method} ${path}: ${response.status()}`).toBe(true);
  return response.json();
}

test('定时入口跨页筛选、详情返回及默认/单轮参数真实执行', async ({ page }) => {
  test.setTimeout(240_000);
  const fixture = new LiveFixture('platform_fixture.py');
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.name));
  const screenshots = resolve(process.env.AUTOJOBS_E2E_EVIDENCE_DIR || resolve(process.cwd(), '../../docs/delivery/2026-11-20-usability-parameters/screenshots'));
  await mkdir(screenshots, { recursive: true });
  try {
    const account = await fixture.receive();
    await page.setViewportSize({ width: 1440, height: 960 });
    await page.goto('/');
    await page.getByLabel('账号', { exact: true }).fill(account.username);
    await page.getByLabel('密码', { exact: true }).fill(account.password);
    await page.getByRole('button', { name: '登录', exact: true }).click();
    await expect(page.getByRole('button', { name: '退出登录', exact: true })).toBeVisible();
    const code = await api(page, 'POST', '/devices/pairing-codes', { name: '参数与导航测试电脑' });
    await fixture.command('pair', { code: code.code });
    await fixture.command('worker_start');
    await expect.poll(async () => (await fixture.command('status')).cloud.status).toBe('connected');
    const runtime = await fixture.command('runtime');
    const deviceId = (await api(page, 'GET', '/devices')).items[0].id;
    const scheduledOutput = join(runtime.parameter_paths.output_dir, '定时默认.csv');
    const manualOutput = join(runtime.parameter_paths.output_dir, '本轮手动.csv');
    const parameters = [
      { name: 'input_dir', kind: 'input_directory', value: runtime.parameter_paths.input_dir },
      { name: 'output_file', kind: 'output_file', value: scheduledOutput },
      { name: 'file_pattern', kind: 'string', value: 'part-*.csv' },
    ];
    const baseline = { name: '指定路径表格合并', device_id: deviceId, python: runtime.python,
      queue_timeout_seconds: 180, timeout_seconds: 30, stop_grace_seconds: 1,
      schedule_times: [], schedule_enabled: false, notify_success: false, parameters };
    // 列表按创建时间升序，先准备一整页无定时任务，让目标任务落在第二页。
    for (let index = 0; index < 21; index++) {
      await api(page, 'POST', '/tasks', { ...baseline, name: `无定时测试任务${index + 1}`, parameters: [] });
    }
    const task = await api(page, 'POST', '/tasks', baseline);
    const session = await (await page.request.get('/api/auth/session')).json();
    const uploaded = await page.request.post(`/api/tasks/${task.id}/versions?filename=parameters.zip`, {
      data: await readFile(runtime.packages['05_parameter_csv_merge']),
      headers: { Origin: 'http://127.0.0.1:5173', 'X-CSRF-Token': session.csrf_token, 'Content-Type': 'application/zip' },
    });
    expect(uploaded.status()).toBe(201);
    const minute = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(new Date(Date.now() + 65_000));
    await api(page, 'PUT', `/tasks/${task.id}`, { ...baseline, schedule_times: [minute], schedule_enabled: true });
    await page.reload();
    await page.getByRole('button', { name: '已开启定时 1 个 →', exact: true }).click();
    await expect(page.getByLabel('定时状态', { exact: true })).toHaveValue('enabled');
    const row = page.getByRole('row').filter({ hasText: baseline.name });
    await expect(row).toContainText(minute);
    await expect(row).toContainText('参数与导航测试电脑');
    await expect(page.getByText('无定时测试任务1', { exact: true })).toHaveCount(0);
    await page.screenshot({ path: resolve(screenshots, 'scheduled-tasks.png'), fullPage: true });
    await row.getByRole('button', { name: `编辑定时：${baseline.name}`, exact: true }).click();
    await expect(page.getByLabel('每天执行时间 · 上海时区', { exact: true })).toHaveValue(minute);
    await page.getByRole('button', { name: '保存任务', exact: true }).click();
    await expect(page.getByRole('dialog')).toHaveCount(0);
    expect((await api(page, 'GET', `/tasks/${task.id}`)).schedule_times).toEqual([minute]);
    await row.getByRole('button', { name: `查看任务：${baseline.name}`, exact: true }).click();
    await expect(page.getByRole('navigation', { name: '任务视图', exact: true })).toHaveCount(0);
    await page.getByRole('button', { name: '编辑默认参数', exact: true }).click();
    await expect(page.getByLabel('参数 1 值', { exact: true })).toHaveValue(runtime.parameter_paths.input_dir);
    const parameterDialog = page.getByRole('dialog', { name: '编辑任务', exact: true });
    await expect.poll(async () => (await parameterDialog.boundingBox())?.width ?? 0).toBeGreaterThan(800);
    expect(await parameterDialog.locator('.table-scroll').evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true);
    await page.screenshot({ path: resolve(screenshots, 'parameter-editor.png'), fullPage: true });
    await page.getByLabel('参数 3 值', { exact: true }).fill('*.csv');
    await page.getByRole('button', { name: '保存任务', exact: true }).click();
    await expect(page.getByRole('dialog')).toHaveCount(0);
    parameters[2]!.value = '*.csv';
    expect((await api(page, 'GET', `/tasks/${task.id}`)).parameters).toEqual(parameters);
    await page.getByRole('button', { name: '立即运行', exact: true }).click();
    await page.getByLabel('参数 2 值', { exact: true }).fill(manualOutput);
    await page.getByRole('button', { name: '确认运行', exact: true }).click();
    await expect(page.getByTestId('run-result')).toContainText('"rows": 4', { timeout: 45_000 });
    expect((await readFile(manualOutput, 'utf8')).split(/\r?\n/).filter(Boolean)).toHaveLength(5);
    await page.getByRole('button', { name: '实际运行参数', exact: true }).click();
    await expect(page.getByText(manualOutput, { exact: true })).toBeVisible();
    await page.screenshot({ path: resolve(screenshots, 'run-parameters.png'), fullPage: true });
    expect((await api(page, 'GET', `/tasks/${task.id}`)).parameters).toEqual(parameters);
    await page.getByRole('button', { name: '返回任务', exact: true }).click();
    await page.getByRole('button', { name: '返回任务列表', exact: true }).click();
    await expect(page.getByLabel('定时状态', { exact: true })).toHaveValue('enabled');
    await page.getByRole('button', { name: '全部任务', exact: true }).click();
    await page.getByRole('button', { name: '下一页', exact: true }).click();
    await page.getByRole('button', { name: `查看任务：${baseline.name}`, exact: true }).click();
    await page.getByRole('button', { name: '返回任务列表', exact: true }).click();
    await expect(page.getByText('第 2 / 2 页', { exact: false })).toBeVisible();
    await expect(page.getByRole('button', { name: `查看任务：${baseline.name}`, exact: true })).toBeVisible();
    await expect.poll(async () => (await api(page, 'GET', `/runs?task_id=${task.id}`)).items.some((run: any) => run.source === 'schedule' && run.state === 'succeeded'), { timeout: 90_000, intervals: [1000] }).toBe(true);
    expect((await readFile(scheduledOutput, 'utf8')).split(/\r?\n/).filter(Boolean)).toHaveLength(5);
    await page.getByRole('button', { name: '定时任务', exact: true }).click();
    await row.getByRole('button', { name: `暂停定时：${baseline.name}`, exact: true }).click();
    await expect(row.getByText('已暂停', { exact: true })).toBeVisible();
    await page.getByLabel('定时状态', { exact: true }).selectOption('enabled');
    await expect(page.getByText('暂无匹配的定时任务')).toBeVisible();
    await page.setViewportSize({ width: 390, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await page.screenshot({ path: resolve(screenshots, 'scheduled-tasks-mobile.png'), fullPage: true });
    // 前置文件失败在中台保留报告，脚本不产生输出。
    const invalid = await api(page, 'POST', `/tasks/${task.id}/runs`, { request_id: randomUUID(), parameters: [
      ...parameters.filter(parameter => parameter.name !== 'input_dir'),
      { name: 'input_dir', kind: 'input_directory', value: join(runtime.parameter_paths.input_dir, '不存在') },
    ] });
    await expect.poll(async () => (await api(page, 'GET', `/runs/${invalid.id}`)).state).toBe('failed');
    const failure = await api(page, 'GET', `/runs/${invalid.id}`);
    expect(failure.error_code).toBe('ENVIRONMENT_NOT_READY');
    expect(failure.result).toBeTruthy();
    expect(errors).toEqual([]);
  } finally {
    await fixture.close();
  }
});
