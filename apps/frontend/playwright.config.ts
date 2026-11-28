import { defineConfig } from '@playwright/test';

const channel = process.env.AUTOJOBS_E2E_BROWSER_CHANNEL;
if (channel && !['chrome', 'msedge'].includes(channel)) throw new Error('仅支持已安装的 chrome/msedge 或默认 Chromium');
// 当前锁定的 Playwright 会额外生成失败 DOM 快照；关闭以免记录配对期间的秘密。
process.env.PLAYWRIGHT_NO_COPY_PROMPT = '1';

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 120_000,
  expect: { timeout: 15_000 },
  reporter: 'list',
  // 登录和配对会展示一次性秘密，禁止自动留存追踪、视频或失败截图。
  use: { baseURL: 'http://127.0.0.1:5173', channel, trace: 'off', video: 'off', screenshot: 'off' },
  webServer: {
    command: 'pnpm dev --port 5173 --strictPort',
    url: 'http://127.0.0.1:5173',
    reuseExistingServer: false,
    timeout: 30_000,
  },
});
