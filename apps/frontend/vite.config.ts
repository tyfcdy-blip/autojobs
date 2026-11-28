import { defineConfig, loadEnv } from 'vite';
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
      proxy: { [`${base}api`]: {
        target: environment.AUTOJOBS_DEV_API_TARGET || 'http://127.0.0.1:8000',
        rewrite: (path: string) => path.slice(base.length - 1),
      } },
    },
    test: { environment: 'jsdom', restoreMocks: true, include: ['tests/**/*.test.ts'] },
  };
});
