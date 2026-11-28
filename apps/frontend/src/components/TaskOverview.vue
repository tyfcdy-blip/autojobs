<script setup lang="ts">
import { computed } from 'vue';
import type { Api } from '../api';
import { usePolling } from '../usePolling';
const props = defineProps<{ api: Api }>();
const emit = defineEmits<{ schedules: [] }>();
const { data: counts, error, pending, refresh } = usePolling(() => true, signal => props.api.taskOverview(signal));
const metrics = computed(() => [
  { label: '任务总数', value: counts.value?.tasks_total, hint: `已开启定时 ${counts.value?.schedules_enabled ?? '—'} 个`, tone: 'teal' },
  { label: '排队 / 执行中', value: counts.value ? `${counts.value.runs_queued} / ${counts.value.runs_active}` : undefined, hint: '包含环境检查与准备', tone: 'busy' },
  { label: '成功运行', value: counts.value?.runs_succeeded, hint: '已收到最终结果', tone: 'success' },
  { label: '异常运行', value: counts.value?.runs_failed, hint: '查看运行记录了解原因', tone: 'warning' },
]);
</script>
<template><section aria-label="任务统计"><p v-if="error" class="alert warning" role="alert">{{ error }} <button :disabled="pending" @click="refresh">重试任务统计</button></p><div class="metrics"><article v-for="metric in metrics" :key="metric.label" class="metric panel"><span class="metric-label">{{ metric.label }}</span><strong :class="metric.tone">{{ metric.value ?? '—' }}</strong><button v-if="metric.label === '任务总数'" class="schedule-shortcut" @click="emit('schedules')">已开启定时 {{ counts?.schedules_enabled ?? '—' }} 个 →</button><span v-else class="footnote">{{ metric.hint }}</span></article></div></section></template>
