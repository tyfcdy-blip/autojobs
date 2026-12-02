<script setup lang="ts">
import { ref } from 'vue';
import type { Api } from '../api';
import { formatTime } from '../presentation';
import { displayJson, sourceLabels, operationLabels, runLabels, runTone, stoppable } from '../runPresentation';
import { usePolling } from '../usePolling';
import { useAction } from '../useAction';
import AppDialog from './AppDialog.vue';
import ParameterSummary from './ParameterSummary.vue';
const props = defineProps<{ api: Api; runId: string; returnLabel?: string }>();
const emit = defineEmits<{ close: []; changed: [] }>();
const { data: run, pending, error, refresh, replace } = usePolling(() => props.runId, signal => props.api.run(props.runId, signal), 3000);
const action = useAction(), confirmStop = ref(false), notice = ref('');
const tab = ref<'result' | 'logs' | 'parameters'>('result');
function control(kind: 'cancel' | 'stop') {
  void action.perform(signal => props.api.controlRun(props.runId, kind, signal), result => { replace(result); confirmStop.value = false; notice.value = kind === 'cancel' ? '取消请求已处理，以当前运行状态为准。' : '停止请求已提交，等待执行电脑确认清理完成。'; emit('changed'); });
}
</script>
<template><section class="panel detail-panel" aria-labelledby="run-detail-title" :aria-busy="pending"><div class="section-heading"><div><div class="eyebrow">运行详情</div><h2 id="run-detail-title">{{ run?.task_name || '正在读取运行记录' }}</h2></div><button class="quiet" @click="emit('close')">{{ returnLabel || '返回运行记录' }}</button></div>
  <p v-if="error" class="alert warning" role="alert">{{ error }} <button :disabled="pending" @click="refresh">重试</button></p><p v-if="action.error.value" class="alert danger" role="alert">{{ action.error.value }}</p><p v-if="notice" class="alert success" role="status">{{ notice }}</p>
  <div v-if="run" class="run-detail-content"><div class="detail-status"><span class="badge" :class="runTone(run.state)">{{ runLabels[run.state] }}</span><span>{{ operationLabels[run.operation] }} · {{ sourceLabels[run.source] }}</span><button v-if="run.state === 'queued'" :disabled="action.pending.value" @click="control('cancel')">取消排队</button><button v-if="stoppable.includes(run.state) && !run.stop_requested" class="danger-text" :disabled="action.pending.value" @click="confirmStop = true">停止运行</button><span v-if="run.stop_requested" class="muted">已请求停止，等待回执</span></div>
    <p v-if="run.state === 'reconciling'" class="alert warning">执行情况尚未核实，设备占用仍保留。请检查电脑连接；不要据此重复提交业务任务。</p>
    <dl class="facts run-facts"><dt>运行标识</dt><dd><code>{{ run.id }}</code></dd><template v-if="run.source === 'api'"><dt>调用系统 / 令牌</dt><dd>{{ run.api_token_name || run.api_token_id || '历史记录未保存' }}</dd><dt>调用账号</dt><dd>{{ run.requested_by_username || '历史记录未保存' }}</dd><dt>外部请求编号</dt><dd>{{ run.external_request_id }}</dd></template><dt>提交时间</dt><dd>{{ formatTime(run.requested_at) }}</dd><dt>计划时间</dt><dd>{{ run.scheduled_for ? formatTime(run.scheduled_for) : '无定时计划' }}</dd><dt>排队截止</dt><dd>{{ formatTime(run.queue_deadline_at) }}</dd><dt>开始时间</dt><dd>{{ run.started_at ? formatTime(run.started_at) : '尚未开始' }}</dd><dt>结束时间</dt><dd>{{ run.finished_at ? formatTime(run.finished_at) : '尚未结束' }}</dd><dt>执行说明</dt><dd>{{ run.message || '等待执行端报告' }}</dd><dt v-if="run.error_code">错误代码</dt><dd v-if="run.error_code"><code>{{ run.error_code }}</code></dd></dl>
    <nav class="section-tabs" aria-label="运行详情分类"><button v-for="(label, key) in { result: '返回结果', logs: '执行日志', parameters: '实际运行参数' }" :key="key" :class="{ active: tab === key }" :aria-pressed="tab === key" @click="tab = key">{{ label }}</button></nav><div v-show="tab === 'result'"><h3>返回结果</h3><pre class="output-block" data-testid="run-result">{{ displayJson(run.result) }}</pre></div><div v-show="tab === 'logs'"><h3>执行日志</h3><p class="footnote">显示执行端回传的日志尾部，最多 32,768 字符；日志不能代替最终执行结果。</p><pre class="output-block log-output">{{ run.logs || '尚无日志回传' }}</pre></div><div v-if="tab === 'parameters'"><p class="footnote">本轮提交时保存的参数；后续修改任务配置不会改变此记录。</p><ParameterSummary :parameters="run.parameters" /></div>
  </div><p v-else class="empty-state" role="status">{{ pending ? '正在加载…' : '暂时无法读取运行详情' }}</p>
  <AppDialog v-if="confirmStop" title="停止这轮运行？" labelledby="stop-title" @close="!action.pending.value && (confirmStop = false)"><p>执行端会先请求脚本清理，超出宽限后终止本轮自有进程。已经写入外部系统的数据不会自动撤销。</p><p v-if="action.error.value" class="alert danger" role="alert">{{ action.error.value }}</p><div class="modal-actions"><button :disabled="action.pending.value" @click="confirmStop = false">继续运行</button><button class="destructive" :disabled="action.pending.value" @click="control('stop')">{{ action.pending.value ? '正在提交…' : '确认停止' }}</button></div></AppDialog>
</section></template>

