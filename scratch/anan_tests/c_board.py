"""C 组：打板、连板过滤（2026-12-20）。

样本、超额、去重规则同 B 组。涨停日收盘价买入，看次日是否继续涨停、次日开盘溢价、之后 1/5/20/60 天超额。
另有市场级别的"短线情绪五指标"：逐日构造，按分位看对次日一进二成功率和打板次日收益的预测力。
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
limit_px = Cprev * (1 + limit)
touch = traded & (H >= limit_px * (1 - 0.003))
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
# 市场情绪只看前面有足够样本的日子
Ustats = U.copy()

up_sh = H - np.maximum(O, C)
rng = H - L
body = np.abs(C - O)
body_px = body / Cf_np
yin = C < O
yang = C > O


def sh(A, k):
    out = np.empty_like(A)
    out[:k] = np.nan if A.dtype.kind == "f" else False
    out[k:] = A[:-k]
    return out


def fw(A, k):
    out = np.full_like(A, np.nan if A.dtype.kind == "f" else False)
    out[:T - k] = A[k:]
    return out


fb = lu & ~sh(lu, 1)                       # 首板
next_lu = np.zeros((T, N), dtype=bool)
next_lu[:-1] = lu[1:]
next_R = np.full((T, N), np.nan, dtype=np.float32)
next_R[:-1] = R[1:]

bc = np.zeros((T, N), dtype=np.float32)     # 连板数（今天收盘时的连板高度）
for t in range(1, T):
    bc[t] = np.where(lu[t], bc[t - 1] + 1, 0)
bc_sh1 = sh(bc, 1)                          # 昨天收盘时的连板数

S = {}
# ── 1. 首板次日连板三条件（BV1WEni6bEiu / BV1VrW16LEQg）──
S["首板·基准"] = fb
S["首板·开盘不高于前收"] = fb & (O <= Cprev * 1.001)
S["首板·上影≥实体一半（剔除一字板）"] = fb & (body > 0) & (up_sh >= 0.5 * body)
S["首板·一字板（开=收=最高=最低，买不到）"] = fb & (body <= 0) & (rng <= 0) & (O == C) & (H == L)
# 一进二模型（BV1WEni6bEiu 转写）：前一天"放量长上影阳线"，今天涨停且开盘不高于昨天收盘，
# 昨天的最高价至少覆盖今天涨停实体的一半（"上影线长度到涨停板的 1/2 位"），两根 K 在均线上方、均线多头。
long_sh = yang & (body > 0) & (up_sh >= 0.5 * body) & (V >= 1.5 * vavg20)
cover = sh(H, 1) >= (O + C) / 2
in_ma = (C > ma20) & (sh(C, 1) > sh(ma20, 1)) & (ma5 > ma10) & (ma10 > ma20)
S["一进二·首板 + 昨放量长上影阳"] = fb & sh(long_sh, 1)
S["一进二·首板 + 昨上影覆盖今日涨停实体一半"] = fb & cover
S["一进二·首板 + 今日开盘≤昨收"] = fb & (O <= sh(C, 1) * 1.001)
S["一进二模型·基础版（长上影放量阳 + 不高开 + 上影覆盖半板）"] = fb & sh(long_sh, 1) & cover & (O <= sh(C, 1) * 1.001)
S["一进二模型·完整版（再要求两K在均线上、均线多头）"] = fb & sh(long_sh, 1) & cover & (O <= sh(C, 1) * 1.001) & in_ma
# 一进二的实际买点是"第一天长上影、第二天首板、第三天去打二板"：以二板当天收盘为入场
model_b = fb & sh(long_sh, 1) & cover & (O <= sh(C, 1) * 1.001)
S["一进二·打板买入（昨日首板符合模型基础版，今日二板收盘买）"] = lu & sh(model_b, 1)
S["一进二·打板买入（昨日首板符合模型完整版）"] = lu & sh(model_b & in_ma, 1)
S["首板·封板坚决（最低价不破开盘、无炸板）"] = fb & (L >= O * 0.995)

# ── 2. 低调首板：缩量首板 / 放量首板 ──
S["首板·缩量（量≤0.8倍20日均量）"] = fb & (V <= 0.8 * vavg20)
S["首板·放量（量≥1.5倍20日均量）"] = fb & (V >= 1.5 * vavg20)
S["首板·总量比前一天缩（V≤前日V）"] = fb & (V <= sh(V, 1))

# ── 3. 涨停量能三段论：按板数和量能分档 ──
for b, lab in ((1, "1板"), (2, "2板"), (3, "3板")):
    S[f"{lab}·缩量（V<20日均量）"] = lu & (bc == b) & (V < vavg20)
    S[f"{lab}·平量（1–2倍）"] = lu & (bc == b) & (V >= vavg20) & (V < 2 * vavg20)
    S[f"{lab}·放量（≥2倍）"] = lu & (bc == b) & (V >= 2 * vavg20)
S["4板及以上·缩量"] = lu & (bc >= 4) & (V < vavg20)
S["4板及以上·放量"] = lu & (bc >= 4) & (V >= 2 * vavg20)
S["5板及以上·缩量"] = lu & (bc >= 5) & (V < vavg20)
S["5板及以上·放量"] = lu & (bc >= 5) & (V >= 2 * vavg20)

# ── 4. 三天两板：三天内两个涨停、中间一天调整，打第二个板 ──
tl = lu & sh(lu, 2) & ~sh(lu, 1)
S["三天两板·打第二个板"] = tl
S["三天两板·第二个板且放量≥2倍"] = tl & (V >= 2 * vavg20)

# ── 5. 涨停后假阴真阳反包 / 小阳推大阳 ──
fy = (C < O) & (C > Cprev)                 # 假阴真阳
idx = np.arange(T)[:, None] + np.zeros((1, N), dtype=np.int64)
li_full = pd.DataFrame(np.where(lu, idx, np.nan)).ffill().to_numpy()
li = np.vstack([np.full((1, N), np.nan), li_full[:-1]])
ago = np.where(np.isnan(li), 999, idx - li).astype(np.int32)
S["涨停后假阴真阳·两日内反包（收>假阴开盘）"] = (ago >= 2) & (ago <= 3) & sh(fy, 1) & yang & (C > sh(O, 1))
S["涨停后假阴真阳·两日内反包（收>昨收）"] = (ago >= 2) & (ago <= 3) & sh(fy, 1) & (C > sh(C, 1))
small_yang = yang & (R > 0) & (R <= 0.03)
S["涨停后连续3小阳·第3天买"] = (ago == 4) & sh(small_yang, 1) & sh(small_yang, 2) & sh(small_yang, 3)
S["涨停后连续2小阳·第2天买"] = (ago == 3) & sh(small_yang, 1) & sh(small_yang, 2)

# ── 6. 龙头首阴：连板≥3 后的第一根阴线 ──
first_yin = (bc_sh1 >= 3) & yin & ~lu
S["连板≥3·首阴且缩量（V<前日V）"] = first_yin & (V < sh(V, 1)) & (C < Cprev)
S["连板≥3·首阴且放量（V≥前日V）"] = first_yin & (V >= sh(V, 1)) & (C < Cprev)
S["连板≥3·首阴·假阴真阳"] = first_yin & fy

# ── 7. 超跌首板启动板：从250日高点回撤 ──
dd250 = Cf_np / hi250 - 1
S["首板·回撤≥50%"] = fb & (dd250 <= -0.5)
S["首板·回撤≥60%"] = fb & (dd250 <= -0.6)
S["首板·回撤<30%"] = fb & (dd250 > -0.3)

# ── 8. 断板次日缩量40%再反包 / 断板急跌抄底 ──
lu2 = sh(lu, 2)
brk_shrink = sh(~lu, 1) & lu2 & (sh(V, 1) <= 0.6 * sh(V, 2))
S["涨停·断板次日缩量≥40%·今日反包涨停"] = lu & brk_shrink
S["涨停·断板次日（未反包）"] = ~lu & sh(lu, 1) & (V <= 0.6 * sh(V, 1))
# 4连板以上断板后，从最后涨停日收盘回撤≥30%后的第一根阳线
peak_lu = np.where(lu, Cf_np, np.nan)
peak_lu = pd.DataFrame(peak_lu).ffill().to_numpy()
had4 = pd.DataFrame(np.where(lu & (bc >= 4), idx, np.nan)).ffill().to_numpy()
had4 = np.vstack([np.full((1, N), np.nan), had4[:-1]])
had4_ago = idx - np.where(np.isnan(had4), -999, had4)
after4 = (had4 >= 0) & (had4_ago <= 40) & ~lu
dd_peak = Cf_np / peak_lu - 1
S["4板+断板后回撤≥30%·阳线"] = after4 & (dd_peak <= -0.3) & yang & (C > Cprev)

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


rows = []


def stats(name, mask, uni=U):
    m = cluster(mask & uni)
    n = int(m.sum())
    if n < 20:
        rows.append([name, n] + [np.nan] * (len(COLS) - 1))
        return
    a = lambda arr: float(np.nanmean(arr[m]))
    rows.append([name, n, int(pd.Series(np.where(m)[1]).nunique()), float(np.nanmean(next_lu[m])) * 100,
                 a(next_open) * 100, a(fx[1]) * 100, a(fx[5]) * 100, a(fx[20]) * 100, a(fx[60]) * 100,
                 float(np.nanmean(fx[20][m] < 0)) * 100, float(np.nanmean(fmin20[m] <= -0.10)) * 100,
                 float(np.nanmean(fmin20[m] <= -0.20)) * 100, a(fmax20) * 100])


stats("对照：全部 U 日", np.ones((T, N), dtype=bool))
stats("对照：全部涨停日（打板基准）", lu)
stats("对照：全部二板（今天涨停且昨天涨停）", lu & sh(lu, 1))
for k, v in S.items():
    stats(k, v)
out = pd.DataFrame(rows, columns=["signal"] + COLS)
print("===== C 组：涨停、连板过滤 =====")
print(out.round(2).to_string(index=False))

# ── 市场级：短线情绪五指标 ──
luU = lu & U
ldU = ld & U
day_lu = luU.sum(1).astype(float)
day_ld = ldU.sum(1).astype(float)
day_lb = (luU & sh(lu, 1)).sum(1).astype(float)
day_touch = (touch & U).sum(1).astype(float)
day_height = np.where(luU.any(1), np.nanmax(np.where(luU, bc, np.nan), axis=1), 0.0)
seal = day_lu / np.maximum(day_touch, 1)
# 昨日涨停今日平均涨幅（涨停溢价率）
prev_lu = np.vstack([np.zeros((1, N), dtype=bool), luU[:-1]])
npv = prev_lu.sum(1)
prem = np.where(npv > 0, np.nansum(np.where(prev_lu, R, 0), 1) / np.maximum(npv, 1), np.nan)
# 明日一进二成功率 = 今天首板中明天继续涨停的比例
nfb = (fb & U).sum(1)
nfb_succ = (fb & U & next_lu).sum(1)
yijiner = np.where(nfb > 0, nfb_succ / np.maximum(nfb, 1), np.nan)
# 今天打板（收盘买全部涨停）次日、5日超额
def basket(arr, mask):
    c = mask.sum(1)
    return np.where(c > 0, np.nansum(np.where(mask, arr, 0), 1) / np.maximum(c, 1), np.nan)

lu_d1 = basket(fx[1], luU)
lu_d5 = basket(fx[5], luU)
lu_open = basket(next_open, luU)

ind = pd.DataFrame({"date": dates, "lu": day_lu, "ld": day_ld, "lb": day_lb, "height": day_height,
                    "seal": seal, "prem": prem, "yijiner": yijiner, "lu_d1": lu_d1, "lu_d5": lu_d5,
                    "lu_open": lu_open})
ind = ind[(ind["date"] >= np.datetime64("2016-01-04"))]
ind = ind.iloc[:-61].reset_index(drop=True)

print("\n===== 市场情绪指标：按分位分组（2016 年以来，每日一个样本）=====")
names = {"lu": "涨停家数", "ld": "跌停家数", "lb": "连板家数", "height": "连板高度", "seal": "封板率",
         "prem": "昨日涨停今日溢价"}
qrows = []
for k, lab in names.items():
    x = ind[k].astype(float)
    q = pd.qcut(x.rank(method="first"), 5, labels=False)
    for b in range(5):
        sub = ind[q == b]
        qrows.append([lab, b + 1, int(len(sub)), round(sub[k].mean(), 3),
                      round(sub["yijiner"].mean() * 100, 2), round(sub["lu_d1"].mean() * 100, 2),
                      round(sub["lu_d5"].mean() * 100, 2), round(sub["lu_open"].mean() * 100, 2)])
qdf = pd.DataFrame(qrows, columns=["指标", "分位", "天数", "均值", "次日一进二%", "打板次日超额%", "打板5日超额%", "打板次日开盘%"])
print(qdf.to_string(index=False))
