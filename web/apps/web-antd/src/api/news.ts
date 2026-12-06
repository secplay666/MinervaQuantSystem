import { requestClient } from '#/api/request';

/** 消息面 (app/news.py): collected news flashes, announcements and official sources. */
export interface NewsItem {
  category: null | string;
  /** the source's own column or section (Jin10 articles: 市场热点 ...) */
  column: null | string;
  content: null | string;
  id: number;
  important: boolean;
  language: string;
  locked: boolean;
  published_at: string;
  source: string;
  source_name: string;
  symbols: string[];
  tags: string[];
  title: null | string;
  url: null | string;
}
export interface NewsPage {
  items: NewsItem[];
  next_before: null | string;
}
export interface NewsSourceStatus {
  category: null | string;
  enabled: boolean;
  failures_24h: number;
  id: string;
  interval_minutes: number;
  items: number;
  kind: string;
  language: string;
  last_24h: number;
  last_fetch: null | { at: string; error: null | string; new: null | number; ok: boolean };
  latest: null | string;
  name: string;
  today: number;
}
export interface NewsStatus {
  now: string;
  sources: NewsSourceStatus[];
  today: number;
  total: number;
}
export interface NewsQuery {
  before?: string;
  language?: string;
  limit?: number;
  q?: string;
  sources?: string;
  unlocked_only?: boolean;
}

export async function newsItemsApi(params: NewsQuery = {}) {
  return requestClient.get<NewsPage>('/news/items', { params });
}

export async function newsStatusApi() {
  return requestClient.get<NewsStatus>('/news/status');
}

/** 消息面宏观多空 (app/news_macro.py): events judged by the local model, daily scores, quiz. */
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
export interface MacroEventQuery {
  before?: string;
  event_type?: string;
  hardness?: string;
  include_irrelevant?: boolean;
  limit?: number;
  min_strength?: number;
  q?: string;
  session?: string;
  target?: string;
}
export interface MacroEventDetail extends MacroEvent {
  items: { content: null | string; id: number; locked: boolean; published_at: string; source: string; title: null | string; url: null | string }[];
  second: MacroAnalysis | null;
}
export interface MacroReview {
  answer: null | Partial<MacroAnalysis>;
  at: string;
  comment: null | string;
  verdict: 'agree' | 'disagree' | 'partly' | 'skip';
}
export interface MacroQuestion {
  analysis: MacroAnalysis | null;
  event: MacroEvent;
  position: number;
  review: MacroReview | null;
  second: MacroAnalysis | null;
}
export interface MacroQuiz {
  analyzer: string;
  done: number;
  name: string;
  questions: MacroQuestion[];
  second_analyzer: string;
  total: number;
}

export async function macroMetaApi() {
  return requestClient.get<MacroMeta>('/news/macro/meta');
}
export async function macroDailyApi(days = 20) {
  return requestClient.get<MacroDaily>('/news/macro/daily', { params: { days } });
}
export async function macroEventsApi(params: MacroEventQuery = {}) {
  return requestClient.get<{ items: MacroEvent[]; next_before: null | string }>('/news/macro/events', { params });
}
export async function macroEventApi(id: number) {
  return requestClient.get<MacroEventDetail>(`/news/macro/events/${id}`);
}
export async function macroQuizApi(name = 'q1') {
  return requestClient.get<MacroQuiz>('/news/macro/quiz', { params: { name } });
}
export async function macroReviewApi(eventId: number, body: { answer?: null | Partial<MacroAnalysis>; comment?: string; verdict: string }) {
  return requestClient.put<MacroReview>(`/news/macro/quiz/${eventId}`, body);
}
