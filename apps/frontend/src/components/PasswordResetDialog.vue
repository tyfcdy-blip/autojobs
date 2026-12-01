<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue';
import type { Api } from '../api';
import { validPassword, type Account } from '../accountContracts';
import { useAction } from '../useAction';
import AppDialog from './AppDialog.vue';
const props = defineProps<{ api: Api; account: Account }>();
const emit = defineEmits<{ close: []; saved: [] }>();
const password = ref(''), confirmation = ref(''), validation = ref('');
const { pending, error, perform } = useAction();
function close() { if (!pending.value) { password.value = ''; confirmation.value = ''; emit('close'); } }
function save() {
  validation.value = '';
  if (!validPassword(password.value)) { validation.value = '密码须为12–128个字符。'; return; }
  if (password.value !== confirmation.value) { validation.value = '两次密码不一致。'; return; }
  void perform(signal => props.api.resetAccountPassword(props.account.id, password.value, signal), () => {
    password.value = ''; confirmation.value = ''; emit('saved');
  });
}
onBeforeUnmount(() => { password.value = ''; confirmation.value = ''; });
</script>
<template><AppDialog title="重置账号密码" labelledby="account-password-title" @close="close">
  <form @submit.prevent="save"><p>为 <strong>{{ account.username }}</strong> 设置新密码。</p><p class="alert warning">确认后，该账号的登录会话和访问令牌都会失效。已提交的任务和定时仍会继续执行。</p>
    <p v-if="validation || error" class="alert danger" role="alert">{{ validation || error }}</p>
    <label for="reset-password">新密码</label><input id="reset-password" v-model="password" type="password" required autocomplete="new-password" :disabled="pending" />
    <label for="reset-password-confirmation">确认新密码</label><input id="reset-password-confirmation" v-model="confirmation" type="password" required autocomplete="new-password" :disabled="pending" />
    <div class="modal-actions"><button type="button" :disabled="pending" @click="close">取消</button><button type="submit" class="danger" :disabled="pending">{{ pending ? '正在重置…' : '确认重置密码' }}</button></div>
  </form>
</AppDialog></template>
