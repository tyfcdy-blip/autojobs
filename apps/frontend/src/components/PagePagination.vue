<script setup lang="ts">
import { computed } from 'vue';
import { pageSizes } from '../usePagination';
const props = defineProps<{ page: number; total: number; pageSize: number; pending: boolean }>();
const emit = defineEmits<{ change: [page: number]; pageSizeChange: [size: number] }>();
const pages = computed(() => Math.max(1, Math.ceil(props.total / props.pageSize)));
function changeSize(event: Event) {
  const size = Number((event.target as HTMLSelectElement).value);
  if (!props.pending && size !== props.pageSize && pageSizes.some(option => option === size)) emit('pageSizeChange', size);
}
function changePage(page: number) {
  if (props.pending) return;
  // 轮询或外部删除可能使当前页超出末页，回退时直接落入有效范围。
  const target = Math.max(1, Math.min(page, pages.value));
  if (target !== props.page) emit('change', target);
}
</script>
<template>
  <div class="table-footer">
    <span class="footnote">共 {{ total }} 条</span>
    <nav class="pagination" aria-label="列表分页">
      <label class="pagination-size">每页条数 <select aria-label="每页条数" :value="pageSize" :disabled="pending" @change="changeSize"><option v-for="size in pageSizes" :key="size" :value="size">{{ size }} 条/页</option></select></label>
      <div class="pagination-pages"><button :disabled="page <= 1 || pending" @click="changePage(page - 1)">上一页</button><span>第 {{ page }} / {{ pages }} 页</span><button :disabled="page >= pages || pending" @click="changePage(page + 1)">下一页</button></div>
    </nav>
  </div>
</template>
