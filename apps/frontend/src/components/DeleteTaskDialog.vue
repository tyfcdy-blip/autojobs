<script setup lang="ts">
import type { Api } from '../api';
import { useAction } from '../useAction';
import AppDialog from './AppDialog.vue';
const props = defineProps<{ api: Api; taskId: string; taskName: string }>();
const emit = defineEmits<{ close: []; deleted: [] }>();
const { pending, error, perform } = useAction();
function remove() {
  void perform(signal => props.api.deleteTask(props.taskId, signal), () => emit('deleted'));
}
</script>

<template>
  <AppDialog title="删除任务？" labelledby="delete-task-title" @close="!pending && emit('close')">
    <p>删除“{{ taskName }}”后，任务将从列表移除并停止后续定时。历史运行记录与脚本版本会保留，执行电脑上的文件不会被删除。</p>
    <p class="notice">如仍有排队、执行中或待核实轮次，请先处理完成。当前没有自助恢复入口，确认后再删除。</p>
    <p v-if="error" class="alert danger" role="alert">{{ error }}</p>
    <div class="modal-actions">
      <button :disabled="pending" @click="emit('close')">取消</button>
      <button class="destructive" :disabled="pending" @click="remove">{{ pending ? '正在删除…' : '确认删除任务' }}</button>
    </div>
  </AppDialog>
</template>
