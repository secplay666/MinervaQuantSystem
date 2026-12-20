"""首板缩量 / 超跌首板 × 集合竞价（开盘价）与盘中（是否开板）能预判什么（2026-12-20）。

数据只有日线：集合竞价能拿到的只有开盘价（9:25 的竞价结果），置为"竞价涨幅 = 开盘价/昨收 − 1"、"开盘涨停"。
竞价成交量、9:15–9:25 撤单、封板时间、封单金额都要分钟/逐笔，目前没有。

A. 竞价能否预判当日首板：对"昨天没涨停"的股票，按今日竞价涨幅分档，看当日首板率、其中缩量首板/超跌首板的比例。
B. 已成形的缩量首板、超跌首板，按首板日的竞价（开盘涨停 / 高开 / 低开）和盘中（是否开板）分组，看之后表现。
"""
import os

import duckdb
import numpy as np
import pandas as pd

con = duckdb.connect(os.environ.get("MQ_DB", os.path.expanduser("~/L1/MinervaQuantSystem/data/market.duckdb")), read_only=True)
long = con.execute("""
select symbol, trade_date, pct_change, volume_shares, turnover_rate_pct, turnover_cny,
       hfq_open, hfq_high, hfq_low, hfq_close
from daily_bars_adjusted
where trade_date >= DATE '2013-01-01' and hfq_close > 0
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
R, V, TO, AMT = mat("pct_change", 0.01), mat("volume_shares"), mat("turnover_rate_pct"), mat("turnover_cny")
del long
traded = ~np.isnan(C)
col_of = {s: j for j, s in enumerate(symbols)}
first = np.where(traded.any(0), traded.argmax(0), T)
age = np.arange(T)[:, None] - first[None, :]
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
lu = traded & (R >= limit - 0.003)

Cf = pd.DataFrame(C).ffill()
Cf_np = Cf.to_numpy()
Cprev = np.vstack([np.full((1, N), np.nan), Cf_np[:-1]])
vavg20 = pd.DataFrame(V).rolling(20).mean().shift(1).to_numpy()
hi250 = pd.DataFrame(H).rolling(250).max().to_numpy()
amt20 = pd.DataFrame(AMT).rolling(20).mean().to_numpy()
dd250 = Cf_np / hi250 - 1

lr = np.log(np.clip(1 + np.nan_to_num(R), 0.3, 2.0))
mkt = np.nanmean(np.where(traded, lr, np.nan), axis=1)
xcs = np.cumsum(np.where(traded, lr, 0.0) - mkt[:, None], axis=0)
fmin20 = np.full((T, N), np.nan, dtype=np.float32)
rev = pd.DataFrame(Cf_np[::-1])
fmin20[:-1] = rev.rolling(20, min_periods=20).min().to_numpy()[::-1][1:] / Cf_np[:-1] - 1
fmax20 = np.full((T, N), np.nan, dtype=np.float32)
fmax20[:-1] = rev.rolling(20, min_periods=20).max().to_numpy()[::-1][1:] / Cf_np[:-1] - 1
next_open = np.full((T, N), np.nan, dtype=np.float32)
next_open[:-1] = O[1:] / Cf_np[:-1] - 1


def fwd(k):
    out = np.full((T, N), np.nan, dtype=np.float32)
    out[:T - k] = xcs[k:] - xcs[:T - k]
    return out


fx = {k: fwd(k) for k in (1, 5, 20, 60)}
start = np.searchsorted(dates, np.datetime64("2016-01-04"))
U = traded & (age >= 120) & (amt20 >= 3e7) & ~st
U[:start] = False
U[T - 61:] = False


def sh(A, k):
    out = np.empty_like(A)
    out[:k] = np.nan if A.dtype.kind == "f" else False
    out[k:] = A[:-k]
    return out


fb = lu & ~sh(lu, 1)
next_lu = np.zeros((T, N), dtype=bool)
next_lu[:-1] = lu[1:]

gap = O / Cprev - 1                                    # 竞价涨幅（9:25 可知）
limit_px = Cprev * (1 + limit)
open_at_limit = traded & (O >= limit_px * 0.997)       # 竞价涨停 / 一字或开盘即板
opened = traded & (L < limit_px * 0.997)               # 盘中开过板（最低价低于涨停价）
yizi = fb & open_at_limit & (H <= O * 1.001) & (L >= O * 0.999)

shrink = fb & (V <= 0.8 * vavg20)                      # 缩量首板
deep = fb & (dd250 <= -0.5)                            # 超跌首板（250 日高点回撤 ≥50%）
deep60 = fb & (dd250 <= -0.6)

cand = U & ~sh(lu, 1)                                  # 昨天没涨停：今天可能成为首板


def rate(mask):
    m = mask & cand
    n = int(m.sum())
    return n, (int((m & lu).sum()) / n * 100 if n else np.nan), (int((m & shrink).sum()) / n * 100 if n else np.nan), \
        (int((m & deep).sum()) / n * 100 if n else np.nan)


print("===== A. 竞价涨幅 → 当日首板率（昨天未涨停的 U 股票，每个股票日一个样本）=====")
rows = []
buckets = [("< −3%", gap < -0.03), ("−3%~0", (gap >= -0.03) & (gap < 0)), ("0~2%", (gap >= 0) & (gap < 0.02)),
           ("2~4%", (gap >= 0.02) & (gap < 0.04)), ("4~7%", (gap >= 0.04) & (gap < 0.07)),
           ("≥7%（未涨停开盘）", (gap >= 0.07) & ~open_at_limit), ("竞价涨停（开盘=涨停价）", open_at_limit)]
for lab, mk in buckets:
    n, p_lu, p_sh, p_dp = rate(mk)
    rows.append([lab, n, round(p_lu, 2), round(p_sh, 3), round(p_dp, 3)])
print(pd.DataFrame(rows, columns=["竞价涨幅", "样本", "当日首板率%", "其中缩量首板%", "其中超跌首板%"]).to_string(index=False))

print("\n===== A2. 只在一个池子里：超跌股（250 日高点回撤≥50%、昨天未涨停）的竞价 → 当日首板率 =====")
pool = cand & (dd250 <= -0.5)
rows = []
for lab, mk in buckets:
    m = mk & pool
    n = int(m.sum())
    rows.append([lab, n, round((m & lu).sum() / n * 100, 2) if n else np.nan,
                 round((m & shrink).sum() / n * 100, 3) if n else np.nan])
print(pd.DataFrame(rows, columns=["竞价涨幅", "样本", "当日首板率%", "其中缩量首板%"]).to_string(index=False))

print("\n===== A3. 昨天是首板：今天竞价 → 次日（一进二）二板率 =====")
yfb = sh(fb, 1) & U
rows = []
for lab, mk in buckets:
    m = mk & yfb
    n = int(m.sum())
    if n < 50:
        rows.append([lab, n, np.nan, np.nan]); continue
    rows.append([lab, n, round((m & lu).sum() / n * 100, 2), round(float(np.nanmean(next_open[m])) * 100, 2)])
print(pd.DataFrame(rows, columns=["竞价涨幅", "样本", "当日二板率%", "次日开盘%"]).to_string(index=False))

COLS = ["n", "stocks", "next_lu%", "next_open%", "d1%", "d5%", "d20%", "d60%", "neg20%", "dd10%", "dd20%", "up20%"]


def cluster(m):
    out = np.zeros_like(m)
    for j in np.flatnonzero(m.any(0)):
        last = -100
        for i in np.flatnonzero(m[:, j]):
            if i - last >= 20:
                out[i, j] = True
                last = i
    return out


def stats(name, mask):
    m = cluster(mask & U)
    n = int(m.sum())
    if n < 20:
        return [name, n] + [np.nan] * (len(COLS) - 1)
    a = lambda arr: float(np.nanmean(arr[m]))
    return [name, n, int(pd.Series(np.where(m)[1]).nunique()), float(np.nanmean(next_lu[m])) * 100,
            a(next_open) * 100, a(fx[1]) * 100, a(fx[5]) * 100, a(fx[20]) * 100, a(fx[60]) * 100,
            float(np.nanmean(fx[20][m] < 0)) * 100, float(np.nanmean(fmin20[m] <= -0.10)) * 100,
            float(np.nanmean(fmin20[m] <= -0.20)) * 100, a(fmax20) * 100]


low_above_prev = traded & (L >= Cprev)                      # 盘中最低都没跌破昨收（仅收盘后可知）
strong_low = traded & (L >= Cprev * 1.05)                  # 盘中最低也在 +5% 以上

print("\n===== B. 缩量首板：按首板日的竞价和盘中最低分组 =====")
G = {
    "对照：全部首板": fb,
    "缩量首板（全部）": shrink,
    "缩量首板·竞价涨停（开盘即涨停）": shrink & open_at_limit,
    "缩量首板·竞价未涨停": shrink & ~open_at_limit,
    "缩量首板·竞价未涨停·高开≥3%": shrink & ~open_at_limit & (gap >= 0.03),
    "缩量首板·竞价未涨停·0~3%": shrink & ~open_at_limit & (gap >= 0) & (gap < 0.03),
    "缩量首板·竞价未涨停·低开<0": shrink & ~open_at_limit & (gap < 0),
    "缩量首板·竞价未涨停·盘中最低≥昨收": shrink & ~open_at_limit & low_above_prev,
    "缩量首板·竞价未涨停·盘中最低<昨收": shrink & ~open_at_limit & ~low_above_prev,
    "缩量首板·竞价未涨停·盘中最低≥+5%": shrink & ~open_at_limit & strong_low,
}
print(pd.DataFrame([stats(k, v) for k, v in G.items()], columns=["signal"] + COLS).round(2).to_string(index=False))

print("\n===== B2. 超跌首板（回撤≥50%）：按竞价和盘中最低分组 =====")
G2 = {
    "对照：全部首板": fb,
    "超跌首板（回撤≥50%，全部）": deep,
    "超跌首板·回撤≥60%": deep60,
    "超跌首板·竞价涨停（开盘即涨停）": deep & open_at_limit,
    "超跌首板·竞价未涨停": deep & ~open_at_limit,
    "超跌首板·竞价未涨停·高开≥3%": deep & ~open_at_limit & (gap >= 0.03),
    "超跌首板·竞价未涨停·0~3%": deep & ~open_at_limit & (gap >= 0) & (gap < 0.03),
    "超跌首板·竞价未涨停·低开<0": deep & ~open_at_limit & (gap < 0),
    "超跌首板·竞价未涨停·盘中最低≥昨收": deep & ~open_at_limit & low_above_prev,
    "超跌首板·竞价未涨停·盘中最低<昨收": deep & ~open_at_limit & ~low_above_prev,
}
print(pd.DataFrame([stats(k, v) for k, v in G2.items()], columns=["signal"] + COLS).round(2).to_string(index=False))

print("\n===== C. 结构：缩量首板里多少是竞价涨停/一字，超跌首板里多少 =====")
for lab, mk in (("全部首板", fb), ("缩量首板", shrink), ("超跌首板", deep)):
    m = mk & U
    n = int(m.sum())
    print(f"{lab}: n={n}, 竞价涨停 {int((m & open_at_limit).sum()) / n * 100:.1f}%, 一字 {int((m & yizi).sum()) / n * 100:.1f}%, "
          f"盘中最低<昨收 {int((m & ~low_above_prev).sum()) / n * 100:.1f}%")
