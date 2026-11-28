import { effectScope, nextTick, ref } from 'vue';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { usePolling } from '../src/usePolling';
import { deferred } from './fixtures';

afterEach(() => vi.useRealTimers());
describe('可取消轮询', () => {
  it('未完成请求不重叠，停止时取消网络且不再轮询', async () => {
    vi.useFakeTimers(); const pending = deferred<string>();
    const loader = vi.fn((_signal: AbortSignal) => pending.promise), scope = effectScope();
    const poll = scope.run(() => usePolling(() => 1, loader))!;
    await poll.refresh(); await vi.advanceTimersByTimeAsync(15000);
    expect(loader).toHaveBeenCalledTimes(1);
    const signal = loader.mock.calls[0]![0]; scope.stop(); expect(signal.aborted).toBe(true);
    pending.resolve('old'); await pending.promise; await nextTick(); await vi.advanceTimersByTimeAsync(10000);
    expect(poll.data.value).toBeNull(); expect(loader).toHaveBeenCalledTimes(1);
  });
  it('切页取消旧请求，即使旧请求迟到也不能覆盖新页面', async () => {
    const old = deferred<string>(), fresh = deferred<string>(), key = ref(1);
    const loader = vi.fn().mockReturnValueOnce(old.promise).mockReturnValueOnce(fresh.promise), scope = effectScope();
    const poll = scope.run(() => usePolling(() => key.value, loader))!;
    key.value = 2; await nextTick(); fresh.resolve('page-2'); await fresh.promise; await nextTick();
    old.resolve('page-1'); await old.promise; await nextTick();
    expect(poll.data.value).toBe('page-2'); scope.stop();
  });
  it('失败保留旧数据并显示错误，恢复后清除错误', async () => {
    vi.useFakeTimers(); const loader = vi.fn().mockResolvedValueOnce('first').mockRejectedValueOnce(new Error('private')).mockResolvedValueOnce('recovered'), scope = effectScope();
    const poll = scope.run(() => usePolling(() => 1, loader))!;
    await nextTick(); await nextTick(); await vi.advanceTimersByTimeAsync(5000);
    expect(poll.data.value).toBe('first'); expect(poll.error.value).toContain('网络'); expect(poll.error.value).not.toContain('private');
    await vi.advanceTimersByTimeAsync(5000); expect(poll.data.value).toBe('recovered'); expect(poll.error.value).toBe(''); scope.stop();
  });
  it('写操作结果取消旧查询，不被撤销前的状态覆盖', async () => {
    const old = deferred<string>(), scope = effectScope();
    const poll = scope.run(() => usePolling(() => 1, () => old.promise))!;
    poll.replace('revoked'); old.resolve('online'); await old.promise; await nextTick();
    expect(poll.data.value).toBe('revoked'); scope.stop();
  });
  it('一组查询部分失败时中止仍在等待的同组请求', async () => {
    const pending = deferred<string>(), scope = effectScope();
    let observedSignal: AbortSignal | undefined;
    const poll = scope.run(() => usePolling(() => 1, signal => {
      observedSignal = signal;
      return Promise.all([Promise.reject(new Error('one request failed')), pending.promise]);
    }))!;
    await nextTick(); await nextTick(); await nextTick();
    expect(observedSignal?.aborted).toBe(true); expect(poll.pending.value).toBe(false);
    scope.stop(); pending.resolve('ignored');
  });
});
