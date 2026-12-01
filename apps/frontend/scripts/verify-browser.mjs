import { chromium } from '@playwright/test';
import { createServer } from 'node:http';
import { readFile, mkdir, writeFile } from 'node:fs/promises';
import { dirname, extname, join, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

// 此脚本仅在验证时替代 HTTP 边界，不在业务构建中导入。
const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const assets = join(root, 'dist');
const output = join(root, 'verification');
await mkdir(output, { recursive: true });
const server = createServer(async (request, response) => {
  const pathname = new URL(request.url || '/', 'http://127.0.0.1').pathname;
  const filename = resolve(assets, `.${pathname === '/' ? '/index.html' : pathname}`);
  if (!filename.startsWith(assets + sep)) { response.writeHead(404).end(); return; }
  try {
    const content = await readFile(filename);
    response.setHeader('Content-Type', { '.html': 'text/html', '.js': 'application/javascript', '.css': 'text/css' }[extname(filename)] || 'application/octet-stream');
    response.end(content);
  } catch { response.writeHead(404).end(); }
});
await new Promise(resolveReady => server.listen(0, '127.0.0.1', resolveReady));
const origin = `http://127.0.0.1:${server.address().port}`;
const session = { user: { id: 'visual-admin', username: 'visual.test', role: 'admin' }, csrf_token: 'visual-test-only' };
const device = {
  id: 'visual-device', name: '浏览器测试电脑', created_at: '2026-11-20T00:00:00Z', last_seen_at: '2026-11-20T01:00:00Z', revoked_at: null,
  online: true, worker_online: true, availability: 'busy',
  machine: { hostname: 'VISUAL-WIN10', os_version: 'Windows 10', python_version: '3.12.8', agent_version: '0.1.0' },
  last_active_run: { run_id: 'visual-run', task_id: '测试：表格整理', state: 'running' }, last_sequence: 5,
};
const results = [];
const version = { id: 'visual-version', task_id: 'visual-task', filename: 'table_summary.py', sha256: 'b'.repeat(64), size_bytes: 1024, manifest: { entrypoint: 'table_summary.py', requirements: [] }, created_at: '2026-11-20T01:00:00Z' };
const task = { created_by: 'visual-admin', created_by_username: 'visual.test', id: 'visual-task', device_name: device.name, name: '测试：每日表格整理', device_id: device.id, python: 'C:\\Python312\\python.exe', queue_timeout_seconds: 1800, timeout_seconds: 86400, stop_grace_seconds: 10, notify_success: false, schedule_times: ['09:00','16:00'], schedule_enabled: false, created_at: '2026-11-20T01:00:00Z', updated_at: '2026-11-20T01:00:00Z', current_version: version, environment: null, next_scheduled_at: null };
const run = { id: 'visual-run', task_id: task.id, task_name: task.name, device_id: device.id, version_id: version.id, operation: 'run', state: 'failed', source: 'manual', requested_at: '2026-11-20T01:00:00Z', scheduled_for: null, queue_deadline_at: '2026-11-20T01:30:00Z', started_at: '2026-11-20T01:00:05Z', finished_at: '2026-11-20T01:01:00Z', stop_requested: false, message: '合成测试：固定文件不存在', error_code: 'FILE_MISSING', result: { missing_file: 'example.xlsx' }, logs: '[合成测试] 环境检查未通过，业务脚本未启动。' };
const paged = items => ({ items, total: items.length, page: 1, page_size: 20 });
let browser;
try {
  browser = await chromium.launch({ channel: 'msedge', headless: true });
  for (const [scenario, width, height] of [['desktop', 1440, 1000], ['narrow', 390, 844]]) {
    const page = await browser.newPage({ viewport: { width, height } });
    const problems = [], expectedAuthMessages = [];
    let authenticated = false;
    page.on('pageerror', error => problems.push(String(error)));
    page.on('console', message => {
      if (!['error', 'warning'].includes(message.type())) return;
      if (message.location().url?.endsWith('/api/auth/session') && message.text().includes('status of 401')) expectedAuthMessages.push(message.text());
      else problems.push(message.text());
    });
    await page.route('**/api/**', async route => {
      const path = route.request().url().split('/api')[1];
      let status = 200, body;
      if (path === '/auth/session') { status = authenticated ? 200 : 401; body = authenticated ? session : { error: { code: 'UNAUTHORIZED', message: '未登录' } }; }
      else if (path === '/auth/login') { authenticated = true; body = session; }
      else if (path === '/overview') body = { devices_total: 1, devices_online: 1, devices_offline: 0, devices_busy: 1, devices_needs_attention: 0 };
      else if (path === '/task-overview') body = { tasks_total: 1, schedules_enabled: 0, runs_queued: 0, runs_active: 0, runs_succeeded: 0, runs_failed: 1 };
      else if (path.startsWith('/tasks?page=')) body = paged([task]);
      else if (path.startsWith('/tasks/visual-task/versions?')) body = paged([version]);
      else if (path === '/tasks/visual-task') body = task;
      else if (path.startsWith('/runs?page=')) body = paged([run]);
      else if (path === '/runs/visual-run') body = run;
      else if (path === '/notifications/channels') body = { items: [{ id: 'visual-channel', name: '合成测试机器人', enabled: true, webhook_configured: true, secret_configured: true, created_at: '2026-11-20T01:00:00Z' }] };
      else if (path.startsWith('/notifications?')) body = paged([{ id: 'visual-delivery', channel_id: 'visual-channel', run_id: run.id, kind: 'failed', state: 'failed', attempts: 3, message: '合成测试：每日表格整理失败，请查看运行记录。', last_error: '合成测试：远端返回错误', created_at: '2026-11-20T01:01:00Z', sent_at: null, next_attempt_at: null }]);
      else if (path.startsWith('/devices?page=')) body = { items: [device], total: 1, page: 1, page_size: 20, heartbeat_interval_seconds: 15, offline_after_seconds: 60 };
      else if (path === '/devices/visual-device') body = device;
      else if (path === '/devices/pairing-codes') { status = 201; body = { code: 'visual-test-code-not-a-real-secret', expires_at: new Date(Date.now() + 600000).toISOString(), device_name: '浏览器测试电脑' }; }
      else throw new Error(`未预期接口：${path}`);
      await route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
    });
    await page.goto(origin, { waitUntil: 'networkidle' });
    await page.getByLabel('账号', { exact: true }).fill('visual.test');
    await page.getByLabel('密码', { exact: true }).fill('visual-test-password');
    if (!await page.locator('#username').evaluate(element => element.checkValidity())) throw new Error('浏览器用户名格式校验失败');
    if (scenario === 'desktop') await page.screenshot({ path: join(output, 'login.png'), fullPage: true, mask: [page.locator('#password')] });
    await page.getByRole('button', { name: '登录', exact: true }).click();
    await page.getByText('浏览器测试电脑', { exact: true }).waitFor();
    await page.screenshot({ path: join(output, `${scenario}-overview.png`), fullPage: true });
    await page.getByRole('button', { name: '查看详情：浏览器测试电脑', exact: true }).click();
    await page.getByRole('heading', { name: '电脑与环境', exact: true }).waitFor();
    const overflowing = await page.evaluate(() => [...document.querySelectorAll('body *')].filter(element => element.getBoundingClientRect().right > innerWidth + 1 && !element.closest('.table-scroll')).map(element => ({ tag: element.tagName, className: element.className, right: element.getBoundingClientRect().right })));
    await page.screenshot({ path: join(output, `${scenario}-detail.png`), fullPage: true });
    const noOverflow = await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth);
    await page.getByRole('button', { name: '连接电脑', exact: true }).click();
    await page.getByLabel('电脑名称', { exact: true }).fill('浏览器测试电脑');
    await page.getByRole('button', { name: '生成配对码', exact: true }).click();
    await page.getByLabel('一次性配对码', { exact: true }).waitFor();
    await page.screenshot({ path: join(output, `${scenario}-pairing.png`), fullPage: true, mask: [page.getByLabel('一次性配对码', { exact: true })] });
    for (let index = 0; index < 8; index++) {
      await page.keyboard.press('Tab');
      if (!await page.evaluate(() => document.activeElement === document.body || Boolean(document.activeElement.closest('dialog')))) throw new Error('弹窗焦点逃逸');
    }
    await page.keyboard.press('Escape');
    if (await page.getByRole('dialog').count() !== 0) throw new Error('Escape 未关闭弹窗');
    for (const [label, heading, key] of [['任务管理', '任务管理', 'tasks'], ['运行记录', '运行记录', 'runs'], ['环境管理', '环境管理', 'environments'], ['通知中心', '通知中心', 'notifications']]) {
      await page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name: new RegExp(label) }).click();
      await page.getByRole('heading', { name: heading, exact: true }).waitFor();
      if (key === 'tasks') {
        await page.getByRole('button', { name: `查看任务：${task.name}`, exact: true }).click();
        await page.getByRole('heading', { name: '上传脚本版本', exact: true }).waitFor();
      } else if (key === 'runs') {
        await page.getByRole('button', { name: `查看运行：${run.id}`, exact: true }).click();
        await page.getByRole('heading', { name: '返回结果', exact: true }).waitFor();
      } else if (key === 'environments') {
        await page.getByRole('button', { name: `查看任务：${task.name}`, exact: true }).click();
        await page.getByRole('heading', { name: '环境检查与准备', exact: true }).waitFor();
      } else { await page.getByRole('heading', { name: /^合成测试机器人/ }).waitFor(); }
      if (!await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)) throw new Error(`${scenario} ${key} 页面横向溢出`);
      await page.screenshot({ path: join(output, `${scenario}-${key}.png`), fullPage: true });
      if (key === 'tasks') {
        await page.getByRole('button', { name: '新建任务', exact: true }).click();
        await page.getByLabel('任务名称', { exact: true }).fill('合成测试：新任务');
        await page.getByLabel('执行电脑', { exact: true }).selectOption(device.id);
        await page.getByLabel('Python 解释器完整路径', { exact: true }).fill(task.python);
        await page.getByLabel('最长排队（分钟）', { exact: true }).fill('30');
        if (!await page.locator('dialog form').evaluate(form => form.checkValidity())) throw new Error('新建任务浏览器校验未通过');
        await page.getByLabel('最长排队（分钟）', { exact: true }).fill(String(1 / 60));
        await page.getByLabel('最长运行（小时）', { exact: true }).fill(String(1 / 3600));
        if (!await page.locator('dialog form').evaluate(form => form.checkValidity())) throw new Error('1秒时限边界被浏览器错误拒绝');
        await page.getByLabel('最长排队（分钟）', { exact: true }).fill('30');
        await page.getByLabel('最长运行（小时）', { exact: true }).fill('24');
        if (!await page.getByLabel('开启后续定时（上传脚本后可开启）', { exact: true }).isDisabled()) throw new Error('新任务尚无脚本时不能开启定时');
        await page.screenshot({ path: join(output, `${scenario}-task-editor.png`), fullPage: true });
        await page.keyboard.press('Escape');
      }
    }
    results.push({ scenario, viewport: [width, height], console_problems: problems, expected_unauthenticated_session: expectedAuthMessages, horizontal_overflow: !noOverflow, overflowing, dialog_keyboard: 'passed', pairing_secret: 'masked in screenshot' });
    await page.close();
  }
} finally {
  await browser?.close();
  await new Promise(resolveClosed => server.close(resolveClosed));
  await writeFile(join(output, 'browser-results.json'), JSON.stringify({ scope: '构建后前端可视验证；HTTP 响应为合成测试边界，不代表真实 PostgreSQL/agent 集成', engine: '@playwright/test 1.65.1 / Microsoft Edge', results }, null, 2) + '\n');
}
for (const result of results) if (result.console_problems.length || result.horizontal_overflow) throw new Error(JSON.stringify(result));
console.log(JSON.stringify(results, null, 2));
