<script setup lang="ts">
import type { FirstBoardDay, FirstBoardRow } from './info-api';

import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRouter } from 'vue-router';

import { showFailToast } from 'vant';

import { qs, request } from '../../api';
import { DOWN, UP } from '../../format';
import { missing } from './info-api';

const router = useRouter();
const data = ref<FirstBoardDay>();
const day = ref<string>();
const refreshing = ref(false);
const failed = ref('');
const picking = ref(false);
let timer: ReturnType<typeof setInterval> | undefined;

const signed = (v?: null | number, digits = 2) =>
  missing(v) ? '—' : `${v! > 0 ? '+' : ''}${(v! * 100).toFixed(digits)}%`;
const pct = (v?: null | number, digits = 1) => (missing(v) ? '—' : `${(v! * 100).toFixed(digits)}%`);
const times = (v?: null | number) => (missing(v) ? '—' : `${v!.toFixed(2)} 倍`);
const yi = (v?: null | number) => (missing(v) ? '—' : `${(v! / 1e8).toFixed(2)} 亿`);
const dayColumns = computed(() => [...(data.value?.days ?? [])].reverse().map((d) => ({ text: d, value: d })));

const statusText = computed(() => {
  const d = data.value;
  if (!d) return '';
  const at = d.updated.slice(11, 19);
  if (d.live) return `盘中，每 ${d.poll_seconds} 秒更新（最后更新 ${at}）`;
  return d.final ? `${d.day} 已收盘` : `${d.day}，监测没有在运行（最后更新 ${at}）`;
});

function tags(r: FirstBoardRow) {
  return {
    deep: r.deep60 ? '超跌首板·回撤≥60%' : r.deep ? '超跌首板' : '',
    shrink: r.shrink ? '缩量首板' : r.shrink_est ? '缩量首板（预计）' : '',
  };
}

async function load() {
  failed.value = '';
  try {
    const result = await request<FirstBoardDay>(`/monitor/first-board${qs({ day: day.value })}`);
    data.value = result;
    day.value = result.day;
  } catch (error: any) {
    failed.value = error.message;
    if (data.value) showFailToast(error.message);
    else if (error?.status === 404) failed.value = '今天还没有首板监测数据（交易日 09:25 起每 30 秒更新）';
  } finally {
    refreshing.value = false;
  }
}

function pickDay({ selectedValues }: { selectedValues: (number | string)[] }) {
  picking.value = false;
  day.value = String(selectedValues[0]);
  void load();
}

watch(() => data.value?.live, (live) => {
  if (timer) clearInterval(timer);
  timer = live ? setInterval(() => void load(), 30_000) : undefined;
});
onMounted(() => void load());
onBeforeUnmount(() => timer && clearInterval(timer));
</script>

<template>
  <van-nav-bar title="实时首板" left-arrow @click-left="router.back()" />
  <van-pull-refresh v-model="refreshing" @refresh="load()">
    <div class="note" style="margin-top: 12px">
      {{ statusText || '交易时段每 30 秒刷新：首板（今日涨停、上一交易日未涨停），并标注超跌首板、缩量首板' }}
    </div>
    <van-empty v-if="failed && !data" :description="failed" />
    <van-loading v-else-if="!data" style="padding: 48px 0; text-align: center" />
    <template v-else>
      <van-cell-group inset>
        <van-cell is-link :value="data.day" @click="picking = true">
          <template #title>日期 <van-tag v-if="data.live" type="primary" style="margin-left: 4px">盘中</van-tag></template>
        </van-cell>
      </van-cell-group>
      <div class="fb-counts">
        <span>首板 <b>{{ data.counts.boards ?? 0 }}</b> 只</span>
        <span style="color: #cf1322">超跌首板 <b>{{ data.counts.deep ?? 0 }}</b></span>
        <span style="color: #d46b08">缩量首板 <b>{{ data.counts.shrink ?? 0 }}</b></span>
        <span v-if="data.errors" class="muted">本日 {{ data.errors }} 次请求失败</span>
      </div>
      <van-empty v-if="!data.boards.length" image-size="80" :description="data.live ? '现在还没有首板' : '这一天没有记录到首板'" />
      <div v-for="r in data.boards" :key="r.symbol" class="card fb-card" @click="router.push(`/instruments/${r.symbol}`)">
        <div class="fb-head">
          <div style="min-width: 0">
            <b>{{ r.name }}</b> <span class="muted">{{ r.symbol }}</span>
            <div class="muted">{{ r.first_seen }} 首次封板<template v-if="r.open_at_limit"> · 竞价涨停</template>
              <template v-if="!r.at_limit"> · 已开板</template><template v-if="r.breaks">（{{ r.breaks }} 次）</template></div>
          </div>
          <div style="text-align: right; white-space: nowrap">
            <div :style="{ color: (r.pct ?? 0) >= 0 ? UP : DOWN, fontWeight: 600 }">{{ missing(r.price) ? '—' : r.price!.toFixed(2) }}</div>
            <div :style="{ color: (r.pct ?? 0) >= 0 ? UP : DOWN, fontSize: '12px' }">{{ signed(r.pct) }}</div>
          </div>
        </div>
        <div style="margin-top: 4px">
          <van-tag v-if="tags(r).deep" type="danger" style="margin-right: 4px">{{ tags(r).deep }}</van-tag>
          <van-tag v-if="tags(r).shrink" color="#d46b08" style="margin-right: 4px">{{ tags(r).shrink }}</van-tag>
          <van-tag v-if="r.open_at_limit" plain type="primary" style="margin-right: 4px">竞价涨停</van-tag>
          <van-tag v-if="!r.at_limit" style="margin-right: 4px">已开板</van-tag>
        </div>
        <div class="fb-line">
          距 250 日高点 <b :style="{ color: (r.drawdown ?? 0) <= -0.5 ? '#cf1322' : undefined }">{{ pct(r.drawdown) }}</b>
          · 当前量/20日均量 <b :style="{ color: (r.vol_ratio_20d ?? 9) <= 0.8 ? '#d46b08' : undefined }">{{ times(r.vol_ratio_20d) }}</b>
          · 预计全天 <b :style="{ color: (r.est_ratio ?? 9) <= 0.8 ? '#d46b08' : undefined }">{{ times(r.est_ratio) }}</b>
        </div>
        <div class="fb-line muted">
          量比 {{ missing(r.vol_ratio_tx) ? '—' : r.vol_ratio_tx!.toFixed(2) }} · 成交额 {{ yi(r.amount) }}
          · 20 日均量 {{ missing(r.avg20_volume) ? '—' : `${(r.avg20_volume! / 1e6).toFixed(0)} 万股` }}
        </div>
      </div>
      <div class="note">
        口径：首板 = 今日价格在涨停价、上一交易日没有涨停（沪深 A 股，非 ST，20 日均成交额 ≥3000 万）。
        超跌首板 = 距前 250 个交易日最高价回撤 ≥50%（回测之后 20 天超额 +1.2%，≥60% 为 +2.0%，普通首板 −1.1%）；
        缩量首板 = 当日量 ≤0.8 倍前 20 日均量，盘中按 ETF 分钟线的日内成交量分布折算全天量（标“预计”），收盘后按实际量；
        回测缩量首板次日连板 27.9%（基准 15.2%），但约四分之一是竞价涨停的一字板，买不到。只是筛选和提示，不是买卖指令。
      </div>
    </template>
  </van-pull-refresh>

  <van-popup v-model:show="picking" position="bottom" round>
    <van-picker title="选择日期" :columns="dayColumns" :model-value="day ? [day] : []" @confirm="pickDay" @cancel="picking = false" />
  </van-popup>
</template>

<style scoped>
.fb-counts { display: flex; flex-wrap: wrap; gap: 10px; margin: 10px 16px 0; font-size: 13px; }
.fb-card { margin: 10px 12px; }
.fb-head { display: flex; justify-content: space-between; gap: 8px; }
.fb-line { margin-top: 4px; font-size: 12px; }
</style>
