<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue';

defineProps<{ title: string; labelledby: string }>();
const emit = defineEmits<{ close: [] }>();
const dialog = ref<HTMLDialogElement>();
onMounted(() => dialog.value?.showModal());
onBeforeUnmount(() => dialog.value?.close());
</script>

<template>
  <dialog ref="dialog" class="modal" :aria-labelledby="labelledby" @cancel.prevent="emit('close')" @click="event => { if (event.target === dialog) emit('close'); }">
    <div class="modal-header"><h2 :id="labelledby">{{ title }}</h2><button class="quiet" aria-label="关闭弹窗" @click="emit('close')">关闭</button></div>
    <slot />
  </dialog>
</template>
