import { onScopeDispose, ref } from 'vue';
import { errorMessage } from './api';

/** 页面卸载取消请求；提交期间串行操作，迟到结果不能更新已销毁界面。 */
export function useAction() {
  const pending = ref(false), error = ref('');
  let controller: AbortController | undefined;
  onScopeDispose(() => controller?.abort());
  async function perform<T>(operation: (signal: AbortSignal) => Promise<T>, success?: (result: T) => void) {
    if (pending.value) return;
    controller = new AbortController(); pending.value = true; error.value = '';
    const current = controller;
    try {
      const result = await operation(current.signal);
      if (!current.signal.aborted) success?.(result);
    } catch (failure) { if (!current.signal.aborted) error.value = errorMessage(failure); }
    finally { if (!current.signal.aborted) pending.value = false; }
  }
  return { pending, error, perform };
}
