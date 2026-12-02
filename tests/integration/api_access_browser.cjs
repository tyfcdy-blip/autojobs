// 本地HTTPS真实API令牌生命周期，不录制含秘密的trace、视频或截图。
const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const frontendRequire = createRequire(path.resolve(__dirname, '../../apps/frontend/package.json'));
const { chromium, expect } = frontendRequire('@playwright/test');
async function main() {
  const runtime = JSON.parse(fs.readFileSync(process.env.AUTOJOBS_API_UI_RUNTIME, 'utf8'));
  const browser = await chromium.launch({ headless: true, channel: process.env.AUTOJOBS_E2E_BROWSER_CHANNEL || 'msedge' });
  try {
    const context = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1440, height: 1000 } });
    const page = await context.newPage();
    await page.goto(runtime.url);
    await page.getByLabel('账号', { exact: true }).fill(runtime.username);
    await page.getByLabel('密码', { exact: true }).fill(runtime.password);
    await page.getByRole('button', { name: '登录', exact: true }).click();
    await page.getByRole('button', { name: /API 接入/ }).click();
    await expect(page.getByRole('heading', { name: 'API 接入', exact: true })).toBeVisible();
    await expect(page.locator('#api-endpoint')).toHaveValue(runtime.url + 'api/open/v1/');
    await page.getByRole('button', { name: '生成令牌', exact: true }).click();
    await page.getByLabel('名称 / 调用系统').fill('API浏览器令牌');
    await page.getByLabel('API浏览器合成任务', { exact: false }).check();
    await page.getByRole('dialog').getByRole('button', { name: '生成令牌', exact: true }).click();
    await expect(page.locator('#api-secret')).toHaveAttribute('type', 'password');
    const secret = await page.locator('#api-secret').inputValue();
    if (!/^ajapi_[A-Za-z0-9_-]{43}$/.test(secret)) throw new Error('TOKEN_FORMAT');
    await page.getByRole('button', { name: '已保存，关闭' }).click();
    await expect(page.locator('#api-secret')).toHaveCount(0);
    const row = page.getByRole('row').filter({ hasText: 'API浏览器令牌' });
    await expect(row).toContainText('已授权 1 个任务');
    await row.getByRole('button', { name: '编辑', exact: true }).click();
    await page.getByLabel('名称 / 调用系统').fill('API浏览器令牌已更新');
    await page.getByLabel('API浏览器合成任务', { exact: false }).uncheck();
    await page.getByRole('button', { name: '保存修改', exact: true }).click();
    await expect(row).toContainText('已授权 0 个任务');
    await expect(page.locator('#api-secret')).toHaveCount(0);
    if (await page.evaluate(value => JSON.stringify({ ...localStorage, ...sessionStorage }).includes(value), secret)) throw new Error('TOKEN_PERSISTED');
    await row.getByRole('button', { name: '撤销', exact: true }).click();
    await page.getByRole('button', { name: '确认撤销', exact: true }).click();
    await expect(row).toContainText('已撤销');
    await page.setViewportSize({ width: 390, height: 844 });
    if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)) throw new Error('MOBILE_OVERFLOW');
    console.log(JSON.stringify({ passed: true, create_edit_revoke: true, secret_not_persisted: true, mobile_no_overflow: true }));
    await context.close();
  } finally { await browser.close(); }
}
main().catch(error => { console.error('API_UI_FAILED:', error.name, String(error.message).replace(/ajapi_[A-Za-z0-9_-]{43}/g, '[redacted-token]').slice(0, 1000)); process.exitCode = 1; });
