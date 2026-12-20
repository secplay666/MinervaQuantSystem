"""B 组 见顶离场提醒 (docs/research/bilibili-chenxiaoqun-2026-12.md §5, backtest 2026-12-20).

Eleven daily-bar signals translated from 阿楠's videos (高位巨量阴, 避雷针, 长箭射天, 高开低走大阴·天量,
天量见天价, 死亡换手率, 高位换手>25%收阴, 换手>30%放量滞涨, 量比 5–10 高位, 量比 >10 放量滞涨, 高位炸板).
Event study 2016–2026, excess over the equal-weight market from the signal day's close: against the same
"already up 30% in 60 sessions" control group (20/60-day excess -1.97%/-3.50%), every signal below averaged
worse for 20 and 60 days, and the average next-day open was 0.8%–4.7% lower.  So the reminder arrives on the
signal day's close: act the same evening or at the next open, not later.

The numbers stored with each name are those 20-day / 60-day excess returns and the share that fell 10% at
some point within 20 sessions (in-sample, so somewhat optimistic).  A reminder, not an order.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np

# (key, displayed name, 20-day excess %, 60-day excess %, share that fell >=10% in 20 days %)
SIGNALS: tuple[tuple[str, str, float, float, float], ...] = (
    ("record_volume", "天量见天价", -13.6, -20.1, 82.0),
    ("death_turnover", "死亡换手率>70%", -17.6, -25.0, 91.8),
    ("high_turnover_yin", "高位换手>25%收阴", -9.8, -15.2, 76.5),
    ("turnover_stall", "换手>30%放量滞涨", -9.5, -14.4, 72.5),
    ("volume_ratio_stall", "量比>10放量滞涨", -7.9, -8.1, 64.9),
    ("volume_ratio_high", "量比5–10·高位", -6.5, -8.2, 66.2),
    ("high_volume_yin", "高位巨量阴", -4.3, -6.8, 61.7),
    ("high_long_shadow", "高位长上影·天量", -4.7, -7.2, 61.1),
    ("arrow", "长箭射天", -5.6, -8.6, 65.1),
    ("gap_yin", "高开低走大阴·天量", -5.3, -7.8, 67.0),
    ("broken_board", "高位炸板", -5.1, -7.4, 64.2),
)
NAMES = {k: name for k, name, *_ in SIGNALS}
STATS = {k: (d20, d60, dd10) for k, _, d20, d60, dd10 in SIGNALS}


@dataclass(frozen=True)
class Alert:
    day: date
    names: tuple[str, ...]      # every signal that fired that day, strongest first
    close: float                # the day's close (hfq, as given)


def alerts(dates: list[date], open_: np.ndarray, high: np.ndarray, low: np.ndarray, close: np.ndarray,
           volume: np.ndarray, turnover: np.ndarray, change: np.ndarray, limit: np.ndarray) -> list[Alert]:
    """Every session where at least one signal fires: (dates, hfq OHLC, volume in shares,
    turnover rate in %, daily change in %, the day's price limit as a fraction)."""
    o, h, l, c = (np.asarray(a, dtype=float) for a in (open_, high, low, close))
    v, to = np.asarray(volume, dtype=float), np.asarray(turnover, dtype=float)
    r = np.asarray(change, dtype=float) / 100.0          # the day's return
    lim = np.asarray(limit, dtype=float)
    n = len(c)
    out: list[Alert] = []
    for t in range(1, n):
        if not (np.isfinite(c[t]) and np.isfinite(o[t]) and np.isfinite(h[t]) and np.isfinite(l[t])
                and np.isfinite(v[t])):
            continue
        prev_c = c[t - 1]
        if not np.isfinite(prev_c) or prev_c <= 0:
            continue
        hit: list[str] = []
        hi = float(h[t])
        up_sh = hi - max(o[t], c[t])
        rng = hi - l[t]
        up_ratio = up_sh / rng if rng > 0 else np.nan
        up_px = up_sh / c[t]
        body_px = abs(c[t] - o[t]) / c[t]
        yin = c[t] < o[t]
        douyin = body_px <= 0.01
        ret60 = c[t] / c[t - 60] - 1.0 if t >= 60 and np.isfinite(c[t - 60]) and c[t - 60] > 0 else np.nan
        ret20 = c[t] / c[t - 20] - 1.0 if t >= 20 and np.isfinite(c[t - 20]) and c[t - 20] > 0 else np.nan
        high30 = np.isfinite(ret60) and ret60 >= 0.30
        high40 = np.isfinite(ret60) and ret60 >= 0.40
        vavg5 = float(np.mean(v[t - 5:t])) if t >= 5 and np.isfinite(v[t - 5:t]).all() else np.nan
        vavg20 = float(np.mean(v[t - 20:t])) if t >= 20 and np.isfinite(v[t - 20:t]).all() else np.nan
        vmax20 = float(np.max(v[t - 20:t])) if t >= 20 and np.isfinite(v[t - 20:t]).all() else np.nan
        vmax250 = float(np.max(v[t - 250:t])) if t >= 250 and np.isfinite(v[t - 250:t]).all() else np.nan
        lb = v[t] / vavg5 if np.isfinite(vavg5) and vavg5 > 0 else np.nan
        big_vol = np.isfinite(vmax20) and v[t] >= vmax20
        rt = r[t] if np.isfinite(r[t]) else np.nan
        turn = to[t] if np.isfinite(to[t]) else np.nan

        if np.isfinite(ret20) and ret20 >= 0.50 and np.isfinite(vmax250) and v[t] >= vmax250 and turn >= 30:
            hit.append("record_volume")
        if turn >= 70:
            hit.append("death_turnover")
        if high30 and turn >= 25 and yin:
            hit.append("high_turnover_yin")
        if turn >= 30 and np.isfinite(rt) and rt < 0.05 and np.isfinite(vavg20) and v[t] >= 1.5 * vavg20:
            hit.append("turnover_stall")
        if np.isfinite(lb) and lb > 10 and np.isfinite(rt) and rt < 0.05:
            hit.append("volume_ratio_stall")
        if high30 and np.isfinite(lb) and 5 <= lb < 10:
            hit.append("volume_ratio_high")
        if high30 and big_vol and ((yin and np.isfinite(up_ratio) and up_ratio >= 0.4) or douyin):
            hit.append("high_volume_yin")
        if high30 and up_px >= 0.03 and big_vol:
            hit.append("high_long_shadow")
        if high40 and up_px >= 0.03 and big_vol:
            hit.append("arrow")
        if (high30 and o[t] > prev_c * 1.005 and yin and (o[t] - c[t]) / c[t] >= 0.03 and big_vol):
            hit.append("gap_yin")
        if high30 and np.isfinite(vavg20) and v[t] >= 2 * vavg20:
            touch = hi / prev_c - 1.0 >= lim[t] - 0.003
            lu = np.isfinite(rt) and rt >= lim[t] - 0.003
            if touch and not lu:
                hit.append("broken_board")
        if hit:
            hit.sort(key=lambda k: [s[0] for s in SIGNALS].index(k))
            out.append(Alert(dates[t], tuple(hit), float(c[t])))
    return out


def message(alert: Alert) -> str:
    """The reminder text: the names that fired, the strongest one's research numbers."""
    key = alert.names[0]
    d20, d60, dd10 = STATS[key]
    names = "、".join(NAMES[k] for k in alert.names)
    if len(alert.names) == 1:
        stat = f"{NAMES[key]}：历史样本之后 20 天平均跑输 {abs(d20):.1f}%、60 天 {abs(d60):.1f}%，{dd10:.0f}% 跌过 10%"
    else:
        stat = f"其中{NAMES[key]}：历史样本之后 20 天平均跑输 {abs(d20):.1f}%、60 天 {abs(d60):.1f}%，{dd10:.0f}% 跌过 10%"
    return f"见顶风险（{names}）—— {stat}；宜减仓、不追高"
