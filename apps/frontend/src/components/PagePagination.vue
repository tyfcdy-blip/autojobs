<script setup lang="ts">
import { computed } from 'vue';
const props = defineProps<{ page: number; total: number; pageSize: number; pending: boolean }>();
const emit = defineEmits<{ change: [page: number] }>();
const pages = computed(() => Math.max(1, Math.ceil(props.total / props.pageSize)));
</script>
<template><div class="table-footer"><span class="footnote">共 {{ total }} 条</span><nav class="pagination" aria-label="列表分页"><button :disabled="page <= 1 || pending" @click="emit('change', page - 1)">上一页</button><span>第 {{ page }} / {{ pages }} 页</span><button :disabled="page >= pages || pending" @click="emit('change', page + 1)">下一页</button></nav></div></template>
