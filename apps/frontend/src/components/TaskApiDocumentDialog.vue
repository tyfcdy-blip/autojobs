<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { errorMessage, type Api } from '../api';
import type { Session } from '../contracts';
import type { Task } from '../platformContracts';
import type { ApiToken } from '../apiTokenContracts';
import { taskTokenAccess } from '../taskApiAccess';
import { downloadTaskApiGuide } from '../taskApiGuide';
import AppDialog from './AppDialog.vue';
import ApiTokenEditor from './ApiTokenEditor.vue';

const props = defineProps<{ api: Api; task: Task; user?: Session['user'] }>();
const emit = defineEmits<{ close: [] }>();
const creating = ref(false), tokens = ref<ApiToken[]>([]), loading = ref(false), error = ref(''), selected = ref(''), notice = ref('');
const selectedToken = computed(() => tokens.value.find(token => token.id === selected.value));
const canDownload = computed(() => selectedToken.value && taskTokenAccess(selectedToken.value, props.task).available);
let controller: AbortController | undefined;
async function loadTokens() {
  controller?.abort(); const request = new AbortController(); controller = request;
  loading.value = true; error.value = ''; tokens.value = []; selected.value = '';
  try {
    const collected = new Map<string, ApiToken>(); let page = 1; let total: number | undefined;
    while (true) {
      const result = await props.api.apiTokens(page, request.signal, 50);
      if (request.signal.aborted) return;
      if (total === undefined) total = result.total;
      if (total > 10000 || result.total !== total || result.page !== page || !result.items.length && collected.size < total) throw new Error('TOKEN_LIST_CHANGED');
      const previous = collected.size;
      for (const token of result.items) collected.set(token.id, token);
      if (result.items.length && previous === collected.size) throw new Error('TOKEN_LIST_CHANGED');
      if (page * result.page_size >= total) break;
      page++;
    }
    if (collected.size !== total) throw new Error('TOKEN_LIST_CHANGED');
    tokens.value = [...collected.values()];
  } catch (cause) { if (!request.signal.aborted) error.value = errorMessage(cause); }
  finally { if (!request.signal.aborted) loading.value = false; }
}
function download() {
  const token = selectedToken.value;
  if (!token || !taskTokenAccess(token, props.task).available) { notice.value = '该令牌当前不可用于此任务，请重新选择。'; return; }
  try {
    downloadTaskApiGuide(props.task, { execute: token.scopes.includes('runs:execute'), status: 'active' });
    notice.value = '已请求下载当前任务的 API 文档，请在浏览器下载列表确认。';
  } catch { error.value = '文档下载失败，请重试或检查浏览器下载权限。'; }
}
function finishCreation() { creating.value = false; void loadTokens(); }
onMounted(loadTokens);
onBeforeUnmount(() => controller?.abort());
</script>
<template>
  <ApiTokenEditor v-if="creating" :api="api" :user="user" :fixed-task="task" @close="finishCreation" />
  <AppDialog v-else title="下载任务 API 文档" labelledby="task-api-document-title" @close="emit('close')">
    <p><strong>{{ task.name }}</strong></p>
    <p class="muted">选择已授权此任务的令牌，或创建仅授权此任务的新令牌。下载不会修改任务、定时或既有令牌。</p>
    <p class="notice">文档使用令牌占位符，不包含完整令牌和任务默认参数值。已有令牌原文无法找回，请在调用方使用此前保存的令牌。</p>
    <p v-if="notice" role="status" class="alert success">{{ notice }}</p>
    <p v-if="loading" role="status">正在读取 API 令牌…</p>
    <p v-else-if="error" role="alert" class="alert warning">{{ error }} <button @click="loadTokens">重试</button></p>
    <template v-else><label for="task-api-token">选择已有令牌</label>
      <select id="task-api-token" v-model="selected"><option value="">请选择令牌</option><option v-for="token in tokens" :key="token.id" :value="token.id" :disabled="!taskTokenAccess(token, task).available">{{ token.name }} · {{ token.created_by_username }} · {{ taskTokenAccess(token, task).label }}</option></select>
      <p v-if="!tokens.length" class="footnote">暂无可见的 API 令牌，可为此任务创建新令牌。</p>
      <p v-if="selectedToken" class="footnote">{{ taskTokenAccess(selectedToken, task).label }}。有效期至 {{ new Date(selectedToken.expires_at).toLocaleString('zh-CN') }}。</p>
    </template>
    <div class="modal-actions task-api-actions"><button @click="creating = true">创建新令牌</button><button class="primary" :disabled="loading || Boolean(error) || !canDownload" @click="download">下载当前任务文档</button></div>
  </AppDialog>
</template>
<style scoped>.task-api-actions{flex-wrap:wrap}.task-api-actions button{max-width:100%}select{max-width:100%}</style>
