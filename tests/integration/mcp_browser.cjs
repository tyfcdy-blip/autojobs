// 真实本地 HTTPS 中台验证令牌页面；不生成秘密截图、trace 或视频。
const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const frontendRequire = createRequire(path.resolve(__dirname, '../../apps/frontend/package.json'));
const { chromium, expect } = frontendRequire('@playwright/test');

async function main() {
  const runtime = JSON.parse(fs.readFileSync(process.env.AUTOJOBS_MCP_UI_RUNTIME, 'utf8'));
  const browser = await chromium.launch({ headless: true, channel: process.env.AUTOJOBS_E2E_BROWSER_CHANNEL || 'msedge' });
  try {
    const context = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1440, height: 1000 } });
    // 仅浏览器测试使用临时自签证书例外；MCP网络测试由专用CA正常验证TLS。
    const page = await context.newPage();
    await page.goto(runtime.url);
    await page.getByLabel('账号', { exact: true }).fill(runtime.username);
    await page.getByLabel('密码', { exact: true }).fill(runtime.password);
    await page.getByRole('button', { name: '登录', exact: true }).click();
    await page.getByRole('button', { name: /MCP 接入/ }).click();
    await expect(page.getByRole('heading', { name: 'MCP 接入', exact: true })).toBeVisible();
    await expect(page.locator('#mcp-endpoint')).toHaveValue(runtime.url + 'api/mcp/');
    await page.getByRole('button', { name: '生成令牌', exact: true }).click();
    await page.getByLabel('名称 / 用途').fill('UI隔离验收');
    await page.getByLabel('操作权限').selectOption('operator');
    await page.getByLabel('有效期（天）').fill('30');
    await page.getByRole('dialog').getByRole('button', { name: '生成令牌', exact: true }).click();
    await expect(page.locator('#mcp-secret')).toHaveAttribute('type', 'password');
    const token = await page.locator('#mcp-secret').inputValue();
    if (!/^ajm_[A-Za-z0-9_-]{43}$/.test(token)) throw new Error('TOKEN_FORMAT');
    await page.getByRole('button', { name: '已保存，关闭' }).click();
    await expect(page.locator('#mcp-secret')).toHaveCount(0);
    await page.getByRole('button', { name: '刷新', exact: true }).click();
    const row = page.getByRole('row').filter({ hasText: 'UI隔离验收' });
    await expect(row).toContainText('个人维护');
    if (await page.evaluate(value => JSON.stringify({ ...localStorage, ...sessionStorage }).includes(value), token)) {
      throw new Error('TOKEN_PERSISTED');
    }
    await row.getByRole('button', { name: '撤销', exact: true }).click();
    await page.getByRole('button', { name: '确认撤销', exact: true }).click();
    await expect(row).toContainText('已撤销');
    await page.reload();
    await page.getByRole('button', { name: /MCP 接入/ }).click();
    await expect(page.getByRole('row').filter({ hasText: 'UI隔离验收' })).toContainText('已撤销');
    await expect(page.locator('#mcp-secret')).toHaveCount(0);
    await page.screenshot({ path: path.join(runtime.evidence, 'mcp-access-desktop.png'), fullPage: true });
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.getByRole('heading', { name: 'MCP 接入', exact: true })).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1);
    if (overflow) throw new Error('MOBILE_OVERFLOW');
    await page.screenshot({ path: path.join(runtime.evidence, 'mcp-access-mobile.png'), fullPage: true });
    console.log(JSON.stringify({ passed: true, browser: 'headless Edge', token_lifecycle: true,
      secret_not_persisted: true, mobile_no_overflow: true }));
    await context.close();
  } finally { await browser.close(); }
}
main().catch(error => {
  const detail = String(error.message).replace(/ajm_[A-Za-z0-9_-]{43}/g, '[redacted-token]').slice(0, 1000);
  console.error('MCP_UI_FAILED:', error.name, detail); process.exitCode = 1;
});
