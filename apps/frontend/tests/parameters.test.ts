import { describe, expect, it } from 'vitest';
import { parseParameters, validateParameters, type Parameter } from '../src/parameters';
import { parseRun, parseTask } from '../src/platformContracts';
import { task, run } from './platform-fixtures';

describe('运行参数边界', () => {
  it('接受中文文本、有限数字、布尔和Windows本机及共享路径', () => {
    const parameters: Parameter[] = [{ name: 'text', kind: 'string', value: '中文 空格' }, { name: 'count', kind: 'number', value: -2.5 }, { name: 'enabled', kind: 'boolean', value: false }, { name: 'input', kind: 'input_file', value: 'D:\\业务 数据\\输入.xlsx' }, { name: 'output', kind: 'output_directory', value: '\\\\server\\share\\output' }];
    expect(validateParameters(parameters)).toBe(''); expect(parseParameters(parameters)).toEqual(parameters);
  });
  it.each([
    { name: '中文', kind: 'string', value: 'x' }, { name: '1name', kind: 'string', value: 'x' },
    { name: 'a'.repeat(65), kind: 'string', value: 'x' }, { name: 'a', kind: 'other', value: 'x' },
    { name: 'a', kind: 'number', value: Infinity }, { name: 'a', kind: 'number', value: '12' },
    { name: 'a', kind: 'boolean', value: 'false' }, { name: 'a', kind: 'string', value: 'x'.repeat(2049) },
    { name: 'a', kind: 'input_file', value: 'relative.xlsx' }, { name: 'a', kind: 'input_directory', value: 'C:relative' },
    { name: 'a', kind: 'output_file', value: 'D:\\bad\nfile' },
    { name: 'a', kind: 'number', value: 9007199254740992 }, { name: 'a\n', kind: 'string', value: '' },
    { name: 'a', kind: 'input_file', value: 'D:\\NUL.txt' }, { name: 'a', kind: 'input_file', value: 'D:\\folder\\..\\file.csv' },
    { name: 'a', kind: 'input_file', value: 'D:\\file:stream' }, { name: 'a', kind: 'input_file', value: '\\\\?\\D:\\file.csv' },
    { name: 'a', kind: 'input_file', value: 'D:\\*.csv' }, { name: 'a', kind: 'string', value: '\ud800' },
  ])('拒绝名称、类型或路径非法输入 %j', parameter => { expect(validateParameters([parameter])).not.toBe(''); expect(() => parseParameters([parameter])).toThrow('INVALID_RESPONSE'); });
  it('拒绝重复名、超过64项以及超过UTF8总字节限制', () => {
    expect(validateParameters([{ name: 'a', kind: 'string', value: '' }, { name: 'a', kind: 'string', value: '' }])).toContain('重复');
    expect(validateParameters(Array.from({ length: 65 }, (_, index) => ({ name: `p${index}`, kind: 'string', value: '' })))).toContain('64');
    expect(validateParameters(Array.from({ length: 6 }, (_, index) => ({ name: `p${index}`, kind: 'string', value: '中'.repeat(2048) })))).toContain('32 KiB');
  });
  it('旧任务和旧运行缺参数读为空，显式非法数据不能伪装为空', () => {
    const { parameters: _taskParameters, ...legacyTask } = task; const { parameters: _runParameters, ...legacyRun } = run;
    expect(parseTask(legacyTask).parameters).toEqual([]); expect(parseRun(legacyRun).parameters).toEqual([]);
    expect(() => parseTask({ ...task, parameters: null })).toThrow(); expect(() => parseRun({ ...run, parameters: 'bad' })).toThrow();
  });
});
