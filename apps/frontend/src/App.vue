<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { ApiError, createApi, errorMessage } from './api';
import type { Session } from './contracts';
import LoginPage from './components/LoginPage.vue';
import DeviceDashboard from './components/DeviceDashboard.vue';
import TaskOverview from './components/TaskOverview.vue';
import TasksPage from './components/TasksPage.vue';
import RunsPage from './components/RunsPage.vue';
import NotificationsPage from './components/NotificationsPage.vue';
import ApiAccessPage from './components/ApiAccessPage.vue';
import McpAccessPage from './components/McpAccessPage.vue';
import AccountsPage from './components/AccountsPage.vue';
import DocumentCenter from './components/DocumentCenter.vue';
import { accountRoleLabels } from './accountContracts';
import type { ScheduleFilter } from './taskForm';
import BrandLockup from './components/BrandLockup.vue';
import { version } from '../package.json';
import './platform.css';
import './brand.css';

const user = ref<Session['user'] | null>(null), checking = ref(true), sessionError = ref(''), notice = ref(''), logoutPending = ref(false), logoutError = ref('');
const sections = { overview: '总览', tasks: '任务管理', devices: '执行电脑', runs: '运行记录', environments: '环境管理', notifications: '通知中心', mcp: 'MCP 接入', api: 'API 接入', accounts: '账号管理', documents: '文档中心' };
const navigation = computed(() => Object.entries(sections).filter(([key]) => key !== 'accounts' || user.value?.role === 'admin') as [keyof typeof sections, string][]);
const section = ref<keyof typeof sections>('overview');
const initialSchedule = ref<ScheduleFilter>('all');
function openSchedules() { initialSchedule.value = 'enabled'; section.value = 'tasks'; }
function navigate(key: keyof typeof sections) { initialSchedule.value = 'all'; section.value = key; document.documentElement.scrollTop = 0; document.body.scrollTop = 0; }
const api = createApi(() => { user.value = null; notice.value = '登录已失效，请重新登录。'; logoutError.value = ''; });
let sessionController: AbortController | undefined, logoutController: AbortController | undefined;
async function restoreSession() {
  sessionController?.abort(); sessionController = new AbortController(); checking.value = true; sessionError.value = '';
  try { user.value = await api.session(sessionController.signal); }
  catch (failure) { if (!sessionController.signal.aborted && !(failure instanceof ApiError && failure.status === 401)) sessionError.value = errorMessage(failure); }
  finally { checking.value = false; }
}
function authenticated(account: Session['user']) { user.value = account; notice.value = ''; section.value = 'overview'; }
async function logout() {
  if (logoutPending.value) return;
  logoutController = new AbortController(); logoutPending.value = true; logoutError.value = '';
  try { await api.logout(logoutController.signal); user.value = null; notice.value = '已安全退出登录。'; }
  catch (failure) { if (!logoutController.signal.aborted) logoutError.value = errorMessage(failure); }
  finally { logoutPending.value = false; }
}
onMounted(restoreSession);
onBeforeUnmount(() => { sessionController?.abort(); logoutController?.abort(); api.clearSession(); });
</script>

<template>
  <main v-if="checking || sessionError" class="session-screen"><BrandLockup /><p v-if="checking" role="status">正在确认登录状态…</p><template v-else><p class="alert warning" role="alert">{{ sessionError }}</p><button class="primary" @click="restoreSession">重新连接</button></template></main>
  <LoginPage v-else-if="!user" :api="api" :notice="notice" @authenticated="authenticated" />
  <div v-else class="app-shell">
    <aside class="sidebar"><div class="brand"><BrandLockup /><span>自动化控制中台</span></div>
      <nav class="main-nav" aria-label="主导航"><button v-for="([key, label], index) in navigation" :key="key" :class="{ active: section === key }" :aria-current="section === key ? 'page' : undefined" @click="navigate(key)"><span class="nav-symbol" aria-hidden="true">{{ String(index + 1).padStart(2, '0') }}</span>{{ label }}</button></nav>
      <div class="sidebar-footer product-meta"><span class="product-version">v{{ version }}</span><span class="product-author">开发者 <strong>@iexi</strong></span></div>
    </aside>
    <div class="workspace"><header class="topbar"><div class="breadcrumb">中台 <span aria-hidden="true">/</span> <strong>{{ sections[section] }}</strong></div><div class="account"><span>{{ user.username }} <span class="role-label">{{ accountRoleLabels[user.role] }}</span></span><button class="quiet" :disabled="logoutPending" @click="logout">{{ logoutPending ? '正在退出…' : '退出登录' }}</button></div></header>
      <main class="main-content"><p v-if="logoutError" role="alert" class="alert danger">退出失败：{{ logoutError }} 当前登录仍保留，请重试。</p>
        <TaskOverview v-if="section === 'overview'" :api="api" @schedules="openSchedules" />
        <DeviceDashboard v-if="section === 'overview' || section === 'devices'" :key="section" :api="api" :section="section" :can-manage="user.role === 'admin'" />
        <TasksPage v-else-if="section === 'tasks' || section === 'environments'" :key="section" :api="api" :environment-only="section === 'environments'" :initial-schedule="initialSchedule" :user="user" />
        <RunsPage v-else-if="section === 'runs'" :api="api" />
        <NotificationsPage v-else-if="section === 'notifications'" :api="api" :can-manage="user.role === 'admin'" />
        <ApiAccessPage v-else-if="section === 'api'" :api="api" :user="user" @open-documents="navigate('documents')" />
        <McpAccessPage v-else-if="section === 'mcp'" :api="api" :user="user" />
        <AccountsPage v-else-if="section === 'accounts' && user.role === 'admin'" :api="api" :current-user-id="user.id" />
        <DocumentCenter v-else-if="section === 'documents'" @open-api="navigate('api')" />
      </main>
    </div>
  </div>
</template>
