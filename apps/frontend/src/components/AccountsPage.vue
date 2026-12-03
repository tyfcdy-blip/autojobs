<script setup lang="ts">
import { ref } from 'vue';
import { usePagination } from '../usePagination';
import type { Api } from '../api';
import { accountRoleLabels, type Account } from '../accountContracts';
import { formatTime } from '../presentation';
import { usePolling } from '../usePolling';
import AccountEditor from './AccountEditor.vue';
import PasswordResetDialog from './PasswordResetDialog.vue';
import PagePagination from './PagePagination.vue';
const props = defineProps<{ api: Api; currentUserId: string }>();
const { page, pageSize, changePageSize } = usePagination();
const editorOpen = ref(false), editing = ref<Account>(), resetting = ref<Account>(), notice = ref('');
const snapshot = usePolling(() => [page.value, pageSize.value], signal => props.api.accounts(page.value, signal, pageSize.value));
function edit(account?: Account) { editing.value = account; editorOpen.value = true; }
function saved(account: Account) {
  editorOpen.value = false; notice.value = `账号“${account.username}”已保存。`;
  // 丢弃保存前仍在途的列表响应，避免回写旧权限状态。
  const current = snapshot.data.value;
  if (current) snapshot.replace({ ...current, items: current.items.map(entry => entry.id === account.id ? account : entry) });
  void snapshot.refresh();
}
</script>
<template>
  <div class="page-heading"><div><h1>账号管理</h1><p class="muted">管理登录身份及权限，任务归属始终记录在创建账号下。</p></div><div class="heading-actions"><button :disabled="snapshot.pending.value" @click="snapshot.refresh">刷新</button><button class="primary" @click="edit()">新增账号</button></div></div>
  <p v-if="snapshot.error.value" class="alert warning" role="alert">{{ snapshot.error.value }} <button :disabled="snapshot.pending.value" @click="snapshot.refresh">重试</button></p>
  <p v-if="notice" class="alert success" role="status">{{ notice }}</p>
  <section class="panel"><div class="section-heading"><div><h2>账号列表</h2><p class="footnote">停用账号会撤销其访问权限；任务和历史记录保留，定时需要另行暂停。</p></div></div>
    <div v-if="!snapshot.data.value?.items.length" class="empty-state" role="status">{{ snapshot.pending.value && !snapshot.data.value ? '正在读取账号…' : '暂无账号' }}</div>
    <div v-else class="table-scroll"><table class="device-table"><thead><tr><th>账号</th><th>角色</th><th>状态</th><th>创建时间</th><th>操作</th></tr></thead><tbody>
      <tr v-for="account in snapshot.data.value.items" :key="account.id"><td><strong>{{ account.username }}</strong><span v-if="account.id === currentUserId" class="cell-secondary">当前账号</span></td><td>{{ accountRoleLabels[account.role] }}</td><td><span class="badge" :class="account.is_active ? 'success' : 'neutral'">{{ account.is_active ? '启用' : '停用' }}</span></td><td>{{ formatTime(account.created_at) }}</td><td><div class="inline-actions"><button :disabled="account.id === currentUserId" @click="edit(account)">编辑权限</button><button @click="resetting = account">重置密码</button></div></td></tr>
    </tbody></table></div>
    <PagePagination v-if="snapshot.data.value" :page="page" :total="snapshot.data.value.total" :page-size="snapshot.data.value.page_size" :pending="snapshot.pending.value" @change="page = $event" @page-size-change="changePageSize" />
  </section>
  <AccountEditor v-if="editorOpen" :api="api" :account="editing" :current-user-id="currentUserId" @close="editorOpen = false" @saved="saved" />
  <PasswordResetDialog v-if="resetting" :api="api" :account="resetting" @close="resetting = undefined" @saved="resetting = undefined; notice = '密码已重置，原会话和令牌已撤销。'; snapshot.refresh()" />
</template>
