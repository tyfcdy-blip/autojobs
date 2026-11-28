<script setup lang="ts">
import type { Device } from '../contracts';
import { connection, execution } from '../presentation';
defineProps<{ device: Device; kind: 'connection' | 'execution' }>();
</script>
<template>
  <span v-if="kind === 'connection'" class="badge" :class="connection(device).tone"><span class="status-dot" aria-hidden="true"></span>{{ connection(device).label }}</span>
  <span v-else class="badge" :class="execution(device).tone">{{ execution(device).label }}</span>
</template>
