<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue';
import type { Api } from '../api';
import type { Session } from '../contracts';
import { mcpProfileDescriptions, mcpProfileLabels, type McpProfile, type McpDataScope } from '../mcpContracts';
import { useAction } from '../useAction';
import AppDialog from './AppDialog.vue';
const props = defineProps<{ api: Api; user?: Session['user'] }>();
const availableProfiles = computed(() => Object.entries(mcpProfileLabels).filter(([key]) => key !== 'admin' || props.user?.role === 'admin'));
const readScope = ref<McpDataScope>('personal');
const emit = defineEmits<{ close: []; created: [] }>();
const name = ref(''), profile = ref<McpProfile>('operator'), days = ref(90);
const validation = ref(''), secret = ref(''), visible = ref(false), copyStatus = ref('');
const { pending, error, perform } = useAction();
function save() {
  validation.value = '';
  if (!name.value.trim() || name.value.length > 80 || /[\u0000-\u001f\u007f]/.test(name.value)) {
    validation.value = '名称请填写 1–80 个字符，不含控制字符。'; return;
  }
  if (!Number.isInteger(days.value) || days.value < 1 || days.value > 365) {
    validation.value = '有效期请填写 1–365 的整数天数。'; return;
  }
  const dataScope = profile.value === 'admin' ? 'platform' : profile.value === 'readonly' && props.user?.role === 'admin' ? readScope.value : 'personal';
  void perform(signal => props.api.createMcpToken({ name: name.value.trim(), profile: profile.value, data_scope: dataScope, expires_in_days: days.value }, signal), result => {
    secret.value = result.token; emit('created');
  });
}
async function copyToken() {
  copyStatus.value = '';
  try { await navigator.clipboard.writeText(secret.value); copyStatus.value = '已复制令牌。'; }
  catch { copyStatus.value = '复制失败，可点击显示后手动复制。'; }
}
function close() { if (!pending.value) { secret.value = ''; emit('close'); } }
onBeforeUnmount(() => { secret.value = ''; });
</script>
<template>
  <AppDialog title="生成 MCP 令牌" labelledby="mcp-token-title" @close="close">
    <template v-if="secret">
      <p class="alert success" role="status">令牌已生成。完整令牌仅显示一次，请妥善保存；使用此令牌的操作归属当前账号。</p>
      <label for="mcp-secret">认证令牌</label>
      <input id="mcp-secret" :value="secret" :type="visible ? 'text' : 'password'" readonly autocomplete="off" spellcheck="false" />
      <div class="inline-actions"><button @click="visible = !visible">{{ visible ? '隐藏令牌' : '显示令牌' }}</button><button class="primary" @click="copyToken">复制令牌</button></div>
      <p v-if="copyStatus" role="status" class="footnote">{{ copyStatus }}</p>
      <p class="muted">通过本机环境变量 AUTOJOBS_MCP_TOKEN 配置认证。不要写入脚本、Skill 或共享文档。丢失后可撤销并重新生成。</p>
      <div class="modal-actions"><button @click="close">已保存，关闭</button></div>
    </template>
    <form v-else @submit.prevent="save">
      <p class="muted">令牌归当前登录账号{{ user ? `“${user.username}”` : '' }}所有。个人范围包括该账号从网页或其他令牌创建的任务；更换令牌不会改变任务归属。</p>
      <p v-if="validation || error" class="alert danger" role="alert">{{ validation || error }}</p>
      <label for="mcp-token-name">名称 / 用途</label><input id="mcp-token-name" v-model="name" required maxlength="80" :disabled="pending" placeholder="例如：我的 Codex 开发令牌" />
      <label for="mcp-token-profile">操作权限</label><select id="mcp-token-profile" v-model="profile" :disabled="pending"><option v-for="([key, label]) in availableProfiles" :key="key" :value="key">{{ label }}</option></select>
      <template v-if="profile === 'readonly' && user?.role === 'admin'"><label for="mcp-token-scope">查看范围</label><select id="mcp-token-scope" v-model="readScope" :disabled="pending"><option value="personal">仅本人任务</option><option value="platform">全平台</option></select></template>
      <p v-else class="footnote">数据范围：{{ profile === 'admin' ? '全平台' : '仅本人任务' }}</p>
      <p class="footnote">{{ mcpProfileDescriptions[profile] }} 所有档位均不能通过 MCP 生成或撤销令牌。</p>
      <label for="mcp-token-days">有效期（天）</label><input id="mcp-token-days" v-model.number="days" type="number" min="1" max="365" step="1" required :disabled="pending" />
      <div class="modal-actions"><button type="button" :disabled="pending" @click="close">取消</button><button type="submit" class="primary" :disabled="pending">{{ pending ? '正在生成…' : '生成令牌' }}</button></div>
    </form>
  </AppDialog>
</template>
