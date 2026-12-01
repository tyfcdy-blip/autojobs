<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue';
import type { Api } from '../api';
import { accountRoleLabels, validPassword, type Account, type AccountRole } from '../accountContracts';
import { useAction } from '../useAction';
import AppDialog from './AppDialog.vue';
const props = defineProps<{ api: Api; account?: Account; currentUserId: string }>();
const emit = defineEmits<{ close: []; saved: [account: Account] }>();
const username = ref(''), password = ref(''), confirmation = ref(''), role = ref<AccountRole>(props.account?.role || 'member');
const active = ref(props.account?.is_active ?? true), validation = ref('');
const { pending, error, perform } = useAction();
function close() { if (!pending.value) { password.value = ''; confirmation.value = ''; emit('close'); } }
function save() {
  validation.value = '';
  if (props.account) {
    if (props.account.id === props.currentUserId && (role.value !== props.account.role || !active.value)) {
      validation.value = '不能停用自己或修改自己的角色。'; return;
    }
    void perform(signal => props.api.updateAccount(props.account!.id, { role: role.value, is_active: active.value }, signal), account => emit('saved', account));
    return;
  }
  if (!/^[a-z][a-z0-9_.-]{2,31}$/.test(username.value.trim())) { validation.value = '账号须为3–32位，以小写字母开头，可包含数字、下划线、点和短横线。'; return; }
  if (!validPassword(password.value)) { validation.value = '密码须为12–128个字符。'; return; }
  if (password.value !== confirmation.value) { validation.value = '两次密码不一致。'; return; }
  void perform(signal => props.api.createAccount({ username: username.value.trim(), password: password.value, role: role.value }, signal), account => {
    password.value = ''; confirmation.value = ''; emit('saved', account);
  });
}
onBeforeUnmount(() => { password.value = ''; confirmation.value = ''; });
</script>
<template>
  <AppDialog :title="account ? '编辑账号权限' : '新增账号'" labelledby="account-editor-title" @close="close">
    <form @submit.prevent="save">
      <p v-if="validation || error" class="alert danger" role="alert">{{ validation || error }}</p>
      <template v-if="account"><p>账号：<strong>{{ account.username }}</strong></p><p class="muted">角色或启用状态变化后，该账号需要重新登录并重新生成令牌。其任务、历史记录和已保存的定时保留。</p></template>
      <template v-else>
        <label for="account-username">账号</label><input id="account-username" v-model="username" required minlength="3" maxlength="32" autocomplete="off" :disabled="pending" />
        <label for="account-password">初始密码</label><input id="account-password" v-model="password" type="password" required autocomplete="new-password" :disabled="pending" />
        <label for="account-password-confirmation">确认初始密码</label><input id="account-password-confirmation" v-model="confirmation" type="password" required autocomplete="new-password" :disabled="pending" />
      </template>
      <label for="account-role">账号角色</label><select id="account-role" v-model="role" :disabled="pending || account?.id === currentUserId"><option v-for="(label, key) in accountRoleLabels" :key="key" :value="key">{{ label }}</option></select>
      <p class="footnote">普通成员管理自己创建的任务；平台管理员管理全部任务、执行电脑、通知配置和账号。</p>
      <template v-if="account"><label for="account-active">账号状态</label><select id="account-active" v-model="active" :disabled="pending || account.id === currentUserId"><option :value="true">启用</option><option :value="false">停用</option></select></template>
      <div class="modal-actions"><button type="button" :disabled="pending" @click="close">取消</button><button type="submit" class="primary" :disabled="pending">{{ pending ? '正在保存…' : account ? '确认保存' : '创建账号' }}</button></div>
    </form>
  </AppDialog>
</template>
