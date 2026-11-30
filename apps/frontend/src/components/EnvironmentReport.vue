<script setup lang="ts">
import { computed } from 'vue';
import { displayJson, runLabels, runTone } from '../runPresentation';
import { formatTime } from '../presentation';
const props = defineProps<{ environment: Record<string, unknown> | null }>();
const stale = computed(() => props.environment?.stale === true);
function object(value: unknown): Record<string, unknown> | null { return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : null; }
const report = computed(() => object(props.environment?.report));
const checks = computed(() => {
  const source = object(report.value?.check) || report.value;
  return Array.isArray(source?.checks) ? source.checks.flatMap(value => { const check = object(value); return check && typeof check.component === 'string' && typeof check.ready === 'boolean' && typeof check.message === 'string' ? [{ component: check.component, ready: check.ready, message: check.message }] : []; }) : [];
});
const preparedPython = computed(() => typeof props.environment?.prepared_python === 'string' ? props.environment.prepared_python : null);
const state = computed(() => !stale.value && typeof props.environment?.state === 'string' ? props.environment.state : '');
const checkedAt = computed(() => typeof props.environment?.checked_at === 'string' && Number.isFinite(Date.parse(props.environment.checked_at)) ? formatTime(props.environment.checked_at) : null);
</script>
<template><p v-if="!environment" class="notice">尚无环境报告。上传版本后可点击“检查环境”。</p><template v-else><p v-if="stale" class="notice">当前版本或参数尚未检查；已保留任务环境，运行前仍会按本轮依赖复检。</p><div class="inline-actions"><span v-if="state" class="badge" :class="runTone(state)">{{ runLabels[state] || state }}</span><span v-if="checkedAt" class="footnote">检查于 {{ checkedAt }}</span></div><p v-if="preparedPython">后续运行使用：<code>{{ preparedPython }}</code></p><div v-if="checks.length" class="environment-checks"><div v-for="(check, index) in checks" :key="index" class="environment-check"><span class="badge" :class="check.ready ? 'success' : 'warning'">{{ check.ready ? '就绪' : '缺项' }}</span><div><strong>{{ check.component }}</strong><p>{{ check.message }}</p></div></div></div><details><summary>查看完整环境报告</summary><pre class="output-block">{{ displayJson(environment) }}</pre></details></template></template>
