<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { version } from '../../package.json';
import { documentUrl, parseDocumentLibrary, type DocumentLibrary } from '../documentLibrary';

defineEmits<{ openApi: [] }>();
const library = ref<DocumentLibrary>(), loading = ref(false), error = ref('');
const search = ref(''), category = ref('全部');
let controller: AbortController | undefined;
let generation = 0;
const categories = computed(() => ['全部', ...new Set(library.value?.items.map(entry => entry.category) ?? [])]);
const documents = computed(() => {
  const words = search.value.trim().toLocaleLowerCase();
  return library.value?.items.filter(entry => (category.value === '全部' || entry.category === category.value)
    && (!words || [entry.title, entry.description, entry.filename].join(' ').toLocaleLowerCase().includes(words))) ?? [];
});
async function load() {
  controller?.abort(); controller = new AbortController();
  const current = ++generation;
  loading.value = true; error.value = '';
  try {
    const response = await fetch(documentUrl('catalog.json'), {
      signal: AbortSignal.any([controller.signal, AbortSignal.timeout(12000)]), redirect: 'error', cache: 'no-store',
    });
    if (!response.ok) throw new Error('下载目录不可用');
    const parsed = parseDocumentLibrary(await response.json());
    if (current === generation) library.value = parsed;
  } catch {
    if (current === generation && !controller.signal.aborted) error.value = '暂时无法读取文档目录，请重试或联系管理员检查发布文件。';
  } finally {
    if (current === generation) loading.value = false;
  }
}
function fileSize(bytes: number) { return bytes < 1024 ? bytes + ' B' : (bytes / 1024).toFixed(1) + ' KB'; }
onMounted(load);
onBeforeUnmount(() => { ++generation; controller?.abort(); });
</script>

<template>
  <div class="page-heading"><div><h1>文档中心</h1><p class="muted">AutoJobs {{ version }} · 从第一次接入到脚本交付，所需资料集中下载。</p></div></div>
  <section class="panel api-shortcut"><div><h2>需要把任务交给外部系统调用？</h2><p class="muted">前往 API 接入，选择任务，下载带任务编号、参数说明和示例的专属文档。</p></div><button @click="$emit('openApi')">前往 API 接入</button></section>
  <section class="panel library-panel" aria-label="使用资料">
    <div class="filter-bar"><div><label for="document-search">搜索资料</label><input id="document-search" v-model="search" type="search" placeholder="输入关键词，例如参数、Skill、更新日志" /></div><div><label for="document-category">资料分类</label><select id="document-category" v-model="category"><option v-for="name in categories" :key="name">{{ name }}</option></select></div></div>
    <p v-if="loading" role="status" class="muted">正在读取文档目录…</p>
    <div v-if="error" class="alert warning" role="alert">{{ error }} <button :disabled="loading" @click="load">重新加载</button></div>
    <template v-if="library">
      <p class="footnote">资料版本 {{ library.version }} · {{ documents.length }} 份资料 · Markdown 文档下载后可用编辑器查看。</p>
      <p v-if="library.version !== version" class="alert warning">页面与资料版本不同，请刷新页面；仍不一致时请联系管理员核对更新。</p>
      <p v-if="!documents.length" class="empty-state" role="status">没有符合条件的资料，请调整关键词或分类。</p>
      <ul v-else class="document-list"><li v-for="entry in documents" :key="entry.id">
        <div class="document-description"><span class="footnote">{{ entry.category }}</span><h2>{{ entry.title }}</h2><p class="muted">{{ entry.description }}</p><span class="footnote">{{ entry.filename }} · {{ fileSize(entry.size_bytes) }}</span></div>
        <a :href="documentUrl(entry.filename)" :download="entry.filename" :aria-label="'下载' + entry.title">下载 {{ entry.filename.split('.').pop()?.toUpperCase() }}</a>
      </li></ul>
    </template>
  </section>
</template>

<style scoped>
.api-shortcut{display:flex;align-items:center;justify-content:space-between;gap:20px;padding:24px;margin-bottom:24px}.api-shortcut h2{margin:0;font-size:17px}.api-shortcut p{margin:8px 0 0}.api-shortcut button{flex-shrink:0}.library-panel{padding:24px}.filter-bar>div:first-child{flex:1}.document-list{list-style:none;margin:0;padding:0}.document-list li{display:flex;align-items:center;gap:24px;justify-content:space-between;padding:22px 0;border-top:1px solid var(--line)}.document-description{min-width:0;overflow-wrap:anywhere}.document-description h2{font-size:17px;margin:5px 0}.document-description p{margin:7px 0;line-height:1.7}.document-list a{flex-shrink:0;color:var(--teal);font-weight:600;text-underline-offset:4px;padding:12px 0}.document-list a:focus-visible{outline:2px solid var(--teal);outline-offset:4px}@media(max-width:600px){.api-shortcut{align-items:flex-start;flex-direction:column}.library-panel{padding:16px}.document-list li{gap:12px;align-items:flex-start;flex-wrap:wrap}.document-list a{padding:8px 0}}
</style>
