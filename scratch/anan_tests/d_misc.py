"""第三批：抖音新增、单独测的候选（2026-12-20）。

1. 换手率分档（7240035000521968930）：各换手率区间之后的 1/5/20/60 天超额。
2. 量比分档 + 量比选股法（7237846402989149475）：量比 2–5、涨幅 0–5%、换手 2–8%。
3. 隔夜持股法（7509422845479357730 / 7623674694780112128）：尾盘买、次日卖。
4. 最笨的交易模式（7612925204305694006）：10 日内涨停 ≤3 次 + 月线 MACD 金叉 + 站上 20 月线 + 日线站上 20 日线。
5. 低位突然爆量 2–4 倍（BV1gUxx6dEJU）。
换手率口径用数据里的流通股本换手率（他说的除以总股本是错的）。
"""
import os

import duckdb
import numpy as np
import pandas as pd

con = duckdb.connect(os.environ.get("MQ_DB", os.path.expanduser("~/L1/MinervaQuantSystem/data/market.duckdb")), read_only=True)
long = con.execute("""
select d.symbol, d.trade_date, d.pct_change, d.volume_shares, d.turnover_rate_pct, d.turnover_cny,
       d.hfq_open, d.hfq_high, d.hfq_low, d.hfq_close, d.close, sc.float_a_shares
from (select symbol, trade_date, pct_change, volume_shares, turnover_rate_pct, turnover_cny,
             hfq_open, hfq_high, hfq_low, hfq_close, close
      from daily_bars_adjusted
      where trade_date >= DATE '2013-01-01' and hfq_close > 0
        and not (symbol like '8%' or symbol like '4%' or symbol like '92%')) d
asof left join share_capital sc on d.symbol = sc.symbol and d.trade_date >= sc.change_date""").fetchdf()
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
RAW_C = mat("close")
FSH = mat("float_a_shares")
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
ma5 = Cf.rolling(5).mean().to_numpy()
ma10 = Cf.rolling(10).mean().to_numpy()
ma20 = Cf.rolling(20).mean().to_numpy()
ma60 = Cf.rolling(60).mean().to_numpy()
hi250 = pd.DataFrame(H).rolling(250).max().to_numpy()
lo250 = pd.DataFrame(L).rolling(250).min().to_numpy()
pos250 = (Cf_np - lo250) / (hi250 - lo250)
Vdf = pd.DataFrame(V)
vavg5 = Vdf.rolling(5).mean().shift(1).to_numpy()
vavg20 = Vdf.rolling(20).mean().shift(1).to_numpy()
vmax20 = Vdf.rolling(20).max().shift(1).to_numpy()
amt20 = pd.DataFrame(AMT).rolling(20).mean().to_numpy()
lb = V / vavg5                                  # 量比（近似：当日量 / 前 5 日均量）
fmv = RAW_C * FSH / 1e8                         # 流通市值（亿元）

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
next_close_raw = np.full((T, N), np.nan, dtype=np.float32)
next_close_raw[:-1] = RAW_C[1:] / RAW_C[:-1] - 1


def fwd(k):
    out = np.full((T, N), np.nan, dtype=np.float32)
    out[:T - k] = xcs[k:] - xcs[:T - k]
    return out


fx = {k: fwd(k) for k in (1, 5, 20, 60)}
start = np.searchsorted(dates, np.datetime64("2016-01-04"))
U = traded & (age >= 120) & (amt20 >= 3e7) & ~st
U[:start] = False
U[T - 61:] = False

yang = C > O
douyin = (np.abs(C - O) / Cf_np) <= 0.01


def sh(A, k):
    out = np.empty_like(A)
    out[:k] = np.nan if A.dtype.kind == "f" else False
    out[k:] = A[:-k]
    return out


S = {}
# 1. 换手率分档
for lo_, hi_, lab in ((-1, 1, "<1%"), (1, 3, "1–3%"), (3, 5, "3–5%"), (5, 10, "5–10%"), (10, 15, "10–15%"),
                      (15, 25, "15–25%"), (25, 50, "25–50%"), (50, 70, "50–70%"), (70, 1e9, "≥70%")):
    S[f"换手率 {lab}"] = (TO >= lo_) & (TO < hi_)
# 2. 量比分档
for lo_, hi_, lab in ((-1, 0.8, "<0.8"), (0.8, 1.5, "0.8–1.5"), (1.5, 2, "1.5–2"), (2, 5, "2–5"), (5, 10, "5–10"), (10, 1e9, ">10")):
    S[f"量比 {lab}"] = (lb >= lo_) & (lb < hi_)
S["量比2–5 + 涨幅0–5% + 换手2–8%"] = (lb >= 2) & (lb < 5) & (R >= 0) & (R <= 0.05) & (TO >= 2) & (TO <= 8)
S["量比2–5 + 涨幅0–5% + 换手2–8% + 站上MA20"] = (lb >= 2) & (lb < 5) & (R >= 0) & (R <= 0.05) & (TO >= 2) & (TO <= 8) & (C > ma20)
# 3. 隔夜持股法
oy = (R >= 0.03) & (R <= 0.05) & (TO >= 5) & (TO <= 10) & (lb > 1) & (fmv >= 50) & (fmv <= 200)
S["隔夜法·四项基础（涨幅3–5%，换手5–10%，量比>1，流通市值50–200亿）"] = oy
S["隔夜法·五项（再加量能温和放大：1<量/5日均量<2）"] = oy & (V > vavg5) & (V < 2 * vavg5)
S["隔夜法·四项但流通市值不限"] = (R >= 0.03) & (R <= 0.05) & (TO >= 5) & (TO <= 10) & (lb > 1)
# 5. 低位突然爆量 2–4 倍
S["低位爆量2–4倍（pos250≤0.3，收阳）"] = (pos250 <= 0.3) & (V >= 2 * vavg20) & (V <= 4 * vavg20) & yang

# 4. 最笨的交易模式：月线条件
mi = dates.astype("datetime64[M]")
months, inv = np.unique(mi, return_inverse=True)
TM = len(months)
last_idx = np.zeros(TM, dtype=int)
for j in range(TM):
    last_idx[j] = np.flatnonzero(inv == j)[-1]
mC = pd.DataFrame(Cf_np[last_idx])
ema12 = mC.ewm(span=12, adjust=False).mean()
ema26 = mC.ewm(span=26, adjust=False).mean()
dif = ema12 - ema26
dea = dif.ewm(span=9, adjust=False).mean()
m_ma20 = mC.rolling(20).mean()
gold = ((dif > dea) & (dif.shift(1) <= dea.shift(1))).to_numpy()
above_m20 = (mC > m_ma20).to_numpy()
m_dif_up = ((dif > dea) & above_m20).to_numpy()
# 每个交易日取“上一个已走完的月份”的条件
prev_m = inv - 1
valid = prev_m >= 0
gold_d = np.zeros((T, N), dtype=bool)
gold_d[valid] = gold[prev_m[valid]]
above_d = np.zeros((T, N), dtype=bool)
above_d[valid] = above_m20[prev_m[valid]]
difup_d = np.zeros((T, N), dtype=bool)
difup_d[valid] = m_dif_up[prev_m[valid]]
# 近 3 个已走完月份内出现过金叉
gold3 = np.zeros((TM, N), dtype=bool)
for k in range(3):
    gold3[k:] |= gold[:TM - k] if k else gold
gold3_d = np.zeros((T, N), dtype=bool)
gold3_d[valid] = gold3[prev_m[valid]]
lu10 = pd.DataFrame(lu.astype(np.float32)).rolling(10).sum().to_numpy()
chk = (C > ma20) & (sh(Cf_np, 1) <= sh(ma20, 1))
S["最笨模式·日线站上MA20 + 10日涨停≤3 + 上月MACD金叉 + 站上20月线"] = chk & (lu10 <= 3) & gold_d & above_d
S["最笨模式·日线站上MA20 + 10日涨停≤3 + 月线DIF>DEA且站上20月线"] = chk & (lu10 <= 3) & difup_d
S["最笨模式·日线站上MA20 + 10日涨停≤3 + 近3月金叉 + 站上20月线"] = chk & (lu10 <= 3) & gold3_d & above_d
S["最笨模式·日线站上MA20 + 10日涨停≤3（不带月线）"] = chk & (lu10 <= 3)
S["最笨模式的持有中：站上MA20 且 10日涨停≤3 且 月线多头"] = (C > ma20) & (lu10 <= 3) & difup_d

COLS = ["n", "stocks", "d1%", "d5%", "d20%", "d60%", "neg20%", "dd10%", "dd20%", "next_open%", "next_close%", "up20%"]


def cluster(m):
    out = np.zeros_like(m)
    for j in np.flatnonzero(m.any(0)):
        last = -100
        for i in np.flatnonzero(m[:, j]):
            if i - last >= 20:
                out[i, j] = True
                last = i
    return out


rows = []


def stats(name, mask, uni=U):
    m = cluster(mask & uni)
    n = int(m.sum())
    if n < 20:
        rows.append([name, n] + [np.nan] * (len(COLS) - 1))
        return
    a = lambda arr: float(np.nanmean(arr[m]))
    rows.append([name, n, int(pd.Series(np.where(m)[1]).nunique()), a(fx[1]) * 100, a(fx[5]) * 100,
                 a(fx[20]) * 100, a(fx[60]) * 100, float(np.nanmean(fx[20][m] < 0)) * 100,
                 float(np.nanmean(fmin20[m] <= -0.10)) * 100, float(np.nanmean(fmin20[m] <= -0.20)) * 100,
                 a(next_open) * 100, a(next_close_raw) * 100, a(fmax20) * 100])


stats("对照：全部 U 日", np.ones((T, N), dtype=bool))
for k, v in S.items():
    stats(k, v)
out = pd.DataFrame(rows, columns=["signal"] + COLS)
print("===== 第三批：单独候选 =====")
print(out.round(2).to_string(index=False))
