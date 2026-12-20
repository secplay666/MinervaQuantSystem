"""B 组：见顶离场信号的事件研究（2026-12-20）。

样本：沪深 A 股（不含北交所），2016-01-04 起，剔 ST，上市满 120 个交易日，20 日平均成交额 ≥ 3000 万，
规则只看信号日收盘前可知的数据；收益为相对全市场等权（对数）的超额，从信号日收盘起算。
对照组：同一"高位"闸门（ret60 = 60 日涨幅 ≥ 30%）下、没有信号的交易日。
事件去重：同一只股票 20 个交易日内的连续信号只取第一天。
每个信号都由阿楠（抖音/B 站）或 B 站「游资陈小群」（老胡）的视频规则翻译而来；阈值按视频说法，没说的取常用值。
"""
import os

import duckdb
import numpy as np
import pandas as pd

con = duckdb.connect(os.path.expanduser("~/L1/MinervaQuantSystem/data/market.duckdb"), read_only=True)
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

Cf = pd.DataFrame(C).ffill()
ma5 = Cf.rolling(5).mean().to_numpy()
ma10 = Cf.rolling(10).mean().to_numpy()
ma20 = Cf.rolling(20).mean().to_numpy()
ma21 = Cf.rolling(21).mean().to_numpy()
ma60 = Cf.rolling(60).mean().to_numpy()
ret20 = (Cf / Cf.shift(20) - 1).to_numpy()
ret60 = (Cf / Cf.shift(60) - 1).to_numpy()
ret5 = (Cf / Cf.shift(5) - 1).to_numpy()
hi250 = pd.DataFrame(H).rolling(250).max().to_numpy()
lo250 = pd.DataFrame(L).rolling(250).min().to_numpy()
pos250 = (Cf.to_numpy() - lo250) / (hi250 - lo250)
Vdf = pd.DataFrame(V)
vmax20 = Vdf.rolling(20).max().shift(1).to_numpy()          # 前 20 日最大量
vmax250 = Vdf.rolling(250).max().shift(1).to_numpy()
vavg5 = Vdf.rolling(5).mean().shift(1).to_numpy()
vavg20 = Vdf.rolling(20).mean().shift(1).to_numpy()
amt20 = pd.DataFrame(AMT).rolling(20).mean().to_numpy()
touch = traded & (H / np.vstack([np.full((1, N), np.nan), Cf.to_numpy()[:-1]]) - 1 >= limit - 0.003)
lu = traded & (R >= limit - 0.003)
e12 = Cf.ewm(span=12, adjust=False).mean()
e26 = Cf.ewm(span=26, adjust=False).mean()
dif = (e12 - e26).to_numpy()
dea = (e12 - e26).ewm(span=9, adjust=False).mean().to_numpy()

lr = np.log(np.clip(1 + np.nan_to_num(R), 0.3, 2.0))
mkt = np.nanmean(np.where(traded, lr, np.nan), axis=1)
xcs = np.cumsum(np.where(traded, lr, 0.0) - mkt[:, None], axis=0)
Cf_np = Cf.to_numpy()
with np.errstate(invalid="ignore"):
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
dn_sh = np.minimum(O, C) - L
rng = H - L
body = np.abs(C - O)
yin = C < O
yang = C > O
with np.errstate(invalid="ignore", divide="ignore"):
    up_ratio = up_sh / rng
    up_px = up_sh / Cf_np
    body_px = body / Cf_np
    lb = V / vavg5                                   # 量比（当日量 / 前 5 日均量）
    douyin = (body_px <= 0.01)                        # 十字星/近似十字

high30 = ret60 >= 0.30
high50 = ret60 >= 0.50
high20 = ret20 >= 0.20
high40 = ret60 >= 0.40
above60 = Cf_np > ma60

S = {}
S["高位巨量阴（阿楠）"] = high30 & (V >= vmax20) & ((yin & (up_ratio >= 0.4)) | douyin)
S["高位长上影·天量（避雷针/长箭射天）"] = high30 & (up_px >= 0.03) & (V >= vmax20)
S["长箭射天（涨幅40%+/天量长上影）"] = high40 & (up_px >= 0.03) & (V >= vmax20)
S["高开低走大阴·天量（五种顶部②）"] = high30 & (O > np.vstack([np.full((1, N), np.nan), Cf_np[:-1]]) * 1.005) & yin & \
    ((O - C) / Cf_np >= 0.03) & (V >= vmax20)
S["天量见天价（涨50%+历史天量+换手30%+）"] = high20 & (ret20 >= 0.50) & (V >= vmax250) & (TO >= 30)
S["死亡换手率>70%"] = TO >= 70
S["高位换手>25%收阴"] = high30 & (TO >= 25) & yin
S["换手>30%放量滞涨"] = (TO >= 30) & (R < 0.05) & (V >= 1.5 * vavg20)
S["量比5-10·高位"] = high30 & (lb >= 5) & (lb < 10)
S["量比>10·放量滞涨"] = (lb > 10) & (R < 0.05)
prev2young = np.zeros((T, N), dtype=bool)
prev2young[2:] = yang[1:-1] & yang[:-2]
# 一阴包多阳：前 2 日为阳线，今日开盘 >= 前 2 日收盘最高，收盘 <= 前 2 日开盘最低
prev_c_max = np.full((T, N), np.nan, dtype=np.float32)
prev_c_max[1:] = np.maximum(Cf_np[:-1], np.vstack([np.full((1, N), np.nan), Cf_np[:-2]]))
prev_o_min = np.full((T, N), np.nan, dtype=np.float32)
prev_o_min[1:] = np.minimum(O[:-1], np.vstack([np.full((1, N), np.nan), O[:-2]]))
S["一阴包多阳"] = high30 & yin & prev2young & (O >= prev_c_max) & (C <= prev_o_min)
S["断头铡刀（跌5%破三线）"] = (R <= -0.05) & (C < ma5) & (C < ma10) & (C < ma20) & (np.vstack([np.full((1, N), np.nan), Cf_np[:-1]]) >= np.vstack([np.full((1, N), np.nan), np.maximum(np.maximum(ma5, ma10), ma20)[:-1]]))
cross510 = (ma5 < ma10) & (np.vstack([np.ones((1, N)) * np.nan, ma5[:-1]]) >= np.vstack([np.ones((1, N)) * np.nan, ma10[:-1]]))
dead = (dif < dea) & (np.vstack([np.ones((1, N)) * np.nan, dif[:-1]]) >= np.vstack([np.ones((1, N)) * np.nan, dea[:-1]]))
S["上下同死叉"] = cross510 & dead & (dif > 0) & (ret60 >= 0.10)
S["高位炸板（触板未封+2倍量）"] = high30 & touch & ~lu & (V >= 2 * vavg20)
S["高位涨停·2倍量"] = high30 & lu & (V >= 2 * vavg20)
S["有效跌破MA60"] = high30 & (C < ma60) & (np.vstack([np.full((1, N), np.nan), Cf_np[:-1]]) >= np.vstack([np.full((1, N), np.nan), ma60[:-1]])) & (C / ma60 - 1 <= -0.03)
S["死亡墓碑（两日大阴）"] = high30 & yin & (R <= -0.02) & (np.vstack([np.full((1, N), np.nan), yin[:-1]]).astype(bool)) & \
    (np.vstack([np.full((1, N), np.nan), R[:-1]]) <= -0.04) & (O >= np.vstack([np.full((1, N), np.nan), Cf_np[:-1]]) * 0.995)
# 21日均线变盘点：前高（t-60..t-10 的最高）与上升的 MA21 相交，且在上升趋势里
peak = pd.DataFrame(H).rolling(51).max().shift(10).to_numpy()
S["21日均线变盘点"] = (ma21 >= peak) & (np.vstack([np.full((1, N), np.nan), ma21[:-1]]) < peak) & above60

COLS = ["n", "stocks", "d1%", "d5%", "d20%", "d60%", "neg20%", "dd10%", "dd20%", "next_open%", "up20%"]

rows = []


def stats(name, mask, uni=U):
    m = mask & uni
    m = cluster(m)
    n = int(m.sum())
    if n < 20:
        rows.append([name, n] + [np.nan] * 10)
        return
    a = lambda arr: float(np.nanmean(arr[m]))
    rows.append([name, n, int(pd.Series(np.where(m)[1]).nunique()),
                 a(fx[1]) * 100, a(fx[5]) * 100, a(fx[20]) * 100, a(fx[60]) * 100,
                 float(np.nanmean(fx[20][m] < 0)) * 100, float(np.nanmean(fmin20[m] <= -0.10)) * 100,
                 float(np.nanmean(fmin20[m] <= -0.20)) * 100, a(next_open) * 100, a(fmax20) * 100])


def cluster(m):
    """同一只股票 20 个交易日内只保留第一个信号。"""
    out = np.zeros_like(m)
    cols = np.flatnonzero(m.any(0))
    for j in cols:
        idx = np.flatnonzero(m[:, j])
        last = -100
        for i in idx:
            if i - last >= 20:
                out[i, j] = True
                last = i
    return out


stats("对照：全部 U 日", np.ones((T, N), dtype=bool))
stats("对照：高位闸门 ret60≥30%", high30)
stats("对照：高位闸门 ret60≥50%", high50)
for k, v in S.items():
    stats(k, v)
out = pd.DataFrame(rows, columns=["signal"] + COLS)
print(out.round(2).to_string(index=False))

print("\n## 未设高位闸门的信号 vs 上升趋势对照")
rows2 = []
up_trend = above60 & (ret60 >= 0.10)
def st2(name, m):
    m = cluster(m & U)
    n = int(m.sum())
    if n < 20: return
    rows2.append([name, n, np.nanmean(fx[20][m]) * 100, np.nanmean(fx[60][m]) * 100,
                  np.nanmean(fmax20[m]) * 100, np.nanmean(fmin20[m] <= -0.2) * 100])
st2("对照：上升趋势(C>MA60 且 ret60≥10%)", up_trend)
for k in ("断头铡刀（跌5%破三线）", "上下同死叉", "21日均线变盘点", "死亡换手率>70%", "换手>30%放量滞涨", "量比>10·放量滞涨"):
    st2(k, S[k])
st2("对照：全部 U 日", np.ones((T, N), dtype=bool))
print(pd.DataFrame(rows2, columns=["signal", "n", "d20%", "d60%", "up20%", "dd20%"]).round(2).to_string(index=False))
