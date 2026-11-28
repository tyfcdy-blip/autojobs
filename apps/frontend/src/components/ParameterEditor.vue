<script setup lang="ts">
import { isPathParameter, parameterKinds, parameterLabels, type Parameter, type ParameterKind } from '../parameters';
const props = defineProps<{ modelValue: Parameter[]; disabled?: boolean }>();
const emit = defineEmits<{ 'update:modelValue': [parameters: Parameter[]] }>();
function update(index: number, changes: Partial<Parameter>) { emit('update:modelValue', props.modelValue.map((parameter, position) => position === index ? { ...parameter, ...changes } : parameter)); }
function changeKind(index: number, event: Event) { const kind = (event.target as HTMLSelectElement).value as ParameterKind; update(index, { kind, value: kind === 'boolean' ? false : kind === 'number' ? 0 : '' }); }
function changeValue(index: number, event: Event) {
  const input = event.target as HTMLInputElement;
  const kind = props.modelValue[index]!.kind;
  update(index, { value: kind === 'number' ? (input.value.trim() ? Number(input.value) : Number.NaN) : kind === 'boolean' ? input.value === 'true' : input.value });
}
</script>
<template><section class="parameter-editor" aria-label="任务参数">
  <p class="footnote">参数名须与脚本读取的名称一致。文件路径指向执行电脑；输出文件夹或输出文件的父文件夹须已存在。这里填写路径，不会上传本机文件。</p>
  <div v-if="modelValue.length" class="table-scroll"><table class="parameter-table"><thead><tr><th>参数名</th><th>类型</th><th>值</th><th>操作</th></tr></thead><tbody>
    <tr v-for="(parameter, index) in modelValue" :key="index"><td><input :aria-label="`参数 ${index + 1} 名称`" :value="parameter.name" :disabled="disabled" maxlength="64" placeholder="input_file" @input="update(index, { name: ($event.target as HTMLInputElement).value })" /></td>
      <td><select :aria-label="`参数 ${index + 1} 类型`" :value="parameter.kind" :disabled="disabled" @change="changeKind(index, $event)"><option v-for="kind in parameterKinds" :key="kind" :value="kind">{{ parameterLabels[kind] }}</option></select></td>
      <td><select v-if="parameter.kind === 'boolean'" :aria-label="`参数 ${index + 1} 值`" :value="String(parameter.value)" :disabled="disabled" @change="changeValue(index, $event)"><option value="true">是（true）</option><option value="false">否（false）</option></select><input v-else :aria-label="`参数 ${index + 1} 值`" :type="parameter.kind === 'number' ? 'number' : 'text'" :value="parameter.value" :disabled="disabled" step="any" :placeholder="isPathParameter(parameter.kind) ? 'D:\业务数据\文件.xlsx' : '参数值'" @input="changeValue(index, $event)" /></td>
      <td><button type="button" class="quiet" :aria-label="`删除参数 ${index + 1}`" :disabled="disabled" @click="emit('update:modelValue', modelValue.filter((_, position) => position !== index))">删除</button></td></tr>
  </tbody></table></div><p v-else class="notice">未配置参数。脚本仍可使用自身配置的固定路径。</p>
  <button type="button" :disabled="disabled || modelValue.length >= 64" @click="emit('update:modelValue', [...modelValue, { name: '', kind: 'string', value: '' }])">添加参数</button><span class="footnote parameter-count">{{ modelValue.length }} / 64 项</span>
</section></template>
