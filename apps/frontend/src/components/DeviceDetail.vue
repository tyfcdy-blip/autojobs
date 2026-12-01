<script setup lang="ts">
import { ref } from 'vue';
import type { Api } from '../api';
import type { Device } from '../contracts';
import { formatTime, runState } from '../presentation';
import { usePolling } from '../usePolling';
import DeviceStatus from './DeviceStatus.vue';
import RevokeDialog from './RevokeDialog.vue';

const props = defineProps<{ api: Api; deviceId: string; canManage?: boolean }>();
const emit = defineEmits<{ close: []; revoked: [] }>();
const { data: device, pending, error, updatedAt, refresh, replace } = usePolling(() => props.deviceId, signal => props.api.device(props.deviceId, signal));
const revokeOpen = ref(false), success = ref('');
function revoked(result: Device) {
  replace(result); revokeOpen.value = false; success.value = '连接已撤销。本机脚本未被远程停止。'; emit('revoked');
}
</script>

<template>
  <section class="panel detail-panel" aria-labelledby="device-detail-title" :aria-busy="pending">
    <div class="section-heading"><div><div class="eyebrow">电脑详情</div><h2 id="device-detail-title">{{ device?.name || '正在读取电脑信息' }}</h2></div><button class="quiet" @click="emit('close')">返回执行电脑</button></div>
    <p v-if="error" class="alert warning" role="alert">{{ error }} {{ device ? '以下保留上次观测，不能代表当前状态。' : '' }} <button :disabled="pending" @click="refresh">重试</button></p>
    <p v-if="success" class="alert success" role="status">{{ success }}</p>
    <p v-if="pending && !device" class="empty-state" role="status">正在加载电脑详情…</p>
    <template v-if="device">
      <div class="detail-status"><DeviceStatus :device="device" kind="connection" /><DeviceStatus :device="device" kind="execution" /><span class="muted">{{ device.worker_online ? '本机执行程序在线' : '本机执行程序状态未确认' }}</span></div>
      <div class="detail-columns">
        <div><h3>电脑与环境</h3><dl class="facts"><dt>主机名</dt><dd>{{ device.machine.hostname }}</dd><dt>操作系统</dt><dd>{{ device.machine.os_version }}</dd><dt>Python</dt><dd>{{ device.machine.python_version }}</dd><dt>执行端版本</dt><dd>{{ device.machine.agent_version }}</dd><dt>接入时间</dt><dd>{{ formatTime(device.created_at) }}</dd><dt>最近心跳</dt><dd>{{ formatTime(device.last_seen_at) }}</dd></dl></div>
        <div><h3>最近观测到的活动</h3><div v-if="device.last_active_run" class="activity-block"><p><span class="muted">任务标识</span><strong>{{ device.last_active_run.task_id }}</strong></p><p><span class="muted">运行标识</span><code>{{ device.last_active_run.run_id }}</code></p><p><span class="muted">观测状态</span><strong>{{ runState[device.last_active_run.state] }}</strong></p></div><p v-else class="notice">{{ device.availability === 'busy' ? '执行电脑正被其他任务占用，当前账号无法查看该任务详情。' : '尚无可见活动记录。仅在线且本机执行程序正常时，才能确认空闲。' }}</p><p class="footnote">心跳用于观测连接与占用，不能证明脚本业务执行成功。离线后保留最后一次活动记录。</p></div>
      </div>
      <div class="detail-footer"><span class="footnote">页面更新：{{ formatTime(updatedAt) }} · 上海时区</span><button v-if="!device.revoked_at && canManage" class="danger-text" @click="revokeOpen = true">撤销连接</button><span v-else-if="device.revoked_at" class="muted">已于 {{ formatTime(device.revoked_at) }} 撤销</span></div>
      <RevokeDialog v-if="revokeOpen && canManage" :api="api" :device="device" @close="revokeOpen = false" @revoked="revoked" />
    </template>
  </section>
</template>
