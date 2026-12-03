<script setup lang="ts">
import { ref, watch } from 'vue';
import { usePagination } from '../usePagination';
import type { Api } from '../api';
import type { Session } from '../contracts';
import TaskApiDocumentDialog from './TaskApiDocumentDialog.vue';
import type { Task } from '../platformContracts';
import { formatTime } from '../presentation';
import { hasSchedule, scheduleDescription, scheduleLabel, taskInput, type ScheduleFilter } from '../taskForm';
import { usePolling } from '../usePolling';
import { useAction } from '../useAction';
import { useDetailNavigation } from '../useDetailNavigation';
import TaskEditor from './TaskEditor.vue';
import TaskDetail from './TaskDetail.vue';
import PagePagination from './PagePagination.vue';
const props = defineProps<{ api: Api; user?: Session['user']; environmentOnly?: boolean; initialSchedule?: ScheduleFilter }>();
const { page, pageSize, changePageSize } = usePagination();
const apiDocumentTask = ref<Task>();
const createOpen = ref(false), editing = ref<Task>(), editorSection = ref<'general' | 'schedule'>('general'), refreshKey = ref(0);
const schedule = ref<ScheduleFilter>(props.initialSchedule || 'all');
const { selectedId, open, close } = useDetailNavigation();
const action = useAction();
const { data: tasks, error, pending, refresh } = usePolling(() => [page.value, pageSize.value, schedule.value, refreshKey.value], signal => props.api.tasks(page.value, signal, schedule.value, pageSize.value));
// 写入可能改变筛选归属与分页总数，取消旧查询后由服务端重新计算，不能保留旧页作当前状态。
function invalidateList() { refreshKey.value++; }
function deleted() { void close(); invalidateList(); }
watch(schedule, () => { page.value = 1; });
watch(() => props.initialSchedule, value => { if (value) schedule.value = value; });
watch(tasks, value => { if (value && page.value > 1 && !value.items.length) page.value = Math.max(1, Math.ceil(value.total / value.page_size)); });
function edit(task?: Task, section: 'general' | 'schedule' = 'general') { editing.value = task; editorSection.value = section; createOpen.value = true; }
function saved(task: Task) { const wasNew = !editing.value; createOpen.value = false; invalidateList(); if (wasNew) void open(task.id); }
function toggleSchedule(task: Task) { void action.perform(signal => props.api.saveTask(task.id, { ...taskInput(task), schedule_enabled: !task.schedule_enabled }, signal), invalidateList); }
</script>
<template>
  <TaskDetail v-if="selectedId" :key="selectedId" :api="api" :task-id="selectedId" :user="user" :environment-only="environmentOnly" @close="close" @changed="invalidateList" @deleted="deleted" />
  <template v-else>
    <div class="page-heading"><div><h1>{{ environmentOnly ? '环境管理' : '任务管理' }}</h1><p class="muted">{{ environmentOnly ? '按任务检查缺项，在独立环境准备依赖。' : '查看任务、每日或 Cron 定时与下一次计划，直接安排执行。' }}</p></div><div class="heading-actions"><button :disabled="pending" @click="refresh">刷新</button><button v-if="!environmentOnly" class="primary" @click="edit()">新建任务</button></div></div>
    <nav v-if="!environmentOnly" class="section-tabs" aria-label="任务视图"><button :class="{ active: schedule === 'all' }" :aria-pressed="schedule === 'all'" @click="schedule = 'all'">全部任务</button><button :class="{ active: schedule !== 'all' }" :aria-pressed="schedule !== 'all'" @click="schedule = 'configured'">定时任务</button></nav>
    <div v-if="schedule !== 'all'" class="filter-bar"><div><label for="schedule-filter">定时状态</label><select id="schedule-filter" v-model="schedule"><option value="configured">全部已配置定时</option><option value="enabled">已开启</option><option value="paused">已暂停</option></select></div><p class="footnote">只显示已设置执行时间的任务；未配置定时的任务可在“全部任务”查看。</p></div>
    <p v-if="error || action.error.value" role="alert" class="alert warning">{{ error || action.error.value }} {{ tasks ? '以下保留上次数据。' : '' }}</p>
    <section class="panel" :aria-busy="pending"><div v-if="!tasks" class="empty-state" role="status">{{ pending ? '正在读取任务…' : '暂时无法读取任务，请刷新重试。' }}</div><div v-else-if="!tasks.items.length" class="empty-state"><h3>{{ schedule === 'all' ? '暂无任务' : '暂无匹配的定时任务' }}</h3><p class="muted">{{ environmentOnly ? '在任务管理中新建任务并上传脚本后，即可检查环境。' : schedule === 'all' ? '先新建任务，再上传单个 Python 脚本或任务包。' : '可从全部任务的“设置定时”入口配置每日时间或 Cron 表达式。' }}</p></div>
      <div v-else class="table-scroll"><table class="device-table"><thead><tr><th>任务 / 执行电脑</th><th>{{ environmentOnly ? '基础解释器' : schedule === 'all' ? '当前版本' : '执行计划' }}</th><th>后续定时</th><th>下一次计划</th><th>操作</th></tr></thead><tbody><tr v-for="task in tasks.items" :key="task.id"><td><strong>{{ task.name }}</strong><span class="cell-secondary">{{ task.created_by_username ? `创建账号：${task.created_by_username}` : '历史任务（管理员管理）' }}</span><span class="cell-secondary">{{ task.device_name }} · 最多排队 {{ task.queue_timeout_seconds / 60 }} 分钟</span></td><td><code v-if="environmentOnly">{{ task.python }}</code><template v-else-if="schedule !== 'all'">{{ scheduleDescription(task) }}<span class="cell-secondary">上海时区</span></template><template v-else>{{ task.current_version?.filename || '尚未上传' }}<span class="cell-secondary">{{ task.current_version ? task.current_version.sha256.slice(0, 12) : '上传后可运行' }}</span></template></td><td><span class="badge" :class="task.schedule_enabled && hasSchedule(task) ? 'success' : 'neutral'">{{ scheduleLabel(task) }}</span><span v-if="schedule === 'all'" class="cell-secondary">{{ scheduleDescription(task) }}</span></td><td>{{ task.next_scheduled_at ? formatTime(task.next_scheduled_at) : '—' }}</td><td><div class="table-actions"><button class="link-button" :aria-label="`查看任务：${task.name}`" @click="open(task.id)">{{ environmentOnly ? '检查与准备' : '管理任务' }}</button><template v-if="!environmentOnly"><button class="link-button" :aria-label="`下载 API 文档：${task.name}`" @click="apiDocumentTask = task">API 文档</button><button class="link-button" :aria-label="`编辑定时：${task.name}`" @click="edit(task, 'schedule')">{{ hasSchedule(task) ? '编辑定时' : '设置定时' }}</button><button v-if="hasSchedule(task)" class="link-button" :aria-label="`${task.schedule_enabled ? '暂停定时' : '开启定时'}：${task.name}`" :disabled="action.pending.value || !task.current_version" @click="toggleSchedule(task)">{{ task.schedule_enabled ? '暂停定时' : '开启定时' }}</button></template></div></td></tr></tbody></table></div>
      <PagePagination v-if="tasks" :page="page" :total="tasks.total" :page-size="tasks.page_size" :pending="pending" @change="page = $event" @page-size-change="changePageSize" />
    </section><p class="page-note">定时使用上海时区；暂停后续定时不会停止正在执行或已经排队的任务。</p>
  </template>
  <TaskApiDocumentDialog v-if="apiDocumentTask" :api="api" :task="apiDocumentTask" :user="user" @close="apiDocumentTask = undefined" />
  <TaskEditor v-if="createOpen" :api="api" :task="editing" :initial-section="editorSection" @close="createOpen = false" @saved="saved" />
</template>

