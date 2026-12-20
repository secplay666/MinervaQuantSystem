"""Three questions on daily data (2016 on, SSE/SZSE, 20-day average turnover >= 30m yuan, listed 120+ sessions,
traded the session before):
  A. buying after a 'dump' (砸盘): big drop, limit-down close, intraday dump recovered, 3-day crash; split by volume,
     position (low base / after a big rally / other) and whether there was company news (2020 on);
  B. the daily-chart shape of a shake-out (洗盘): in a 60-day box, the close breaks 3%+ below the box low, then
     closes back above it within 5 sessions (Wyckoff 'spring');
  C. limit-up relay (游资接力): buying at the close of the n-th consecutive limit-up and what the next day brings.
Entry at the close of the event day unless stated; excess = minus the equal-weight market.  Rules fixed before
running."""
import os

import duckdb
import numpy as np
import pandas as pd

con = duckdb.connect(os.path.expanduser("~/L1/MinervaQuantSystem/data/market.duckdb"), read_only=True)
long = con.execute("""
select symbol, trade_date, pct_change, turnover_rate_pct, turnover_cny, hfq_open, hfq_high, hfq_low, hfq_close
from daily_bars_adjusted
where trade_date >= DATE '2015-01-01' and hfq_close > 0
  and not (symbol like '8%' or symbol like '4%' or symbol like '92%')""").fetchdf()
dates = np.array(sorted(long["trade_date"].unique()), dtype="datetime64[D]")
symbols = np.array(sorted(long["symbol"].unique()))
T, N = len(dates), len(symbols)
di = np.searchsorted(dates, long["trade_date"].values.astype("datetime64[D]"))
si = np.searchsorted(symbols, long["symbol"].values)


def mat(col, scale=1.0):
    m = np.full((T, N), np.nan, dtype=np.float32)
    m[di, si] = long[col].to_numpy(dtype=np.float64) * scale
    return m


O, H, L, C = mat("hfq_open"), mat("hfq_high"), mat("hfq_low"), mat("hfq_close")
R, TO, AMT = mat("pct_change", 0.01), mat("turnover_rate_pct"), mat("turnover_cny")
del long
traded = ~np.isnan(C)
col_of = {s: j for j, s in enumerate(symbols)}

# price limits
st = np.zeros((T, N), dtype=bool)
for s, a, b in con.execute("select symbol, start_date, end_date from risk_warning_intervals").fetchall():
    if s in col_of:
        i0 = np.searchsorted(dates, np.datetime64(a))
        i1 = T if b is None else np.searchsorted(dates, np.datetime64(b))
        st[i0:i1, col_of[s]] = True
limit = np.full((T, N), 0.10, dtype=np.float32)
limit[:, np.char.startswith(symbols.astype(str), "688")] = 0.20
limit[np.ix_(dates >= np.datetime64("2020-08-24"), np.char.startswith(symbols.astype(str), "30"))] = 0.20
limit = np.where(st, 0.05, limit)
lu = traded & (R >= limit - 0.003)          # limit-up close
ld = traded & (R <= -limit + 0.003)         # limit-down close
one_word = lu & (H == L)                     # 一字板: no trade below the limit all day

# excess log returns
lr = np.log(np.clip(1 + np.nan_to_num(R), 0.3, 2.0)) * traded
mkt = np.nanmean(np.where(traded, lr, np.nan), axis=1)
cs = np.cumsum(lr - mkt[:, None] * traded, axis=0)
Cf = pd.DataFrame(C).ffill().to_numpy()


def fwd(k):
    out = np.full((T, N), np.nan, dtype=np.float32)
    out[:T - k] = cs[k:] - cs[:T - k]
    return out


fx = {k: fwd(k) for k in (1, 5, 20, 60)}
rev = pd.DataFrame(Cf[::-1])
fmin20 = np.full((T, N), np.nan, dtype=np.float32)
fmax25 = np.full((T, N), np.nan, dtype=np.float32)
fmin20[:-1] = (rev.rolling(20, min_periods=20).min().to_numpy()[::-1])[1:] / Cf[:-1] - 1
fmax25[:-1] = (rev.rolling(25, min_periods=25).max().to_numpy()[::-1])[1:] / Cf[:-1] - 1
gap_next = np.full((T, N), np.nan, dtype=np.float32)
gap_next[:-1] = O[1:] / C[:-1] - 1          # next open vs this close
ret_next = np.full((T, N), np.nan, dtype=np.float32)
ret_next[:-1] = C[1:] / C[:-1] - 1
lu_next = np.zeros((T, N), dtype=bool)
lu_next[:-1] = lu[1:]

# universe
first = np.where(traded.any(0), traded.argmax(0), T)
age = np.arange(T)[:, None] - first[None, :]
amt20 = pd.DataFrame(AMT).rolling(20, min_periods=15).mean().shift(1).to_numpy()
to20 = pd.DataFrame(TO).rolling(20, min_periods=15).mean().shift(1).to_numpy()
prev_traded = np.zeros((T, N), dtype=bool)
prev_traded[1:] = traded[:-1]
U = traded & prev_traded & (age >= 120) & (amt20 >= 3e7) & (dates >= np.datetime64("2016-01-01"))[:, None]
U[-61:] = False                              # need 60 sessions after

# position before the day (windows end the session before)
Cp = pd.DataFrame(Cf).shift(1)
range60 = (Cp.rolling(60).max() / Cp.rolling(60).min() - 1).to_numpy()
lo250, hi250 = Cp.rolling(250).min().to_numpy(), Cp.rolling(250).max().to_numpy()
pos250 = (Cp.to_numpy() - lo250) / (hi250 - lo250)
ret60 = (Cp / Cp.shift(60) - 1).to_numpy()
lowbase = (range60 <= 0.30) & (pos250 <= 0.40)
rally = ret60 >= 0.50
vr = TO / to20                               # volume vs the last 20 days

# company news around the day: earnings forecasts (2020 on), holder reductions, risk warnings
news = np.zeros((T, N), dtype=bool)
for sql in ("select symbol, notice_date from earnings_forecast",
            "select symbol, notice_date from holder_changes where direction = '减持'",
            "select symbol, start_date from risk_warning_intervals"):
    ev = con.execute(sql).fetchdf().dropna()
    ev = ev[ev["symbol"].isin(col_of)]
    i = np.searchsorted(dates, pd.to_datetime(ev.iloc[:, 1]).values.astype("datetime64[D]"))
    j = ev["symbol"].map(col_of).to_numpy()
    for k in (0, 1):  # the session on/after the notice and the next (evening notices)
        ok = i + k < T
        news[i[ok] + k, j[ok]] = True
since2020 = (dates >= np.datetime64("2020-01-01"))[:, None]


def stats(mask, label):
    m = mask & U
    n = int(m.sum())
    if n < 30:
        return [label, n] + [np.nan] * 9
    f = {k: v[m] for k, v in fx.items()}
    return [label, n, *(np.nanmean(f[k]) * 100 for k in (1, 5, 20, 60)),
            np.nanmean(f[5] > 0) * 100, np.nanmean(f[20] > 0) * 100,
            np.nanmean(fmin20[m] <= -0.2) * 100, np.nanmean(fmax25[m] >= 0.6) * 100,
            np.nanmean(gap_next[m]) * 100]


COLS = ["event", "n", "1d%", "5d%", "20d%", "60d%", "win5%", "win20%", "fell20%", "pump%", "next_open_gap%"]


def show(rows, title):
    print(f"\n## {title}")
    print(pd.DataFrame(rows, columns=COLS).round(2).to_string(index=False))


big = traded & (R <= -0.07) & ~ld
intraday = traded & (L / np.where(prev_traded, np.roll(Cf, 1, axis=0), np.nan) - 1 <= -0.07) & (R >= -0.02)
crash3 = traded & (Cf / np.roll(Cf, 3, axis=0) - 1 <= -0.15)
anyday = np.ones((T, N), dtype=bool)
show([stats(anyday, "all stock-days (baseline)"), stats(lowbase, "all low-base days (baseline)"),
      stats(big, "big drop -7% or worse, not limit-down"), stats(ld, "limit-down close"),
      stats(intraday, "intraday -7% or worse, closed -2% or better"),
      stats(crash3, "3-day fall of 15%+")], "A1. after a dump, all positions (2016 on)")
show([stats(e & (vr < 1), f"{name}, volume below usual") for name, e in (("big drop", big), ("limit-down", ld))]
     + [stats(e & (vr >= 1) & (vr < 2), f"{name}, volume 1-2x") for name, e in (("big drop", big), ("limit-down", ld))]
     + [stats(e & (vr >= 2), f"{name}, volume 2x+") for name, e in (("big drop", big), ("limit-down", ld))],
     "A2. by volume (缩量 / 放量)")
dump = big | ld
show([stats(dump & lowbase, "big drop or limit-down, in a low base"),
      stats(dump & rally, "big drop or limit-down, after a 50%+ rally"),
      stats(dump & ~lowbase & ~rally, "big drop or limit-down, elsewhere"),
      stats(intraday & lowbase, "intraday dump recovered, in a low base"),
      stats(intraday & rally, "intraday dump recovered, after a 50%+ rally")], "A3. by position")
show([stats(dump & since2020 & news, "big drop or limit-down WITH company news (2020 on)"),
      stats(dump & since2020 & ~news, "big drop or limit-down, no news found (2020 on)"),
      stats(dump & since2020 & ~news & lowbase, "  ... no news, in a low base"),
      stats(dump & since2020 & ~news & lowbase & (vr < 1), "  ... no news, low base, volume below usual")],
     "A4. news or not (news = earnings forecast, holder reduction notice, risk warning start)")
yr_rows = []
for y in range(2016, 2027):
    ym = (dates >= np.datetime64(f"{y}-01-01")) & (dates < np.datetime64(f"{y + 1}-01-01"))
    yr_rows.append(stats(dump & lowbase & ym[:, None], f"low-base dump {y}"))
show(yr_rows, "A5. low-base dumps by year")

# B. spring: a 60-day box (sessions t-65..t-6) spanning <= 30%, a close 3%+ below its low in t-5..t-1, today back above
Cs = pd.DataFrame(Cf)
box_lo = Cs.shift(6).rolling(60).min().to_numpy()
box_hi = Cs.shift(6).rolling(60).max().to_numpy()
broke = Cs.shift(1).rolling(5).min().to_numpy() <= box_lo * 0.97
spring = (box_hi / box_lo - 1 <= 0.30) & broke & (Cf >= box_lo) & (np.roll(Cf, 1, axis=0) < box_lo)
spring_low = spring & (pos250 <= 0.4)
show([stats(spring, "spring: broke the box low by 3%+, back above within 5 sessions"),
      stats(spring_low, "spring in the lower 40% of the year range"),
      stats(spring & (vr >= 1.5), "spring with volume 1.5x+ on the recovery day")], "B. shake-out shape (spring)")

# C. limit-up relay
board = np.zeros((T, N), dtype=np.int16)
for t in range(1, T):
    board[t] = np.where(lu[t], board[t - 1] + 1, 0)
rows = []
for n in range(1, 9):
    m = U & lu & (board == n if n < 8 else board >= n) & ~one_word
    k = int(m.sum())
    rows.append([f"board {n}{'+' if n == 8 else ''}", k, np.nanmean(gap_next[m]) * 100, np.nanmean(ret_next[m]) * 100,
                 np.nanmean(lu_next[m]) * 100, np.nanmean(ret_next[m] <= -0.05) * 100,
                 np.nanmean(fx[5][m]) * 100, np.nanmean(fx[20][m]) * 100, np.nanmean(fx[20][m] > 0) * 100])
print("\n## C. buying at the close of the n-th consecutive limit-up (not 一字板 that day), since 2016")
print(pd.DataFrame(rows, columns=["board", "n", "next_open%", "next_close%", "next_limit_up%", "next_close<=-5%",
                                  "5d_excess%", "20d_excess%", "win20%"]).round(2).to_string(index=False))
m1 = U & lu & ~one_word
print(f"share of limit-up days that were 一字板 (unbuyable): {(U & one_word).sum() / (U & lu).sum():.0%}")
