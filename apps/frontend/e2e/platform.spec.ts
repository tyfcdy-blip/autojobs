import { test, expect, type Page } from '@playwright/test';
import { mkdir, readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { randomUUID } from 'node:crypto';
import { LiveFixture } from './fixture';

async function api(page: Page, method: string, path: string, body?: unknown) {
  const session = await page.request.get('/api/auth/session');
  expect(session.status()).toBe(200);
  const response = await page.request.fetch(`/api${path}`, {
    method, headers: { Origin: 'http://127.0.0.1:5173', 'X-CSRF-Token': (await session.json()).csrf_token },
    ...(body === undefined ? {} : { data: body }),
  });
  expect(response.ok(), `${method} ${path}: HTTP ${response.status()}`).toBe(true);
  return response.json();
}

async function upload(page: Page, taskId: string, packagePath: string) {
  const session = await (await page.request.get('/api/auth/session')).json();
  const response = await page.request.post(`/api/tasks/${taskId}/versions?filename=fixture.zip`, {
    data: await readFile(packagePath), headers: { Origin: 'http://127.0.0.1:5173',
      'X-CSRF-Token': session.csrf_token, 'Content-Type': 'application/zip' },
  });
  expect(response.status()).toBe(201);
}

test('完整Win11试点：上传、环境、成功失败、队列、停止、超时、定时和通知记录', async ({ page }) => {
  test.setTimeout(360_000);
  const fixture = new LiveFixture('platform_fixture.py');
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.name));
  const screenshots = resolve(process.env.AUTOJOBS_E2E_EVIDENCE_DIR || resolve(process.cwd(), '../../docs/delivery/2026-11-20-platform-completion/screenshots'));
  await mkdir(screenshots, { recursive: true });
  try {
    const account = await fixture.receive();
    await page.goto('/');
    await page.getByLabel('账号', { exact: true }).fill(account.username);
    await page.getByLabel('密码', { exact: true }).fill(account.password);
    await page.getByRole('button', { name: '登录', exact: true }).click();
    await page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name: '执行电脑', exact: true }).click();
    await page.getByRole('button', { name: '连接电脑', exact: true }).click();
    await page.getByLabel('电脑名称', { exact: true }).fill('Win11完整试点电脑');
    await page.getByRole('button', { name: '生成配对码', exact: true }).click();
    const code = await page.getByLabel('一次性配对码', { exact: true }).innerText();
    await fixture.command('pair', { code });
    await page.getByRole('button', { name: '完成', exact: true }).click();
    await fixture.command('worker_start');
    await expect.poll(async () => (await fixture.command('status')).cloud.status).toBe('connected');
    const runtime = await fixture.command('runtime');
    expect(runtime.control_exit).toBeNull();
    const devices = await api(page, 'GET', '/devices');
    const deviceId = devices.items[0].id;
    await page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name: '任务管理', exact: true }).click();
    await page.getByRole('button', { name: '新建任务', exact: true }).click();
    await page.getByLabel('任务名称', { exact: true }).fill('试点表格汇总');
    await page.getByLabel('执行电脑', { exact: true }).selectOption(deviceId);
    await page.getByLabel('Python 解释器完整路径', { exact: true }).fill(runtime.python);
    await page.getByLabel('最长排队（分钟）', { exact: true }).fill('3');
    await page.getByRole('button', { name: '保存任务', exact: true }).click();
    await page.getByLabel('脚本文件', { exact: true }).setInputFiles(runtime.packages.summary);
    await page.getByRole('button', { name: '上传版本', exact: true }).click();
    await expect(page.getByText('当前版本', { exact: true }).last()).toBeVisible();
    await page.getByRole('button', { name: '立即运行', exact: true }).click();
    await expect(page.getByTestId('run-result')).toContainText('"quantity": 10', { timeout: 40_000 });
    await page.getByRole('button', { name: '执行日志', exact: true }).click();
    await expect(page.locator('.log-output')).toContainText('数量合计 10');
    await page.screenshot({ path: resolve(screenshots, 'task-success.png'), fullPage: true });
    const tasks = await api(page, 'GET', '/tasks');
    const summaryTask = tasks.items[0];
    const baseline = { name: '试点任务', device_id: deviceId, python: runtime.python,
      queue_timeout_seconds: 180, timeout_seconds: 60, stop_grace_seconds: 1,
      notify_success: false, schedule_times: [], schedule_enabled: false };
    const makeTask = async (name: string, packagePath: string, overrides: Record<string, unknown> = {}) => {
      const configuration = { ...baseline, ...overrides, name };
      const task = await api(page, 'POST', '/tasks', { ...configuration, schedule_enabled: false });
      await upload(page, task.id, packagePath);
      if (configuration.schedule_enabled) await api(page, 'PUT', `/tasks/${task.id}`, configuration);
      return task;
    };
    const start = (taskId: string, operation = 'runs', requestId = randomUUID()) =>
      api(page, 'POST', `/tasks/${taskId}/${operation}`, { request_id: requestId });
    const waitState = async (runId: string, expected: string, timeout = 50_000) => {
      await expect.poll(async () => (await api(page, 'GET', `/runs/${runId}`)).state,
        { timeout, intervals: [500, 1000] }).toBe(expected);
      return api(page, 'GET', `/runs/${runId}`);
    };

    // 同一个手动请求重复提交，只创建一次运行。
    const requestId = randomUUID();
    const once = await start(summaryTask.id, 'runs', requestId);
    const duplicate = await start(summaryTask.id, 'runs', requestId);
    expect(duplicate.id).toBe(once.id);
    await waitState(once.id, 'succeeded');
    expect((await api(page, 'GET', '/notifications')).items).toHaveLength(0);

    // 真正创建隔离环境，然后用该版本环境再次运行。
    await page.getByRole('button', { name: '返回任务', exact: true }).click();
    await page.getByRole('button', { name: '准备独立环境', exact: true }).click();
    await page.getByRole('button', { name: '确认准备', exact: true }).click();
    await expect(page.locator('.detail-status')).toContainText('环境准备');
    await expect(page.locator('.detail-status').getByText('成功', { exact: true })).toBeVisible({ timeout: 60_000 });
    const prepared = await api(page, 'GET', `/tasks/${summaryTask.id}`);
    expect(prepared.environment).not.toBeNull();
    const preparedRun = await waitState((await start(summaryTask.id)).id, 'succeeded');
    expect(preparedRun.result.result.python.toLowerCase()).toBe(prepared.environment.prepared_python.toLowerCase());
    const checkedRun = await waitState((await start(summaryTask.id, 'environment/check')).id, 'succeeded');
    expect(JSON.stringify(checkedRun.result)).toContain('"ready":true');

    // 使用真实每日计划，日期与时间由上海时区计算，稍后的控制测试同时进行。
    const nextMinute = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(new Date(Date.now() + 65_000));
    const scheduled = await makeTask('试点每日计划', runtime.packages.summary, { schedule_times: [nextMinute], schedule_enabled: true });
    const failedTask = await makeTask('试点业务失败', runtime.packages.failure);
    const failedRun = await start(failedTask.id);
    const failure = await waitState(failedRun.id, 'failed');
    expect(JSON.stringify(failure.result)).toContain('字段校验');
    await expect.poll(async () => (await api(page, 'GET', '/notifications')).items.some((n: any) => n.run_id === failedRun.id)).toBe(true);

    const longTask = await makeTask('试点串行停止', runtime.packages.long_running);
    const active = await start(longTask.id);
    await waitState(active.id, 'running');
    const queued = await start(summaryTask.id);
    expect((await api(page, 'GET', `/runs/${queued.id}`)).state).toBe('queued');
    await api(page, 'POST', `/runs/${queued.id}/cancel`, {});
    await waitState(queued.id, 'cancelled');
    const shortQueue = await makeTask('试点排队超时', runtime.packages.summary, { queue_timeout_seconds: 1 });
    const expired = await start(shortQueue.id);
    await waitState(expired.id, 'queue_expired');
    await api(page, 'POST', `/runs/${active.id}/stop`, {});
    await waitState(active.id, 'stopped');
    const shortRun = await makeTask('试点运行超时', runtime.packages.long_running, { timeout_seconds: 2 });
    await waitState((await start(shortRun.id)).id, 'timed_out');

    await expect.poll(async () => (await api(page, 'GET', `/runs?task_id=${scheduled.id}`)).items.some((r: any) => r.source === 'schedule' && r.state === 'succeeded'),
      { timeout: 90_000, intervals: [1000] }).toBe(true);
    await api(page, 'PUT', `/tasks/${scheduled.id}`, { ...baseline, name: scheduled.name, schedule_times: [nextMinute], schedule_enabled: false });
    expect((await api(page, 'GET', `/tasks/${scheduled.id}`)).next_scheduled_at).toBeNull();

    await page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name: '运行记录', exact: true }).click();
    await expect(page.getByRole('heading', { name: '运行记录', exact: true })).toBeVisible();
    await page.screenshot({ path: resolve(screenshots, 'runs.png'), fullPage: true });
    await page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name: '通知中心', exact: true }).click();
    await expect(page.getByRole('heading', { name: '通知中心', exact: true })).toBeVisible();
    await page.screenshot({ path: resolve(screenshots, 'notifications.png'), fullPage: true });
    await page.setViewportSize({ width: 390, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await page.screenshot({ path: resolve(screenshots, 'notifications-mobile.png'), fullPage: true });
    expect(errors).toEqual([]);
  } finally {
    await fixture.close();
  }
});

test('真实故障恢复：中台中断结果补传、控制进程重启、worker强停不重跑', async ({ page }) => {
  test.setTimeout(180_000);
  const fixture = new LiveFixture('platform_fixture.py');
  try {
    const account = await fixture.receive();
    await page.goto('/');
    await page.getByLabel('账号', { exact: true }).fill(account.username);
    await page.getByLabel('密码', { exact: true }).fill(account.password);
    await page.getByRole('button', { name: '登录', exact: true }).click();
    await expect(page.getByRole('button', { name: '退出登录', exact: true })).toBeVisible();
    const pairing = await api(page, 'POST', '/devices/pairing-codes', { name: 'Win11故障恢复电脑' });
    await fixture.command('pair', { code: pairing.code });
    await fixture.command('worker_start');
    await expect.poll(async () => (await fixture.command('status')).cloud.status).toBe('connected');
    const runtime = await fixture.command('runtime');
    const devices = await api(page, 'GET', '/devices');
    const task = await api(page, 'POST', '/tasks', { name: '断线补传验证', device_id: devices.items[0].id,
      python: runtime.python, queue_timeout_seconds: 90, timeout_seconds: 30, stop_grace_seconds: 1,
      notify_success: false, schedule_times: [], schedule_enabled: false });
    await upload(page, task.id, runtime.packages.delayed);
    const run = await api(page, 'POST', `/tasks/${task.id}/runs`, { request_id: randomUUID() });
    await expect.poll(async () => (await api(page, 'GET', `/runs/${run.id}`)).state).toBe('running');
    await fixture.command('server_stop');
    await expect.poll(async () => (await fixture.command('status')).runs.find((r: any) => r.run_id === run.id)?.state,
      { timeout: 30_000, intervals: [500] }).toBe('succeeded');
    await fixture.command('server_start');
    await expect.poll(async () => (await api(page, 'GET', `/runs/${run.id}`)).state, { timeout: 30_000 }).toBe('succeeded');
    expect((await api(page, 'GET', `/runs?task_id=${task.id}`)).total).toBe(1);
    await fixture.command('control_stop');
    await fixture.command('control_start');
    expect((await fixture.command('runtime')).control_exit).toBeNull();
    await upload(page, task.id, runtime.packages.long_running);
    const crashRun = await api(page, 'POST', `/tasks/${task.id}/runs`, { request_id: randomUUID() });
    await expect.poll(async () => (await api(page, 'GET', `/runs/${crashRun.id}`)).state).toBe('running');
    await fixture.command('worker_stop');
    await expect.poll(async () => (await api(page, 'GET', `/runs/${crashRun.id}`)).state).toBe('reconciling');
    await fixture.command('worker_start');
    await expect.poll(async () => (await fixture.command('status')).cloud.status).toBe('connected');
    expect((await api(page, 'GET', `/runs/${crashRun.id}`)).state).toBe('reconciling');
    const localRuns = (await fixture.command('status')).runs.filter((r: any) => r.run_id === crashRun.id);
    expect(localRuns).toHaveLength(1);
    expect(localRuns[0].state).toBe('reconciling');
    const queued = await api(page, 'POST', `/tasks/${task.id}/runs`, { request_id: randomUUID() });
    // 保留未核实占用；后续任务不能因为重新在线而获得运行权限。
    const observeUntil = Date.now() + 8000;
    await expect.poll(async () => {
      expect((await api(page, 'GET', `/runs/${queued.id}`)).state).toBe('queued');
      expect((await fixture.command('status')).runs.some((r: any) => r.run_id === queued.id)).toBe(false);
      return Date.now() >= observeUntil;
    }, { timeout: 12_000, intervals: [1000] }).toBe(true);
    await api(page, 'POST', `/runs/${queued.id}/cancel`, {});
  } finally {
    await fixture.close();
  }
});
