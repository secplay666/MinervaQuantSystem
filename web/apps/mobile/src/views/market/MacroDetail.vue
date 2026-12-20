<script setup lang="ts">
import type { MacroDaily, MacroEvent, MacroEventDetail, MacroEventPage, MacroMeta, MacroPart } from './macro-api';

import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';

import { showFailToast } from 'vant';

import { qs, request } from '../../api';
import { dayLabel, fmtScore, PART_NAMES, strengthDots } from './macro-api';
import { loadMeta, macroStore } from './macro-store';

const route = useRoute();
const router = useRouter();
const session = computed(() => (typeof route.query.session === 'string' && route.query.session) || undefined);
const target = computed(() => (typeof route.query.target === 'string' && route.query.target) || undefined);

const meta = ref<MacroMeta | null>(macroStore.meta);
const daily = ref<MacroDaily | null>(macroStore.daily);
const keyword = ref('');
const includeIrrelevant = ref(false);
const events = ref<MacroEvent[]>([]);
const nextBefore = ref<null | string>(null);
const eventsLoading = ref(false);
const refreshing = ref(false);
const details = ref<Record<number, MacroEventDetail>>({});
let searchTimer: ReturnType<typeof setTimeout> | undefined;
let seq = 0;

const targetName = computed<Record<string, string>>(() => Object.fromEntries((meta.value?.targets ?? []).map((t) => [t.id, t.name])));
const typeName = computed(() => Object.fromEntries((meta.value?.event_types ?? []).map((t) => [t.id, t.name])));
const sources = computed(() => macroStore.sources);

const columnOf = computed<Record<string, boolean>>(() => Object.fromEntries((daily.value?.columns ?? []).map((c) => [c.day, c.session])));
const dayText = computed(() => (session.value ? dayLabel(session.value, columnOf.value[session.value]) : '全部交易日'));
const selCell = computed(() => (session.value && target.value ? daily.value?.scores[session.value]?.[target.value] : undefined));
const selParts = computed(() => {
  const parts = session.value && target.value ? daily.value?.parts?.[session.value]?.[target.value] : undefined;
  if (!parts) return [];
  return (['after', 'closed', 'day'] as MacroPart[]).filter((p) => parts[p] !== undefined).map((p) => `${PART_NAMES[p]} ${fmtScore(parts[p])}`);
});

/** The grid is normally in the store (came from the heatmap page); on a fresh start or deep link fetch it. */
async function ensureData() {
  if (!meta.value) meta.value = await loadMeta().catch(() => null);
  const need = !daily.value || Boolean(session.value && !daily.value.columns.some((c) => c.day === session.value));
  if (need) {
    try {
      daily.value = await request<MacroDaily>(`/news/macro/daily${qs({ days: session.value ? 250 : macroStore.days })}`);
    } catch {
      // the breakdown is optional; the events still load
    }
  }
}

function query(before?: null | string) {
  return {
    before: before ?? undefined,
    include_irrelevant: includeIrrelevant.value || undefined,
    limit: 50,
    q: keyword.value.trim() || undefined,
    session: session.value,
    target: target.value,
  };
}
async function loadEvents(more = false) {
  const mine = ++seq;
  eventsLoading.value = true;
  try {
    const page = await request<MacroEventPage>(`/news/macro/events${qs(query(more ? nextBefore.value : undefined))}`);
    if (mine !== seq) return;
    if (more) {
      const seen = new Set(events.value.map((e) => e.id));
      events.value = [...events.value, ...page.items.filter((e) => !seen.has(e.id))];
    } else {
      events.value = page.items;
    }
    nextBefore.value = page.next_before;
  } catch (error: any) {
    if (mine !== seq) return;
    if (!more) {
      events.value = [];
      nextBefore.value = null;
    }
    showFailToast(error?.message ?? '事件加载失败');
  } finally {
    if (mine === seq) eventsLoading.value = false;
  }
}
async function reload() {
  await Promise.all([ensureData(), loadEvents()]);
  refreshing.value = false;
}
async function toggleDetail(id: number) {
  if (details.value[id]) {
    const next = { ...details.value };
    delete next[id];
    details.value = next;
    return;
  }
  try {
    const detail = await request<MacroEventDetail>(`/news/macro/events/${id}`);
    details.value = { ...details.value, [id]: detail };
  } catch (error: any) {
    showFailToast(error?.message ?? '加载失败');
  }
}

watch([session, target, includeIrrelevant], () => {
  details.value = {};
  void loadEvents();
  void ensureData();
});
watch(keyword, () => {
  if (searchTimer) clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    details.value = {};
    void loadEvents();
  }, 350);
});
onMounted(() => {
  void ensureData();
  void loadEvents();
});
onBeforeUnmount(() => {
  if (searchTimer) clearTimeout(searchTimer);
});
</script>

<template>
  <van-nav-bar title="多空明细" left-arrow @click-left="router.back()" />
  <van-pull-refresh v-model="refreshing" @refresh="reload">
    <div class="card mx-sum">
      <div class="mx-sum-title">{{ target ? (targetName[target] ?? target) : '全部目标' }} · {{ dayText }}</div>
      <template v-if="session && target">
        <template v-if="selCell">
          净分 <b>{{ fmtScore(selCell.score) }}</b>（利多 {{ selCell.bull.toFixed(1) }}，利空 {{ selCell.bear.toFixed(1) }}；{{ selCell.topics }} 个话题、{{ selCell.events }} 件事，同一话题只计最强的一件）
          <template v-if="selParts.length > 1"><br />其中 {{ selParts.join('，') }}（同一话题在每段里各计一次，分段相加可能和合计不同）</template>
        </template>
        <template v-else-if="daily">这一格没有计入的事件</template>
      </template>
    </div>

    <div class="card mx-events">
      <div class="mx-filter">
        <input v-model="keyword" class="mx-input" placeholder="关键词或话题" enterkeyhint="search" />
        <van-checkbox v-model="includeIrrelevant" icon-size="16px">包括不计入</van-checkbox>
      </div>
      <div v-if="eventsLoading && events.length === 0" style="padding: 24px 0; text-align: center"><van-loading size="24" /></div>
      <van-empty v-else-if="events.length === 0" image-size="60" description="没有符合条件的事件" />
      <div v-for="e in events" :key="e.id" class="mx-event">
        <div class="mx-tags">
          <span class="muted mx-mono">{{ e.first_at.slice(5, 16) }}</span>
          <van-tag plain>{{ e.sources.length > 1 ? `${e.sources.length} 家` : (sources[e.sources[0] ?? ''] ?? e.sources[0]) }}</van-tag>
          <template v-if="e.analysis?.ok">
            <van-tag plain>硬度 {{ e.analysis.hardness }}</van-tag>
            <van-tag plain>{{ typeName[e.analysis.event_type] ?? e.analysis.event_type }}</van-tag>
            <van-tag v-if="!e.analysis.relevant" plain>不计入</van-tag>
            <van-tag v-for="i in e.analysis.impacts" :key="i.target" :color="i.direction > 0 ? '#d93b40' : '#00897b'">
              {{ targetName[i.target] ?? i.target }} {{ i.direction > 0 ? '利多' : '利空' }} {{ strengthDots(i.strength) }}
            </van-tag>
            <span v-if="e.analysis.topic" class="muted">#{{ e.analysis.topic }}</span>
            <span class="muted">把握{{ e.analysis.confidence }}</span>
          </template>
          <van-tag v-if="e.locked" color="#c8961e">付费内容</van-tag>
        </div>
        <div class="mx-text" :class="{ 'mx-clamp': !details[e.id] }" @click="toggleDetail(e.id)">
          <b v-if="e.title">{{ e.title }}</b>{{ e.title && e.text ? ' ' : '' }}{{ e.text }}
        </div>
        <div v-if="e.analysis?.reason" class="muted" style="margin-top: 4px; line-height: 17px">判断依据：{{ e.analysis.reason }}</div>
        <div v-if="details[e.id]" class="mx-detail">
          <div v-for="it in details[e.id]?.items ?? []" :key="it.id" class="mx-item">
            <div class="muted"><span class="mx-mono">{{ it.published_at.slice(5, 16) }}</span> · {{ sources[it.source] ?? it.source }}</div>
            <div style="line-height: 18px">{{ (it.title ? it.title + ' ' : '') + (it.content ?? '').slice(0, 200) }}</div>
            <a v-if="it.url" :href="it.url" target="_blank" rel="noopener noreferrer">原文</a>
          </div>
          <div v-if="!(details[e.id]?.items ?? []).length" class="muted">没有可显示的原文</div>
          <div class="muted" style="margin-top: 4px">再点正文收起</div>
        </div>
      </div>
      <div v-if="nextBefore" style="margin-top: 10px; text-align: center">
        <van-button size="small" plain :loading="eventsLoading" @click="loadEvents(true)">加载更早的</van-button>
      </div>
    </div>
    <div class="note">净分 = 方向 × 强度 × 硬度 × 把握，只作参考，不是买卖信号。</div>
  </van-pull-refresh>
</template>

<style scoped>
.mx-sum { margin: 12px 12px 0; padding: 10px 12px; font-size: 13px; line-height: 20px; }
.mx-sum-title { margin-bottom: 4px; font-size: 15px; font-weight: 600; }
.mx-events { margin: 8px 12px 0; padding: 10px 12px; }
.mx-filter { display: flex; align-items: center; gap: 8px; }
.mx-input { flex: 1; min-width: 0; height: 30px; padding: 0 12px; border: none; border-radius: 15px; background: #f5f6f8; font-size: 13px; outline: none; }
.mx-event { padding: 8px 0; }
.mx-event + .mx-event { border-top: 1px dashed #ebedf0; }
.mx-tags { display: flex; flex-wrap: wrap; align-items: center; gap: 4px; }
.mx-mono { font-family: ui-monospace, monospace; }
.mx-text { margin-top: 4px; font-size: 14px; line-height: 21px; white-space: pre-line; word-break: break-word; }
.mx-clamp { display: -webkit-box; overflow: hidden; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
.mx-detail { margin-top: 6px; padding: 6px 8px; border-radius: 6px; background: #f7f8fa; font-size: 12px; }
.mx-item { padding: 3px 0; line-height: 18px; }
.mx-item a { margin-left: 4px; color: #2a78d6; }
</style>
