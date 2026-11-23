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
