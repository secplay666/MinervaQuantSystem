<script lang="ts" setup>
import type { EchartsUIType } from '@vben/plugins/echarts';

import type { LiquidityPanel, LiquidityTile } from '#/api';

import { computed, onMounted, ref, watch } from 'vue';

import { Page } from '@vben/common-ui';
import { EchartsUI, useEcharts } from '@vben/plugins/echarts';
import { usePreferences } from '@vben/preferences';

import { Alert, Card, Col, RadioButton, RadioGroup, Row, Spin, Tag, Tooltip } from 'ant-design-vue';

import { usLiquidityApi } from '#/api';

const { isDark } = usePreferences();
const data = ref<LiquidityPanel>();
const years = ref(3);
const loading = ref(false);
const failed = ref('');

// Validated categorical palette (dataviz validate_palette, same as the 恐慌指数 page); fixed order per chart.
// Light-mode slots 3–4 are below 3:1 against the surface, so every line carries an end label with its value.
const PALETTE = { dark: ['#3987e5', '#d95926', '#199e70', '#c98500'], light: ['#2a78d6', '#eb6834', '#1baf7a', '#eda100'] };
const color = (i: number) => PALETTE[isDark.value ? 'dark' : 'light'][i % 4];
const ink = computed(() => (isDark.value ? '#c3c2b7' : '#52514e'));
const muted = computed(() => (isDark.value ? '#8a8980' : '#8c8b85'));
const band = computed(() => (isDark.value ? 'rgba(160,160,150,0.18)' : 'rgba(120,120,110,0.14)'));

const refs = Array.from({ length: 9 }, () => ref<EchartsUIType>());
const renders = refs.map((r) => useEcharts(r).renderEcharts);
const [bsRef, netRef, corridorRef, spreadRef, srfRef, tgaRef, curveRef, stressRef, hyRef] = refs;

const STATUS = {
  alert: { color: 'error', icon: '⛔', label: '警戒' },
  missing: { color: 'default', icon: '…', label: '无数据' },
  normal: { color: 'success', icon: '✓', label: '正常' },
  watch: { color: 'warning', icon: '⚠', label: '关注' },
} as const;
const counts = computed(() => {
  const t = data.value?.tiles ?? [];
  return { alert: t.filter((x) => x.status === 'alert').length, watch: t.filter((x) => x.status === 'watch').length };
});

function fmt(v: null | number | undefined, digits = 2): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  return v.toFixed(digits);
}
function signed(v: null | number | undefined, digits = 2): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  return `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(digits)}`;
}
function tileValue(t: LiquidityTile): string {
  return fmt(t.value, t.digits);
}

async function load() {
  loading.value = true;
  failed.value = '';
  try {
    data.value = await usLiquidityApi(years.value);
  } catch (error: any) {
    failed.value = error?.response?.data?.detail?.message ?? error?.message ?? '加载失败';
  } finally {
    loading.value = false;
  }
}

type Line = { id: string; name?: string; on?: string; scale?: number; type?: 'bar' | 'line' };
function seriesOf(line: Line, index: number, digits: number) {
  const s = data.value?.series[line.id];
  const k = line.scale ?? 1;
  // ``on``: keep only the dates of another series (a daily series drawn with weekly ones), so the tooltip lists all
  const days = line.on ? new Set((data.value?.series[line.on]?.points ?? []).map(([d]) => d)) : null;
  const points = (s?.points ?? []).filter(([d]) => !days || days.has(d)).map(([d, v]) => [d, v * k]);
  const name = line.name ?? s?.name ?? line.id;
  if (line.type === 'bar') {
    return { barMaxWidth: 6, color: color(index), data: points, name, type: 'bar' as const };
  }
  return {
    color: color(index), connectNulls: true, data: points, name, showSymbol: false, symbol: 'circle', symbolSize: 8, type: 'line' as const,
    endLabel: { color: ink.value, formatter: (p: any) => `${name} ${fmt(p.value?.[1], digits)}`, show: true },
    labelLayout: { moveOverlap: 'shiftY' as const }, lineStyle: { width: 2 },
  };
}
function marks(lines: { label: string; y: number }[]) {
  return {
    data: lines.map((m) => ({ label: { color: muted.value, formatter: m.label, position: 'insideStartTop', show: !!m.label }, yAxis: m.y })),
    lineStyle: { color: muted.value, type: 'dashed', width: 1 }, silent: true, symbol: 'none',
  };
}
function option(lines: Line[], unit: string, digits: number, extra: { marks?: { label: string; y: number }[]; series?: any[] } = {}): any {
  const axis = { axisLabel: { color: muted.value }, axisLine: { lineStyle: { color: muted.value } } };
  const series: any[] = lines.map((l, i) => seriesOf(l, i, digits));
  if (extra.marks?.length && series[0]) series[0].markLine = marks(extra.marks);
  return {
    animation: false,
    grid: { bottom: 28, left: 52, right: 150, top: lines.length > 1 ? 36 : 16 },
    legend: lines.length > 1 ? { textStyle: { color: ink.value }, top: 0 } : undefined,
    series: [...(extra.series ?? []), ...series],
    tooltip: { trigger: 'axis', valueFormatter: (v: any) => (typeof v === 'number' ? `${v.toFixed(digits)} ${unit}` : v) },
    xAxis: { ...axis, type: 'time' },
    yAxis: { ...axis, name: unit, nameTextStyle: { color: muted.value }, scale: true,
             splitLine: { lineStyle: { color: isDark.value ? '#2a2a2c' : '#ececea' } }, type: 'value' },
  };
}

function corridorBand() {
  // The target range as a band: the lower bound invisible, the width stacked on it in neutral gray.
  const lo = data.value?.series.DFEDTARL?.points ?? [];
  const hiMap = new Map((data.value?.series.DFEDTARU?.points ?? []).map(([d, v]) => [d, v]));
  return [
    { data: lo, lineStyle: { opacity: 0 }, name: '目标区间', showSymbol: false, stack: 'band', tooltip: { show: false }, type: 'line' },
    { areaStyle: { color: band.value }, data: lo.map(([d, v]) => [d, (hiMap.get(d) ?? v) - v]), lineStyle: { opacity: 0 },
      name: '目标区间', showSymbol: false, stack: 'band', tooltip: { show: false }, type: 'line' },
  ];
}

function draw() {
  if (!data.value) return;
  const [bs, net, corridor, spread, srf, tga, curve, stress, hy] = renders;
  bs!(option([{ id: 'WALCL', name: '总资产' }, { id: 'WRESBAL', name: '银行准备金' }, { id: 'WTREGEN', name: 'TGA' },
              { id: 'RRPONTSYD', name: '逆回购', on: 'WALCL', scale: 0.001 }], '万亿美元', 2,
             { marks: [{ label: '', y: 3 }] }));
  net!(option([{ id: 'NET_LIQUIDITY', name: '净流动性' }], '万亿美元', 2));
  const c = option([{ id: 'SOFR' }, { id: 'IORB', name: '准备金利率' }, { id: 'EFFR', name: '联邦基金' }, { id: 'RRPONTSYAWARD', name: '逆回购利率' }], '%', 2,
                   { series: corridorBand() });
  c.legend = { ...c.legend!, data: ['SOFR', '准备金利率', '联邦基金', '逆回购利率'] } as any;
  corridor!(c);
  spread!(option([{ id: 'SOFR_IORB', name: 'SOFR − 准备金利率', type: 'bar' }], '基点', 0, { marks: [{ label: '0', y: 0 }, { label: '警戒 10', y: 10 }] }));
  srf!(option([{ id: 'RPONTSYD', name: '常备回购', type: 'bar' }], '十亿美元', 1));
  tga!(option([{ id: 'TGA_DAILY', name: 'TGA' }], '十亿美元', 0));
  curve!(option([{ id: 'T10Y2Y', name: '10年−2年' }, { id: 'T10Y3M', name: '10年−3个月' }, { id: 'THREEFYTP10', name: '期限溢价' }], '个百分点', 2,
                { marks: [{ label: '0', y: 0 }] }));
  stress!(option([{ id: 'STLFSI4', name: '圣路易斯压力' }, { id: 'NFCI', name: '芝加哥金融状况' }], '指数', 2,
                 { marks: [{ label: '0 = 历史平均', y: 0 }, { label: '明显紧张 1', y: 1 }] }));
  hy!(option([{ id: 'BAMLH0A0HYM2', name: '高收益债利差' }], '%', 2, { marks: [{ label: '关注 4.5', y: 4.5 }, { label: '警戒 6', y: 6 }] }));
}

const charts = [
  { ref: bsRef, title: '美联储资产负债表', note: '准备金、TGA、逆回购是负债端的三个大项，后两个增加时准备金就会减少（周三数据；虚线是准备金 3 万亿关注线）' },
  { ref: netRef, title: '净流动性', note: '总资产 − TGA − 逆回购（周三数据），粗看美元流动性的方向' },
  { ref: corridorRef, title: '利率走廊', note: '灰色带是联邦基金目标区间；SOFR 高出准备金利率说明回购市场缺钱' },
  { ref: spreadRef, title: 'SOFR − 准备金利率', note: '大于 0 偏紧，月末季末常有短暂跳升；持续高于 10 基点值得警惕' },
  { ref: srfRef, title: '常备回购（SRF）使用量', note: '银行拿美债向美联储借钱；平时接近 0，持续使用说明缺现金' },
  { ref: tgaRef, title: '财政部存款 TGA（每日）', note: '发债高峰和报税季会快速上升，从银行体系抽走资金' },
  { ref: curveRef, title: '收益率曲线和期限溢价', note: '小于 0 为倒挂；期限溢价上升时长端利率可能脱离降息独自上行' },
  { ref: stressRef, title: '金融压力', note: '两个指数都以 0 为历史平均，越高越紧张' },
  { ref: hyRef, title: '高收益债利差', note: 'FRED 只提供最近三年；扩大说明信用风险偏好下降' },
];

watch(years, load);
watch([data, isDark], draw, { flush: 'post' });
onMounted(load);
</script>

<template>
  <Page title="美国流动性" description="美联储资产负债表、货币市场利率、收益率曲线和金融压力，用来看美元流动性的松紧。数据来自 FRED 和美国财政部，每个工作日早上更新；状态线是经验值，只作参考">
    <template #extra>
      <span class="text-muted-foreground mr-3 text-sm">
        <template v-if="data">
          {{ counts.alert ? `${counts.alert} 项警戒，` : '' }}{{ counts.watch }} 项关注 · 更新于 {{ data.updated?.slice(5, 16) ?? '—' }}
        </template>
      </span>
      <RadioGroup v-model:value="years" size="small">
        <RadioButton :value="1">1 年</RadioButton>
        <RadioButton :value="3">3 年</RadioButton>
        <RadioButton :value="5">5 年</RadioButton>
        <RadioButton :value="10">10 年</RadioButton>
      </RadioGroup>
    </template>
    <Spin :spinning="loading">
      <Alert v-if="failed" type="info" show-icon :message="failed" class="mb-4" />
      <Alert v-if="data && Object.keys(data.failed).length" type="warning" show-icon class="mb-4"
             :message="`这次更新有 ${Object.keys(data.failed).length} 项没取到，沿用上次的数据：${Object.keys(data.failed).join('、')}`" />
      <template v-if="data">
        <Row :gutter="[12, 12]">
          <Col v-for="t in data.tiles" :key="t.id" :xs="24" :sm="12" :lg="8" :xxl="4">
            <Card size="small" class="h-full">
              <div class="flex items-center justify-between gap-2">
                <Tooltip :title="t.hint"><span class="cursor-help font-medium">{{ t.name }} ⓘ</span></Tooltip>
                <Tag :color="STATUS[t.status].color" class="m-0">{{ STATUS[t.status].icon }} {{ STATUS[t.status].label }}</Tag>
              </div>
              <div class="mt-2">
                <span class="text-2xl font-semibold">{{ tileValue(t) }}</span>
                <span class="text-muted-foreground ml-1 text-xs">{{ t.unit }}</span>
              </div>
              <div class="text-muted-foreground mt-1 text-xs">
                {{ t.date ?? '' }}{{ t.averaged_days ? ` · ${t.averaged_days} 日平均（最新 ${fmt(t.latest, t.digits)}）` : '' }}
              </div>
              <div class="text-muted-foreground text-xs">一周 {{ signed(t.change_1w, t.digits) }} · 四周 {{ signed(t.change_4w, t.digits) }}</div>
              <div class="mt-1 text-xs">{{ t.reason }}</div>
            </Card>
          </Col>
        </Row>
        <Row :gutter="[12, 12]" class="mt-3">
          <Col v-for="c in charts" :key="c.title" :xs="24" :xl="12">
            <Card size="small" :title="c.title">
              <div class="text-muted-foreground mb-1 text-xs">{{ c.note }}</div>
              <!-- a function ref: a ref object inside v-for would be filled with an array -->
              <EchartsUI :ref="(el: any) => c.ref && (c.ref.value = el)" height="280px" />
            </Card>
          </Col>
        </Row>
      </template>
    </Spin>
  </Page>
</template>
