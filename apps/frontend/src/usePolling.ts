import { onScopeDispose, ref, shallowRef, watch } from 'vue';
import { errorMessage } from './api';

export function usePolling<T>(source: () => unknown, loader: (signal: AbortSignal) => Promise<T>, interval = 5000) {
  const data = shallowRef<T | null>(null), pending = ref(false), error = ref(''), updatedAt = ref<Date | null>(null);
  let timer: ReturnType<typeof setTimeout> | undefined;
  let active: AbortController | undefined;
  let disposed = false;
  async function refresh() {
    if (disposed || active) return;
    clearTimeout(timer);
    const controller = new AbortController();
    active = controller;
    pending.value = true;
    try {
      const result = await loader(controller.signal);
      if (!controller.signal.aborted && !disposed) { data.value = result; error.value = ''; updatedAt.value = new Date(); }
    } catch (failure) {
      if (!controller.signal.aborted && !disposed) error.value = errorMessage(failure);
    } finally {
      // 一组读取中某个请求先失败时，也结束其余未完成请求，避免下轮重叠。
      controller.abort();
      if (active === controller) {
        active = undefined;
        pending.value = false;
        if (!disposed) timer = setTimeout(() => void refresh(), interval);
      }
    }
  }
  watch(source, () => {
    clearTimeout(timer);
    active?.abort(); active = undefined;
    data.value = null; updatedAt.value = null; error.value = '';
    void refresh();
  }, { immediate: true });
  onScopeDispose(() => { disposed = true; clearTimeout(timer); active?.abort(); });
  function replace(result: T) {
    // 写操作已返回更新状态，先取消旧查询，避免迟到响应覆盖撤销结果。
    clearTimeout(timer); active?.abort(); active = undefined;
    data.value = result; error.value = ''; updatedAt.value = new Date(); pending.value = false;
    if (!disposed) timer = setTimeout(() => void refresh(), interval);
  }
  return { data, pending, error, updatedAt, refresh, replace };
}
