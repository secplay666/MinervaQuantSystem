<script setup lang="ts">
import type { ActionSheetAction } from 'vant';

import type { MacroColumn, MacroDaily, MacroTarget } from './macro-api';

import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';

import { showFailToast } from 'vant';

import { qs, request } from '../../api';
import { fmtScore, shadeLevel, weekday } from './macro-api';
import { macroStore } from './macro-store';

const router = useRouter();
const daily = computed(() => macroStore.daily);
const failed = ref('');
const loading = ref(false);
const pickingMonth = ref(false);
const currentMonth = ref('');
const scrollEl = ref<HTMLElement>();
let timer: ReturnType<typeof setInterval> | undefined;
let raf = 0;
let boundEl: HTMLElement | undefined;

const DAY_OPTIONS = [60, 120, 250];

const targets = computed<MacroTarget[]>(() => daily.value?.targets ?? []);
const groups = computed(() => {
  const out: { name: string; targets: MacroTarget[] }[] = [];
  for (const t of targets.value) {
    let g = out.find((x) => x.name === t.group);
    if (!g) out.push((g = { name: t.group, targets: [] }));
    g.targets.push(t);
  }
  return out;
});
/** Fixed |score| bounds of the shades (config heatmap.shades): a cell's shade depends on its own score only. */
const shades = computed(() => daily.value?.shades ?? [15, 45]);

function cell(day: string, target: string) {
  return daily.value?.scores[day]?.[target];
}
function level(score: number | undefined) {
  return shadeLevel(score, shades.value);
}

/** Rows are dates, newest first; the calendar days without a session (weekend, holiday) are rows of their own too. */
const columns = computed<MacroColumn[]>(() => {
  const cols = daily.value?.columns ?? (daily.value?.sessions ?? []).map((day) => ({ day, session: true }));
  return [...cols].reverse();
});
const months = computed(() => {
  const out: { columns: MacroColumn[]; label: string; month: string }[] = [];
  for (const c of columns.value) {
    const m = c.day.slice(0, 7);
    let g = out[out.length - 1];
    if (!g || g.month !== m) {
      g = { columns: [], label: `${m.slice(0, 4)} 年 ${Number(m.slice(5, 7))} 月`, month: m };
      out.push(g);
    }
    g.columns.push(c);
  }
  return out;
});
const currentMonthLabel = computed(() => months.value.find((m) => m.month === currentMonth.value)?.label ?? months.value[0]?.label ?? '');
const monthActions = computed<ActionSheetAction[]>(() =>
  months.value.map((m) => ({ name: m.label, callback: () => jumpTo(m.month) })));

const updatedText = computed(() => {
  const d = daily.value;
  if (!d) return '';
  const at = d.latest_analysis ? `，最近判断 ${d.latest_analysis.slice(5, 16)}` : '';
  return `近期 ${d.events} 件事，已判断 ${d.analysed}，计入 ${d.counted}${at}`;
});

function headHeight(): number {
  return scrollEl.value?.querySelector<HTMLElement>('thead')?.offsetHeight ?? 0;
}
/** The month whose rows are at the top of the view (shown on the month button while scrolling). */
function trackMonth() {
  const el = scrollEl.value;
  if (!el || !months.value.length) return;
  const line = el.getBoundingClientRect().top + headHeight() + 4;
  let found = months.value[0]!.month;
  for (const m of months.value) {
    const row = el.querySelector<HTMLElement>(`[data-month="${m.month}"]`);
    if (row && row.getBoundingClientRect().top <= line) found = m.month;
    else if (row) break;
  }
  currentMonth.value = found;
}
function onScroll() {
  if (raf) return;
  raf = requestAnimationFrame(() => {
    raf = 0;
    trackMonth();
  });
}
function jumpTo(month: string) {
  pickingMonth.value = false;
  const el = scrollEl.value;
  const row = el?.querySelector<HTMLElement>(`[data-month="${month}"]`);
  if (!el || !row) return;
  const top = row.getBoundingClientRect().top - el.getBoundingClientRect().top + el.scrollTop - headHeight();
  el.scrollTo({ top: Math.max(0, top) });
  currentMonth.value = month;
}

function rememberScroll() {
  macroStore.scrollTop = scrollEl.value?.scrollTop ?? 0;
}
function openCell(day: string, target: string) {
  rememberScroll();
  void router.push({ path: '/macro/detail', query: { session: day, target } });
}
function openDay(day: string) {
  rememberScroll();
  void router.push({ path: '/macro/detail', query: { session: day } });
}
function openTarget(target: string) {
  rememberScroll();
  void router.push({ path: '/macro/detail', query: { target } });
}

async function loadDaily(quiet = false) {
  try {
    macroStore.daily = await request<MacroDaily>(`/news/macro/daily${qs({ days: macroStore.days })}`);
    failed.value = '';
  } catch (error: any) {
    const message = error?.message ?? '加载失败';
    if (!macroStore.daily) failed.value = message;
    else if (!quiet) showFailToast(message);
  }
}
async function setDays(n: number) {
  if (macroStore.days === n) return;
  macroStore.days = n;
  macroStore.scrollTop = 0;
  loading.value = true;
  await loadDaily(false);
  loading.value = false;
  await nextTick();
  scrollEl.value?.scrollTo({ top: 0 });
  trackMonth();
}
async function reload() {
  loading.value = true;
  await loadDaily(false);
  loading.value = false;
  await nextTick();
  trackMonth();
}

onMounted(async () => {
  if (!macroStore.daily) loading.value = true;
  await loadDaily(true);
  loading.value = false;
  await nextTick();
  const el = scrollEl.value;
  if (el) {
    if (macroStore.scrollTop > 0) el.scrollTop = macroStore.scrollTop;
    el.addEventListener('scroll', onScroll, { passive: true });
    boundEl = el;
    trackMonth();
  }
  timer = setInterval(() => void loadDaily(true), 120_000);
});
onBeforeUnmount(() => {
  if (timer) clearInterval(timer);
  if (raf) cancelAnimationFrame(raf);
  boundEl?.removeEventListener('scroll', onScroll);
});
</script>

<template>
  <div class="mx-page">
    <van-nav-bar title="宏观多空" left-arrow @click-left="router.back()" />
    <van-empty v-if="failed && !daily" :description="failed">
      <van-button size="small" type="primary" @click="reload">重试</van-button>
    </van-empty>
    <van-loading v-else-if="loading && !daily" style="padding: 48px 0; text-align: center" />
    <template v-else-if="daily">
      <div class="mx-bar">
        <div class="mx-row">
          <button type="button" class="mx-month-btn" @click="pickingMonth = true">{{ currentMonthLabel || '年月' }} <span class="mx-caret">▾</span></button>
          <span class="muted">跳到年月</span>
          <div class="mx-legend">
            <span>利空</span>
            <span v-for="lv in [-3, -2, -1]" :key="lv" class="mx-swatch" :class="`lv${lv}`"></span>
            <span class="mx-swatch lv0"></span>
            <span v-for="lv in [1, 2, 3]" :key="lv" class="mx-swatch" :class="`lv${lv}`"></span>
            <span>利多</span>
          </div>
        </div>
        <div class="mx-row">
          <span class="muted mx-updated">{{ updatedText }}</span>
          <div class="mx-days">
            <button v-for="n in DAY_OPTIONS" :key="n" type="button" class="mx-day" :class="{ on: macroStore.days === n }" @click="setDays(n)">{{ n }} 天</button>
          </div>
          <button type="button" class="mx-refresh" :disabled="loading" @click="reload">刷新</button>
        </div>
      </div>
      <div ref="scrollEl" class="mx-scroll">
        <table class="mx-heat">
          <thead>
            <tr>
              <th class="mx-corner" rowspan="2">日期</th>
              <th v-for="g in groups" :key="g.name" :colspan="g.targets.length" class="mx-grouph">{{ g.name }}</th>
            </tr>
            <tr>
              <th v-for="t in targets" :key="t.id" class="mx-targeth">
                <button type="button" class="mx-targbtn" @click="openTarget(t.id)">{{ t.name }}</button>
              </th>
            </tr>
          </thead>
          <tbody>
            <template v-for="m in months" :key="m.month">
              <tr :data-month="m.month" class="mx-monthrow">
                <td :colspan="targets.length + 1"><div class="mx-month-in">{{ m.label }}</div></td>
              </tr>
              <tr v-for="c in m.columns" :key="c.day">
                <th class="mx-dcell" :class="{ closed: !c.session }">
                  <button type="button" class="mx-daybtn" @click="openDay(c.day)">
                    {{ c.day.slice(5) }}<br /><span class="mx-wd">{{ weekday(c.day) }}{{ c.session ? '' : ' 休' }}</span>
                  </button>
                </th>
                <td v-for="t in targets" :key="t.id">
                  <button type="button" class="mx-cell" :class="[`lv${level(cell(c.day, t.id)?.score)}`, { empty: !cell(c.day, t.id), closed: !c.session }]"
                          @click="openCell(c.day, t.id)">
                    {{ cell(c.day, t.id) ? fmtScore(cell(c.day, t.id)?.score) : '·' }}
                  </button>
                </td>
              </tr>
            </template>
          </tbody>
        </table>
      </div>
      <div class="note mx-foot">
        横轴是资产、纵轴是日期（最新在上）。点格子看该资产当天的净分和事件，点日期看当天全部事件，点资产名称看该资产的全部事件。
        净分 = 方向 × 强度 × 硬度 × 把握，只作参考；深浅按 |净分|：&lt; {{ shades[0] }} / {{ shades[0] }}–{{ shades[1] }} / ≥ {{ shades[1] }}；虚线框 = 休市日，当天的消息也计入之后的第一个交易日。
      </div>
    </template>
  </div>

  <van-action-sheet v-model:show="pickingMonth" title="跳到年月" :actions="monthActions" cancel-text="取消" />
</template>

<style scoped>
.mx-page { display: flex; flex-direction: column; height: 100vh; height: 100dvh; overflow: hidden; background: #f5f6f8; }
.mx-page > .van-nav-bar { flex-shrink: 0; }
.mx-bar { flex-shrink: 0; padding: 6px 12px 7px; background: #fff; border-bottom: 1px solid #ebedf0; }
.mx-row { display: flex; align-items: center; gap: 8px; }
.mx-row + .mx-row { margin-top: 6px; }
.mx-month-btn { flex-shrink: 0; padding: 2px 10px; border: 1px solid #2a78d6; border-radius: 4px; background: #fff; color: #2a78d6; font-size: 13px; font-weight: 600; }
.mx-caret { font-size: 11px; }
.mx-legend { display: flex; align-items: center; gap: 3px; margin-left: auto; color: #646566; font-size: 12px; }
.mx-updated { flex: 1; min-width: 0; overflow: hidden; font-size: 11px; white-space: nowrap; text-overflow: ellipsis; }
.mx-days { display: flex; flex-shrink: 0; overflow: hidden; border: 1px solid #2a78d6; border-radius: 4px; }
.mx-day { padding: 2px 6px; border: none; background: #fff; color: #2a78d6; font-size: 12px; }
.mx-day + .mx-day { border-left: 1px solid #2a78d6; }
.mx-day.on { background: #2a78d6; color: #fff; }
.mx-refresh { flex-shrink: 0; padding: 2px 8px; border: 1px solid #dcdee0; border-radius: 4px; background: #fff; color: #323233; font-size: 12px; }

.mx-scroll { position: relative; flex: 1; min-height: 0; overflow: auto; -webkit-overflow-scrolling: touch; }
.mx-foot { flex-shrink: 0; margin: 0; padding: 6px 12px 8px; border-top: 1px solid #ebedf0; background: #fff; font-size: 11px; line-height: 16px; }

/* Diverging red (利多) / teal-green (利空) around a neutral gray, as on the PC page (validated palette);
   the signed score is printed in every cell.  Plain hex shades (sRGB mixes with the neutral) so older WebViews need no color-mix. */
.mx-scroll .lv0, .mx-legend .lv0 { background: var(--mid); }
.mx-scroll .lv1, .mx-legend .lv1 { background: var(--pos1); }
.mx-scroll .lv2, .mx-legend .lv2 { background: var(--pos2); }
.mx-scroll .lv3, .mx-legend .lv3 { background: var(--pos3); }
.mx-scroll .lv-1, .mx-legend .lv-1 { background: var(--neg1); }
.mx-scroll .lv-2, .mx-legend .lv-2 { background: var(--neg2); }
.mx-scroll .lv-3, .mx-legend .lv-3 { background: var(--neg3); }
.mx-scroll, .mx-legend {
  --mid: #f0efec;
  --pos1: #e9bcbc; --pos2: #e59999; --pos3: #e07577;
  --neg1: #add2cc; --neg2: #7dbeb6; --neg3: #4da99f;
}
.mx-swatch { display: inline-block; width: 14px; height: 12px; border-radius: 2px; background: var(--mid); }

/* Border-spacing 0: every gap is a cell's own 1px padding, so the sticky header and date column cover scrolling content completely. */
.mx-heat { border-spacing: 0; border-collapse: separate; font-size: 12px; background: #fff; }
.mx-heat th, .mx-heat td { box-sizing: border-box; padding: 1px; }
.mx-heat thead th { position: sticky; z-index: 2; background: #fff; font-weight: 400; text-align: center; }
.mx-heat thead tr:first-child th { top: 0; height: 18px; line-height: 16px; }
.mx-heat thead tr:nth-child(2) th { top: 18px; height: 26px; }
.mx-corner { left: 0; z-index: 3 !important; min-width: 48px; color: #969799; font-size: 11px; text-align: left !important; vertical-align: bottom; }
.mx-grouph { padding: 1px 2px !important; color: #969799; font-size: 10px; text-align: left !important; white-space: nowrap; }
.mx-targeth { min-width: 48px; max-width: 48px; vertical-align: bottom; }
.mx-targbtn { width: 46px; padding: 0; border: none; background: transparent; color: #323233; font-size: 11px; line-height: 14px; white-space: nowrap; }

.mx-monthrow td { padding: 8px 2px 2px !important; background: #fff; color: #969799; font-size: 11px; text-align: left; }
.mx-month-in { position: sticky; left: 4px; display: inline-block; }

.mx-dcell { position: sticky; left: 0; z-index: 1; min-width: 48px; background: #fff; font-weight: 400; text-align: left; }
.mx-daybtn { width: 46px; padding: 0 0 0 2px; border: none; background: transparent; color: #323233; font-size: 11px; line-height: 1.2; text-align: left; }
.mx-dcell.closed .mx-daybtn { color: #969799; }
.mx-wd { color: #969799; font-size: 10px; }

.mx-cell { box-sizing: border-box; width: 46px; height: 26px; padding: 0; border: none; border-radius: 4px; background: var(--mid); color: #323233; font-size: 12px; font-variant-numeric: tabular-nums; }
.mx-heat .mx-cell.empty { color: #969799; }
.mx-heat .mx-cell.closed { border: 1px dashed rgba(150, 151, 153, 0.6); }
.mx-cell:active { outline: 2px solid #2a78d6; outline-offset: 1px; }
</style>
