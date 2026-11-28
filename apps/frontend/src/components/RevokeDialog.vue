<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue';
import type { Api } from '../api';
import { errorMessage } from '../api';
import type { Device } from '../contracts';
import AppDialog from './AppDialog.vue';

const props = defineProps<{ api: Api; device: Device }>();
const emit = defineEmits<{ close: []; revoked: [device: Device] }>();
const pending = ref(false), error = ref('');
let controller: AbortController | undefined;
async function revoke() {
  if (pending.value) return;
  controller = new AbortController(); pending.value = true; error.value = '';
  try { const result = await props.api.revoke(props.device.id, controller.signal); if (!controller.signal.aborted) emit('revoked', result); }
  catch (failure) { if (!controller.signal.aborted) error.value = errorMessage(failure); }
  finally { pending.value = false; }
}
onBeforeUnmount(() => controller?.abort());
</script>

<template>
  <AppDialog title="撤销电脑连接" labelledby="revoke-title" @close="emit('close')">
    <p>确定撤销 <strong>{{ device.name }}</strong> 与中台的连接？</p>
    <div class="alert warning">撤销后不再接收这台电脑的心跳。此操作不会远程停止电脑上正在运行的本机脚本。执行端会保留旧凭据和诊断信息；再次接入前，请按执行端恢复说明处理旧连接，再使用新配对码。</div>
    <p v-if="error" class="alert danger" role="alert">{{ error }}</p>
    <div class="modal-actions"><button autofocus @click="emit('close')">取消</button><button class="destructive" :disabled="pending" @click="revoke">{{ pending ? '正在撤销…' : '确认撤销' }}</button></div>
  </AppDialog>
</template>
