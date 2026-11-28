export const parameterKinds = ['string', 'number', 'boolean', 'input_file', 'input_directory', 'output_file', 'output_directory'] as const;
export type ParameterKind = typeof parameterKinds[number];
export interface Parameter { name: string; kind: ParameterKind; value: string | number | boolean }
export const parameterLabels: Record<ParameterKind, string> = { string: '文本', number: '数字', boolean: '是 / 否', input_file: '输入文件', input_directory: '输入文件夹', output_file: '输出文件', output_directory: '输出文件夹' };
export function isPathParameter(kind: ParameterKind): boolean { return kind !== 'string' && kind !== 'number' && kind !== 'boolean'; }
function validWindowsPath(value: string): boolean {
  const path = value.replaceAll('/', '\\');
  if (/^[\\]{2}[?.]\\/.test(path) || /[\x00-\x1f<>"|?*]/.test(path)) return false;
  const local = /^[A-Za-z]:\\/.exec(path), network = /^\\\\([^\\]+)\\([^\\]+)(?:\\|$)/.exec(path);
  if (!local && !network) return false;
  if (network && network.slice(1).some(segment => /[:]|[ .]$/.test(segment) || segment === '.' || segment === '..')) return false;
  const tail = path.slice((local || network)![0].length);
  return !tail.split('\\').filter(Boolean).some(segment => /:|[ .]$/.test(segment) || segment === '.' || segment === '..' || /^(con|prn|aux|nul|conin\$|conout\$|com[1-9¹²³]|lpt[1-9¹²³])$/i.test(segment.split('.')[0]!.trimEnd()));
}

/** 表单和响应解析共用边界；路径实际存在及可读写性由执行电脑检查。 */
export function validateParameters(value: unknown): string {
  if (!Array.isArray(value) || value.length > 64) return '参数最多 64 项。';
  const names = new Set<string>();
  for (const candidate of value) {
    if (!candidate || typeof candidate !== 'object' || Array.isArray(candidate)) return '参数格式不正确。';
    const parameter = candidate as Record<string, unknown>;
    if (typeof parameter.name !== 'string' || !/^[A-Za-z_][A-Za-z0-9_]{0,63}(?![\s\S])/.test(parameter.name)) return '参数名须以英文字母或下划线开头，仅包含英文字母、数字和下划线，最多 64 字符。';
    if (names.has(parameter.name)) return '参数名称不能重复。';
    names.add(parameter.name);
    if (!parameterKinds.includes(parameter.kind as ParameterKind)) return '请选择有效的参数类型。';
    if (parameter.kind === 'number') {
      if (typeof parameter.value !== 'number' || !Number.isFinite(parameter.value) || (Number.isInteger(parameter.value) && !Number.isSafeInteger(parameter.value))) return '数字参数须为有限数字；整数不能超出 ±9007199254740991。';
    } else if (parameter.kind === 'boolean') {
      if (typeof parameter.value !== 'boolean') return '是 / 否参数须选择对应的布尔值。';
    } else {
      if (typeof parameter.value !== 'string' || Array.from(parameter.value).length > 2048 || /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/.test(parameter.value)) return '文本和路径参数最多 2048 个有效字符。';
      if (isPathParameter(parameter.kind as ParameterKind)) {
        if (!validWindowsPath(parameter.value)) return '路径须为执行电脑上的普通 Windows 完整路径；不能含设备名、通配符或上级目录，例如 D:\\业务数据\\输入.xlsx。';
      }
    }
  }
  const serialized = `[${value.map(parameter => `{"name": ${JSON.stringify(parameter.name)}, "kind": ${JSON.stringify(parameter.kind)}, "value": ${JSON.stringify(parameter.value)}}`).join(', ')}]`;
  if (new TextEncoder().encode(serialized).byteLength > 32768) return '所有参数合计不能超过 32 KiB。';
  return '';
}

export function parseParameters(value: unknown): Parameter[] {
  if (value === undefined) return [];
  if (validateParameters(value)) throw new Error('INVALID_RESPONSE');
  return (value as Parameter[]).map(({ name, kind, value: parameterValue }) => ({ name, kind, value: parameterValue }));
}

export function copyParameters(parameters: Parameter[]): Parameter[] { return parameters.map(parameter => ({ ...parameter })); }
