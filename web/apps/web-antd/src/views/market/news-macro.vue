<script lang="ts" setup>
import type { MacroCell, MacroColumn, MacroDaily, MacroEvent, MacroEventDetail, MacroMeta, MacroPart } from '#/api';

import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';

import { Page } from '@vben/common-ui';

import { Alert, Button, Card, Checkbox, CheckboxGroup, Empty, InputSearch, RadioButton, RadioGroup, Select, Spin, Tag, Tooltip } from 'ant-design-vue';

import { macroDailyApi, macroEventApi, macroEventsApi, macroMetaApi, newsStatusApi } from '#/api';

const meta = ref<MacroMeta>();
const daily = ref<MacroDaily>();
const days = ref(20);
const failed = ref('');
const loading = ref(false);
const sourceNames = ref<Record<string, string>>({});

const selSession = ref<null | string>(null);
const selTarget = ref<null | string>(null);
const eventType = ref<string | undefined>();
const hardness = ref<string[]>([]);
const minStrength = ref<number | undefined>();
const keyword = ref('');
const includeIrrelevant = ref(false);
const events = ref<MacroEvent[]>([]);
const nextBefore = ref<null | string>(null);
const eventsLoading = ref(false);
const details = ref<Record<number, MacroEventDetail>>({});
let timer: ReturnType<typeof setInterval> | undefined;

const targetName = computed(() => Object.fromEntries((meta.value?.targets ?? []).map((t) => [t.id, t.name])));
const typeName = computed(() => Object.fromEntries((meta.value?.event_types ?? []).map((t) => [t.id, t.name])));
const hardnessName = computed(() => Object.fromEntries((meta.value?.hardness ?? []).map((h) => [h.id, h.name])));
const groups = computed(() => {
  const out: { name: string; targets: { id: string; name: string }[] }[] = [];
  for (const t of meta.value?.targets ?? []) {
    let g = out.find((x) => x.name === t.group);
    if (!g) out.push((g = { name: t.group, targets: [] }));
    g.targets.push(t);
  }
  return out;
});

/** Fixed |score| bounds of the shades (config heatmap.shades): a cell's shade depends on its own score only. */
const shades = computed(() => daily.value?.shades ?? [15, 45]);
const columns = computed<MacroColumn[]>(() => daily.value?.columns ?? (daily.value?.sessions ?? []).map((day) => ({ day, session: true })));
const columnOf = computed(() => Object.fromEntries(columns.value.map((c) => [c.day, c])));
const WEEKDAYS = '日一二三四五六';
const weekday = (day: string) => WEEKDAYS[new Date(`${day}T00:00:00`).getDay()] ?? '';
const PART_NAMES: Record<MacroPart, string> = { after: '上一交易日收盘后', closed: '休市日', day: '当天 15:00 前' };

function cell(day: string, target: string): MacroCell | undefined {
  return daily.value?.scores[day]?.[target];
}
/** 0 neutral, ±1..3 shades; the sign is also printed in the cell, so colour is never the only channel. */
function level(score: number | undefined): number {
  if (!score) return 0;
  const a = Math.abs(score);
  const [s2 = 15, s3 = 45] = shades.value;
  const lv = a >= s3 ? 3 : a >= s2 ? 2 : 1;
  return score > 0 ? lv : -lv;
}
function fmt(score: number | undefined): string {
  if (score === undefined) return '';
  if (score === 0) return '0';
  return `${score > 0 ? '+' : '−'}${Math.abs(score).toFixed(1)}`;
}
function dayLabel(day: string): string {
  const col = columnOf.value[day];
  return col && !col.session ? `${day}（周${weekday(day)}，休市）` : `${day}（周${weekday(day)}）`;
}
function cellTitle(day: string, target: string): string {
  const c = cell(day, target);
  const col = columnOf.value[day];
  const name = `${targetName.value[target] ?? target} · ${dayLabel(day)}`;
  const closedNote = col && !col.session ? `休市日单独显示当天 0–24 点的消息，这些消息也计入 ${col.counts_for ?? '下一个交易日'}。` : '';
  if (!c) return `${name}：没有计入的事件。${closedNote}`;
  let text = `${name}：净分 ${fmt(c.score)}（利多 ${c.bull.toFixed(1)}，利空 ${c.bear.toFixed(1)}；${c.topics} 个话题、${c.events} 件事，同一话题只计最强的一件）。`;
  const parts = col?.session ? daily.value?.parts?.[day]?.[target] : undefined;
  if (parts && Object.keys(parts).length > 1) {
    const list = (['after', 'closed', 'day'] as MacroPart[]).filter((p) => parts[p] !== undefined).map((p) => `${PART_NAMES[p]} ${fmt(parts[p])}`);
    text += `其中 ${list.join('，')}（同一话题在每段里各计一次，分段相加可能和合计不同）。`;
  }
  return `${text}${closedNote}点击查看事件`;
}
function pick(session: null | string, target: null | string) {
  if (selSession.value === session && selTarget.value === target) {
    selSession.value = null;
    selTarget.value = null;
  } else {
    selSession.value = session;
    selTarget.value = target;
  }
}

const updatedText = computed(() => {
  const d = daily.value;
  if (!d) return '';
  const at = d.latest_analysis ? `，最近判断 ${d.latest_analysis.slice(5, 16)}` : '';
  return `近期 ${d.events} 件事，已判断 ${d.analysed}，计入 ${d.counted}${at}`;
});

async function loadDaily() {
  try {
    daily.value = await macroDailyApi(days.value);
    failed.value = '';
  } catch (error: any) {
    failed.value = error?.response?.data?.detail?.message ?? error?.message ?? '加载失败';
  }
}
function query(before?: null | string) {
  return {
    before: before ?? undefined,
    event_type: eventType.value || undefined,
    hardness: hardness.value.length > 0 ? hardness.value.join('') : undefined,
    include_irrelevant: includeIrrelevant.value || undefined,
    limit: 50,
    min_strength: minStrength.value || undefined,
    q: keyword.value.trim() || undefined,
    session: selSession.value ?? undefined,
    target: selTarget.value ?? undefined,
  };
}
async function loadEvents() {
  eventsLoading.value = true;
  try {
    const page = await macroEventsApi(query());
    events.value = page.items;
    nextBefore.value = page.next_before;
  } catch {
    events.value = [];
  } finally {
    eventsLoading.value = false;
  }
}
async function loadMore() {
  if (!nextBefore.value) return;
  eventsLoading.value = true;
  try {
    const page = await macroEventsApi(query(nextBefore.value));
    const seen = new Set(events.value.map((e) => e.id));
    events.value = [...events.value, ...page.items.filter((e) => !seen.has(e.id))];
    nextBefore.value = page.next_before;
  } finally {
    eventsLoading.value = false;
  }
}
async function toggleDetail(id: number) {
  if (details.value[id]) {
    const next = { ...details.value };
    delete next[id];
    details.value = next;
    return;
  }
  details.value = { ...details.value, [id]: await macroEventApi(id) };
}

watch([selSession, selTarget, eventType, hardness, minStrength, includeIrrelevant], loadEvents);
watch(days, loadDaily);
onMounted(async () => {
  loading.value = true;
  try {
    meta.value = await macroMetaApi();
    const status = await newsStatusApi().catch(() => null);
    sourceNames.value = Object.fromEntries((status?.sources ?? []).map((s) => [s.id, s.name]));
    await Promise.all([loadDaily(), loadEvents()]);
  } catch (error: any) {
    failed.value = error?.response?.data?.detail?.message ?? error?.message ?? '加载失败';
  } finally {
    loading.value = false;
  }
  timer = setInterval(loadDaily, 120_000);
});
onBeforeUnmount(() => timer && clearInterval(timer));

const strengthDots = (n: number) => '●'.repeat(n) + '○'.repeat(3 - n);
</script>

<template>
  <Page title="宏观多空" description="本地大模型逐条判断消息对各大类资产的影响，按 A 股交易日汇总（15:00 以后的算到下一个交易日）；周末和节假日另外单独成列。净分 = 方向 × 强度 × 硬度 × 把握，只作参考">
    <template #extra>
      <span class="text-muted-foreground mr-3 text-sm">{{ updatedText }}</span>
      <RadioGroup v-model:value="days" size="small">
        <RadioButton :value="10">10 天</RadioButton>
        <RadioButton :value="20">20 天</RadioButton>
        <RadioButton :value="60">60 天</RadioButton>
      </RadioGroup>
    </template>
    <Spin :spinning="loading">
      <Alert v-if="failed" type="info" show-icon :message="failed" class="mb-4" />
      <Card v-if="daily && meta" size="small" class="macro-heat">
        <div class="mb-3 flex flex-wrap items-center gap-3 text-xs">
          <span class="text-muted-foreground">格子里是当天的净分，点一下看事件：</span>
          <span class="flex items-center gap-1">
            <span>利空</span>
            <span v-for="lv in [-3, -2, -1]" :key="lv" class="swatch" :class="`lv${lv}`"></span>
            <span class="swatch lv0"></span>
            <span v-for="lv in [1, 2, 3]" :key="lv" class="swatch" :class="`lv${lv}`"></span>
            <span>利多</span>
          </span>
          <span class="text-muted-foreground">深浅按 |净分|（固定档位）：&lt; {{ shades[0] }} / {{ shades[0] }}–{{ shades[1] }} / ≥ {{ shades[1] }}</span>
          <span class="text-muted-foreground"><span class="closed-key">虚线框</span>= 休市日，单独显示当天的消息，这些消息也计入之后的第一个交易日</span>
          <Tag v-if="selSession || selTarget" class="cursor-pointer" @click="pick(null, null)">清除选择</Tag>
        </div>
        <div v-if="columns.length === 0"><Empty description="还没有计入的事件" /></div>
        <div v-else class="overflow-x-auto">
          <table class="heat">
            <thead>
              <tr>
                <th class="name"></th>
                <th v-for="c in columns" :key="c.day" class="day" :class="{ closed: !c.session }">
                  <button type="button" class="day-btn" :class="{ on: selSession === c.day && !selTarget }" :title="dayLabel(c.day)" @click="pick(c.day, null)">
                    {{ c.day.slice(5) }}<br /><span class="wd">{{ weekday(c.day) }}{{ c.session ? '' : ' 休' }}</span>
                  </button>
                </th>
              </tr>
            </thead>
            <tbody>
              <template v-for="g in groups" :key="g.name">
                <tr><td :colspan="columns.length + 1" class="group">{{ g.name }}</td></tr>
                <tr v-for="t in g.targets" :key="t.id">
                  <th class="name">
                    <button type="button" class="day-btn" :class="{ on: selTarget === t.id && !selSession }" @click="pick(null, t.id)">{{ t.name }}</button>
                  </th>
                  <td v-for="c in columns" :key="c.day">
                    <Tooltip :title="cellTitle(c.day, t.id)" :mouse-enter-delay="0.15">
                      <button type="button" class="cell" :class="[`lv${level(cell(c.day, t.id)?.score)}`, { on: selSession === c.day && selTarget === t.id, empty: !cell(c.day, t.id), closed: !c.session }]"
                              :aria-label="cellTitle(c.day, t.id)" @click="pick(c.day, t.id)">
                        {{ cell(c.day, t.id) ? fmt(cell(c.day, t.id)?.score) : '·' }}
                      </button>
                    </Tooltip>
                  </td>
                </tr>
              </template>
            </tbody>
          </table>
        </div>
      </Card>

      <Card size="small" class="mt-4" :title="`事件：${selSession ? dayLabel(selSession) : '全部交易日'} · ${selTarget ? targetName[selTarget] : '全部目标'}`">
        <div class="mb-3 flex flex-wrap items-center gap-3">
          <Select v-model:value="eventType" allow-clear placeholder="事件类型" size="small" style="width: 160px"
                  :options="(meta?.event_types ?? []).map((t) => ({ label: t.name, value: t.id }))" />
          <span class="text-xs">硬度</span>
          <CheckboxGroup v-model:value="hardness" :options="(meta?.hardness ?? []).map((h) => ({ label: `${h.id} ${h.name}`, value: h.id }))" />
          <Select v-model:value="minStrength" allow-clear placeholder="最小强度" size="small" style="width: 110px"
                  :options="[1, 2, 3].map((n) => ({ label: `强度 ≥ ${n}`, value: n }))" />
          <InputSearch v-model:value="keyword" placeholder="关键词或话题" size="small" style="width: 200px" allow-clear @search="loadEvents" />
          <Checkbox v-model:checked="includeIrrelevant">包括不计入的</Checkbox>
        </div>
        <Spin :spinning="eventsLoading">
          <div>
            <div v-for="e in events" :key="e.id" class="border-b border-dashed py-2 last:border-b-0">
              <div class="flex flex-wrap items-center gap-2 text-xs">
                <span class="text-muted-foreground font-mono">{{ e.first_at.slice(5, 16) }}</span>
                <Tooltip :title="e.sources.map((s) => sourceNames[s] ?? s).join('、')">
                  <Tag class="m-0">{{ e.sources.length > 1 ? `${e.sources.length} 家` : (sourceNames[e.sources[0] ?? ''] ?? e.sources[0]) }}</Tag>
                </Tooltip>
                <template v-if="e.analysis?.ok">
                  <Tooltip :title="hardnessName[e.analysis.hardness]"><Tag class="m-0">硬度 {{ e.analysis.hardness }}</Tag></Tooltip>
                  <Tag class="m-0">{{ typeName[e.analysis.event_type] ?? e.analysis.event_type }}</Tag>
                  <Tag v-if="!e.analysis.relevant" class="m-0">不计入</Tag>
                  <Tag v-for="i in e.analysis.impacts" :key="i.target" class="m-0" :color="i.direction > 0 ? 'red' : 'green'">
                    {{ targetName[i.target] ?? i.target }} {{ i.direction > 0 ? '利多' : '利空' }} {{ strengthDots(i.strength) }}
                  </Tag>
                  <span v-if="e.analysis.topic" class="text-muted-foreground">#{{ e.analysis.topic }}</span>
                  <span class="text-muted-foreground">把握{{ e.analysis.confidence }}</span>
                </template>
                <Tag v-if="e.locked" color="gold" class="m-0">付费内容</Tag>
              </div>
              <div class="mt-1 cursor-pointer leading-6" @click="toggleDetail(e.id)">
                <span v-if="e.title" class="font-medium">{{ e.title }}</span>
                <span v-if="e.title && e.text" class="mx-1"> </span>
                <span class="text-foreground/80" :class="details[e.id] ? '' : 'line-clamp-2'" style="white-space: pre-line">{{ e.text }}</span>
              </div>
              <div v-if="e.analysis?.reason" class="text-muted-foreground mt-1 text-xs">判断依据：{{ e.analysis.reason }}</div>
              <div v-if="details[e.id]" class="bg-muted/40 mt-2 rounded p-2 text-xs">
                <div v-for="it in details[e.id]?.items ?? []" :key="it.id" class="py-0.5">
                  <span class="text-muted-foreground font-mono">{{ it.published_at.slice(5, 16) }}</span>
                  <span class="mx-2">{{ sourceNames[it.source] ?? it.source }}</span>
                  <span>{{ (it.title ? it.title + ' ' : '') + (it.content ?? '').slice(0, 120) }}</span>
                  <a v-if="it.url" :href="it.url" target="_blank" rel="noopener noreferrer" class="ml-2">原文</a>
                </div>
              </div>
            </div>
            <Empty v-if="!eventsLoading && events.length === 0" description="没有符合条件的事件" />
            <div v-if="nextBefore" class="mt-3 text-center">
              <Button :loading="eventsLoading" @click="loadMore">加载更早的</Button>
            </div>
          </div>
        </Spin>
      </Card>
    </Spin>
  </Page>
</template>

<style scoped>
/* Diverging red (利多) / teal-green (利空) around a neutral gray, validated for colour-vision deficiency
   (dataviz validate_palette: dark #e5484d/#2a9d8f, light #d93b40/#00897b); the signed score is printed in every cell. */
.macro-heat {
  --pos: #d93b40;
  --neg: #00897b;
  --mid: #f0efec;
}
:global(.dark) .macro-heat {
  --pos: #e5484d;
  --neg: #2a9d8f;
  --mid: #383835;
}
.heat {
  border-collapse: separate;
  border-spacing: 2px;
  font-size: 12px;
}
.heat th.name {
  min-width: 72px;
  text-align: left;
  white-space: nowrap;
}
.heat th.day {
  font-weight: normal;
  text-align: center;
}
.heat td.group {
  padding-top: 6px;
  font-size: 11px;
  color: hsl(var(--muted-foreground));
}
.day-btn {
  padding: 0 4px;
  border-radius: 4px;
}
.day-btn.on {
  outline: 2px solid hsl(var(--primary));
}
.day-btn {
  line-height: 1.25;
}
.day-btn .wd {
  font-size: 11px;
  color: hsl(var(--muted-foreground));
}
.heat th.day.closed .day-btn {
  color: hsl(var(--muted-foreground));
}
.cell {
  width: 52px;
  height: 24px;
  border-radius: 4px;
  font-variant-numeric: tabular-nums;
  background: var(--mid);
  color: hsl(var(--foreground));
}
.cell.empty {
  color: hsl(var(--muted-foreground));
}
/* a day without a session: narrower, with a dashed frame (not colour alone) */
.cell.closed {
  width: 44px;
  border: 1px dashed hsl(var(--muted-foreground) / 0.6);
}
.closed-key {
  display: inline-block;
  padding: 0 4px;
  margin-right: 2px;
  border: 1px dashed hsl(var(--muted-foreground) / 0.6);
  border-radius: 3px;
}
.cell.on,
.cell:focus-visible {
  outline: 2px solid hsl(var(--primary));
  outline-offset: 1px;
}
.swatch {
  display: inline-block;
  width: 14px;
  height: 12px;
  border-radius: 2px;
  background: var(--mid);
}
.lv1 { background: color-mix(in oklab, var(--pos) 28%, var(--mid)); }
.lv2 { background: color-mix(in oklab, var(--pos) 48%, var(--mid)); }
.lv3 { background: color-mix(in oklab, var(--pos) 68%, var(--mid)); }
.lv-1 { background: color-mix(in oklab, var(--neg) 28%, var(--mid)); }
.lv-2 { background: color-mix(in oklab, var(--neg) 48%, var(--mid)); }
.lv-3 { background: color-mix(in oklab, var(--neg) 68%, var(--mid)); }
</style>
