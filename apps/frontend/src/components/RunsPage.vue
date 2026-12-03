<script setup lang="ts">
import { ref, watch } from 'vue';
import { usePagination } from '../usePagination';
import type { Api } from '../api';
import { formatTime } from '../presentation';
import { sourceLabels, operationLabels, runLabels, runTone } from '../runPresentation';
import { usePolling } from '../usePolling';
import RunDetail from './RunDetail.vue';
import PagePagination from './PagePagination.vue';
import { useDetailNavigation } from '../useDetailNavigation';
const props = defineProps<{ api: Api; taskId?: string }>();
const emit = defineEmits<{ openRun: [id: string] }>();
const { page, pageSize, changePageSize } = usePagination();
const state = ref(''), operation = ref(''), source = ref('');
const { selectedId, open, close } = useDetailNavigation();
function selectRun(id: string) { if (props.taskId) emit('openRun', id); else void open(id); }
watch([state, operation, source], () => { page.value = 1; });
const { data: runs, error, pending, refresh } = usePolling(() => [page.value, pageSize.value, state.value, operation.value, source.value, props.taskId], signal => props.api.runs(page.value, { state: state.value, operation: operation.value, source: source.value, task_id: props.taskId }, signal, pageSize.value), 3000);
</script>
<template><RunDetail v-if="selectedId" :key="selectedId" :api="api" :run-id="selectedId" @close="close" @changed="refresh" /><template v-else><div class="page-heading"><div><h1>运行记录</h1><p class="muted">每一轮独立留痕，查看进度、脚本返回值和执行日志。</p></div><button :disabled="pending" @click="refresh">刷新</button></div>
  <div class="filter-bar"><div><label for="run-source">触发来源</label><select id="run-source" v-model="source"><option value="">全部来源</option><option v-for="(label, key) in sourceLabels" :key="key" :value="key">{{ label }}</option></select></div><div><label for="run-state">运行状态</label><select id="run-state" v-model="state"><option value="">全部状态</option><option v-for="(label, key) in runLabels" :key="key" :value="key">{{ label }}</option></select></div><div><label for="run-operation">操作类型</label><select id="run-operation" v-model="operation"><option value="">全部类型</option><option v-for="(label, key) in operationLabels" :key="key" :value="key">{{ label }}</option></select></div></div>
  <p v-if="error" class="alert warning" role="alert">{{ error }}</p><section class="panel" :aria-busy="pending"><div v-if="!runs || !runs.items.length" class="empty-state" role="status"><h3>{{ pending && !runs ? '正在读取运行记录…' : '暂无匹配的运行记录' }}</h3><p class="muted">在任务管理中发起运行，或等待下一次定时触发。</p></div><div v-else class="table-scroll"><table class="device-table"><thead><tr><th>任务</th><th>状态</th><th>类型与来源</th><th>提交时间</th><th>操作</th></tr></thead><tbody><tr v-for="run in runs.items" :key="run.id" :class="{ selected: selectedId === run.id }"><td><strong>{{ run.task_name }}</strong><span class="cell-secondary">{{ run.message || '等待执行端报告' }}</span></td><td><span class="badge" :class="runTone(run.state)">{{ runLabels[run.state] }}</span></td><td>{{ operationLabels[run.operation] }}<span class="cell-secondary">{{ sourceLabels[run.source] }}</span></td><td>{{ formatTime(run.requested_at) }}</td><td><button class="link-button" :aria-label="`查看运行：${run.id}`" @click="selectRun(run.id)">查看详情</button></td></tr></tbody></table></div><PagePagination v-if="runs" :page="page" :total="runs.total" :page-size="runs.page_size" :pending="pending" @change="page = $event" @page-size-change="changePageSize" /></section>
  </template>
</template>

