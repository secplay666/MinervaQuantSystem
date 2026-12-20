"""A 组：涨停后回调再买（第一版，代表性买法）的事件研究（2026-12-20）。

样本、超额、去重规则同 B 组。基准 = 首板（涨停且前一日未涨停）之后 1–20 个交易日里的任意一天（"首板后随便买"）。
每个买法按视频条件翻译；信号日收盘买入，看之后 1/5/20/60 天的超额。阈值没说的取常用值，写在注释里。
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
ld = traded & (R <= -limit + 0.003)

Cf = pd.DataFrame(C).ffill()
Cf_np = Cf.to_numpy()
Cprev = np.vstack([np.full((1, N), np.nan), Cf_np[:-1]])
ma5 = Cf.rolling(5).mean().to_numpy()
ma10 = Cf.rolling(10).mean().to_numpy()
ma20 = Cf.rolling(20).mean().to_numpy()
ma60 = Cf.rolling(60).mean().to_numpy()
ret20 = (Cf / Cf.shift(20) - 1).to_numpy()
ret60 = (Cf / Cf.shift(60) - 1).to_numpy()
hi250 = pd.DataFrame(H).rolling(250).max().to_numpy()
lo250 = pd.DataFrame(L).rolling(250).min().to_numpy()
pos250 = (Cf_np - lo250) / (hi250 - lo250)
Vdf = pd.DataFrame(V)
vavg20 = Vdf.rolling(20).mean().shift(1).to_numpy()
vmax20 = Vdf.rolling(20).max().shift(1).to_numpy()
cmax60 = Cf.rolling(60).max().shift(1).to_numpy()
cmin5 = Cf.rolling(5).min().to_numpy()
cmax5 = Cf.rolling(5).max().to_numpy()
amt20 = pd.DataFrame(AMT).rolling(20).mean().to_numpy()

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

up_sh = H - np.maximum(O, C)
rng = H - L
body = np.abs(C - O)
body_px = body / Cf_np
yin = C < O
yang = C > O
douyin = body_px <= 0.01


def sh(A, k):
    out = np.empty_like(A)
    out[:k] = np.nan if A.dtype.kind == "f" else False
    out[k:] = A[:-k]
    return out


def fw(A, k):
    out = np.full_like(A, np.nan if A.dtype.kind == "f" else False)
    out[:T - k] = A[k:]
    return out


fb = lu & ~sh(lu, 1)                       # 首板：今日涨停、昨日未涨停
idx = np.arange(T)[:, None] + np.zeros((1, N), dtype=np.int64)
li_full = pd.DataFrame(np.where(fb, idx, np.nan)).ffill().to_numpy()
li = np.vstack([np.full((1, N), np.nan), li_full[:-1]])      # 最近一个首板（严格早于今天）
ago = np.where(np.isnan(li), 999, idx - li).astype(np.int32)
li_int = np.where(np.isnan(li), -1, li).astype(np.int64)


def at(M, k=li_int):
    return np.take_along_axis(M, np.clip(k, 0, None), axis=0).astype(np.float32)


Ca, Va, La, Oa = at(Cf_np), at(V), at(L), at(O)
posa = at(pos250)
vavg20a = at(vavg20)
has_anchor = li_int >= 0

S = {}
S["① 首板后缩倍量+十字星（涨停后三种走势①）"] = has_anchor & (ago >= 1) & (ago <= 10) & (V <= 0.5 * Va) & douyin
S["② 首板上方横盘第5天（涨停后三种走势②）"] = has_anchor & (ago == 5) & (cmin5 >= Ca * 0.99) & (cmax5 <= Ca * 1.15)
S["③ 涨停后阳-缩量阴-阳企稳（涨停回调企稳/东方红）"] = has_anchor & (ago >= 2) & (ago <= 10) & yang & sh(yin, 1) & \
    (sh(V, 1) < sh(V, 2)) & (V > sh(V, 1)) & (sh(V, 1) < Va)
S["④ 首板次日缩量（不涨停）"] = has_anchor & (ago == 1) & ~lu & (V <= 0.67 * Va) & (Va >= 1.5 * vavg20a)
S["⑤ 首板后回踩5日线不破（雨后春笋）"] = has_anchor & (ago >= 1) & (ago <= 5) & (L <= ma5) & (C >= ma5) & ~lu
S["⑥ 首板后回踩大阳底（回眸一笑）"] = has_anchor & (ago >= 1) & (ago <= 5) & (L <= Oa) & (C >= Oa)
S["⑦ 低位反包（阴跌5%次日反包一半）"] = has_anchor & (posa <= 0.5) & (ago >= 2) & (ago <= 12) & sh(yin, 1) & \
    (sh(R, 1) <= -0.05) & ~sh(ld, 1) & yang & (C >= (sh(O, 1) + sh(C, 1)) / 2)
S["⑧ 低位涨停倍量阴后涨停突破"] = lu & sh(yin, 1) & (sh(V, 1) >= 2 * sh(V, 2)) & sh(fb, 2) & (C > sh(C, 1))
S["⑨ 倍阳缩倍阴（倍量阳+5%突破MA60，次日缩倍量阴回踩）"] = yin & (V <= 0.5 * sh(V, 1)) & (sh(V, 1) >= 2 * sh(V, 2)) & \
    sh(yang, 1) & (sh(R, 1) >= 0.05) & (C >= ma60) & (sh(C, 1) >= 0.9 * cmax60)
by = (V >= 2 * sh(V, 1)) & yang & (R >= 0.05)
li_by_full = pd.DataFrame(np.where(by, idx, np.nan)).ffill().to_numpy()
li_by = np.vstack([np.full((1, N), np.nan), li_by_full[:-1]])
agob = np.where(np.isnan(li_by), 999, idx - li_by).astype(np.int32)
li_by_int = np.where(np.isnan(li_by), -1, li_by).astype(np.int64)
Cb, Vb, Lb = at(Cf_np, li_by_int), at(V, li_by_int), at(L, li_by_int)
S["⑩ 倍量不穿（倍量阳线后缩量回踩不破低点）"] = (li_by_int >= 0) & (agob >= 1) & (agob <= 20) & \
    (V <= 0.5 * Vb) & (C < Cb) & (L >= Lb)
Vnext_a = at(fw(V, 1))
vmax_after_a = at(fw(vmax20, 1))
Cafter_a = at(fw(Cf_np, 1))
S["⑪ 涨停后高量洗盘（次日高量，后突破高量柱收盘价）"] = has_anchor & (ago >= 2) & (ago <= 30) & \
    (Vnext_a >= vmax_after_a) & (C > Cafter_a) & (sh(C, 1) <= Cafter_a) & (C > ma60) & (sh(C, 1) > ma60)
L1, L2, L3 = at(fw(L, 1)), at(fw(L, 2)), at(fw(L, 3))
broken_L = np.fmin(np.fmin(L1, L2), L3) < La * 0.995
S["⑫ 三破三收（破涨停低点后收回，站上5日线放量）"] = has_anchor & (ago >= 4) & (ago <= 10) & broken_L & \
    (C > La) & (C > ma5) & (V > sh(V, 1))
S["⑬ 首板低吸（缩量回踩10日线企稳）"] = has_anchor & (ago >= 3) & (ago <= 15) & (L <= ma10) & (C >= ma10) & (V <= 0.8 * Va)
S["⑭ 涨停后高量阴回调（次日反包站上高量阴收盘）"] = has_anchor & (ago >= 2) & (ago <= 10) & sh(yin, 1) & \
    (sh(V, 1) >= 1.5 * sh(vavg20, 1)) & (C > sh(C, 1)) & (sh(C, 1) <= sh(C, 2))

COLS = ["n", "stocks", "d1%", "d5%", "d20%", "d60%", "neg20%", "dd10%", "dd20%", "next_open%", "up20%"]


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
        rows.append([name, n] + [np.nan] * 10)
        return
    a = lambda arr: float(np.nanmean(arr[m]))
    rows.append([name, n, int(pd.Series(np.where(m)[1]).nunique()), a(fx[1]) * 100, a(fx[5]) * 100,
                 a(fx[20]) * 100, a(fx[60]) * 100, float(np.nanmean(fx[20][m] < 0)) * 100,
                 float(np.nanmean(fmin20[m] <= -0.10)) * 100, float(np.nanmean(fmin20[m] <= -0.20)) * 100,
                 a(next_open) * 100, a(fmax20) * 100])


baseA = U & (ago >= 1) & (ago <= 20)
stats("对照：首板后 1–20 日任意一天（基准）", baseA)
stats("对照：全部 U 日", np.ones((T, N), dtype=bool))
for k, v in S.items():
    stats(k, v)
out = pd.DataFrame(rows, columns=["signal"] + COLS)
print(out.round(2).to_string(index=False))
