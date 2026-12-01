<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue';
import type { Api } from '../api';
import { errorMessage } from '../api';
import type { Device } from '../contracts';
import type { Task } from '../platformContracts';
import { parseDailyTimes, validateTask } from '../taskForm';
import { useAction } from '../useAction';
import AppDialog from './AppDialog.vue';
import ParameterEditor from './ParameterEditor.vue';
import { copyParameters } from '../parameters';
const props = defineProps<{ api: Api; task?: Task; initialSection?: 'general' | 'schedule' | 'parameters' }>();
const emit = defineEmits<{ close: []; saved: [task: Task] }>();
const original = props.task;
const scheduleMode = ref<'daily' | 'cron'>(original?.schedule_mode || 'daily'), cron = ref(original?.schedule_cron || '');
const tab = ref(props.initialSection || 'general'), parameters = ref(copyParameters(original?.parameters || []));
const name = ref(original?.name || ''), deviceId = ref(original?.device_id || ''), python = ref(original?.python || '');
const queueMinutes = ref<number | ''>(original ? original.queue_timeout_seconds / 60 : ''), timeoutHours = ref(original ? original.timeout_seconds / 3600 : 24);
const grace = ref(original?.stop_grace_seconds ?? 10), notifySuccess = ref(original?.notify_success ?? false), scheduleEnabled = ref(original?.schedule_enabled ?? false), times = ref(original?.schedule_times.join(', ') || '');
const devices = ref<Device[]>([]), devicePage = ref(0), deviceTotal = ref(0), deviceLoading = ref(false), deviceError = ref(''), validation = ref('');
const controller = new AbortController();
const { pending, error, perform } = useAction();
async function loadDevices() {
  if (deviceLoading.value) return; deviceLoading.value = true; deviceError.value = '';
  try { const response = await props.api.devices(devicePage.value + 1, controller.signal); if (!controller.signal.aborted) { devices.value.push(...response.items); devicePage.value = response.page; deviceTotal.value = response.total; } }
  catch (failure) { if (!controller.signal.aborted) deviceError.value = errorMessage(failure); }
  finally { if (!controller.signal.aborted) deviceLoading.value = false; }
}
onMounted(loadDevices); onBeforeUnmount(() => controller.abort());
function save() {
  if (pending.value) return;
  let scheduleTimes: string[];
  try { scheduleTimes = scheduleMode.value === 'daily' ? parseDailyTimes(times.value) : []; } catch (failure) { validation.value = (failure as Error).message; return; }
  const input = { name: name.value.trim(), device_id: deviceId.value, python: python.value.trim(), queue_timeout_seconds: Number(queueMinutes.value) * 60, timeout_seconds: Number(timeoutHours.value) * 3600, stop_grace_seconds: Number(grace.value), notify_success: notifySuccess.value, schedule_times: scheduleTimes, schedule_enabled: scheduleEnabled.value, parameters: parameters.value, schedule_mode: scheduleMode.value, schedule_cron: scheduleMode.value === 'cron' ? cron.value.trim().replace(/\s+/g, ' ') : '' };
  validation.value = validateTask(input); if (validation.value) return;
  void perform(signal => props.api.saveTask(original?.id || null, input, signal), task => emit('saved', task));
}
</script>
<template><AppDialog class="wide-modal" :title="original ? '编辑任务' : '新建任务'" labelledby="task-editor-title" @close="!pending && emit('close')"><form novalidate @submit.prevent="save">
  <nav class="section-tabs" aria-label="任务设置分类"><button v-for="(label, key) in { general: '基本配置', schedule: '定时设置', parameters: '默认参数' }" :key="key" type="button" :class="{ active: tab === key }" :aria-pressed="tab === key" @click="tab = key">{{ label }}</button></nav>
  <p class="muted">固定绑定一台电脑；所有任务都进入这台电脑的串行队列。</p>
  <p v-if="validation || error" class="alert danger" role="alert">{{ validation || error }}</p>
  <div v-show="tab === 'general'">
  <label for="task-name">任务名称</label><input id="task-name" v-model="name" required maxlength="80" :disabled="pending" />
  <label for="task-device">执行电脑</label><select id="task-device" v-model="deviceId" required :disabled="pending || deviceLoading"><option value="" disabled>选择已接入的电脑</option><option v-if="original && !devices.some(device => device.id === original?.device_id)" :value="original.device_id">当前绑定电脑</option><option v-for="device in devices" :key="device.id" :value="device.id">{{ device.name }} · {{ device.online ? '在线' : '离线' }}</option></select>
  <p v-if="deviceError" class="alert warning" role="alert">{{ deviceError }} <button type="button" :disabled="deviceLoading" @click="loadDevices">重新读取电脑</button></p><button v-if="devices.length < deviceTotal" type="button" class="link-button" :disabled="deviceLoading" @click="loadDevices">加载更多电脑</button>
  <label for="task-python">Python 解释器完整路径</label><input id="task-python" v-model="python" required maxlength="2048" placeholder="C:\Python312\python.exe" :disabled="pending" /><p class="footnote">填写执行电脑上的路径，可指定已有虚拟环境；环境准备会另建独立环境。</p>
  <div class="form-grid"><div><label for="task-queue">最长排队（分钟）</label><input id="task-queue" v-model="queueMinutes" type="number" :min="1 / 60" max="525600" step="any" required :disabled="pending" /></div><div><label for="task-timeout">最长运行（小时）</label><input id="task-timeout" v-model="timeoutHours" type="number" :min="1 / 3600" max="8760" step="any" required :disabled="pending" /></div></div>
  <label for="task-grace">停止清理宽限（秒）</label><input id="task-grace" v-model="grace" type="number" min="0" max="300" step="any" required :disabled="pending" />
  <label class="checkbox-row"><input v-model="notifySuccess" type="checkbox" :disabled="pending" />成功时也发送通知</label></div>
  <div v-show="tab === 'schedule'">
  <label for="task-schedule-mode">定时方式 · 上海时区</label><select id="task-schedule-mode" v-model="scheduleMode" :disabled="pending"><option value="daily">每天固定时间</option><option value="cron">Cron 表达式</option></select>
  <div v-if="scheduleMode === 'daily'"><label for="task-times">每天执行时间 · 上海时区</label><input id="task-times" v-model="times" placeholder="09:00, 15:30" :disabled="pending" /><p class="footnote">多个时间用逗号分隔，最多 24 个。留空时仅手动运行。</p></div>
  <div v-else><label for="task-cron">Cron 表达式 · 分 时 日 月 周</label><input id="task-cron" v-model="cron" maxlength="160" placeholder="0 9 * * 1-5" :disabled="pending" /><p class="footnote">支持 *、逗号、区间与步长；0 或 7 表示周日。不支持秒、英文名称、L、W、#。日或周以 * 开头（含 */步长）时，两字段须同时匹配；否则满足其一。</p><p class="notice">工作日 09:00：<code>0 9 * * 1-5</code>；每 30 分钟：<code>*/30 * * * *</code>；每月 1 日 09:00：<code>0 9 1 * *</code>。保存后请核对下一次计划。</p></div>
  <label class="checkbox-row"><input v-model="scheduleEnabled" type="checkbox" :disabled="pending || !original?.current_version" />开启后续定时{{ !original?.current_version ? '（上传脚本后可开启）' : '' }}</label></div>
  <div v-show="tab === 'parameters'"><p class="notice">定时运行使用这里的默认参数；手动运行可以只修改本轮副本。</p><ParameterEditor v-model="parameters" :disabled="pending" /></div>
  <p v-if="original" class="notice">修改只影响后续新建的运行；正在执行和已排队的轮次保留原配置。</p>
  <div class="modal-actions"><button type="button" :disabled="pending" @click="emit('close')">取消</button><button class="primary" type="submit" :disabled="pending">{{ pending ? '正在保存…' : '保存任务' }}</button></div>
</form></AppDialog></template>
