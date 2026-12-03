import { test, expect } from '@playwright/test';
import { overview, page as devices, session } from '../tests/fixtures';
import { task } from '../tests/platform-fixtures';

const basePath = process.env.VITE_BASE_PATH || '/';
test('全局分页在真实浏览器中切换条数、回首页、保留筛选与空状态', async ({ page }) => {
  const calls: URL[] = []; let empty = false;
  await page.route('**/api/**', async route => {
    const url = new URL(route.request().url());
    const path = url.pathname.slice(basePath.length - 1);
    if (path === '/api/auth/session') return route.fulfill({ json: session });
    if (path === '/api/overview') return route.fulfill({ json: overview });
    if (path === '/api/task-overview') return route.fulfill({ json: { tasks_total: 61, schedules_enabled: 0, runs_queued: 0, runs_active: 0, runs_succeeded: 0, runs_failed: 0 } });
    const allowed = ['/api/devices', '/api/tasks', '/api/runs', '/api/accounts', '/api/api-tokens', '/api/mcp-tokens', '/api/notifications'];
    if (path === '/api/notifications/channels') return route.fulfill({ json: { items: [] } });
    if (!allowed.includes(path)) throw new Error('分页测试意外路径：' + path);
    calls.push(url);
    const current = Number(url.searchParams.get('page')), size = Number(url.searchParams.get('page_size'));
    return route.fulfill({ json: { ...devices, items: empty ? [] : path === '/api/tasks' ? [task] : [], total: empty ? 0 : 61, page: current, page_size: size } });
  });
  await page.goto(basePath);
  const nav = page.getByRole('navigation', { name: '主导航' });
  for (const name of ['执行电脑', '任务管理', '环境管理', '运行记录', '账号管理', 'API 接入', 'MCP 接入', '通知中心']) {
    empty = false;
    await nav.getByRole('button', { name: new RegExp(name) }).click();
    if (name === '通知中心') await page.getByRole('button', { name: '发送记录', exact: true }).click();
    if (name === '运行记录') await page.getByLabel('运行状态', { exact: true }).selectOption('failed');
    if (name === '任务管理') { await page.getByRole('button', { name: '定时任务', exact: true }).click(); await page.getByLabel('定时状态', { exact: true }).selectOption('paused'); }
    const size = page.getByRole('combobox', { name: '每页条数', exact: true });
    await expect(size).toHaveValue('10');
    expect((await page.locator('.page-heading').boundingBox())!.height).toBeLessThanOrEqual(52);
    await page.getByRole('button', { name: '下一页', exact: true }).click();
    await expect(page.getByText('第 2 / 7 页', { exact: true })).toBeVisible();
    await size.selectOption('50'); await expect(page.getByText('第 1 / 2 页', { exact: true })).toBeVisible();
    expect(calls.at(-1)!.searchParams.get('page')).toBe('1'); expect(calls.at(-1)!.searchParams.get('page_size')).toBe('50');
    if (name === '运行记录') { await expect(page.getByLabel('运行状态', { exact: true })).toHaveValue('failed'); expect(calls.at(-1)!.searchParams.get('state')).toBe('failed'); }
    if (name === '任务管理') { await expect(page.getByLabel('定时状态', { exact: true })).toHaveValue('paused'); expect(calls.at(-1)!.searchParams.get('schedule')).toBe('paused'); }
    empty = true; await size.selectOption('10'); await expect(page.getByText('第 1 / 1 页', { exact: true })).toBeVisible();
    await expect(size).toHaveValue('10'); expect(calls.at(-1)!.searchParams.get('page_size')).toBe('10');
    await expect(page.getByRole('button', { name: '下一页', exact: true })).toBeDisabled();
  }
  for (const width of [320, 390, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    const select = page.getByRole('combobox', { name: '每页条数', exact: true });
    await expect(select).toBeVisible();
    const selector = (await select.boundingBox())!;
    const previous = (await page.getByRole('button', { name: '上一页', exact: true }).boundingBox())!;
    const separated = selector.x + selector.width <= previous.x || selector.y + selector.height <= previous.y;
    expect(separated, `${width}px 下选择框与上一页不相交`).toBe(true);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  }
  await page.screenshot({ path: '../../docs/delivery/2026-12-03-task-docs-usability/pagination-1440.png' });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: '../../docs/delivery/2026-12-03-task-docs-usability/pagination-390.png' });
});
