<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { version } from '../../package.json';
import { documentUrl, parseDocumentLibrary, type DocumentLibrary } from '../documentLibrary';
import { canReadDocument, documentTab, documentTabs, isUserDocument, readDocument, readVerifiedResource, type DocumentTab } from '../documentReading';
import DocumentReader from './DocumentReader.vue';

defineEmits<{ openApi: [] }>();
const library = ref<DocumentLibrary>(), loading = ref(false), libraryError = ref('');
const tab = ref<DocumentTab>('guides'), search = ref(''), selectedId = ref(''), directoryOpen = ref(false);
const source = ref(''), reading = ref(false), readingError = ref(''), copyStatus = ref('');
const downloading = ref(false), downloadStatus = ref(''), downloadError = ref('');
const outline = ref<Array<{ id: string; text: string; level: number }>>([]), activeHeading = ref('');
const readingPane = ref<HTMLElement>();
const remembered: Partial<Record<DocumentTab, string>> = {};
let catalogController: AbortController | undefined, readingController: AbortController | undefined, downloadController: AbortController | undefined;
let catalogGeneration = 0, readingGeneration = 0;
const visibleDocuments = computed(() => {
  const words = search.value.trim().toLocaleLowerCase();
  return library.value?.items.filter(entry => isUserDocument(entry) && documentTab(entry) === tab.value
    && (!words || [entry.title, entry.description, entry.filename].join(' ').toLocaleLowerCase().includes(words))) ?? [];
});
const selected = computed(() => visibleDocuments.value.find(entry => entry.id === selectedId.value));
const currentTab = computed(() => documentTabs.find(entry => entry.id === tab.value)!);
const readable = computed(() => selected.value && canReadDocument(selected.value));
function chooseTab(next: DocumentTab) { tab.value = next; search.value = ''; directoryOpen.value = false; }
function tabKey(event: KeyboardEvent, index: number) {
  const target = event.key === 'ArrowRight' ? (index + 1) % documentTabs.length : event.key === 'ArrowLeft' ? (index + documentTabs.length - 1) % documentTabs.length : event.key === 'Home' ? 0 : event.key === 'End' ? documentTabs.length - 1 : -1;
  if (target < 0) return;
  event.preventDefault(); chooseTab(documentTabs[target]!.id);
  void nextTick(() => document.getElementById('document-tab-' + documentTabs[target]!.id)?.focus());
}
function chooseDocument(identifier: string) { selectedId.value = identifier; remembered[tab.value] = identifier; directoryOpen.value = false; }
watch(visibleDocuments, entries => {
  if (entries.some(entry => entry.id === selectedId.value)) return;
  chooseDocument(entries.find(entry => entry.id === remembered[tab.value])?.id ?? entries[0]?.id ?? '');
});
async function loadLibrary() {
  catalogController?.abort(); const request = new AbortController(); catalogController = request;
  const generation = ++catalogGeneration; loading.value = true; libraryError.value = '';
  try {
    const response = await fetch(documentUrl('catalog.json'), { signal: AbortSignal.any([request.signal, AbortSignal.timeout(12000)]), redirect: 'error', cache: 'no-store' });
    if (!response.ok) throw new Error('目录不可用');
    const parsed = parseDocumentLibrary(await response.json());
    if (generation === catalogGeneration) library.value = parsed;
  } catch {
    if (generation === catalogGeneration && !request.signal.aborted) libraryError.value = '暂时无法读取文档目录，请重试或联系管理员核对资料。';
  } finally { if (generation === catalogGeneration) loading.value = false; }
}
async function loadSelected() {
  downloadController?.abort(); downloading.value = false; downloadStatus.value = ''; downloadError.value = '';
  readingController?.abort(); const request = new AbortController(); readingController = request;
  const generation = ++readingGeneration;
  source.value = ''; readingError.value = ''; copyStatus.value = ''; outline.value = []; activeHeading.value = '';
  reading.value = false;
  const entry = selected.value;
  if (!entry || !canReadDocument(entry)) return;
  reading.value = true;
  try {
    const text = await readDocument(entry, request.signal);
    if (generation !== readingGeneration) return;
    source.value = text;
    await nextTick();
    if (generation === readingGeneration && readingPane.value) readingPane.value.scrollTop = 0;
  } catch {
    if (generation === readingGeneration && !request.signal.aborted) readingError.value = '正文暂时无法打开，可能是网络异常或资料版本不一致。请重试，也可下载文件查看。';
  } finally { if (generation === readingGeneration) reading.value = false; }
}
watch(selected, loadSelected);
async function downloadPackage() {
  const entry = selected.value;
  if (!entry || !entry.filename.endsWith('.zip') || downloading.value) return;
  downloadController?.abort(); const request = new AbortController(); downloadController = request;
  downloading.value = true; downloadStatus.value = ''; downloadError.value = '';
  try {
    const bytes = await readVerifiedResource(entry, request.signal);
    if (request.signal.aborted || selected.value !== entry) return;
    const url = URL.createObjectURL(new Blob([bytes], { type: 'application/zip' }));
    const anchor = document.createElement('a'); anchor.href = url; anchor.download = entry.filename;
    document.body.append(anchor);
    try { anchor.click(); } finally { anchor.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000); }
    downloadStatus.value = '安装包校验通过，已请求下载，请在浏览器下载列表确认。';
  } catch {
    if (!request.signal.aborted) downloadError.value = '安装包下载或完整性校验失败，未保存文件。请重试；持续失败请联系管理员重新发布资料。';
  } finally { if (downloadController === request) downloading.value = false; }
}
async function copyFullText() {
  const generation = readingGeneration;
  try { await navigator.clipboard.writeText(source.value); if (generation === readingGeneration) copyStatus.value = '已复制全文'; }
  catch { if (generation === readingGeneration) copyStatus.value = '复制失败，请允许剪贴板访问或下载文档'; }
}
function jumpTo(identifier: string) {
  const pane = readingPane.value;
  const heading = pane && Array.from(pane.querySelectorAll<HTMLElement>('[id]')).find(element => element.id === identifier);
  if (!pane || !heading) return;
  pane.scrollTo({ top: heading.getBoundingClientRect().top - pane.getBoundingClientRect().top + pane.scrollTop - 24,
    behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' });
  activeHeading.value = identifier;
}
function updatePosition() {
  const pane = readingPane.value;
  if (!pane) return;
  const top = pane.getBoundingClientRect().top + 70;
  const identifiers = new Set(outline.value.map(heading => heading.id));
  const headings = Array.from(pane.querySelectorAll<HTMLElement>('.document-reader [id]')).filter(heading => identifiers.has(heading.id));
  activeHeading.value = headings.filter(heading => heading.getBoundingClientRect().top <= top).at(-1)?.id ?? outline.value[0]?.id ?? '';
}
function setOutline(value: Array<{ id: string; text: string; level: number }>) { outline.value = value; activeHeading.value = value[0]?.id ?? ''; }
onMounted(loadLibrary);
onBeforeUnmount(() => { ++catalogGeneration; ++readingGeneration; catalogController?.abort(); readingController?.abort(); downloadController?.abort(); });
</script>

<template>
  <div class="page-heading reading-heading"><div><h1>文档中心</h1><p class="muted">查阅指南、接口说明与开发资源，直接开始下一步。</p></div><button @click="$emit('openApi')">任务 API 文档 <span aria-hidden="true">↗</span></button></div>
  <p v-if="libraryError" class="alert warning" role="alert">{{ libraryError }} <button :disabled="loading" @click="loadLibrary">重新加载</button></p>
  <p v-if="library && library.version !== version" class="alert warning">页面与资料版本不同，请刷新页面或联系管理员。</p>
  <section class="documentation-shell panel" aria-label="文档阅读中心">
    <div class="documentation-tabs" role="tablist" aria-label="文档分类">
      <button v-for="(entry,index) in documentTabs" :id="'document-tab-' + entry.id" :key="entry.id" role="tab" :aria-selected="tab === entry.id" :tabindex="tab === entry.id ? 0 : -1" aria-controls="document-content" :class="{ active: tab === entry.id }" @click="chooseTab(entry.id)" @keydown="tabKey($event,index)">{{ entry.title }}</button>
      <span class="library-version">v{{ library?.version ?? version }}</span>
    </div>
    <p v-if="loading && !library" class="empty-state" role="status">正在读取文档目录…</p>
    <div v-else-if="library" id="document-content" class="documentation-layout" role="tabpanel" :aria-labelledby="'document-tab-' + tab">
      <aside class="document-directory" :class="{ expanded: directoryOpen }" aria-label="文档目录">
        <div class="directory-heading"><div><span class="directory-eyebrow">{{ currentTab.title }}</span><p>{{ currentTab.description }}</p></div><button class="directory-toggle" :aria-expanded="directoryOpen" @click="directoryOpen = !directoryOpen">{{ directoryOpen ? '收起目录' : '展开目录' }}</button></div>
        <div class="directory-content"><label class="sr-only" for="document-search">搜索本页签文档</label><input id="document-search" v-model="search" type="search" placeholder="搜索本页签文档" />
          <p v-if="!visibleDocuments.length" class="directory-empty" role="status">没有符合条件的文档</p>
          <nav v-else aria-label="选择文档"><button v-for="entry in visibleDocuments" :key="entry.id" :class="{ selected: entry.id === selectedId }" :aria-current="entry.id === selectedId ? 'page' : undefined" @click="chooseDocument(entry.id)"><span>{{ entry.title }}</span><small>{{ entry.filename.endsWith('.zip') ? '安装包' : entry.filename.endsWith('.py') ? '代码' : '' }}</small></button></nav>
          <p class="directory-count">{{ visibleDocuments.length }} 份资料</p>
        </div>
      </aside>
      <article v-if="selected" class="document-article" aria-labelledby="document-title">
        <div class="document-toolbar"><span>{{ currentTab.title }} <span aria-hidden="true">/</span> {{ selected.title }}</span><div><button v-if="readable" :disabled="reading || !source" @click="copyFullText">复制全文</button><button v-if="selected.filename.endsWith('.zip')" :disabled="downloading" :aria-label="'下载' + selected.title" @click="downloadPackage">{{ downloading ? '正在校验…' : '下载 ZIP' }}</button><a v-else :href="documentUrl(selected.filename)" :download="selected.filename" :aria-label="'下载' + selected.title">下载 {{ selected.filename.split('.').pop()?.toUpperCase() }}</a></div></div>
        <p v-if="copyStatus" class="copy-status" role="status">{{ copyStatus }}</p>
        <p v-if="downloadStatus" class="copy-status" role="status">{{ downloadStatus }}</p>
        <p v-if="downloadError" class="alert warning" role="alert">{{ downloadError }}</p>
        <div ref="readingPane" class="document-scroll" tabindex="0" aria-label="文档正文" @scroll.passive="updatePosition">
          <div class="article-intro"><span class="article-category">{{ currentTab.title }}</span><h1 id="document-title">{{ selected.title }}</h1><p>{{ selected.description }}</p></div>
          <p v-if="reading" role="status" class="reading-message">正在打开文档…</p>
          <div v-else-if="readingError" class="alert warning" role="alert">{{ readingError }} <button @click="loadSelected">重新打开</button></div>
          <DocumentReader v-else-if="readable && source" :key="selected.id" :source="source" :filename="selected.filename" :hide-title="true" @outline="setOutline" />
          <div v-else-if="!readable" class="package-resource"><div class="package-symbol" aria-hidden="true">AJ</div><h2>完整安装包</h2><p>包含技能说明、脚本模板、SDK、打包和上传工具。下载后保留整个目录，按“Codex与Skill接入”完成安装。</p><button class="primary" :disabled="downloading" @click="downloadPackage">{{ downloading ? '正在下载并校验…' : '下载完整 Skill' }}</button><dl><dt>文件</dt><dd>{{ selected.filename }}</dd><dt>大小</dt><dd>{{ (selected.size_bytes / 1024).toFixed(1) }} KB</dd></dl><p class="muted">发布与下载时自动校验安装包，无需另外下载校验文件。已有有效的 MCP 连接可继续使用。</p></div>
        </div>
      </article>
      <div v-else class="document-empty" role="status"><h2>没有匹配的文档</h2><p>请调整关键词，或切换上方页签。</p><button @click="search = ''">清空搜索</button></div>
      <aside class="document-outline" aria-label="本页章节"><strong>本页内容</strong><nav v-if="outline.length"><button v-for="entry in outline" :key="entry.id" :class="{ current: activeHeading === entry.id, nested: entry.level > 2 }" :aria-current="activeHeading === entry.id ? 'location' : undefined" @click="jumpTo(entry.id)">{{ entry.text }}</button></nav><p v-else>{{ readable ? '正文内容' : '资源下载' }}</p></aside>
    </div>
    <div v-else-if="!loading" class="empty-state"><p>文档目录暂时不可用</p><button @click="loadLibrary">重新加载</button></div>
  </section>
</template>

<style scoped src="../documentCenter.css"></style>
