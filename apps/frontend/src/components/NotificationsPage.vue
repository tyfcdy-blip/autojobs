<script setup lang="ts">
import { ref } from 'vue';
import type { Api } from '../api';
import type { Channel } from '../platformContracts';
import { formatTime } from '../presentation';
import { usePolling } from '../usePolling';
import { useAction } from '../useAction';
import ChannelEditor from './ChannelEditor.vue';
import PagePagination from './PagePagination.vue';
const props = defineProps<{ api: Api }>();
const page = ref(1), editorOpen = ref(false), editing = ref<Channel>(), notice = ref('');
const tab = ref<'channels' | 'deliveries'>('channels');
const action = useAction();
const { data: snapshot, error, pending, refresh } = usePolling(() => page.value, async signal => { const [channels, deliveries] = await Promise.all([props.api.channels(signal), props.api.notifications(page.value, signal)]); return { channels, deliveries }; });
const deliveryLabels: Record<string, string> = { pending: '等待发送', sending: '发送中', sent: '已发送', failed: '发送失败', unconfigured: '未配置机器人', suppressed: '已按规则静默' };
const kindLabels: Record<string, string> = { test: '测试通知', stopped: '已停止', cancelled: '已取消', reconciling: '执行情况待核实', run_failed: '运行失败', run_succeeded: '运行成功', failed: '运行失败', succeeded: '运行成功', timed_out: '运行超时', queue_expired: '排队超时', missed: '漏跑', device_offline: '电脑离线', environment_failed: '环境操作失败' };
function edit(channel?: Channel) { editing.value = channel; editorOpen.value = true; }
function test(channel: Channel) { void action.perform(signal => props.api.testChannel(channel.id, signal), () => { notice.value = `“${channel.name}”的测试通知已加入发送队列，请查看发送结果。`; tab.value = 'deliveries'; void refresh(); }); }
</script>
<template><div class="page-heading"><div><h1>通知中心</h1><p class="muted">维护钉钉机器人，追踪异常通知是否送达。</p></div><div class="heading-actions"><button :disabled="pending" @click="refresh">刷新</button><button class="primary" @click="edit()">添加机器人</button></div></div>
  <p v-if="error || action.error.value" class="alert warning" role="alert">{{ error || action.error.value }}</p><p v-if="notice" class="alert success" role="status">{{ notice }}</p>
  <nav class="section-tabs" aria-label="通知中心分类"><button :class="{ active: tab === 'channels' }" :aria-pressed="tab === 'channels'" @click="tab = 'channels'">机器人配置</button><button :class="{ active: tab === 'deliveries' }" :aria-pressed="tab === 'deliveries'" @click="tab = 'deliveries'">发送记录</button></nav><section v-if="tab === 'channels'" class="panel"><div class="section-heading"><div><h2>钉钉机器人</h2><p class="footnote">失败和超时通知独立记录；成功通知由每个任务单独开启，默认关闭。</p></div></div><div v-if="!snapshot || !snapshot.channels.length" class="empty-state" role="status"><h3>{{ pending && !snapshot ? '正在读取机器人…' : '尚未配置机器人' }}</h3><p class="muted">添加机器人后，新产生的通知将投递到钉钉群。</p></div><div v-else class="channel-list"><article v-for="channel in snapshot.channels" :key="channel.id" class="channel-row"><div><h3>{{ channel.name }} <span class="badge" :class="channel.enabled ? 'success' : 'neutral'">{{ channel.enabled ? '已启用' : '已停用' }}</span></h3><p class="footnote">Webhook {{ channel.webhook_configured ? '已配置' : '未配置' }} · 加签{{ channel.secret_configured ? '已配置' : '未配置' }}</p></div><div class="inline-actions"><button :disabled="action.pending.value" @click="edit(channel)">编辑</button><button :disabled="action.pending.value || !channel.enabled" @click="test(channel)">发送测试通知</button></div></article></div></section>
  <section v-else class="panel"><div class="section-heading"><div><h2>发送记录</h2><p class="footnote">“已加入队列”不等于已送达；发送失败会有限重试，任务不会因此重新运行。</p></div></div><div v-if="!snapshot || !snapshot.deliveries.items.length" class="empty-state" role="status">{{ pending && !snapshot ? '正在读取记录…' : '暂无通知记录' }}</div><div v-else class="table-scroll"><table class="device-table"><thead><tr><th>通知内容</th><th>发送状态</th><th>尝试次数</th><th>创建 / 送达时间</th></tr></thead><tbody><tr v-for="delivery in snapshot.deliveries.items" :key="delivery.id"><td><strong>{{ kindLabels[delivery.kind] || delivery.kind }}</strong><span class="cell-secondary notification-message">{{ delivery.message }}</span><span v-if="delivery.last_error" class="cell-secondary danger-copy">{{ delivery.last_error }}</span></td><td><span class="badge" :class="delivery.state === 'sent' ? 'success' : delivery.state === 'failed' ? 'danger' : 'neutral'">{{ deliveryLabels[delivery.state] }}</span><span v-if="delivery.next_attempt_at" class="cell-secondary">下次尝试 {{ formatTime(delivery.next_attempt_at) }}</span></td><td>{{ delivery.attempts }}</td><td>{{ formatTime(delivery.created_at) }}<span class="cell-secondary">{{ delivery.sent_at ? formatTime(delivery.sent_at) : '尚未送达' }}</span></td></tr></tbody></table></div><PagePagination v-if="snapshot" :page="page" :total="snapshot.deliveries.total" :page-size="snapshot.deliveries.page_size" :pending="pending" @change="page = $event" /></section>
  <ChannelEditor v-if="editorOpen" :api="api" :channel="editing" @close="editorOpen = false" @saved="editorOpen = false; refresh()" />
</template>

