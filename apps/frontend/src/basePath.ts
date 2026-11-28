/** 静态资源与 API 共用同一站内前缀；禁止构建配置把请求导向其他来源。 */
export function validateBasePath(value: string | undefined): string {
  const base = value === undefined ? '/' : value;
  if (base.length > 256 || !/^\/(?:[A-Za-z0-9][A-Za-z0-9_-]*\/)*$/.test(base)) {
    throw new Error('VITE_BASE_PATH 必须是以 / 开头和结尾的站内路径，路径段仅允许英文字母、数字、下划线和连字符。');
  }
  return base;
}
