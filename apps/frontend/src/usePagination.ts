import { ref } from 'vue';

export const pageSizes = [10, 20, 50] as const;
export function usePagination() {
  const page = ref(1), pageSize = ref(20);
  function changePageSize(size: number) {
    if (!pageSizes.some(option => option === size) || size === pageSize.value) return;
    page.value = 1;
    pageSize.value = size;
  }
  return { page, pageSize, changePageSize };
}
