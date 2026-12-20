<script lang="ts" setup>
import type { FirstBoardDay, FirstBoardRow } from '#/api';

import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';

import { Page } from '@vben/common-ui';

import { Alert, Card, Select, Spin, Table, Tag, Tooltip } from 'ant-design-vue';

import { firstBoardApi } from '#/api';
import { DOWN_COLOR, UP_COLOR } from '#/utils/format';

const data = ref<FirstBoardDay>();
const day = ref<string>();
const loading = ref(false);
const failed = ref('');
let timer: ReturnType<typeof setInterval> | undefined;

const missing = (v?: null | number) => v === null || v === undefined || Number.isNaN(v);
const pct = (v?: null | number, digits = 1) => (missing(v) ? '—' : `${(v! * 100).toFixed(digits)}%`);
const signed = (v?: null | number, digits = 1) => (missing(v) ? '—' : `${v! > 0 ? '+' : ''}${(v! * 100).toFixed(digits)}%`);
const times = (v?: null | number) => (missing(v) ? '—' : `${v!.toFixed(2)} 倍`);
const yi = (v?: null | number) => (missing(v) ? '—' : `${(v! / 1e8).toFixed(2)} 亿`);
const wan = (v?: null | number) => (missing(v) ? '—' : v! >= 1e8 ? `${(v! / 1e8).toFixed(1)} 亿股` : `${(v! / 1e6).toFixed(0)} 万股`);

const statusText = computed(() => {
  const d = data.value;
  if (!d) return '';
  const at = d.updated.slice(11, 19);
  if (d.live) return `盘中，每 ${d.poll_seconds} 秒更新（最后更新 ${at}）`;
  return d.final ? `${d.day} 已收盘` : `${d.day}，监测没有在运行（最后更新 ${at}）`;
});

async function load() {
  loading.value = !data.value;
  failed.value = '';
  try {
    const result = await firstBoardApi(day.value);
    data.value = result;
    day.value = result.day;
  } catch (error: any) {
    if (error?.response?.status === 404) {
      data.value = undefined;
      failed.value = '今天还没有首板监测数据（交易日 09:25 起每 30 秒更新）';
    } else {
      failed.value = error?.response?.data?.detail?.message ?? error?.message ?? '加载失败';
    }
  } finally {
    loading.value = false;
  }
}

const columns = [
  { title: '首次封板', key: 'first_seen', width: 92 },
  { title: '股票', key: 'stock', width: 150 },
  { title: '现价', key: 'price', align: 'right' as const, width: 78 },
  { title: '涨幅', key: 'pct', align: 'right' as const, width: 78 },
  { title: '标记', key: 'tags', width: 230 },
  { title: '距 250 日高点', key: 'drawdown', align: 'right' as const, width: 110 },
  { title: '当前量/20日均量', key: 'vol_ratio_20d', align: 'right' as const, width: 120 },
  { title: '预计全天', key: 'est_ratio', align: 'right' as const, width: 90 },
  { title: '量比', key: 'vol_ratio_tx', align: 'right' as const, width: 72 },
  { title: '成交额', key: 'amount', align: 'right' as const, width: 92 },
  { title: '20日均量', key: 'avg20_volume', align: 'right' as const, width: 92 },
];

function rowKey(r: FirstBoardRow) {
  return r.symbol;
}

watch(() => data.value?.live, (live) => {
  if (timer) clearInterval(timer);
  timer = live ? setInterval(() => void load(), 30_000) : undefined;
});

onMounted(() => void load());
onBeforeUnmount(() => timer && clearInterval(timer));
</script>

<template>
  <Page title="实时首板" :description="statusText || '交易时段每 30 秒刷新：首板（今日涨停、上一个交易日未涨停），并标注超跌首板、缩量首板'">
    <Alert v-if="failed" type="info" show-icon :message="failed" class="mb-3" />
    <Spin :spinning="loading">
      <template v-if="data">
        <div class="mb-3 flex flex-wrap items-center gap-2">
          <Select v-model:value="day" size="small" class="!w-40" :options="data.days.map((d) => ({ label: d, value: d }))"
                  @change="load()" />
          <Tag v-if="data.live" color="processing">盘中</Tag>
          <Tag>首板 {{ data.counts.boards ?? 0 }} 只</Tag>
          <Tag color="red">超跌首板 {{ data.counts.deep ?? 0 }}</Tag>
          <Tag color="orange">缩量首板 {{ data.counts.shrink ?? 0 }}</Tag>
          <span v-if="data.errors" class="text-xs text-gray-500">本日有 {{ data.errors }} 次请求失败（已自动跳过）</span>
        </div>
        <Card size="small">
          <Table size="small" :pagination="false" :columns="columns as any" :data-source="data.boards" :row-key="rowKey"
                 :scroll="{ x: 1180 }">
            <template #bodyCell="{ column, record }">
              <template v-if="column.key === 'first_seen'">{{ record.first_seen }}</template>
              <template v-else-if="column.key === 'stock'">
                {{ record.name }} <span class="text-gray-400">{{ record.symbol }}</span>
              </template>
              <template v-else-if="column.key === 'price'">{{ missing(record.price) ? '—' : record.price.toFixed(2) }}</template>
              <template v-else-if="column.key === 'pct'">
                <span :style="{ color: (record.pct ?? 0) >= 0 ? UP_COLOR : DOWN_COLOR }">{{ signed(record.pct, 2) }}</span>
              </template>
              <template v-else-if="column.key === 'tags'">
                <Tag v-if="record.deep60" color="red">超跌首板·回撤≥60%</Tag>
                <Tag v-else-if="record.deep" color="red">超跌首板</Tag>
                <Tag v-if="record.shrink_est || record.shrink" color="orange">{{ record.shrink ? '缩量首板' : '缩量首板（预计）' }}</Tag>
                <Tag v-if="record.open_at_limit" color="purple">竞价涨停</Tag>
                <Tag v-if="!record.at_limit" color="default">已开板</Tag>
                <Tag v-if="record.breaks" color="default">开板 {{ record.breaks }} 次</Tag>
              </template>
              <template v-else-if="column.key === 'drawdown'">
                <span :style="{ color: (record.drawdown ?? 0) <= -0.5 ? '#cf1322' : undefined }">{{ pct(record.drawdown, 1) }}</span>
              </template>
              <template v-else-if="column.key === 'vol_ratio_20d'">{{ times(record.vol_ratio_20d) }}</template>
              <template v-else-if="column.key === 'est_ratio'">
                <span :style="{ color: (record.est_ratio ?? 9) <= 0.8 ? '#cf1322' : undefined }">{{ times(record.est_ratio) }}</span>
              </template>
              <template v-else-if="column.key === 'vol_ratio_tx'">{{ missing(record.vol_ratio_tx) ? '—' : record.vol_ratio_tx!.toFixed(2) }}</template>
              <template v-else-if="column.key === 'amount'">{{ yi(record.amount) }}</template>
              <template v-else-if="column.key === 'avg20_volume'">{{ wan(record.avg20_volume) }}</template>
            </template>
          </Table>
          <div class="mt-2 text-xs text-gray-500">
            <Tooltip title="首板：今日价格在涨停价，上一个交易日没有涨停。回测（2016–2026-12，沪深 A 股，非 ST，20 日均成交额 ≥3000 万）">
              <span class="underline decoration-dotted">口径</span>
            </Tooltip>：
            <b>超跌首板</b> = 现价距前 250 个交易日最高价回撤 ≥50%（回测之后 20 天超额 +1.2%；回撤 ≥60% 为 +2.0%；普通首板 −1.1%）；
            <b>缩量首板</b> = 当日量 ≤0.8 倍前 20 日均量，盘中按 ETF 分钟线的日内成交量分布把当前量折算成全天量（标“预计”），收盘后按实际量；
            回测缩量首板次日连板 27.9%（基准 15.2%）、5 天超额 +3.2%，但其中约四分之一是竞价涨停的一字板，买不到。
            只是筛选和提示，不是买卖指令。
          </div>
        </Card>
      </template>
    </Spin>
  </Page>
</template>
