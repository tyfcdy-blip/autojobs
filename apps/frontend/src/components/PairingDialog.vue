<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue';
import type { Api } from '../api';
import { errorMessage } from '../api';
import type { PairingCode } from '../contracts';
import { formatTime } from '../presentation';
import AppDialog from './AppDialog.vue';

const props = defineProps<{ api: Api }>();
const emit = defineEmits<{ close: [] }>();
const name = ref(''), pairing = ref<PairingCode | null>(null), pending = ref(false), error = ref(''), copyStatus = ref(''), expired = ref(false);
const now = ref(Date.now());
let controller: AbortController | undefined, timer: ReturnType<typeof setInterval> | undefined;
let disposed = false;
const remaining = computed(() => pairing.value ? Math.max(0, Math.ceil((Date.parse(pairing.value.expires_at) - now.value) / 1000)) : 0);
const remainingLabel = computed(() => `${Math.floor(remaining.value / 60)} 分 ${remaining.value % 60} 秒`);
function tick() {
  now.value = Date.now();
  if (pairing.value && remaining.value <= 0) { pairing.value = null; expired.value = true; copyStatus.value = ''; clearInterval(timer); }
}
async function generate() {
  if (pending.value || !name.value.trim() || name.value.trim().length > 80) return;
  controller = new AbortController(); pending.value = true; error.value = ''; expired.value = false;
  try {
    const result = await props.api.pairingCode(name.value.trim(), controller.signal);
    if (controller.signal.aborted || disposed) return;
    pairing.value = result; tick();
    if (pairing.value) timer = setInterval(tick, 1000);
  } catch (failure) { if (!controller.signal.aborted) error.value = errorMessage(failure); }
  finally { pending.value = false; }
}
async function copy() {
  if (!pairing.value || remaining.value <= 0) return;
  try {
    await navigator.clipboard.writeText(pairing.value.code);
    if (!disposed && pairing.value) copyStatus.value = '配对码已复制。请只粘贴到目标电脑的执行端。';
  } catch { if (!disposed) copyStatus.value = '未能访问剪贴板，请手动选择并复制上方配对码。'; }
}
onBeforeUnmount(() => { disposed = true; controller?.abort(); clearInterval(timer); pairing.value = null; });
</script>

<template>
  <AppDialog title="连接执行电脑" labelledby="pairing-title" @close="emit('close')">
    <template v-if="pairing">
      <p>在 <strong>{{ pairing.device_name }}</strong> 的执行端中输入以下配对码。</p>
      <p class="notice">仅显示本次。关闭后无法再次查看；每个配对码只能连接一台电脑。</p>
      <div class="pair-code" aria-label="一次性配对码">{{ pairing.code }}</div>
      <div class="pair-expiry"><span>剩余 {{ remainingLabel }}</span><span class="muted">{{ formatTime(pairing.expires_at) }} 到期</span></div>
      <p v-if="copyStatus" role="status" class="notice">{{ copyStatus }}</p>
      <div class="modal-actions"><button @click="emit('close')">完成</button><button class="primary" @click="copy">复制配对码</button></div>
    </template>
    <form v-else @submit.prevent="generate">
      <p>为这台电脑设置一个便于识别的名称，再到执行端完成配对。</p>
      <p v-if="expired" class="alert warning" role="status">配对码已过期并清除。需要连接时，请重新生成。</p>
      <label for="device-name">电脑名称</label>
      <input id="device-name" v-model="name" autofocus required maxlength="80" :disabled="pending" placeholder="例如：财务执行电脑" />
      <p class="footnote">名称最多 80 个字符；配对完成后电脑才会出现在列表中。</p>
      <p v-if="error" role="alert" class="alert danger">{{ error }}</p>
      <div class="modal-actions"><button type="button" @click="emit('close')">取消</button><button class="primary" :disabled="pending || !name.trim()">{{ pending ? '正在生成…' : '生成配对码' }}</button></div>
    </form>
  </AppDialog>
</template>
