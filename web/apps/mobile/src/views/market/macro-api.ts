/** Types of the 宏观多空 page (app/news_macro.py): events judged by the local model, daily bull/bear scores. */
export interface MacroTarget {
  group: string;
  hint: string;
  id: string;
  name: string;
}
export interface MacroOption {
  hint?: string;
  id: string;
  name: string;
}
export interface MacroMeta {
  analyzer: string;
  event_types: MacroOption[];
  hardness: MacroOption[];
  session_cutoff: string;
  speaker_roles: string[];
  targets: MacroTarget[];
  weights: Record<string, Record<string, number>>;
}
export interface MacroImpact {
  direction: number;
  strength: number;
  target: string;
}
export interface MacroAnalysis {
  confidence: string;
  error?: null | string;
  event_type: string;
  hardness: string;
  horizon: string;
  impacts: MacroImpact[];
  ok: boolean;
  reason: string;
  relevant: boolean;
  scheduled: boolean;
  speaker: null | string;
  speaker_role: string;
  surprise: string;
  topic: null | string;
}
export interface MacroEvent {
  analysis: MacroAnalysis | null;
  first_at: string;
  id: number;
  language: null | string;
  last_at: string;
  locked: boolean;
  n_items: number;
  sources: string[];
  text: null | string;
  title: null | string;
}
export interface MacroCell {
  bear: number;
  bull: number;
  events: number;
  score: number;
  topics: number;
}
/** A heatmap column: a session, or a day without one (weekend, holiday) whose events also count for ``counts_for``. */
export interface MacroColumn {
  counts_for?: string;
  day: string;
  session: boolean;
}
/** Parts of a session's window: after the previous close, on the closed days in between, the day itself. */
export type MacroPart = 'after' | 'closed' | 'day';
export interface MacroDaily {
  analysed: number;
  analyzer: string;
  columns: MacroColumn[];
  counted: number;
  events: number;
  latest_analysis: null | string;
  parts: Record<string, Record<string, Partial<Record<MacroPart, number>>>>;
  scores: Record<string, Record<string, MacroCell>>;
  sessions: string[];
  shades: number[];
  since: null | string;
  targets: MacroTarget[];
}
export interface MacroEventDetail extends MacroEvent {
  items: { content: null | string; id: number; locked: boolean; published_at: string; source: string; title: null | string; url: null | string }[];
  second: MacroAnalysis | null;
}
export interface MacroEventPage {
  items: MacroEvent[];
  next_before: null | string;
}
export interface NewsStatus {
  sources: { id: string; name: string }[];
}

const WEEKDAYS = '日一二三四五六';
export function weekday(day: string): string {
  return WEEKDAYS[new Date(`${day}T00:00:00`).getDay()] ?? '';
}
/** 0 neutral, ±1..3 shades; the sign is also printed in the cell, so colour is never the only channel. */
export function shadeLevel(score: number | undefined, shades: number[]): number {
  if (!score) return 0;
  const a = Math.abs(score);
  const [s2 = 15, s3 = 45] = shades;
  const lv = a >= s3 ? 3 : a >= s2 ? 2 : 1;
  return score > 0 ? lv : -lv;
}
export function fmtScore(score: number | undefined): string {
  if (score === undefined) return '';
  if (score === 0) return '0';
  return `${score > 0 ? '+' : '−'}${Math.abs(score).toFixed(1)}`;
}
export const PART_NAMES: Record<MacroPart, string> = { after: '上一交易日收盘后', closed: '休市日', day: '当天 15:00 前' };
export function dayLabel(day: string, session?: boolean): string {
  return session === false ? `${day}（周${weekday(day)}，休市）` : `${day}（周${weekday(day)}）`;
}
export const strengthDots = (n: number) => '●'.repeat(n) + '○'.repeat(3 - n);
