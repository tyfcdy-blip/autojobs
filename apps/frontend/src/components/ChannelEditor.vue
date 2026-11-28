<script setup lang="ts">
import { ref } from 'vue';
import type { Api } from '../api';
import type { Channel, ChannelInput } from '../platformContracts';
import { useAction } from '../useAction';
import AppDialog from './AppDialog.vue';
const props = defineProps<{ api: Api; channel?: Channel }>();
const emit = defineEmits<{ close: []; saved: [] }>();
const name = ref(props.channel?.name || ''), webhook = ref(''), secret = ref(''), enabled = ref(props.channel?.enabled ?? true), clearSecret = ref(false), validation = ref('');
const { pending, error, perform } = useAction();
function save() {
  validation.value = '';
  if (!name.value.trim() || name.value.length > 80) { validation.value = '机器人名称请填写 1–80 个字符。'; return; }
  if (webhook.value || !props.channel) {
    try { const url = new URL(webhook.value); if (url.origin !== 'https://oapi.dingtalk.com' || url.pathname !== '/robot/send' || !/^[A-Za-z0-9_-]{16,256}$/.test(url.searchParams.get('access_token') || '') || [...url.searchParams].length !== 1 || url.username || url.password || url.hash) throw new Error(); }
    catch { validation.value = '请填写钉钉群机器人的有效 HTTPS Webhook。'; return; }
  }
  const input: ChannelInput = { name: name.value.trim(), enabled: enabled.value };
  if (webhook.value) input.webhook = webhook.value;
  if (clearSecret.value) input.secret = ''; else if (secret.value) input.secret = secret.value;
  void perform(signal => props.api.saveChannel(props.channel?.id || null, input, signal), () => { webhook.value = ''; secret.value = ''; emit('saved'); });
}
</script>
<template><AppDialog :title="channel ? '编辑钉钉机器人' : '添加钉钉机器人'" labelledby="channel-editor-title" @close="!pending && emit('close')"><form @submit.prevent="save"><p class="muted">从钉钉群自定义机器人中复制 Webhook；如启用加签，同时填写签名密钥。</p><p v-if="validation || error" class="alert danger" role="alert">{{ validation || error }}</p>
  <label for="channel-name">机器人名称</label><input id="channel-name" v-model="name" maxlength="80" required :disabled="pending" />
  <label for="channel-webhook">Webhook {{ channel ? '（留空保留）' : '' }}</label><input id="channel-webhook" v-model="webhook" type="password" autocomplete="new-password" maxlength="2048" :required="!channel" :disabled="pending" /><p v-if="channel?.webhook_configured" class="footnote">已配置，服务器不会返回原始地址。</p>
  <label for="channel-secret">加签密钥 {{ channel ? '（留空保留）' : '（可选）' }}</label><input id="channel-secret" v-model="secret" type="password" autocomplete="new-password" maxlength="256" :disabled="pending || clearSecret" /><p v-if="channel?.secret_configured" class="footnote">已配置加签密钥。</p>
  <label v-if="channel?.secret_configured" class="checkbox-row"><input v-model="clearSecret" type="checkbox" :disabled="pending" />清除已有加签密钥</label><label class="checkbox-row"><input v-model="enabled" type="checkbox" :disabled="pending" />启用这个机器人</label>
  <div class="modal-actions"><button type="button" :disabled="pending" @click="emit('close')">取消</button><button class="primary" type="submit" :disabled="pending">{{ pending ? '正在保存…' : '保存机器人' }}</button></div>
</form></AppDialog></template>
