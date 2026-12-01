import { flushPromises, mount } from '@vue/test-utils';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { ApiError, type Api } from '../src/api';
import DeleteTaskDialog from '../src/components/DeleteTaskDialog.vue';
import { deferred } from './fixtures';

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
});
afterEach(() => { document.body.innerHTML = ''; });

it('打开删除对话框不会删除，取消不发送请求', async () => {
  const deleteTask = vi.fn();
  const wrapper = mount(DeleteTaskDialog, { props: { api: { deleteTask } as unknown as Api, taskId: 'task', taskName: '测试任务' } });
  expect(wrapper.text()).toContain('历史运行记录与脚本版本会保留');
  expect(deleteTask).not.toHaveBeenCalled();
  await wrapper.findAll('button').find(button => button.text() === '取消')!.trigger('click');
  expect(wrapper.emitted('close')).toHaveLength(1);
  expect(deleteTask).not.toHaveBeenCalled(); wrapper.unmount();
});

it('确认删除中阻止重复提交，成功才通知父页面刷新', async () => {
  const pending = deferred<void>();
  const deleteTask = vi.fn(() => pending.promise);
  const wrapper = mount(DeleteTaskDialog, { props: { api: { deleteTask } as unknown as Api, taskId: 'task', taskName: '测试任务' } });
  const confirm = wrapper.findAll('button').find(button => button.text() === '确认删除任务')!;
  await confirm.trigger('click'); await confirm.trigger('click');
  expect(deleteTask).toHaveBeenCalledOnce();
  expect(wrapper.emitted('deleted')).toBeUndefined();
  pending.resolve(); await flushPromises();
  expect(wrapper.emitted('deleted')).toHaveLength(1); wrapper.unmount();
});

it('在途冲突显示错误且不关闭对话框或假报删除成功', async () => {
  const deleteTask = vi.fn().mockRejectedValue(new ApiError(409, '仍有排队轮次，请先处理完成'));
  const wrapper = mount(DeleteTaskDialog, { props: { api: { deleteTask } as unknown as Api, taskId: 'task', taskName: '测试任务' } });
  await wrapper.findAll('button').find(button => button.text() === '确认删除任务')!.trigger('click');
  await flushPromises();
  expect(wrapper.text()).toContain('仍有排队轮次');
  expect(wrapper.emitted('deleted')).toBeUndefined(); wrapper.unmount();
});
