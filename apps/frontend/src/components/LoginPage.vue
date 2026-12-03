<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue';
import type { Api } from '../api';
import { errorMessage } from '../api';
import type { Session } from '../contracts';
import BrandLockup from './BrandLockup.vue';

const props = defineProps<{ api: Api; notice: string }>();
const emit = defineEmits<{ authenticated: [user: Session['user']] }>();
const username = ref(''), password = ref(''), pending = ref(false), error = ref('');
const valid = computed(() => /^[a-z][a-z0-9_.-]{2,31}$/.test(username.value.trim()) && password.value.length >= 1 && password.value.length <= 128);
let controller: AbortController | undefined;
async function submit() {
  if (pending.value || !valid.value) return;
  controller = new AbortController(); pending.value = true; error.value = '';
  try {
    const user = await props.api.login(username.value.trim(), password.value, controller.signal);
    if (!controller.signal.aborted) emit('authenticated', user);
  } catch (failure) { if (!controller.signal.aborted) error.value = errorMessage(failure); }
  finally { password.value = ''; pending.value = false; }
}
onBeforeUnmount(() => { controller?.abort(); password.value = ''; });
</script>

<template>
  <main class="login-page">
    <div class="login-brand"><BrandLockup /><span>自动化控制中台</span></div>
    <section class="login-panel panel" aria-labelledby="login-title">
      <div class="eyebrow">管理员工作台</div>
      <h1 id="login-title">登录中台</h1>
      <p class="muted">查看执行电脑的连接与运行状态。</p>
      <p v-if="notice" class="notice" role="status">{{ notice }}</p>
      <form @submit.prevent="submit">
        <label for="username">账号</label>
        <input id="username" v-model="username" name="username" autocomplete="username" required minlength="3" maxlength="32" pattern="[a-z][a-z0-9_.\-]{2,31}" aria-describedby="username-help" :disabled="pending" autofocus />
        <p id="username-help" class="footnote">3–32 位，以小写字母开头，可包含数字、下划线、点和短横线。</p>
        <label for="password">密码</label>
        <input id="password" v-model="password" name="password" type="password" autocomplete="current-password" required maxlength="128" :disabled="pending" />
        <p v-if="error" class="alert danger" role="alert">{{ error }}</p>
        <button class="primary login-submit" type="submit" :disabled="pending || !valid">{{ pending ? '正在登录…' : '登录' }}</button>
      </form>
      <p class="footnote">请使用已创建的管理员账号。没有默认账号或密码。</p>
    </section>
    <p class="login-footer">执行电脑 · 连接状态 · 运行观测</p>
  </main>
</template>
