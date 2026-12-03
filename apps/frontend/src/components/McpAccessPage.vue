<script setup lang="ts">
import { computed, ref } from 'vue';
import { usePagination } from '../usePagination';
import type { Api } from '../api';
import type { Session } from '../contracts';
import { validateBasePath } from '../basePath';
import { mcpProfileLabels, type McpToken } from '../mcpContracts';
import { formatTime } from '../presentation';
import { useAction } from '../useAction';
import { usePolling } from '../usePolling';
import AppDialog from './AppDialog.vue';
import McpTokenEditor from './McpTokenEditor.vue';
import PagePagination from './PagePagination.vue';
const props = defineProps<{ api: Api; user?: Session['user'] }>();
const { page, pageSize, changePageSize } = usePagination();
const editorOpen = ref(false), revoking = ref<McpToken>(), notice = ref('');
const action = useAction();
const snapshot = usePolling(() => [page.value, pageSize.value], signal => props.api.mcpTokens(page.value, signal, pageSize.value));
const endpoint = computed(() => new URL(`${validateBasePath(import.meta.env.BASE_URL)}api/mcp/`, location.origin).href);
const command = computed(() => `codex mcp add autojobs --url "${endpoint.value}" --bearer-token-env-var AUTOJOBS_MCP_TOKEN`);
function state(token: McpToken) {
  if (token.revoked_at) return '已撤销';
  return Date.parse(token.expires_at) <= Date.now() ? '已过期' : '有效';
}
function revoke() {
  if (!revoking.value) return;
  const id = revoking.value.id;
  void action.perform(signal => props.api.revokeMcpToken(id, signal), token => {
    const current = snapshot.data.value;
    if (current) snapshot.replace({ ...current, items: current.items.map(entry => entry.id === id ? token : entry) });
    revoking.value = undefined; notice.value = '令牌已撤销，后续 MCP 请求将被拒绝。';
  });
}
</script>
<template>
  <div class="page-heading"><div><h1>MCP 接入</h1><p class="muted">把脚本编写、部署、定时和结果查询接入 Codex。</p></div><div class="heading-actions"><button :disabled="snapshot.pending.value" @click="snapshot.refresh">刷新</button><button class="primary" @click="editorOpen = true">生成令牌</button></div></div>
  <p v-if="snapshot.error.value || action.error.value" class="alert warning" role="alert">{{ snapshot.error.value || action.error.value }}</p>
  <p v-if="notice" class="alert success" role="status">{{ notice }}</p>
  <section class="panel"><div class="section-heading"><h2>连接到当前中台</h2></div>
    <div class="mcp-connection-body">
    <label for="mcp-endpoint">远程 MCP 地址</label><input id="mcp-endpoint" :value="endpoint" readonly />
    <p class="muted">将 Skill 安装到 Codex，并在本机设置令牌环境变量 AUTOJOBS_MCP_TOKEN，然后注册此地址：</p><pre class="mcp-command">{{ command }}</pre>
    <p class="footnote">令牌只授权当前中台。文件参数指向执行电脑；脚本包从使用者电脑上传。设置定时后，Codex 关闭也会继续调度。</p>
    </div>
  </section>
  <section class="panel"><div class="section-heading"><div><h2>访问令牌</h2><p class="footnote">列表只显示令牌前缀，不提供完整令牌查询。</p></div></div>
    <div v-if="!snapshot.data.value?.items.length" class="empty-state" role="status">{{ snapshot.pending.value && !snapshot.data.value ? '正在读取令牌…' : '暂无访问令牌' }}</div>
    <div v-else class="table-scroll"><table class="device-table"><thead><tr><th>名称 / 前缀</th><th>持有人 / 范围</th><th>权限</th><th>状态</th><th>到期 / 最近使用</th><th>操作</th></tr></thead><tbody>
      <tr v-for="token in snapshot.data.value.items" :key="token.id"><td><strong>{{ token.name }}</strong><span class="cell-secondary">{{ token.prefix }}…</span></td><td>{{ token.created_by_username }}<span class="cell-secondary">{{ token.data_scope === 'platform' ? '全平台' : '仅本人任务' }}</span></td><td>{{ mcpProfileLabels[token.profile] }}</td><td><span class="badge" :class="state(token) === '有效' ? 'success' : 'neutral'">{{ state(token) }}</span></td><td>{{ formatTime(token.expires_at) }}<span class="cell-secondary">{{ token.last_used_at ? formatTime(token.last_used_at) : '尚未使用' }}</span></td><td><button :disabled="Boolean(token.revoked_at) || action.pending.value" @click="revoking = token">撤销</button></td></tr>
    </tbody></table></div>
    <PagePagination v-if="snapshot.data.value" :page="page" :total="snapshot.data.value.total" :page-size="snapshot.data.value.page_size" :pending="snapshot.pending.value" @change="page = $event" @page-size-change="changePageSize" />
  </section>
  <McpTokenEditor v-if="editorOpen" :api="api" :user="user" @close="editorOpen = false" @created="snapshot.refresh()" />
  <AppDialog v-if="revoking" title="撤销访问令牌" labelledby="mcp-revoke-title" @close="!action.pending.value && (revoking = undefined)">
    <p>确认撤销“{{ revoking.name }}”？使用此令牌的后续 MCP 请求将无法访问中台。</p><p class="muted">已提交的任务和已有定时会继续执行；如需停止，请在任务管理中另外处理。</p>
    <p v-if="action.error.value" class="alert danger" role="alert">{{ action.error.value }}</p><div class="modal-actions"><button :disabled="action.pending.value" @click="revoking = undefined">取消</button><button class="danger" :disabled="action.pending.value" @click="revoke">{{ action.pending.value ? '正在撤销…' : '确认撤销' }}</button></div>
  </AppDialog>
</template>
<style scoped>
.panel + .panel { margin-top: 24px; }
.mcp-connection-body { padding: 0 24px 20px; }
.mcp-command { padding: 16px; border-radius: 8px; background: #f4f6f8; white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.7; }
</style>
