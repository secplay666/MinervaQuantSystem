/** Shared display helpers of the 仓位管家 pages. */
import type { Router } from 'vue-router';

import type { PmLabel } from '#/api';

import { PM_LABEL } from '#/api';

export function px(value?: null | number, digits = 2): string {
  return value === null || value === undefined ? '—' : value.toFixed(digits);
}

export function labelColor(label?: null | PmLabel): string {
  return label ? PM_LABEL[label]?.color ?? 'default' : 'default';
}

export function labelName(label?: null | PmLabel): string {
  return label ? PM_LABEL[label]?.name ?? label : '—';
}

/** Completion as a 0..100 progress value (beyond the target shows full). */
export function progress(completion?: null | number): number {
  if (completion === null || completion === undefined) return 0;
  return Math.max(0, Math.min(100, Math.round(completion * 100)));
}

/** The chart of a code in a real browser tab (the chart page's own convention). */
export function openChart(router: Router, symbol: string): void {
  window.open(router.resolve({ path: '/chart', query: { symbol } }).href, '_blank', 'noopener');
}

/** B 组 见顶离场的信号名（与后端 position/top_risk.py 的 key 对应）。 */
export const TOP_RISK_NAMES: Record<string, string> = {
  arrow: '长箭射天',
  broken_board: '高位炸板',
  death_turnover: '死亡换手率>70%',
  gap_yin: '高开低走大阴·天量',
  high_long_shadow: '高位长上影·天量',
  high_turnover_yin: '高位换手>25%收阴',
  high_volume_yin: '高位巨量阴',
  record_volume: '天量见天价',
  turnover_stall: '换手>30%放量滞涨',
  volume_ratio_high: '量比5–10·高位',
  volume_ratio_stall: '量比>10放量滞涨',
};
