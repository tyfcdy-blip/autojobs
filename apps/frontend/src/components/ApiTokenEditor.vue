<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import type { Api } from '../api';
import type { Session } from '../contracts';
import type { Task } from '../platformContracts';
import type { ApiDataScope, ApiToken, ApiTokenInput } from '../apiTokenContracts';
import { ApiError, errorMessage } from '../api';
import { useAction } from '../useAction';
import { downloadTaskApiGuide } from '../taskApiGuide';
import AppDialog from './AppDialog.vue';
const props = defineProps<{ api: Api; user?: Session['user']; token?: ApiToken; documentsOnly?: boolean; fixedTask?: Task }>();
const emit = defineEmits<{ close: []; saved: [] }>();
const name = ref(props.token?.name || (props.fixedTask ? `${props.fixedTask.name.slice(0, 65)} API` : '')), scope = ref<ApiDataScope>(props.token?.data_scope || 'personal');
const selected = ref<string[]>([...(props.token?.allowed_task_ids || (props.fixedTask ? [props.fixedTask.id] : []))]), execute = ref(props.token ? props.token.scopes.includes('runs:execute') : true);
const days = ref(90), resetExpiry = ref(false), validation = ref(''), tasks = ref<Task[]>([]), loading = ref(true), loadError = ref('');
const secret = ref(''), visible = ref(false), copyStatus = ref('');
const action = useAction();
let controller: AbortController | undefined;
const ownerId = computed(() => props.token?.created_by || props.user?.id);
const available = computed(() => tasks.value.filter(task => (!props.fixedTask || task.id === props.fixedTask.id) && (scope.value === 'platform' || task.created_by === ownerId.value) && (!props.documentsOnly || props.token?.allowed_task_ids.includes(task.id))));
const selectedTasks = computed(() => available.value.filter(task => selected.value.includes(task.id)));
const downloadNotice = ref(''), downloadError = ref('');
function download(task: Task) {
  downloadNotice.value = ''; downloadError.value = '';
  try {
    const status = props.token?.revoked_at ? 'revoked' : props.token && Date.parse(props.token.expires_at) <= Date.now() ? 'expired' : props.documentsOnly || secret.value ? 'active' : 'draft';
    downloadTaskApiGuide(task, { execute: execute.value, status });
    downloadNotice.value = `已请求下载“${task.name}”的接入文档，请在浏览器下载列表确认。`;
  } catch { downloadError.value = '文档下载失败，请重试或检查浏览器下载权限。'; }
}
const unavailableIds = computed(() => selected.value.filter(id => !available.value.some(task => task.id === id)));
watch(scope, () => { selected.value = props.fixedTask ? [props.fixedTask.id] : selected.value.filter(id => available.value.some(task => task.id === id)); });
async function loadTasks() {
  controller?.abort(); const current = new AbortController(); controller = current; loading.value = true; loadError.value = '';
  try {
    const collected = new Map<string, Task>(); let page = 1; let expectedTotal: number | undefined;
    while (true) {
      const result = await props.api.tasks(page, current.signal);
      if (current.signal.aborted) return;
      if (result.total > 10000 || page > 1000) throw new ApiError(422, '任务超过可选择上限，请先整理任务范围。');
      if (expectedTotal === undefined) expectedTotal = result.total;
      if (result.total !== expectedTotal) throw new ApiError(409, '任务列表已变化，请重新读取后再配置授权。');
      const previousCount = collected.size;
      for (const task of result.items) collected.set(task.id, task);
      if (result.items.length && collected.size === previousCount) throw new ApiError(409, '任务分页没有进展，请重新读取。');
      if (result.page !== page || (!result.items.length && collected.size < result.total)) throw new Error('INVALID_TASK_PAGE');
      if (page * result.page_size >= result.total) break;
      page += 1;
    }
    if (collected.size !== expectedTotal) throw new ApiError(409, '任务列表已变化，请重新读取后再配置授权。');
    tasks.value = [...collected.values()];
  } catch (error) { if (!current.signal.aborted) loadError.value = errorMessage(error); }
  finally { if (!current.signal.aborted) loading.value = false; }
}
function close() { if (!action.pending.value) { secret.value = ''; emit('close'); } }
function save() {
  if (props.documentsOnly) return;
  validation.value = '';
  if (loading.value || loadError.value) { validation.value = '请先完成可授权任务的读取。'; return; }
  if (!name.value.trim() || name.value.length > 80 || /[\u0000-\u001f\u007f]/.test(name.value)) { validation.value = '名称请填写1–80个字符，不含控制字符。'; return; }
  if ((!props.token || resetExpiry.value) && (!Number.isInteger(days.value) || days.value < 1 || days.value > 365)) { validation.value = '有效期请填写1–365的整数天数。'; return; }
  if (props.fixedTask && (selected.value.length !== 1 || selected.value[0] !== props.fixedTask.id || !available.value.some(task => task.id === props.fixedTask!.id))) { validation.value = '请在可授权范围内选择当前任务；管理员为他人的任务创建令牌时须显式选择全平台范围。'; return; }
  if (selected.value.length > 500) { validation.value = '单个令牌最多授权500个任务。'; return; }
  if (unavailableIds.value.length) { validation.value = '请先移除失效或当前范围内不可授权的任务。'; return; }
  const body: ApiTokenInput = { name: name.value.trim(), data_scope: scope.value, scopes: execute.value ? ['runs:read','runs:execute'] : ['runs:read'], allowed_task_ids: [...selected.value] };
  if (!props.token || resetExpiry.value) body.expires_in_days = days.value;
  if (props.token) void action.perform(signal => props.api.updateApiToken(props.token!.id, body, signal), () => { emit('saved'); emit('close'); });
  else void action.perform(signal => props.api.createApiToken(body, signal), result => { secret.value = result.token; emit('saved'); });
}
async function copyToken() { try { await navigator.clipboard.writeText(secret.value); copyStatus.value = '已复制令牌。'; } catch { copyStatus.value = '复制失败，可显示后手动复制。'; } }
onMounted(loadTasks);
onBeforeUnmount(() => { controller?.abort(); secret.value = ''; });
</script>
<template>
<AppDialog :title="documentsOnly ? '下载任务接入文档' : token ? '编辑 API 令牌' : '生成 API 令牌'" labelledby="api-token-title" @close="close">
  <p v-if="downloadNotice" class="alert success" role="status">{{ downloadNotice }}</p>
  <p v-if="downloadError" class="alert danger" role="alert">{{ downloadError }}</p>
  <template v-if="documentsOnly">
    <p class="muted">下载当前授权任务的参数配置快照，不修改令牌或授权。文档不含令牌和任务默认参数值。</p>
    <p v-if="token?.revoked_at || (token && Date.parse(token.expires_at) <= Date.now())" class="alert warning">该令牌已撤销或过期，文档仅供参考，下载不会恢复访问权限。</p>
    <p v-if="!execute" class="footnote">此令牌仅查询，不能提交任务；只能查询本令牌自己的历史运行。</p>
    <p v-if="loading" role="status">正在读取任务…</p>
    <p v-else-if="loadError" class="alert warning" role="alert">{{ loadError }} <button @click="loadTasks">重试</button></p>
    <p v-else-if="!available.length" class="empty-state" role="status">暂无当前可见且在此令牌白名单内的任务。已移除、已删除或无权查看的任务不提供文档。</p>
    <div v-else class="api-task-options"><div v-for="task in available" :key="task.id" class="guide-task-row"><span>{{ task.name }}</span><button @click="download(task)">下载接入文档</button></div></div>
    <div class="modal-actions"><button @click="close">关闭</button></div>
  </template>
  <template v-else-if="secret"><p class="alert success" role="status">令牌已生成，完整令牌仅显示一次，请妥善保存。</p><label for="api-secret">认证令牌</label><input id="api-secret" :value="secret" :type="visible ? 'text' : 'password'" readonly autocomplete="off" spellcheck="false" /><div class="inline-actions"><button @click="visible = !visible">{{ visible ? '隐藏令牌' : '显示令牌' }}</button><button @click="copyToken">复制令牌</button></div><p v-if="copyStatus" role="status">{{ copyStatus }}</p><p class="footnote">仅在外部系统安全配置中保存，使用 Authorization: Bearer 传递，不写入聊天或业务脚本。</p><p class="footnote">可继续下载已选择任务的接入文档；文档不含完整令牌。</p><div class="api-task-options"><div v-for="task in selectedTasks" :key="task.id" class="guide-task-row"><span>{{ task.name }}</span><button @click="download(task)">下载接入文档</button></div></div><div class="modal-actions"><button @click="close">已保存，关闭</button></div></template>
  <form v-else @submit.prevent="save">
    <p class="muted">{{ token ? '编辑不会更换令牌原文，保存后授权立即生效。' : '令牌归当前账号所有，仅允许调用指定任务。' }} 修改授权不会取消已提交的运行；移除任务后仍可查询本令牌自己的历史结果。</p>
    <p v-if="validation || action.error.value" class="alert danger" role="alert">{{ validation || action.error.value }}</p>
    <label for="api-token-name">名称 / 调用系统</label><input id="api-token-name" v-model="name" maxlength="80" required :disabled="action.pending.value" />
    <label for="api-token-scope">任务授权范围</label><select id="api-token-scope" v-model="scope" :disabled="action.pending.value || user?.role !== 'admin'"><option value="personal">仅签发人本人的任务</option><option v-if="user?.role === 'admin'" value="platform">全平台任务</option></select>
    <p v-if="fixedTask" class="notice">仅授权当前任务：{{ fixedTask.name }}。管理员为他人的任务创建令牌时，请选择全平台范围；白名单仍仅包含这一个任务。</p><p class="footnote">授权始终受签发账号当前权限上限限制；管理员编辑他人令牌也不能突破该账号的任务权限。</p><label class="checkbox-row"><input v-model="execute" type="checkbox" :disabled="action.pending.value" />允许触发运行</label><p class="footnote">始终保留本令牌的历史运行查询权限；不允许修改脚本、定时、电脑或机器人。</p>
    <fieldset :disabled="action.pending.value || loading"><legend>{{ fixedTask ? '可执行任务（仅当前任务）' : '可执行任务（可多选）' }}</legend><p v-if="loading" role="status">正在读取可授权任务…</p><p v-else-if="loadError" class="alert warning" role="alert">{{ loadError }} <button type="button" @click="loadTasks">重试</button></p><p v-else-if="!available.length" class="muted">当前范围暂无可授权任务。</p><div class="api-task-options"><div v-for="task in available" :key="task.id" class="guide-task-row"><label class="checkbox-row"><input v-model="selected" :value="task.id" type="checkbox" :disabled="Boolean(fixedTask)" />{{ task.name }} <span class="footnote">{{ task.created_by_username || '历史任务' }}</span></label><button type="button" :disabled="!selected.includes(task.id) || Boolean(loadError)" @click="download(task)">下载接入文档</button></div></div><p v-for="id in unavailableIds" :key="id" class="alert warning">失效或不可授权的任务：{{ id }} <button type="button" @click="selected = selected.filter(value => value !== id)">移除</button></p></fieldset>
    <p class="footnote">下载不代表授权；未保存的选择须保存后生效。已选择{{ selected.length }}个任务；未选择任何任务时不能触发运行。切换范围会移除不再可授权的选择。</p>
    <label v-if="token" class="checkbox-row"><input v-model="resetExpiry" type="checkbox" :disabled="action.pending.value" />重新设置有效期（从本次保存时起计算）</label>
    <template v-if="!token || resetExpiry"><label for="api-token-days">有效期（天）</label><input id="api-token-days" v-model.number="days" type="number" min="1" max="365" step="1" required :disabled="action.pending.value" /></template><p v-else class="footnote">保留当前到期时间，不自动延长。</p>
    <div class="modal-actions"><button type="button" :disabled="action.pending.value" @click="close">取消</button><button type="submit" class="primary" :disabled="action.pending.value || loading || Boolean(loadError)">{{ action.pending.value ? '正在保存…' : token ? '保存修改' : '生成令牌' }}</button></div>
  </form>
</AppDialog>
</template>
<style scoped>.guide-task-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin: 8px 0; } .guide-task-row button { flex-shrink: 0; } .api-task-options { max-height: 260px; overflow-y: auto; } fieldset { border: 1px solid #dce2e8; border-radius: 8px; padding: 12px; margin-top: 18px; }</style>
