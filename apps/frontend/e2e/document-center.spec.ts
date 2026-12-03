import { test, expect, type Page, type Locator } from '@playwright/test';
import { createHash } from 'node:crypto';
import { readFile, mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import { overview, page as devices, session } from '../tests/fixtures';
import { task } from '../tests/platform-fixtures';
import pkg from '../package.json' with { type: 'json' };

const taskId = 'f1de9ec3-709d-4dc3-8889-be4950947548';
const secretValue = 'ajapi_' + 'S'.repeat(43);
const privateValue = 'NEVER_EXPORT_PRIVATE_DEFAULT';
const basePath = process.env.VITE_BASE_PATH || '/';
const selectedTask = { ...task, id: taskId, name: '订单汇总交付', parameters: [{ name: 'input_file', kind: 'input_file', value: 'D:\\' + privateValue + '\\data.xlsx' }] };
const apiToken = { id: 'fixture-api-token', name: '测试调用方', prefix: 'ajapi_fixture', created_by: session.user.id,
  created_by_username: session.user.username, data_scope: 'personal', scopes: ['runs:read', 'runs:execute'],
  allowed_task_ids: [taskId], created_at: '2026-12-03T00:00:00Z', expires_at: '2027-03-01T00:00:00Z', revoked_at: null, last_used_at: null };

async function enter(page: Page, role: 'admin' | 'member') {
  const account = { ...session, user: { ...session.user, role } };
  const tokens = [apiToken];
  let authenticated = false;
  await page.route('**/api/**', async route => {
    const request = route.request(), path = new URL(request.url()).pathname.slice(basePath.length - 1);
    if (path === '/api/auth/login') authenticated = true;
    if (!authenticated) return route.fulfill({ status: 401, json: {} });
    const empty = { items: [], total: 0, page: 1, page_size: 20 };
    if (path === '/api/api-tokens' && request.method() === 'POST') {
      const record = { ...apiToken, ...request.postDataJSON(), id: 'new-fixture-token' };
      tokens.push(record);
      return route.fulfill({ status: 201, json: { record, token: secretValue } });
    }
    const routes: Record<string, unknown> = {
      '/api/auth/login': account, '/api/auth/session': account, '/api/overview': overview,
      '/api/devices': devices, '/api/tasks': { ...empty, items: [selectedTask], total: 1 },
      '/api/api-tokens': { ...empty, items: tokens, total: tokens.length },
      '/api/task-overview': { tasks_total: 1, schedules_enabled: 0, runs_queued: 0, runs_active: 0, runs_succeeded: 0, runs_failed: 0 },
    };
    if (!(path in routes)) throw new Error('测试出现意外API路径：' + path);
    return route.fulfill({ json: routes[path] });
  });
  await page.goto(basePath);
  await page.getByLabel('账号', { exact: true }).fill(account.user.username);
  await page.getByLabel('密码', { exact: true }).fill('synthetic-documents-password');
  await page.getByRole('button', { name: '登录', exact: true }).click();
  await expect(page.getByRole('navigation', { name: '主导航' })).toBeVisible();
}

async function download(page: Page, target: Locator) {
  const pending = page.waitForEvent('download');
  await target.click();
  const result = await pending;
  expect(await result.failure()).toBeNull();
  const path = await result.path();
  if (!path) throw new Error('浏览器下载没有落盘');
  return { filename: result.suggestedFilename(), contents: await readFile(path) };
}

test('管理员和成员可分栏阅读12项用户资料，安装包自动校验且版本品牌正确', async ({ page }) => {
  for (const role of ['admin', 'member'] as const) {
    await page.setViewportSize({ width: 1440, height: 1000 });
    await enter(page, role);
    await expect(page.locator('.product-meta')).toContainText('v' + pkg.version);
    await expect(page.locator('.product-meta')).toContainText('@iexi');
    expect(await page.locator('.brand-mark').evaluate((image: HTMLImageElement) => image.complete && image.naturalWidth > 0)).toBe(true);
    const favicon = page.locator('link[rel="icon"][sizes="32x32"]');
    expect(await favicon.getAttribute('href')).toBe(basePath + 'brand/favicon-32.png');
    expect((await page.request.get((await favicon.getAttribute('href'))!)).status()).toBe(200);
    await page.getByRole('navigation').getByRole('button', { name: /文档中心/ }).click();
    await expect(page.getByRole('heading', { name: '文档中心', exact: true })).toBeVisible();
    const downloaded = new Map<string, Buffer>();
    const catalog = (await (await page.request.get(basePath + 'documents/catalog.json')).json()).items as Array<{ id: string; title: string; filename: string; sha256: string }>;
    const groups: Array<[string, string[]]> = [['使用指南', ['start', 'agent', 'settings', 'scripts', 'accounts']], ['API 参考', ['api', 'client']], ['资源与 Skill', ['skill-guide', 'full-standard', 'sdk', 'skill']], ['版本记录', ['changes']]];
    for (const [name, identifiers] of groups) {
      await page.getByRole('tab', { name, exact: true }).click();
      for (const identifier of identifiers) {
        const entry = catalog.find(entry => entry.id === identifier)!;
        await page.getByRole('navigation', { name: '选择文档' }).getByRole('button').filter({ hasText: entry.title }).click();
        await expect(page.locator('#document-title')).toHaveText(entry.title);
        if (!entry.filename.endsWith('.zip')) {
          await expect(page.getByRole('button', { name: '复制全文', exact: true })).toBeEnabled();
          await expect(page.locator('.document-reader')).toBeVisible();
          expect((await page.locator('.document-reader').innerText()).length).toBeGreaterThan(20);
        }
        else await expect(page.getByRole('heading', { name: '完整安装包', exact: true })).toBeVisible();
        const result = await download(page, entry.filename.endsWith('.zip') ? page.locator('.document-toolbar').getByRole('button', { name: '下载' + entry.title, exact: true }) : page.locator('.document-toolbar a[download]'));
        downloaded.set(result.filename, result.contents);
        if (entry.filename.endsWith('.zip')) await expect(page.getByRole('status')).toContainText('安装包校验通过');
      }
    }
    expect(downloaded.size).toBe(12);
    const archive = downloaded.get('AutoJobs-MCP-Skill-2.1.1.zip')!;
    expect(archive.subarray(0, 4)).toEqual(Buffer.from([80, 75, 3, 4]));
    expect(createHash('sha256').update(archive).digest('hex')).toBe(catalog.find(entry => entry.id === 'skill')!.sha256);
    await page.getByRole('tab', { name: '资源与 Skill', exact: true }).click();
    await expect(page.getByRole('navigation', { name: '选择文档' })).not.toContainText('SHA256');
    await page.getByRole('tab', { name: '版本记录', exact: true }).click();
    expect(downloaded.get('api-client.py')).toEqual(await readFile(resolve('../../docs/user/api-client.py')));
    expect(downloaded.get('changelog.md')!.toString('utf8')).toContain('## 2.1.1');
    await page.getByLabel('搜索本页签文档').fill('查不到的内容');
    await expect(page.getByText('没有符合条件的文档', { exact: true })).toBeVisible();
    await page.getByLabel('搜索本页签文档').fill('');
    await page.getByRole('tab', { name: '使用指南', exact: true }).click();
    await page.getByRole('navigation', { name: '选择文档' }).getByRole('button', { name: '快速开始', exact: true }).click();
    await expect(page.getByRole('button', { name: '复制全文', exact: true })).toBeEnabled();
    const evidence = resolve('../../docs/delivery/2026-12-03-task-docs-usability/screenshots');
    await mkdir(evidence, { recursive: true });
    if (role === 'admin') await page.screenshot({ path: resolve(evidence, `document-center-desktop-${basePath === '/' ? 'root' : 'prefix'}.png`), fullPage: true });
    await page.setViewportSize({ width: 390, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await expect(page.locator('.product-meta')).toBeVisible();
    await page.getByRole('button', { name: '展开目录', exact: true }).click();
    await expect(page.getByRole('navigation', { name: '选择文档' })).toBeVisible();
    await page.getByRole('button', { name: '收起目录', exact: true }).click();
    await page.screenshot({ path: resolve(evidence, `document-center-${role}-${basePath === '/' ? 'root' : 'prefix'}.png`), fullPage: true });
    await page.unroute('**/api/**');
    await page.context().clearCookies();
  }
});

test('安装包损坏时阻止保存，重试通过后再触发浏览器下载', async ({ page }) => {
  let corrupt = true, saved = 0;
  page.on('download', () => { saved++; });
  await page.route('**/documents/AutoJobs-MCP-Skill-2.1.1.zip', route => corrupt
    ? route.fulfill({ status: 200, body: 'synthetic corrupted archive' }) : route.continue());
  await enter(page, 'member');
  await page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name: /文档中心/ }).click();
  await page.getByRole('tab', { name: '资源与 Skill', exact: true }).click();
  await page.getByRole('navigation', { name: '选择文档' }).getByRole('button').filter({ hasText: 'AutoJobs Skill完整包' }).click();
  const target = page.getByRole('button', { name: '下载完整 Skill', exact: true });
  await target.click();
  await expect(page.getByRole('alert')).toContainText('未保存文件');
  expect(saved).toBe(0);
  await expect(target).toBeEnabled();
  corrupt = false;
  const result = await download(page, target);
  expect(result.filename).toBe('AutoJobs-MCP-Skill-2.1.1.zip');
  await expect(page.getByRole('status')).toContainText('安装包校验通过');
  expect(saved).toBe(1);
});

test('在线正文复制、章节内滚动、代码复制与正文失败重试', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.setViewportSize({ width: 1440, height: 1000 });
  let failOnce = true;
  await page.route('**/documents/getting-started.md', async route => {
    if (failOnce) { failOnce = false; return route.fulfill({ status: 503, body: 'unavailable' }); }
    return route.continue();
  });
  await enter(page, 'admin');
  await page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name: /文档中心/ }).click();
  await expect(page.getByText('正文暂时无法打开', { exact: false })).toBeVisible();
  await page.getByRole('button', { name: '重新打开', exact: true }).click();
  await expect(page.getByRole('button', { name: '复制全文', exact: true })).toBeEnabled();
  await page.getByRole('button', { name: '复制全文', exact: true }).click();
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  // Windows系统剪贴板把LF规范为CRLF；比较正文内容并保留其余全部字符。
  expect(copied.replace(/\r\n/g, '\n')).toBe((await readFile(resolve('../../docs/user/getting-started.md'))).toString('utf8').replace(/\r\n/g, '\n'));
  await page.getByRole('complementary', { name: '本页章节' }).getByRole('button', { name: '遇到问题', exact: true }).click();
  await expect.poll(() => page.locator('.document-scroll').evaluate(element => element.scrollTop)).toBeGreaterThan(0);
  await page.getByRole('tab', { name: 'API 参考', exact: true }).click();
  await expect(page.getByRole('button', { name: '复制 json 代码', exact: true })).toBeVisible();
  await page.getByRole('button', { name: '复制 json 代码', exact: true }).click();
  expect(JSON.parse(await page.evaluate(() => navigator.clipboard.readText())).request_id).toBeTruthy();
});

test('创建选择、签发后和既有令牌均可下载任务文档，秘密与默认配置不进入文件', async ({ page }) => {
  await enter(page, 'admin');
  await page.getByRole('navigation').getByRole('button', { name: /API 接入/ }).click();
  await page.getByRole('button', { name: '生成令牌', exact: true }).click();
  const dialog = page.getByRole('dialog');
  const output = dialog.getByRole('button', { name: '下载接入文档', exact: true });
  await expect(output).toBeDisabled();
  await dialog.getByRole('checkbox', { name: /订单汇总交付/ }).check();
  const before = await download(page, output);
  expect(before.filename).toContain(taskId);
  const assertSafe = (contents: Buffer) => {
    const markdown = contents.toString('utf8');
    expect(markdown).toContain(taskId);
    expect(markdown).toContain('input_file');
    expect(markdown).toContain('api-client.py');
    expect(markdown).toContain('/api/open/v1/');
    for (const value of [secretValue, privateValue, session.csrf_token, apiToken.prefix, selectedTask.python, selectedTask.device_id]) expect(markdown).not.toContain(value);
  };
  assertSafe(before.contents);
  expect(before.contents.toString('utf8')).toContain('未保存');
  await dialog.getByLabel('名称 / 调用系统').fill('示例系统');
  await dialog.getByRole('button', { name: '生成令牌', exact: true }).click();
  await expect(dialog.getByLabel('认证令牌')).toHaveValue(secretValue);
  assertSafe((await download(page, output)).contents);
  await dialog.getByRole('button', { name: '已保存，关闭' }).click();
  await page.getByRole('button', { name: '下载任务文档', exact: true }).first().click();
  await expect(dialog.getByRole('button', { name: '保存修改', exact: true })).toHaveCount(0);
  assertSafe((await download(page, output)).contents);
});
