<script lang="ts" setup>
import type { NewsItem, NewsSourceStatus, NewsStatus } from '#/api';

import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';

import { Page } from '@vben/common-ui';

import { Alert, Button, Card, Checkbox, Empty, InputSearch, RadioButton, RadioGroup, Select, Spin, Table, Tag, Tooltip } from 'ant-design-vue';

import { newsItemsApi, newsStatusApi } from '#/api';

const status = ref<NewsStatus>();
const items = ref<NewsItem[]>([]);
const nextBefore = ref<null | string>(null);
const loading = ref(false);
const loadingMore = ref(false);
const failed = ref('');
const chosen = ref<string[]>([]);
const language = ref<string>('');
const keyword = ref('');
const unlockedOnly = ref(false);
const expanded = ref<Set<number>>(new Set());
const showStatus = ref(false);
let timer: ReturnType<typeof setInterval> | undefined;

const sourceOptions = computed(() => (status.value?.sources ?? []).map((s) => ({ label: s.name, value: s.id })));
const query = () => ({
  language: language.value || undefined,
  limit: 100,
  q: keyword.value.trim() || undefined,
  sources: chosen.value.length > 0 ? chosen.value.join(',') : undefined,
  unlocked_only: unlockedOnly.value || undefined,
});

/** A source's health, as a word and a colour (never colour alone). */
function health(s: NewsSourceStatus | Record<string, any>): { color: string; label: string } {
  if (!s.enabled) return { color: 'default', label: '已停用' };
  if (!s.last_fetch) return { color: 'default', label: '未采集' };
  if (!s.last_fetch.ok) return { color: 'error', label: '失败' };
  return { color: 'success', label: '正常' };
}

const updatedText = computed(() => {
  const s = status.value;
  if (!s) return '';
  const last = s.sources.map((x) => x.last_fetch?.at ?? '').sort().at(-1) ?? '';
  return `共 ${s.total} 条，今天 ${s.today} 条${last ? `，最后采集 ${last.slice(5, 16)}` : ''}`;
});

async function loadStatus() {
  try {
    status.value = await newsStatusApi();
  } catch {
    /* the list call reports the error */
  }
}

async function load() {
  loading.value = items.value.length === 0;
  failed.value = '';
  try {
    const page = await newsItemsApi(query());
    items.value = page.items;
    nextBefore.value = page.next_before;
  } catch (error: any) {
    failed.value = error?.response?.data?.detail?.message ?? error?.message ?? '加载失败';
  } finally {
    loading.value = false;
  }
}

async function loadMore() {
  if (!nextBefore.value) return;
  loadingMore.value = true;
  try {
    const page = await newsItemsApi({ ...query(), before: nextBefore.value });
    const seen = new Set(items.value.map((i) => i.id));
    items.value = [...items.value, ...page.items.filter((i) => !seen.has(i.id))];
    nextBefore.value = page.next_before;
  } finally {
    loadingMore.value = false;
  }
}

/** Every minute: new items on top, the rest of the list kept. */
async function refresh() {
  await loadStatus();
  try {
    const page = await newsItemsApi(query());
    const seen = new Set(items.value.map((i) => i.id));
    const fresh = page.items.filter((i) => !seen.has(i.id));
    if (fresh.length > 0) items.value = [...fresh, ...items.value];
  } catch {
    /* keep what is shown */
  }
}

function toggleSource(id: string) {
  chosen.value = chosen.value.includes(id) ? chosen.value.filter((x) => x !== id) : [...chosen.value, id];
}
function toggleExpand(id: number) {
  const next = new Set(expanded.value);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  expanded.value = next;
}

watch([chosen, language, unlockedOnly], load);
onMounted(async () => {
  await loadStatus();
  await load();
  timer = setInterval(refresh, 60_000);
});
onBeforeUnmount(() => timer && clearInterval(timer));

const statusColumns = [
  { dataIndex: 'name', key: 'name', title: '来源' },
  { key: 'health', title: '状态' },
  { dataIndex: 'today', key: 'today', title: '今天', align: 'right' as const },
  { dataIndex: 'last_24h', key: 'last_24h', title: '24 小时', align: 'right' as const },
  { dataIndex: 'items', key: 'items', title: '累计', align: 'right' as const },
  { key: 'interval', title: '间隔' },
  { key: 'last', title: '最后采集' },
  { key: 'error', title: '错误' },
];
</script>

<template>
  <Page title="消息面" description="各渠道快讯、公告和官方消息，后台自动采集。现在只展示原文，多空分析在后续阶段加上">
    <template #extra>
      <span class="text-muted-foreground mr-3 text-sm">{{ updatedText }}</span>
      <Button size="small" @click="showStatus = !showStatus">{{ showStatus ? '收起采集状态' : '采集状态' }}</Button>
    </template>
    <Spin :spinning="loading">
      <Alert v-if="failed" type="info" show-icon :message="failed" class="mb-4" />
      <Card v-if="status" size="small">
        <div class="flex flex-wrap gap-2">
          <Tooltip v-for="s in status.sources.filter((x) => x.enabled)" :key="s.id"
                   :title="s.last_fetch?.ok === false ? `采集失败：${s.last_fetch.error}` : `${s.category ?? ''} · 每 ${s.interval_minutes} 分钟`">
            <Tag class="cursor-pointer" :color="chosen.includes(s.id) ? 'blue' : undefined" @click="toggleSource(s.id)">
              {{ s.name }} {{ s.today }}<span v-if="s.last_fetch?.ok === false" class="ml-1 text-red-500">· 失败</span>
            </Tag>
          </Tooltip>
          <Tag v-if="chosen.length" class="cursor-pointer" @click="chosen = []">清除筛选</Tag>
        </div>
        <div class="mt-3 flex flex-wrap items-center gap-3">
          <RadioGroup v-model:value="language" size="small">
            <RadioButton value="">全部</RadioButton>
            <RadioButton value="zh">中文</RadioButton>
            <RadioButton value="en">英文</RadioButton>
          </RadioGroup>
          <InputSearch v-model:value="keyword" placeholder="关键词，如 美联储、黄金、降准" style="width: 260px" size="small" allow-clear @search="load" />
          <Checkbox v-model:checked="unlockedOnly">只看免费全文</Checkbox>
          <Select v-model:value="chosen" mode="multiple" :options="sourceOptions" placeholder="按来源筛选" size="small" style="min-width: 220px" allow-clear />
        </div>
      </Card>
      <Card v-if="showStatus && status" size="small" title="采集状态" class="mt-4">
        <Table :columns="statusColumns" :data-source="status.sources" row-key="id" size="small" :pagination="false">
          <template #bodyCell="{ column, record }">
            <template v-if="column.key === 'health'"><Tag :color="health(record).color">{{ health(record).label }}</Tag></template>
            <template v-else-if="column.key === 'interval'">{{ record.interval_minutes }} 分钟</template>
            <template v-else-if="column.key === 'last'">{{ record.last_fetch?.at?.slice(5, 16) ?? '—' }}</template>
            <template v-else-if="column.key === 'error'">
              <span class="text-xs text-red-500">{{ record.last_fetch?.ok === false ? record.last_fetch.error?.slice(0, 80) : '' }}</span>
              <span v-if="record.failures_24h" class="text-muted-foreground ml-1 text-xs">（24 小时失败 {{ record.failures_24h }} 次）</span>
            </template>
          </template>
        </Table>
      </Card>
      <Card size="small" class="mt-4">
        <!-- one wrapper: Card flattens its slot, which would break the keyed v-for (stale rows after a filter) -->
        <div>
          <div v-for="item in items" :key="item.id" class="border-b border-dashed py-2 last:border-b-0">
            <div class="flex flex-wrap items-center gap-2 text-xs">
              <span class="text-muted-foreground font-mono">{{ item.published_at.slice(5, 16) }}</span>
              <Tag class="m-0">{{ item.source_name }}</Tag>
              <Tag v-if="item.important" color="red" class="m-0">重要</Tag>
              <Tag v-if="item.locked" color="gold" class="m-0">付费内容</Tag>
              <Tag v-if="item.category && !['快讯', '全球快讯'].includes(item.category)" class="m-0">{{ item.category }}</Tag>
              <Tag v-if="item.column" color="purple" class="m-0">{{ item.column }}</Tag>
              <Tag v-for="t in item.tags" :key="t" color="blue" class="m-0">{{ t }}</Tag>
              <span v-for="s in item.symbols" :key="s" class="text-muted-foreground">{{ s }}</span>
            </div>
            <div class="mt-1 cursor-pointer leading-6" @click="toggleExpand(item.id)">
              <span v-if="item.title" class="font-medium">{{ item.title }}</span>
              <span v-if="item.title && item.content" class="mx-1"> </span>
              <span v-if="item.content" :class="expanded.has(item.id) ? '' : 'line-clamp-2'" class="text-foreground/80" style="white-space: pre-line">{{ item.content }}</span>
              <a v-if="item.url" :href="item.url" target="_blank" rel="noopener noreferrer" class="ml-2 text-xs" @click.stop>原文</a>
            </div>
          </div>
          <Empty v-if="!loading && items.length === 0" description="没有符合条件的消息" />
          <div v-if="nextBefore" class="mt-3 text-center">
            <Button :loading="loadingMore" @click="loadMore">加载更早的</Button>
          </div>
        </div>
      </Card>
    </Spin>
  </Page>
</template>
