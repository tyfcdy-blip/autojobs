// 仅供独占容器验证：临时证书由HTTPX另行校验证书链，此浏览器只验证页面行为。
import fs from 'node:fs';
import { createRequire } from 'node:module';

const require = createRequire(new URL('../../apps/frontend/package.json', import.meta.url));
const { chromium, expect } = require('@playwright/test');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const browser = await chromium.launch({ channel: 'msedge', headless: true });
try {
  const page = await browser.newPage({ ignoreHTTPSErrors: true, viewport: { width: 1440, height: 1000 } });
  const requests = [];
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('request', request => {
    const url = new URL(request.url());
    if (url.origin === input.origin && url.pathname.includes('/api/')) requests.push(url.pathname);
  });
  await page.goto(`${input.origin}/autojobs/`);
  await page.getByLabel('账号', { exact: true }).fill(input.username);
  await page.getByLabel('密码', { exact: true }).fill(input.password);
  await page.getByRole('button', { name: '登录', exact: true }).click();
  await expect(page.getByRole('navigation', { name: '主导航' })).toBeVisible();
  const sections = {
    '任务管理': ['tasks'], '执行电脑': ['devices', 'overview'],
    '运行记录': ['runs'], '环境管理': ['tasks'],
    '通知中心': ['notifications', 'notifications/channels'],
    '总览': ['task-overview', 'devices', 'overview'],
  };
  for (const [label, endpoints] of Object.entries(sections)) {
    const responses = endpoints.map(endpoint => page.waitForResponse(response =>
      new URL(response.url()).pathname === `/autojobs/api/${endpoint}` && response.request().method() === 'GET'));
    const [received] = await Promise.all([
      Promise.all(responses),
      page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name: new RegExp(label) }).click(),
    ]);
    for (const response of received) {
      if (response.status() !== 200) throw new Error(`页面 ${label} 查询失败：${response.status()}`);
      await response.finished();
    }
    await expect(page.locator('.breadcrumb strong')).toHaveText(label);
    await expect(page.locator('[aria-busy="true"]')).toHaveCount(0);
    await expect(page.getByText(/^正在读取/)).toHaveCount(0);
    await expect(page.getByRole('alert')).toHaveCount(0);
  }
  await page.screenshot({ path: input.screenshot });
  await page.getByRole('button', { name: '退出登录', exact: true }).click();
  await expect(page.getByRole('heading', { name: '登录中台' })).toBeVisible();
  if (errors.length || !requests.length || requests.some(path => !path.startsWith('/autojobs/api/'))) {
    throw new Error(JSON.stringify({ errors, requests }));
  }
  console.log(JSON.stringify({ passed: true, prefixedRequests: requests.length, sections: 6 }));
} finally {
  await browser.close();
}
