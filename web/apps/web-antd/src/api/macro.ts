import { requestClient } from '#/api/request';

/** 美国流动性面板 (macro/us_liquidity.py): FRED series and the daily TGA. */
export interface LiquidityTile {
  averaged_days?: null | number;
  change_1w?: null | number;
  change_4w?: null | number;
  date?: string;
  digits: number;
  freq?: string;
  hint?: string;
  id: string;
  latest?: null | number;
  name: string;
  reason: string;
  status: 'alert' | 'missing' | 'normal' | 'watch';
  unit?: string;
  value: null | number;
}
export interface LiquiditySeries {
  freq?: string;
  name: string;
  points: [string, number][];
  unit?: string;
}
export interface LiquidityPanel {
  failed: Record<string, string>;
  series: Record<string, LiquiditySeries>;
  since: string;
  tiles: LiquidityTile[];
  updated?: string;
}

export async function usLiquidityApi(years = 3) {
  return requestClient.get<LiquidityPanel>('/macro/us-liquidity', { params: { years } });
}
