<script lang="ts" setup>
import type { MacroAnalysis, MacroImpact, MacroMeta, MacroQuestion, MacroQuiz } from '#/api';

import { computed, onMounted, reactive, ref } from 'vue';

import { Page } from '@vben/common-ui';

import { Alert, Button, Card, Empty, Input, message, Pagination, Progress, RadioButton, RadioGroup, Select, Spin, Switch, Tag } from 'ant-design-vue';

import { macroMetaApi, macroQuizApi, macroReviewApi, newsStatusApi } from '#/api';

const meta = ref<MacroMeta>();
const quiz = ref<MacroQuiz>();
const loading = ref(false);
const failed = ref('');
const filter = ref<'all' | 'differ' | 'done' | 'todo'>('todo');
const page = ref(1);
const PAGE = 10;
const sourceNames = ref<Record<string, string>>({});

type Draft = { answer: Partial<MacroAnalysis>; comment: string; saving: boolean; verdict: string };
const drafts = reactive<Record<number, Draft>>({});

const targetName = computed(() => Object.fromEntries((meta.value?.targets ?? []).map((t) => [t.id, t.name])));
const typeName = computed(() => Object.fromEntries((meta.value?.event_types ?? []).map((t) => [t.id, t.name])));
const hardnessName = computed(() => Object.fromEntries((meta.value?.hardness ?? []).map((h) => [h.id, h.name])));

function counted(a: MacroAnalysis | null | undefined): string {
  if (!a?.ok) return '没有判断';
  if (a.event_type === 'price_report') return '行情播报，不计入';
  if (!a.relevant || a.impacts.length === 0) return '不计入';
  return '计入';
}
function impactsText(a: MacroAnalysis | null | undefined): string {
  if (!a?.ok || a.impacts.length === 0) return '—';
  return a.impacts.map((i) => `${targetName.value[i.target] ?? i.target}${i.direction > 0 ? '利多' : '利空'}${i.strength}`).join('，');
}
function impactsKey(a: MacroAnalysis | null | undefined): string {
  return (a?.impacts ?? []).map((i) => `${i.target}${i.direction * i.strength}`).sort().join(',');
}
const FIELDS: { key: string; label: string; show: (a: MacroAnalysis) => string }[] = [
  { key: 'counted', label: '是否计入', show: (a) => counted(a) },
  { key: 'event_type', label: '类型', show: (a) => typeName.value[a.event_type] ?? a.event_type },
  { key: 'hardness', label: '硬度', show: (a) => `${a.hardness} ${hardnessName.value[a.hardness] ?? ''}` },
  { key: 'impacts', label: '影响', show: (a) => impactsText(a) },
  { key: 'surprise', label: '意外程度', show: (a) => a.surprise },
  { key: 'scheduled', label: '预定发布', show: (a) => (a.scheduled ? '是' : '否') },
  { key: 'speaker', label: '说话人', show: (a) => `${a.speaker || '—'}（${a.speaker_role}）` },
  { key: 'confidence', label: '把握', show: (a) => `${a.confidence}，${a.horizon}` },
  { key: 'topic', label: '话题', show: (a) => a.topic || '—' },
];
function differs(q: MacroQuestion, key: string): boolean {
  const a = q.analysis;
  const b = q.second;
  if (!a?.ok || !b?.ok) return false;
  if (key === 'counted') return counted(a) !== counted(b);
  if (key === 'impacts') return impactsKey(a) !== impactsKey(b);
  if (key === 'speaker' || key === 'topic') return false;
  if (key === 'confidence') return a.confidence !== b.confidence;
  return (a as any)[key] !== (b as any)[key];
}
function anyDiff(q: MacroQuestion): boolean {
  return ['counted', 'event_type', 'hardness', 'impacts'].some((k) => differs(q, k));
}

const shown = computed(() => {
  const qs = quiz.value?.questions ?? [];
  if (filter.value === 'todo') return qs.filter((q) => !q.review);
  if (filter.value === 'done') return qs.filter((q) => q.review);
  if (filter.value === 'differ') return qs.filter((q) => anyDiff(q));
  return qs;
});
const pageItems = computed(() => shown.value.slice((page.value - 1) * PAGE, page.value * PAGE));

function draft(q: MacroQuestion): Draft {
  const id = q.event.id;
  if (!drafts[id]) {
    const base = q.review?.answer ?? q.analysis ?? {};
    drafts[id] = {
      answer: { relevant: base.relevant ?? false, event_type: base.event_type ?? 'other', hardness: base.hardness ?? 'A',
                impacts: (base.impacts ?? []).map((i: MacroImpact) => ({ ...i })), confidence: base.confidence ?? '中' },
      comment: q.review?.comment ?? '',
      saving: false,
      verdict: q.review?.verdict ?? '',
    };
  }
  return drafts[id] as Draft;
}
function useSecond(q: MacroQuestion) {
  const d = draft(q);
  const b = q.second;
  if (!b) return;
  d.answer = { relevant: b.relevant && b.event_type !== 'price_report' && b.impacts.length > 0, event_type: b.event_type,
               hardness: b.hardness, impacts: b.impacts.map((i) => ({ ...i })), confidence: b.confidence };
  if (!d.verdict || d.verdict === 'agree') d.verdict = 'disagree';
}
function addImpact(d: Draft) {
  d.answer.impacts = [...(d.answer.impacts ?? []), { target: 'a_share', direction: 1, strength: 1 }];
}
function removeImpact(d: Draft, i: number) {
  d.answer.impacts = (d.answer.impacts ?? []).filter((_, k) => k !== i);
}
async function save(q: MacroQuestion) {
  const d = draft(q);
  if (!d.verdict) {
    message.warning('先选一个结论');
    return;
  }
  d.saving = true;
  try {
    const needsAnswer = d.verdict === 'partly' || d.verdict === 'disagree';
    const review = await macroReviewApi(q.event.id, { verdict: d.verdict, answer: needsAnswer ? d.answer : null, comment: d.comment });
    q.review = review;
    if (quiz.value) quiz.value.done = quiz.value.questions.filter((x) => x.review).length;
    message.success(`第 ${q.position} 题已保存`);
  } catch (error: any) {
    message.error(error?.response?.data?.detail?.message ?? '保存失败');
  } finally {
    d.saving = false;
  }
}

onMounted(async () => {
  loading.value = true;
  try {
    const [m, qz, status] = await Promise.all([macroMetaApi(), macroQuizApi('q1'), newsStatusApi().catch(() => null)]);
    meta.value = m;
    quiz.value = qz;
    sourceNames.value = Object.fromEntries((status?.sources ?? []).map((s) => [s.id, s.name]));
    if (qz.done === qz.total) filter.value = 'all';
  } catch (error: any) {
    failed.value = error?.response?.data?.detail?.message ?? error?.message ?? '加载失败';
  } finally {
    loading.value = false;
  }
});
</script>

<template>
  <Page title="多空判断抽查" description="检查本地模型对每件事的判断：看原文，对照两种判断，给出你的结论。你的答案会作为以后比较和调整模型的标准">
    <template #extra>
      <span v-if="quiz" class="mr-3 flex items-center gap-2 text-sm">
        已完成 {{ quiz.done }} / {{ quiz.total }}
        <Progress :percent="Math.round((quiz.done / Math.max(1, quiz.total)) * 100)" size="small" style="width: 120px" :show-info="false" />
      </span>
      <RadioGroup v-model:value="filter" size="small" @change="page = 1">
        <RadioButton value="todo">未做</RadioButton>
        <RadioButton value="differ">两种判断不同</RadioButton>
        <RadioButton value="done">已做</RadioButton>
        <RadioButton value="all">全部</RadioButton>
      </RadioGroup>
    </template>
    <Spin :spinning="loading">
      <Alert v-if="failed" type="info" show-icon :message="failed" class="mb-4" />
      <Alert v-if="quiz" type="info" show-icon class="mb-4"
             :message="`左边是本地模型（${quiz.analyzer}）的判断，右边是 Claude 读题后的判断，不一致的项标了“≠”。结论选“模型对 / 部分对 / 模型错”，后两种请在下面改成你认为对的答案（可以一键采用右边的判断再改）。拿不准的可以跳过或写备注，我们再讨论。`" />
      <div v-for="q in pageItems" :key="q.event.id" class="mb-4">
        <Card size="small">
          <template #title>
            <span>第 {{ q.position }} 题</span>
            <span class="text-muted-foreground ml-3 text-xs font-normal">
              {{ q.event.first_at.slice(5, 16) }} · {{ q.event.sources.map((s) => sourceNames[s] ?? s).join('、') }}（{{ q.event.n_items }} 条）
            </span>
            <Tag v-if="q.event.locked" color="gold" class="ml-2">付费内容</Tag>
            <Tag v-if="q.review" color="blue" class="ml-2">已做：{{ { agree: '模型对', partly: '部分对', disagree: '模型错', skip: '跳过' }[q.review.verdict] }}</Tag>
          </template>
          <div class="mb-3 leading-6">
            <div v-if="q.event.title" class="font-medium">{{ q.event.title }}</div>
            <div class="text-foreground/85" style="white-space: pre-line">{{ q.event.text }}</div>
          </div>
          <table class="cmp mb-3 w-full text-xs">
            <thead>
              <tr><th></th><th>模型的判断</th><th>另一种判断（Claude）</th></tr>
            </thead>
            <tbody>
              <tr v-for="f in FIELDS" :key="f.key">
                <th>{{ f.label }}<span v-if="differs(q, f.key)" class="diff" aria-label="两种判断不同"> ≠</span></th>
                <td>{{ q.analysis?.ok ? f.show(q.analysis) : '—' }}</td>
                <td>{{ q.second?.ok ? f.show(q.second) : '—' }}</td>
              </tr>
              <tr>
                <th>理由</th>
                <td>{{ q.analysis?.reason ?? '—' }}</td>
                <td>{{ q.second?.reason ?? '—' }}</td>
              </tr>
            </tbody>
          </table>
          <div class="flex flex-wrap items-center gap-3">
            <span class="text-sm">你的结论：</span>
            <RadioGroup v-model:value="draft(q).verdict" size="small">
              <RadioButton value="agree">模型对</RadioButton>
              <RadioButton value="partly">部分对</RadioButton>
              <RadioButton value="disagree">模型错</RadioButton>
              <RadioButton value="skip">跳过</RadioButton>
            </RadioGroup>
            <Button v-if="q.second?.ok" size="small" @click="useSecond(q)">采用右边的判断</Button>
          </div>
          <div v-if="draft(q).verdict === 'partly' || draft(q).verdict === 'disagree'" class="bg-muted/40 mt-3 rounded p-3 text-sm">
            <div class="flex flex-wrap items-center gap-3">
              <span>计入多空</span><Switch v-model:checked="draft(q).answer.relevant" size="small" />
              <span>类型</span>
              <Select v-model:value="draft(q).answer.event_type" size="small" style="width: 150px"
                      :options="(meta?.event_types ?? []).map((t) => ({ label: t.name, value: t.id }))" />
              <span>硬度</span>
              <Select v-model:value="draft(q).answer.hardness" size="small" style="width: 150px"
                      :options="(meta?.hardness ?? []).map((h) => ({ label: `${h.id} ${h.name}`, value: h.id }))" />
              <span>把握</span>
              <Select v-model:value="draft(q).answer.confidence" size="small" style="width: 70px" :options="['高', '中', '低'].map((v) => ({ label: v, value: v }))" />
            </div>
            <div v-if="draft(q).answer.relevant" class="mt-2">
              <div v-for="(imp, k) in draft(q).answer.impacts ?? []" :key="k" class="mb-1 flex items-center gap-2">
                <Select v-model:value="imp.target" size="small" style="width: 120px" :options="(meta?.targets ?? []).map((t) => ({ label: t.name, value: t.id }))" />
                <RadioGroup v-model:value="imp.direction" size="small">
                  <RadioButton :value="1">利多</RadioButton>
                  <RadioButton :value="-1">利空</RadioButton>
                </RadioGroup>
                <span class="text-xs">强度</span>
                <RadioGroup v-model:value="imp.strength" size="small">
                  <RadioButton :value="1">1</RadioButton>
                  <RadioButton :value="2">2</RadioButton>
                  <RadioButton :value="3">3</RadioButton>
                </RadioGroup>
                <Button size="small" type="link" danger @click="removeImpact(draft(q), k)">删除</Button>
              </div>
              <Button size="small" @click="addImpact(draft(q))">加一个目标</Button>
            </div>
          </div>
          <div class="mt-3 flex items-center gap-2">
            <Input v-model:value="draft(q).comment" size="small" placeholder="备注（可选）：为什么、拿不准的地方" />
            <Button type="primary" size="small" :loading="draft(q).saving" @click="save(q)">保存</Button>
          </div>
        </Card>
      </div>
      <Empty v-if="!loading && quiz && shown.length === 0" description="这一栏没有题目" />
      <div v-if="shown.length > PAGE" class="mt-2 text-center">
        <Pagination v-model:current="page" :page-size="PAGE" :total="shown.length" size="small" :show-size-changer="false" />
      </div>
    </Spin>
  </Page>
</template>

<style scoped>
.cmp th,
.cmp td {
  padding: 3px 6px;
  border-bottom: 1px dashed hsl(var(--border));
  text-align: left;
  vertical-align: top;
}
.cmp thead th {
  font-weight: 600;
}
.cmp tbody th {
  width: 90px;
  font-weight: normal;
  color: hsl(var(--muted-foreground));
  white-space: nowrap;
}
.diff {
  font-weight: 700;
  color: hsl(var(--destructive));
}
</style>
