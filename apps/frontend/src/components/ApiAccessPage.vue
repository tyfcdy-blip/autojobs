<script setup lang="ts">
import { computed, ref } from 'vue';
import { usePagination } from '../usePagination';
import type { Api } from '../api';
import type { Session } from '../contracts';
import { taskApiRoot } from '../taskApiGuide';
import type { ApiToken } from '../apiTokenContracts';
import { formatTime } from '../presentation';
import { useAction } from '../useAction';
import { usePolling } from '../usePolling';
import AppDialog from './AppDialog.vue';
import ApiTokenEditor from './ApiTokenEditor.vue';
import PagePagination from './PagePagination.vue';
const props = defineProps<{ api: Api; user?: Session['user'] }>();
const emit = defineEmits<{ openDocuments: [] }>();
const documentsOnly = ref(false);
function openTaskDocuments(token: ApiToken) { editing.value = token; documentsOnly.value = true; editorOpen.value = true; }
const { page, pageSize, changePageSize } = usePagination();
const editorOpen = ref(false), revoking = ref<ApiToken>(), notice = ref('');
const editing = ref<ApiToken>();
const action = useAction();
function edit(token?: ApiToken) { documentsOnly.value = false; editing.value = token; editorOpen.value = true; }
const snapshot = usePolling(() => [page.value, pageSize.value], signal => props.api.apiTokens(page.value, signal, pageSize.value));
const endpoint = computed(() => taskApiRoot(location.origin, import.meta.env.BASE_URL));

function state(token: ApiToken) {
  if (token.revoked_at) return '已撤销';
  return Date.parse(token.expires_at) <= Date.now() ? '已过期' : '有效';
}
function revoke() {
  if (!revoking.value) return;
  const id = revoking.value.id;
  void action.perform(signal => props.api.revokeApiToken(id, signal), token => {
    const current = snapshot.data.value;
    if (current) snapshot.replace({ ...current, items: current.items.map(entry => entry.id === id ? token : entry) });
    revoking.value = undefined; notice.value = '令牌已撤销，后续 API 请求将被拒绝。';
  });
}
</script>
<template>
  <div class="page-heading"><div><h1>API 接入</h1><p class="muted">允许外部业务系统带令牌触发指定任务，并查询执行结果。</p></div><div class="heading-actions"><button @click="emit('openDocuments')">用户文档中心</button><button :disabled="snapshot.pending.value" @click="snapshot.refresh">刷新</button><button class="primary" @click="edit()">生成令牌</button></div></div>
  <p v-if="snapshot.error.value || action.error.value" class="alert warning" role="alert">{{ snapshot.error.value || action.error.value }}</p>
  <p v-if="notice" class="alert success" role="status">{{ notice }}</p>
  <section class="panel"><div class="section-heading"><h2>外部系统调用</h2></div><div class="mcp-connection-body"><label for="api-endpoint">API 根地址</label><input id="api-endpoint" :value="endpoint" readonly /><p class="muted">请确认此地址已配置有效 HTTPS 服务，本地 HTTP 站点须配置对应 HTTPS 入口。在请求头携带 Authorization: Bearer &lt;API令牌&gt;。请求内容使用 JSON。</p><ol><li>POST tasks/{任务ID}/runs，携带唯一 request_id 和可选本轮参数。</li><li>返回202与运行编号，表示已受理；同一请求编号重试不会重复运行。</li><li>GET runs/{运行编号} 查询状态，GET runs/{运行编号}/result 获取最终结果。</li></ol><p class="footnote">排队与执行采用原任务规则；请求成功不等于脚本成功。文件路径指向执行电脑，不会自动上传文件。不要把令牌粘贴到聊天或公开文档。</p></div></section>
  <section class="panel"><div class="section-heading"><div><h2>访问令牌</h2><p class="footnote">列表只显示令牌前缀，不提供完整令牌查询。</p></div></div>
    <div v-if="!snapshot.data.value?.items.length" class="empty-state" role="status">{{ snapshot.pending.value && !snapshot.data.value ? '正在读取令牌…' : '暂无访问令牌' }}</div>
    <div v-else class="table-scroll"><table class="device-table"><thead><tr><th>名称 / 前缀</th><th>持有人 / 范围</th><th>权限 / 可执行任务</th><th>状态</th><th>到期 / 最近使用</th><th>操作</th></tr></thead><tbody>
      <tr v-for="token in snapshot.data.value.items" :key="token.id"><td><strong>{{ token.name }}</strong><span class="cell-secondary">{{ token.prefix }}…</span></td><td>{{ token.created_by_username }}<span class="cell-secondary">{{ token.data_scope === 'platform' ? '全平台' : '仅本人任务' }}</span></td><td>{{ token.scopes.includes('runs:execute') ? '触发与查询' : '仅查询' }}<span class="cell-secondary">已授权 {{ token.allowed_task_ids.length }} 个任务</span></td><td><span class="badge" :class="state(token) === '有效' ? 'success' : 'neutral'">{{ state(token) }}</span></td><td>{{ formatTime(token.expires_at) }}<span class="cell-secondary">{{ token.last_used_at ? formatTime(token.last_used_at) : '尚未使用' }}</span></td><td><button @click="openTaskDocuments(token)">下载任务文档</button> <button :disabled="Boolean(token.revoked_at) || action.pending.value" @click="edit(token)">编辑</button> <button :disabled="Boolean(token.revoked_at) || action.pending.value" @click="revoking = token">撤销</button></td></tr>
    </tbody></table></div>
    <PagePagination v-if="snapshot.data.value" :page="page" :total="snapshot.data.value.total" :page-size="snapshot.data.value.page_size" :pending="snapshot.pending.value" @change="page = $event" @page-size-change="changePageSize" />
  </section>
  <ApiTokenEditor v-if="editorOpen" :api="api" :user="user" :token="editing" :documents-only="documentsOnly" @close="editorOpen = false" @saved="snapshot.refresh()" />
  <AppDialog v-if="revoking" title="撤销访问令牌" labelledby="mcp-revoke-title" @close="!action.pending.value && (revoking = undefined)">
    <p>确认撤销“{{ revoking.name }}”？使用此令牌的后续 API 请求将无法访问中台。</p><p class="muted">已提交的运行会继续执行；如需停止，请在运行记录中另外处理。</p>
    <p v-if="action.error.value" class="alert danger" role="alert">{{ action.error.value }}</p><div class="modal-actions"><button :disabled="action.pending.value" @click="revoking = undefined">取消</button><button class="danger" :disabled="action.pending.value" @click="revoke">{{ action.pending.value ? '正在撤销…' : '确认撤销' }}</button></div>
  </AppDialog>
</template>
<style scoped>
.panel + .panel { margin-top: 24px; }
.mcp-connection-body { padding: 0 24px 20px; }
</style>
