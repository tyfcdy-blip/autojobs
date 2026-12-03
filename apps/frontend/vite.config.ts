import { fileURLToPath } from 'node:url';
import { defineConfig, loadEnv, searchForWorkspaceRoot } from 'vite';
import vue from '@vitejs/plugin-vue';
import { validateBasePath } from './src/basePath.ts';

export default defineConfig(({ mode }) => {
  const environment = loadEnv(mode, '.', ['AUTOJOBS_', 'VITE_BASE_PATH']);
  const base = validateBasePath(environment.VITE_BASE_PATH);
  return {
    base,
    plugins: [vue()],
    build: { target: 'es2022' },
    server: {
      // 仅共享这一份公开示例源；不开放项目外的配置或秘密目录。
      fs: { allow: [searchForWorkspaceRoot(process.cwd()),
        fileURLToPath(new URL('../../docs/user/api-client.py', import.meta.url)),
        fileURLToPath(new URL('../../docs/user/api-client.py', import.meta.url)) + '?raw'] },
      proxy: { [`${base}api`]: {
        target: environment.AUTOJOBS_DEV_API_TARGET || 'http://127.0.0.1:8000',
        rewrite: (path: string) => path.slice(base.length - 1),
      } },
    },
    test: { environment: 'jsdom', restoreMocks: true, include: ['tests/**/*.test.ts'] },
  };
});
