<script setup lang="ts">
import { parameterLabels, type Parameter } from '../parameters';
defineProps<{ parameters: Parameter[] }>();
</script>
<template><div v-if="parameters.length" class="table-scroll"><table class="device-table parameter-summary"><thead><tr><th>参数名</th><th>类型</th><th>值</th></tr></thead><tbody><tr v-for="parameter in parameters" :key="parameter.name"><td><code>{{ parameter.name }}</code></td><td>{{ parameterLabels[parameter.kind] }}</td><td><code>{{ String(parameter.value) }}</code></td></tr></tbody></table></div><p v-else class="notice">本次未配置参数。</p></template>
