<script setup lang="ts">
import TaskApiDocumentDialog from './TaskApiDocumentDialog.vue';
import type { Session } from '../contracts';
import { ref, watch } from 'vue';
import { usePagination } from '../usePagination';
import type { Api } from '../api';
import type { Task } from '../platformContracts';
import { formatTime } from '../presentation';
import { displayJson } from '../runPresentation';
import { usePolling } from '../usePolling';
import { useAction } from '../useAction';
import TaskEditor from './TaskEditor.vue';
import DeleteTaskDialog from './DeleteTaskDialog.vue';
import AppDialog from './AppDialog.vue';
import PagePagination from './PagePagination.vue';
import RunDetail from './RunDetail.vue';
import EnvironmentReport from './EnvironmentReport.vue';
import ParameterEditor from './ParameterEditor.vue';
import ParameterSummary from './ParameterSummary.vue';
import RunsPage from './RunsPage.vue';
import { copyParameters, validateParameters, type Parameter } from '../parameters';
import { hasSchedule, scheduleDescription, scheduleLabel, taskInput } from '../taskForm';
import { useDetailNavigation } from '../useDetailNavigation';
const props = defineProps<{ api: Api; user?: Session['user']; taskId: string; environmentOnly?: boolean }>();
const emit = defineEmits<{ close: []; changed: []; deleted: [] }>();
const deleteOpen = ref(false), apiDocumentOpen = ref(false);
const { page: versionPage, pageSize, changePageSize } = usePagination();
const editorOpen = ref(false), prepareOpen = ref(false), file = ref<File | null>(null), fileError = ref(''), notice = ref(''), refreshKey = ref(0);
const { selectedId: runId, open: openRun, close: closeRun } = useDetailNavigation();
const tab = ref<'general' | 'versions' | 'environment' | 'runs'>(props.environmentOnly ? 'environment' : 'general');
const editorSection = ref<'general' | 'schedule' | 'parameters'>('general');
const runOpen = ref(false), runParameters = ref<Parameter[]>([]), parameterError = ref('');
let initialTabChosen = false;
const action = useAction();
const { data: snapshot, pending, error, refresh, replace } = usePolling(() => [props.taskId, versionPage.value, pageSize.value, refreshKey.value], async signal => ({ task: await props.api.task(props.taskId, signal), versions: await props.api.versions(props.taskId, versionPage.value, signal, pageSize.value) }));
function applyConfirmedTask(task: Task) {
  // PUT 回包是已确认配置，先终止写入前的查询，防止迟到回包撤销页面上的新状态。
  if (snapshot.value) { replace({ ...snapshot.value, task }); void refresh(); }
  else refreshKey.value++;
  emit('changed');
}
function taskSaved(task: Task) { editorOpen.value = false; applyConfirmedTask(task); }
watch(snapshot, value => { if (value && !initialTabChosen) { if (!props.environmentOnly && !value.task.current_version) tab.value = 'versions'; initialTabChosen = true; } });
// 请求失败时保留同一幂等键；收到明确结果后下一次主动运行才使用新键。
const requestIds = { run: crypto.randomUUID(), check: crypto.randomUUID(), prepare: crypto.randomUUID() };
let attemptedParameters: string | undefined;
let attemptedOverride: Parameter[] | undefined;
function edit(section: 'general' | 'schedule' | 'parameters' = 'general') { editorSection.value = section; editorOpen.value = true; }
function requestRun() {
  if (!snapshot.value) return;
  if (!snapshot.value.task.parameters.length) { start('run'); return; }
  configureRun();
}
function configureRun() {
  if (!snapshot.value) return;
  runParameters.value = copyParameters(snapshot.value.task.parameters); parameterError.value = ''; runOpen.value = true;
}
function start(operation: 'run' | 'check' | 'prepare', parameters?: Parameter[]) {
  if (action.pending.value) return;
  if (parameters !== undefined) { parameterError.value = validateParameters(parameters); if (parameterError.value) return; }
  let submitted = parameters === undefined ? undefined : copyParameters(parameters);
  if (operation === 'run') {
    const signature = JSON.stringify(submitted ?? snapshot.value?.task.parameters ?? []);
    // 未收到回执时，相同参数重试复用请求键；用户改变本轮参数意味着新的显式运行请求。
    if (attemptedParameters !== undefined && attemptedParameters === signature) {
      // 省略覆盖与显式空数组在服务端属于不同请求；换入口重试也必须沿用首次发送的模式。
      submitted = attemptedOverride === undefined ? undefined : copyParameters(attemptedOverride);
    } else {
      if (attemptedParameters !== undefined) requestIds.run = crypto.randomUUID();
      attemptedOverride = submitted === undefined ? undefined : copyParameters(submitted);
    }
    attemptedParameters = signature;
  }
  void action.perform(signal => props.api.start(props.taskId, operation, requestIds[operation], signal, submitted), run => { requestIds[operation] = crypto.randomUUID(); if (operation === 'run') { attemptedParameters = undefined; attemptedOverride = undefined; } void openRun(run.id); runOpen.value = false; prepareOpen.value = false; notice.value = '已加入执行电脑队列。'; emit('changed'); void refresh(); });
}
function selectFile(event: Event) {
  const selected = (event.target as HTMLInputElement).files?.[0] || null; fileError.value = ''; file.value = null;
  if (!selected) return;
  if (!/\.(py|zip)$/i.test(selected.name)) { fileError.value = '请选择 .py 脚本或 .zip 任务包。'; return; }
  if (selected.size < 1 || selected.size > 20 * 1024 * 1024) { fileError.value = '文件须非空且不超过 20 MiB。'; return; }
  file.value = selected;
}
function upload() {
  if (!file.value) { fileError.value = '请先选择脚本文件。'; return; }
  const uploadFile = file.value;
  void action.perform(signal => props.api.upload(props.taskId, uploadFile, signal), () => { file.value = null; notice.value = '新版本已上传。后续运行使用新版本，已有轮次不受影响。'; refreshKey.value++; emit('changed'); });
}
function toggleSchedule() {
  if (!snapshot.value) return;
  const task = snapshot.value.task;
  void action.perform(signal => props.api.saveTask(task.id, { ...taskInput(task), schedule_enabled: !task.schedule_enabled }, signal), updated => { notice.value = updated.schedule_enabled ? '已开启后续定时。' : '已暂停后续定时；已排队和正在运行的轮次仍保留。'; applyConfirmedTask(updated); });
}
</script>
<template><RunDetail v-if="runId" :key="runId" :api="api" :run-id="runId" return-label="返回任务" @close="closeRun" @changed="refresh" /><section v-show="!runId" class="panel detail-panel" aria-labelledby="task-detail-title" :aria-busy="pending"><div class="section-heading"><div><div class="eyebrow">{{ environmentOnly ? '任务环境' : '任务详情' }}</div><h2 id="task-detail-title">{{ snapshot?.task.name || '正在读取任务' }}</h2></div><div class="inline-actions"><button v-if="snapshot" @click="edit()">编辑配置</button><button v-if="snapshot && !environmentOnly" @click="apiDocumentOpen = true">API 文档</button><button v-if="snapshot && !environmentOnly" class="danger-text" @click="deleteOpen = true">删除任务</button><button class="quiet" @click="emit('close')">返回任务列表</button></div></div>
  <p v-if="error" class="alert warning" role="alert">{{ error }} <button :disabled="pending" @click="refresh">重试</button></p><p v-if="action.error.value" class="alert danger" role="alert">{{ action.error.value }}</p><p v-if="notice" class="alert success" role="status">{{ notice }}</p>
  <div v-if="snapshot" class="task-detail-content">
    <div class="inline-actions"><button v-if="!environmentOnly" class="primary" :disabled="action.pending.value || !snapshot.task.current_version" @click="requestRun">立即运行</button><button v-if="!environmentOnly" :disabled="action.pending.value || !snapshot.task.current_version" @click="configureRun">调整参数运行</button><button v-if="!environmentOnly && hasSchedule(snapshot.task)" :disabled="action.pending.value" @click="toggleSchedule">{{ snapshot.task.schedule_enabled ? '暂停后续定时' : '开启后续定时' }}</button><button :disabled="action.pending.value || !snapshot.task.current_version" @click="start('check')">检查环境</button><button :disabled="action.pending.value || !snapshot.task.current_version" @click="prepareOpen = true">准备独立环境</button></div>
    <p v-if="!snapshot.task.current_version" class="notice">请先上传脚本版本，再检查环境或发起运行。</p>
    <nav class="section-tabs" aria-label="任务详情分类"><button v-for="(label, key) in { general: '基本配置', versions: '脚本版本', environment: '环境检查', runs: '运行记录' }" :key="key" :class="{ active: tab === key }" :aria-pressed="tab === key" @click="tab = key">{{ label }}</button></nav><div v-if="tab === 'general'"><dl class="facts"><dt>创建账号</dt><dd>{{ snapshot.task.created_by_username || '历史任务（管理员管理）' }}</dd><dt>执行电脑</dt><dd>{{ snapshot.task.device_name }}</dd><dt>Python 路径</dt><dd><code>{{ snapshot.task.python }}</code></dd><dt>最长排队</dt><dd>{{ snapshot.task.queue_timeout_seconds / 60 }} 分钟</dd><dt>最长运行</dt><dd>{{ snapshot.task.timeout_seconds / 3600 }} 小时</dd><dt>后续定时</dt><dd>{{ scheduleLabel(snapshot.task) }} · {{ scheduleDescription(snapshot.task) }}（上海时区）</dd><dt>下一次计划</dt><dd>{{ snapshot.task.next_scheduled_at ? formatTime(snapshot.task.next_scheduled_at) : '无待执行计划' }}</dd></dl><div class="inline-actions"><button @click="edit('schedule')">编辑定时</button><button @click="edit('parameters')">编辑默认参数</button></div><h3 class="detail-subheading">默认运行参数</h3><ParameterSummary :parameters="snapshot.task.parameters" /></div>
    <section v-if="tab === 'environment'" class="detail-section"><h3>环境检查与准备</h3><p class="footnote">检查会识别解释器、声明依赖、固定文件和浏览器路径。准备操作复用本任务环境，只补缺项或不匹配依赖；网页登录状态仍由脚本与维护人员确认。</p><EnvironmentReport :environment="snapshot.task.environment" /></section>
    <section v-if="tab === 'versions'" class="detail-section"><h3>上传脚本版本</h3><p class="footnote">支持单个 .py 或 ZIP（根目录包含 autojobs.json），最大 20 MiB。版本不可变，正在运行的脚本不会被替换。</p><form class="upload-form" @submit.prevent="upload"><label class="sr-only" :for="`upload-${taskId}`">脚本文件</label><input :id="`upload-${taskId}`" type="file" accept=".py,.zip" :disabled="action.pending.value" @change="selectFile" /><button type="submit" :disabled="action.pending.value || !file">{{ action.pending.value ? '正在提交…' : '上传版本' }}</button></form><p v-if="fileError" class="alert danger" role="alert">{{ fileError }}</p>
      <div class="table-scroll"><table class="device-table version-table"><thead><tr><th>文件名</th><th>版本摘要</th><th>上传时间</th></tr></thead><tbody><tr v-for="version in snapshot.versions.items" :key="version.id"><td>{{ version.filename }} <span v-if="snapshot.task.current_version?.id === version.id" class="badge success">当前版本</span><span class="cell-secondary">{{ (version.size_bytes / 1024).toFixed(1) }} KiB</span></td><td><code :title="version.sha256">{{ version.sha256.slice(0, 16) }}</code></td><td>{{ formatTime(version.created_at) }}</td></tr><tr v-if="!snapshot.versions.items.length"><td colspan="3">尚未上传版本</td></tr></tbody></table></div><PagePagination :page="versionPage" :total="snapshot.versions.total" :page-size="snapshot.versions.page_size" :pending="pending" @change="versionPage = $event" @page-size-change="changePageSize" />
    </section>
    <RunsPage v-show="tab === 'runs'" v-if="tab === 'runs'" :api="api" :task-id="taskId" @open-run="openRun" /></div><p v-else class="empty-state" role="status">{{ pending ? '正在加载任务详情…' : '暂时无法读取任务' }}</p>
  <TaskApiDocumentDialog v-if="apiDocumentOpen && snapshot" :api="api" :task="snapshot.task" :user="user" @close="apiDocumentOpen = false" />
  <DeleteTaskDialog v-if="deleteOpen && snapshot" :api="api" :task-id="taskId" :task-name="snapshot.task.name" @close="deleteOpen = false" @deleted="deleteOpen = false; emit('deleted')" />
  <TaskEditor v-if="editorOpen && snapshot" :api="api" :task="snapshot.task" :initial-section="editorSection" @close="editorOpen = false" @saved="taskSaved" />
  <AppDialog v-if="prepareOpen && snapshot" title="准备独立运行环境" labelledby="prepare-title" @close="!action.pending.value && (prepareOpen = false)"><p>为“{{ snapshot.task.name }}”复用本任务环境；首次准备时创建独立环境，按当前版本声明补齐缺失或不匹配的依赖。</p><code>{{ snapshot.task.python }}</code><pre class="output-block">{{ displayJson(snapshot.task.current_version?.manifest.requirements || []) }}</pre><p class="notice">此操作与脚本运行共用电脑队列，缺项安装需要联网。已满足版本要求的依赖会复用；依赖变更可能影响旧任务版本，失败后需复检。不会修改执行端自身或用户共享 Python。</p><p v-if="action.error.value" class="alert danger" role="alert">{{ action.error.value }}</p><div class="modal-actions"><button :disabled="action.pending.value" @click="prepareOpen = false">取消</button><button class="primary" :disabled="action.pending.value" @click="start('prepare')">{{ action.pending.value ? '正在提交…' : '确认准备' }}</button></div></AppDialog>
</section><AppDialog v-if="runOpen" class="wide-modal" title="确认本轮运行参数" labelledby="run-parameters-title" @close="!action.pending.value && (runOpen = false)"><p>本轮修改只用于这次手动运行，不改变任务默认参数或后续定时。执行电脑会在启动脚本前检查所填路径。</p><ParameterEditor v-model="runParameters" :disabled="action.pending.value" /><p v-if="parameterError || action.error.value" class="alert danger" role="alert">{{ parameterError || action.error.value }}</p><div class="modal-actions"><button :disabled="action.pending.value" @click="runOpen = false">取消</button><button class="primary" :disabled="action.pending.value" @click="start('run', runParameters)">{{ action.pending.value ? '正在提交…' : '确认运行' }}</button></div></AppDialog></template>



