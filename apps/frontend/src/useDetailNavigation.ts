import { nextTick, ref } from 'vue';

function scrollToPosition(top: number) {
  document.documentElement.scrollTop = top;
  document.body.scrollTop = top;
}

/** 详情替换列表时，父页面仍持有页码和筛选，返回只恢复原滚动位置。 */
export function useDetailNavigation() {
  const selectedId = ref<string | null>(null);
  let listScroll = 0;
  async function open(id: string) { listScroll = window.scrollY; selectedId.value = id; await nextTick(); scrollToPosition(0); }
  async function close() { selectedId.value = null; await nextTick(); scrollToPosition(listScroll); }
  return { selectedId, open, close };
}
