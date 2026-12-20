/** State shared by the heatmap page and the detail page: the loaded grid (going back is instant) and the chosen range. */
import { reactive } from 'vue';

import { request } from '../../api';
import type { MacroDaily, MacroMeta, NewsStatus } from './macro-api';

export const macroStore = reactive({
  days: 60,
  daily: null as MacroDaily | null,
  meta: null as MacroMeta | null,
  sources: {} as Record<string, string>,
  /** Scroll position of the heatmap, restored when coming back from the detail page. */
  scrollTop: 0,
});

export async function loadMeta(): Promise<MacroMeta> {
  if (macroStore.meta) return macroStore.meta;
  const [m, status] = await Promise.all([
    request<MacroMeta>('/news/macro/meta'),
    request<NewsStatus>('/news/status').catch(() => null),
  ]);
  macroStore.meta = m;
  macroStore.sources = Object.fromEntries((status?.sources ?? []).map((s) => [s.id, s.name]));
  return m;
}
