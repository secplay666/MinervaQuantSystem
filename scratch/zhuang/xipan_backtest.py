"""Backtest of the 洗盘跟庄术 pattern (Bilibili BV1nECWz8ErV): 涨停(缩量) + 横盘(放量) + 涨停 -> buy the second limit-up.

Rules (fixed before running; liquid SSE/SZSE stocks, 2016 on, not ST):
  A  a limit-up close; position: the close sits in the lower half of the 250-session range ("位置不高");
     strict  : A's volume below the average of the 5 sessions before (缩量 as usually meant);
     loose   : no condition on A against the days before (the video's own example was only small against the
               volume that followed).
  W  3-30 sessions after A: every close within -12%..+10% of A's close, no touch of the limit-up price;
     放量: the window's average volume above A's, at most 3x ("不要太大").
  B  the first session after W that touches the limit-up price.  Entry at the limit price (打板; a board that
     opens again still fills); a 一字板 can't be bought and is skipped.
Baselines: every limit-up touch (generic 打板), and A+W+B without any volume rule.
Costs: 0.2% per round trip.  Excess = minus the equal-weight market from the close of B.
"""
import os

import duckdb
import numpy as np
import pandas as pd

con = duckdb.connect(os.path.expanduser("~/L1/MinervaQuantSystem/data/market.duckdb"), read_only=True)
long = con.execute("""
select symbol, trade_date, pct_change, volume_shares, turnover_cny, hfq_open, hfq_high, hfq_low, hfq_close
from daily_bars_adjusted
where trade_date >= DATE '2015-01-01' and hfq_close > 0
  and not (symbol like '8%' or symbol like '4%' or symbol like '92%')""").fetchdf()
dates = np.array(sorted(long["trade_date"].unique()), dtype="datetime64[D]")
symbols = np.array(sorted(long["symbol"].unique()))
T, N = len(dates), len(symbols)
di = np.searchsorted(dates, long["trade_date"].values.astype("datetime64[D]"))
si = np.searchsorted(symbols, long["symbol"].values)


def mat(col, scale=1.0):
    m = np.full((T, N), np.nan, dtype=np.float64)
    m[di, si] = long[col].to_numpy(dtype=np.float64) * scale
    return m


O, H, L, C = mat("hfq_open"), mat("hfq_high"), mat("hfq_low"), mat("hfq_close")
R, V, AMT = mat("pct_change", 0.01), mat("volume_shares"), mat("turnover_cny")
del long
traded = ~np.isnan(C)
col_of = {s: j for j, s in enumerate(symbols)}
Cf = pd.DataFrame(C).ffill().to_numpy()
Cprev = np.vstack([np.full((1, N), np.nan), Cf[:-1]])

st = np.zeros((T, N), dtype=bool)
for s, a, b in con.execute("select symbol, start_date, end_date from risk_warning_intervals").fetchall():
    if s in col_of:
        st[np.searchsorted(dates, np.datetime64(a)):(T if b is None else np.searchsorted(dates, np.datetime64(b))),
           col_of[s]] = True
limit = np.full((T, N), 0.10)
limit[:, np.char.startswith(symbols.astype(str), "688")] = 0.20
limit[np.ix_(dates >= np.datetime64("2020-08-24"), np.char.startswith(symbols.astype(str), "30"))] = 0.20
limit = np.where(st, 0.05, limit)
with np.errstate(invalid="ignore"):
    lu = traded & (R >= limit - 0.003)
    touch = traded & (H / Cprev - 1 >= limit - 0.003)
    one_word = touch & (H == L)

lr = np.log(np.clip(1 + np.nan_to_num(R), 0.3, 2.0)) * traded
mkt = np.nanmean(np.where(traded, lr, np.nan), axis=1)
mcs = np.cumsum(mkt)
first = np.where(traded.any(0), traded.argmax(0), T)
amt20 = pd.DataFrame(AMT).rolling(20, min_periods=15).mean().to_numpy()
v5 = pd.DataFrame(V).rolling(5, min_periods=4).mean().shift(1).to_numpy()
Cs = pd.DataFrame(Cf)
lo250, hi250 = Cs.rolling(250).min().to_numpy(), Cs.rolling(250).max().to_numpy()
pos250 = (Cf - lo250) / (hi250 - lo250)
start = np.searchsorted(dates, np.datetime64("2016-01-01"))


def outcome(b, j, entry):
    """Trade outcomes for an entry at price ``entry`` on session b (column j)."""
    if b + 21 >= T:
        return None
    c = Cf[b:b + 21, j]
    out = {"day_close": c[0] / entry - 1, "next_open": O[b + 1, j] / entry - 1 if traded[b + 1, j] else np.nan,
           "next_close": c[1] / entry - 1}
    for k in (5, 20):
        out[f"r{k}"] = c[k] / entry - 1
        out[f"x{k}"] = np.log(c[k] / entry) - (mcs[b + k] - mcs[b])
    out["up20_10d"] = np.nanmax(c[1:11]) / entry - 1 >= 0.20
    out["up30_20d"] = np.nanmax(c[1:21]) / entry - 1 >= 0.30
    out["down10_10d"] = np.nanmin(c[1:11]) / entry - 1 <= -0.10
    return out


events = []
A_rows, A_cols = np.nonzero(lu[start:T - 40])
A_rows = A_rows + start
for a, j in zip(A_rows, A_cols):
    if st[a, j] or a - first[j] < 120 or not (amt20[a, j] >= 5e6):
        continue
    ca, va = Cf[a, j], V[a, j]
    win_c, win_v, win_touch = Cf[a + 1:a + 32, j], V[a + 1:a + 32, j], touch[a + 1:a + 32, j]
    k_hit = np.flatnonzero(win_touch)
    if not len(k_hit):
        continue
    k = k_hit[0]                       # B = a + 1 + k; window = a+1 .. a+k (k sessions)
    if k < 3 or k > 30:
        continue
    wc, wv = win_c[:k], win_v[:k]
    if np.nanmin(wc) < ca * 0.88 or np.nanmax(wc) > ca * 1.10 or np.isnan(wv).sum() > 1:
        continue
    b = a + 1 + k
    if st[b, j]:
        continue
    wmean = np.nanmean(wv)
    ev = {"symbol": symbols[j], "a_date": dates[a], "b_date": dates[b], "k": k, "pos250": pos250[a, j],
          "vol_a_vs_prev5": va / v5[a, j], "vol_win_vs_a": wmean / va, "vol_b_vs_win": V[b, j] / wmean,
          "one_word_b": bool(one_word[b, j]), "sealed_b": bool(lu[b, j]), "board": "20cm" if limit[b, j] >= 0.2 else "10cm",
          "amt20": amt20[a, j]}
    entry = H[b, j]                    # the limit price when it is touched
    o = outcome(b, j, entry)
    if o is None:
        continue
    ev.update(o)
    events.append(ev)
ev = pd.DataFrame(events)
ev["year"] = pd.to_datetime(ev["b_date"]).dt.year
ev["low_pos"] = ev["pos250"] <= 0.5
ev["strict_shrink"] = ev["vol_a_vs_prev5"] < 1
ev["win_expand"] = ev["vol_win_vs_a"].between(1, 3)
liquid = ev["amt20"] >= 2e7
illiquid_ok = ~ev["one_word_b"] & ~liquid
buyable = ~ev["one_word_b"] & liquid

# generic 打板 baseline: every limit-up touch (not 一字, not ST, liquid, listed 120+ sessions)
base = []
rows, cols = np.nonzero(touch[start:T - 25] & ~one_word[start:T - 25] & ~st[start:T - 25])
rows = rows + start
rng = np.random.default_rng(0)
pick = rng.choice(len(rows), size=min(len(rows), 60000), replace=False)
for b, j in zip(rows[pick], cols[pick]):
    if b - first[j] < 120 or not (amt20[b - 1, j] >= 2e7):
        continue
    o = outcome(b, j, H[b, j])
    if o:
        o["sealed_b"] = bool(lu[b, j])
        base.append(o)
base = pd.DataFrame(base)

COST = 0.002


def summary(d, label):
    if len(d) == 0:
        return [label, 0] + [np.nan] * 12
    return [label, len(d), d["sealed_b"].mean() * 100, d["day_close"].mean() * 100, d["next_open"].mean() * 100,
            (d["next_close"] - COST).mean() * 100, ((d["next_close"] - COST) > 0).mean() * 100,
            (d["r5"] - COST).mean() * 100, ((d["r5"] - COST) > 0).mean() * 100, d["x20"].mean() * 100,
            d["up20_10d"].mean() * 100, d["up30_20d"].mean() * 100, d["down10_10d"].mean() * 100,
            (d["r20"] - COST).median() * 100]


COLS = ["version", "trades", "sealed%", "day_close%", "next_open%", "sell_next_close%", "win_next%", "hold5%",
        "win5%", "x20%", "+20%_in10d", "+30%_in20d", "-10%_in10d", "hold20_median%"]
lp = ev["low_pos"] & buyable
rows = [summary(base, "baseline: every limit-up touch (打板)"),
        summary(ev[buyable], "limit-up + 3-30d box + limit-up, no volume rule, any position"),
        summary(ev[lp], "  ... low position (lower half of the year range)"),
        summary(ev[lp & ev["win_expand"]], "  ... + box volume 1-3x A  (= LOOSE video rule)"),
        summary(ev[lp & ev["win_expand"] & ev["strict_shrink"]], "  ... + A below its prior 5-day volume (= STRICT rule)"),
        summary(ev[lp & ev["win_expand"] & ~ev["strict_shrink"]], "  loose rule but A NOT shrunk (control)"),
        summary(ev[lp & ~ev["win_expand"]], "  low position, box volume NOT 1-3x A (control)")]
for name, m in (("loose, box 3-6 days", ev["k"].between(3, 6)), ("loose, box 7-15 days", ev["k"].between(7, 15)),
                ("loose, box 16-30 days", ev["k"].between(16, 30)), ("loose, 10cm boards", ev["board"] == "10cm"),
                ("loose, 20cm boards", ev["board"] == "20cm"),
                ("loose, B volume above the box", ev["vol_b_vs_win"] > 1)):
    rows.append(summary(ev[lp & ev["win_expand"] & m], name))
rows.append(summary(ev[lp & ev["win_expand"] & ev["sealed_b"]], "loose, only boards that close sealed (hindsight)"))
rows.append(summary(ev[illiquid_ok & ev["low_pos"] & ev["win_expand"]], "loose, ILLIQUID stocks (20d amount 5-20m)"))
rows.append(summary(ev[illiquid_ok & ev["low_pos"] & ev["win_expand"] & ev["strict_shrink"]],
                    "strict, ILLIQUID stocks (20d amount 5-20m)"))
print("## per trade (entry at the limit price on B; costs 0.2%)")
print(pd.DataFrame(rows, columns=COLS).round(2).to_string(index=False))
print(f"\nB days that were 一字板 (unbuyable), loose rule: {(ev[ev['low_pos'] & ev['win_expand']]['one_word_b']).mean():.1%}")

loose = ev[lp & ev["win_expand"]].copy()
print("\n## loose rule by year")
yr = loose.groupby("year").apply(lambda d: pd.Series(dict(zip(COLS[1:], summary(d, "")[1:]))), include_groups=False)
print(yr[["trades", "sealed%", "sell_next_close%", "win_next%", "hold5%", "win5%", "x20%", "+30%_in20d"]].round(2)
      .to_string())


# portfolio: 10 slots of 10% each, a signal takes a free slot at the limit price, sold at the close H sessions later
def portfolio(sig, hold):
    sig = sig.sort_values(["b_date", "symbol"])
    by_day = {d: g for d, g in sig.groupby("b_date")}
    slots, equity, curve = [], 1.0, []
    for t in range(start, T - 1):
        d = dates[t]
        day_ret = 0.0
        keep = []
        for (j, b, entry, prev) in slots:
            px = Cf[t, j]
            day_ret += 0.1 * (px / prev - 1)
            if t - b >= hold:
                day_ret -= 0.1 * COST
            else:
                keep.append((j, b, entry, px))
        slots = keep
        if d in by_day:
            for s in by_day[d]["symbol"]:
                if len(slots) >= 10:
                    break
                j = col_of[s]
                entry = H[t, j]
                day_ret += 0.1 * (Cf[t, j] / entry - 1)
                slots.append((j, t, entry, Cf[t, j]))
        equity *= 1 + day_ret
        curve.append(equity)
    curve = np.array(curve)
    years = len(curve) / 244
    dd = (curve / np.maximum.accumulate(curve) - 1).min()
    return curve[-1] ** (1 / years) - 1, dd, curve[-1]


ew = np.log1p(np.nanmean(np.where(traded, np.clip(np.nan_to_num(R), -0.3, 1.0), np.nan), axis=1))
yrs = (T - 2 - start) / 244
print("\n## portfolio, 10 slots x 10%, 2016-01 .. now")
print(f"  reference: equal-weight all stocks, rebalanced daily, CAGR {np.exp(ew[start:T - 1].sum()) ** (1 / yrs) - 1:+.1%}")
for sym in ("sh000300", "sh000852"):
    ix = con.execute(f"select trade_date, close from index_bars where symbol = '{sym}' and trade_date >= DATE '2015-12-31' "
                     "order by trade_date").fetchdf()
    if len(ix):
        print(f"  reference: {sym} CAGR {(ix['close'].iloc[-1] / ix['close'].iloc[0]) ** (1 / yrs) - 1:+.1%}")
for name, sig in (("loose rule", loose), ("strict rule", ev[lp & ev["win_expand"] & ev["strict_shrink"]]),
                  ("no volume rule, low position", ev[lp]),
                  ("loose rule, illiquid stocks", ev[illiquid_ok & ev["low_pos"] & ev["win_expand"]]),
                  ("baseline-like: every box+limit-up", ev[buyable])):
    for hold in (1, 5, 20):
        cagr, dd, final = portfolio(sig, hold)
        print(f"  {name:30s} hold {hold:2d}: CAGR {cagr:+.1%}, max drawdown {dd:.1%}, x{final:.2f}")

hs = ev[(ev["symbol"] == "002907") & (pd.to_datetime(ev["b_date"]).dt.year == 2022)]
print("\nvideo example 002907 华森制药 in the events:")
print(hs[["a_date", "b_date", "k", "pos250", "vol_a_vs_prev5", "vol_win_vs_a", "sealed_b", "next_close", "r20",
          "up30_20d"]].round(2).to_string(index=False))
ev.to_parquet(os.path.expanduser("~/L1/research/zhuang/xipan_events.parquet"))
