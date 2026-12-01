<script setup lang="ts">
import { computed, ref } from 'vue';
import type { Api } from '../api';
import { formatTime } from '../presentation';
import { usePolling } from '../usePolling';
import DeviceStatus from './DeviceStatus.vue';
import DeviceDetail from './DeviceDetail.vue';
import PairingDialog from './PairingDialog.vue';
import { useDetailNavigation } from '../useDetailNavigation';

const props = defineProps<{ api: Api; section: 'overview' | 'devices'; canManage?: boolean }>();
const page = ref(1), pairingOpen = ref(false);
const { selectedId, open: selectDevice, close } = useDetailNavigation();
const { data: snapshot, error, pending, updatedAt, refresh } = usePolling(() => page.value, async signal => {
  const [overview, devices] = await Promise.all([props.api.overview(signal), props.api.devices(page.value, signal)]);
  return { overview, devices };
});
const pageCount = computed(() => snapshot.value ? Math.max(1, Math.ceil(snapshot.value.devices.total / snapshot.value.devices.page_size)) : 1);
const metrics = computed(() => {
  const overview = snapshot.value?.overview;
  return [
    { label: '接入电脑', value: overview?.devices_total, hint: '未撤销的执行电脑', tone: 'teal' },
    { label: '在线', value: overview?.devices_online, hint: '已收到有效心跳', tone: 'success' },
    { label: '忙碌', value: overview?.devices_busy, hint: '执行程序正在占用', tone: 'busy' },
    { label: '需要关注', value: overview?.devices_needs_attention, hint: '离线、执行程序离线或待核实', tone: 'warning' },
  ];
});
</script>

<template>
  <DeviceDetail v-if="selectedId" :key="selectedId" :api="api" :device-id="selectedId" :can-manage="canManage" @close="close" @revoked="refresh" />
  <template v-else>
  <div class="page-heading"><div><h1>{{ section === 'overview' ? '设备总览' : '执行电脑' }}</h1><p class="muted">{{ section === 'overview' ? '掌握执行电脑的连接状态与任务占用。' : '在线状态与执行状态分别监测。' }}</p></div><div class="heading-actions"><button :disabled="pending" @click="refresh">{{ pending ? '刷新中…' : '刷新状态' }}</button><button v-if="canManage" class="primary" @click="pairingOpen = true">连接电脑</button></div></div>
  <p v-if="error" class="alert warning" role="alert">{{ error }} {{ snapshot ? '正在显示上次数据，请勿据此判断当前状态。' : '' }} <button :disabled="pending" @click="refresh">重试</button></p>
  <div v-if="section === 'overview'" class="metrics" :aria-busy="pending">
    <article v-for="metric in metrics" :key="metric.label" class="metric panel"><span class="metric-label">{{ metric.label }}</span><strong :class="metric.tone">{{ metric.value ?? '—' }}</strong><span class="footnote">{{ metric.hint }}</span></article>
  </div>
  <section class="panel devices-panel" aria-labelledby="devices-title" :aria-busy="pending">
    <div class="section-heading"><div><h2 id="devices-title">执行电脑</h2><p v-if="snapshot" class="footnote">共 {{ snapshot.devices.total }} 台 · 离线 {{ snapshot.overview.devices_offline }} 台</p></div><span class="footnote">{{ updatedAt ? `更新于 ${formatTime(updatedAt)}` : '等待中台数据' }}</span></div>
    <div v-if="!snapshot" class="empty-state" role="status"><h3>{{ pending ? '正在读取电脑状态…' : '暂时无法读取电脑' }}</h3><p class="muted">{{ pending ? '连接信息由执行端心跳上报。' : '恢复连接后可刷新重试。' }}</p></div>
    <div v-else-if="!snapshot.devices.items.length" class="empty-state"><h3>{{ page === 1 ? '还没有接入的执行电脑' : '这一页没有电脑' }}</h3><p class="muted">{{ page === 1 ? canManage ? '生成一次性配对码，在目标电脑的执行端完成连接。' : '请联系平台管理员接入执行电脑。' : '列表可能已更新，请返回上一页。' }}</p><button v-if="page === 1 && canManage" class="primary" @click="pairingOpen = true">连接第一台电脑</button><button v-else-if="page > 1" @click="page = Math.max(1, page - 1)">返回上一页</button></div>
    <div v-else class="table-scroll"><table class="device-table"><thead><tr><th scope="col">电脑</th><th scope="col">连接状态</th><th scope="col">执行状态</th><th scope="col">最近观测任务</th><th scope="col">最近心跳</th><th scope="col"><span class="sr-only">操作</span></th></tr></thead><tbody><tr v-for="device in snapshot.devices.items" :key="device.id" :class="{ selected: selectedId === device.id }"><td><strong>{{ device.name }}</strong><span class="cell-secondary">{{ device.machine.hostname }}</span></td><td><DeviceStatus :device="device" kind="connection" /></td><td><DeviceStatus :device="device" kind="execution" /></td><td><span class="task-id">{{ device.last_active_run?.task_id || (device.availability === 'busy' ? '其他任务占用中' : '无可见活动记录') }}</span><span v-if="!device.worker_online" class="cell-secondary">执行程序状态未确认</span></td><td class="time-cell">{{ formatTime(device.last_seen_at) }}</td><td><button class="link-button" :aria-label="`查看详情：${device.name}`" @click="selectDevice(device.id)">查看详情</button></td></tr></tbody></table></div>
    <div v-if="snapshot" class="table-footer"><span class="footnote">心跳间隔 {{ snapshot.devices.heartbeat_interval_seconds }} 秒 · 超过 {{ snapshot.devices.offline_after_seconds }} 秒未收到新心跳判定离线</span><nav aria-label="电脑列表分页" class="pagination"><button :disabled="page <= 1 || pending" @click="page--">上一页</button><span>第 {{ page }} / {{ pageCount }} 页</span><button :disabled="page >= pageCount || pending" @click="page++">下一页</button></nav></div>
  </section>
  <p class="page-note">离线或本机执行程序未在线时，占用显示为“待确认”。最近活动仅为观测记录。</p>
  </template>
  <PairingDialog v-if="pairingOpen && canManage" :api="api" @close="pairingOpen = false" />
</template>
