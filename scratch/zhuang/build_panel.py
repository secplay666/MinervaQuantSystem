"""Low-base violent rallies (庄股式低位暴力拉升): build the weekly panel of low-consolidation stocks.

Universe at each sample session t (every 5th session from 2016):
  * A shares on SSE/SZSE (no BSE), listed for 300+ sessions, traded at t and on 57+ of the last 60 sessions;
  * 低位横盘: the last 60 closes span at most 30% (max/min - 1 <= 0.30) and the close sits in the lower 40% of
    the 250-session range (back-adjusted prices).
Label: pump = the highest close of the next 25 sessions is at least +60% above the close at t, with the stock
traded on 23+ of those sessions (a rally through a long suspension is a restructuring, not a pump).
Features: only what is known at the close of t (shareholder counts from the first session after the notice).
Rules fixed before running.  Writes ~/L1/research/zhuang/panel.parquet.
"""
import os

import duckdb
import numpy as np
import pandas as pd

OUT = os.path.expanduser("~/L1/research/zhuang")
os.makedirs(OUT, exist_ok=True)
con = duckdb.connect("data/market.duckdb", read_only=True)
LOAD_FROM = "2014-10-01"
SAMPLE_FROM = np.datetime64("2016-01-04")
FWD, PUMP = 25, 0.60

long = con.execute(f"""
select symbol, trade_date, close, pct_change, turnover_rate_pct, turnover_cny, hfq_close, hfq_high, hfq_low
from daily_bars_adjusted
where trade_date >= DATE '{LOAD_FROM}' and hfq_close > 0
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


C, H, L = mat("hfq_close"), mat("hfq_high"), mat("hfq_low")
P, R, TO, AMT = mat("close"), mat("pct_change", 0.01), mat("turnover_rate_pct"), mat("turnover_cny")
del long
traded = ~np.isnan(C)
first = np.where(traded.any(0), traded.argmax(0), T)
print(f"{T} sessions {dates[0]}..{dates[-1]}, {N} symbols")

# ST status and price limits
st = np.zeros((T, N), dtype=bool)
rw = con.execute("select symbol, start_date, end_date from risk_warning_intervals").fetchdf()
col_of = {s: j for j, s in enumerate(symbols)}
for s, a, b in rw.itertuples(index=False):
    if s in col_of:
        i0 = np.searchsorted(dates, np.datetime64(pd.Timestamp(a).date()))
        i1 = T if pd.isna(b) else np.searchsorted(dates, np.datetime64(pd.Timestamp(b).date()))
        st[i0:i1, col_of[s]] = True
star = np.char.startswith(symbols.astype(str), "688")
chinext = np.char.startswith(symbols.astype(str), "30")
limit = np.full((T, N), 0.10, dtype=np.float32)
limit[:, star] = 0.20
limit[np.ix_(dates >= np.datetime64("2020-08-24"), chinext)] = 0.20
limit = np.where(st, 0.05, limit)
limit_up = (R >= limit - 0.003) & traded

# equal-weight market (log) for excess returns
lr = np.log(np.clip(1 + np.nan_to_num(R), 0.5, 1.5))
mkt = np.nanmean(np.where(traded, lr, np.nan), axis=1)
cs_mkt = np.cumsum(mkt)

names = con.execute("select symbol, name, board from security_master").fetchdf().drop_duplicates("symbol") \
    .set_index("symbol")

samples = [t for t in range(260, T, 5) if dates[t] >= SAMPLE_FROM]
if samples[-1] != T - 1:
    samples.append(T - 1)  # the latest session: features only, for the current candidates
rows = []
with np.errstate(all="ignore"):
    for t in samples:
        w60, w250 = slice(t - 59, t + 1), slice(t - 249, t + 1)
        c = C[t]
        ok = traded[t] & (first <= t - 300) & (traded[w60].sum(0) >= 57) & (traded[w250].sum(0) >= 230)
        c60, c250 = C[w60], C[w250]
        range60 = np.nanmax(c60, 0) / np.nanmin(c60, 0) - 1
        lo250, hi250 = np.nanmin(c250, 0), np.nanmax(c250, 0)
        pos250 = (c - lo250) / (hi250 - lo250)
        base = ok & (range60 <= 0.30) & (pos250 <= 0.40)
        j = np.flatnonzero(base)
        if not len(j):
            continue
        f = {"t": t, "date": dates[t], "j": j, "symbol": symbols[j], "range60": range60[j], "pos250": pos250[j]}
        to60, to250 = np.nanmean(TO[w60][:, j], 0), np.nanmean(TO[w250][:, j], 0)
        f["to60"] = to60
        f["to_ratio"] = np.log((to60 + 1e-3) / (to250 + 1e-3))
        f["to10_ratio"] = np.log((np.nanmean(TO[t - 9:t + 1][:, j], 0) + 1e-3) / (to60 + 1e-3))
        r60, r250 = R[w60][:, j], R[w250][:, j]
        vol60 = np.nanstd(r60, 0)
        f["vol60"] = vol60
        f["vol_ratio"] = np.log(vol60 / np.nanstd(r250, 0))
        f["ret20"] = c[j] / C[t - 20, j] - 1
        f["ret60"] = c[j] / C[t - 60, j] - 1
        f["ret250"] = c[j] / C[t - 250, j] - 1
        f["xret250"] = np.log(c[j] / C[t - 250, j]) - (cs_mkt[t] - cs_mkt[t - 250])
        f["higher_lows"] = np.nanmin(C[t - 19:t + 1][:, j], 0) / np.nanmin(C[t - 59:t - 39][:, j], 0) - 1
        tw = TO[w60][:, j]
        f["up_vol_share"] = np.nansum(np.where(r60 > 0, tw, 0), 0) / np.nansum(tw, 0)
        hh, ll, cc = H[w60][:, j], L[w60][:, j], C[w60][:, j]
        clv = np.where(hh > ll, (2 * cc - hh - ll) / (hh - ll), 0)
        f["clv60"] = np.nanmean(clv, 0)
        f["up_days60"] = np.nanmean(np.where(np.isnan(r60), np.nan, (r60 > 0).astype(float)), 0)
        f["n_limitup60"] = limit_up[w60][:, j].sum(0)
        f["n_limitup250"] = limit_up[w250][:, j].sum(0)
        f["spike60"] = np.nanmax(tw, 0) / np.nanmedian(tw, 0)
        cap = AMT[t - 4:t + 1][:, j] / (TO[t - 4:t + 1][:, j] / 100)
        f["float_cap"] = np.nanmedian(cap, 0)
        f["price"] = P[t, j]
        f["st"] = st[t, j]
        f["star_chinext"] = star[j] | chinext[j]
        f["mret60"] = np.full(len(j), cs_mkt[t] - cs_mkt[t - 60])
        if t + FWD < T:
            fwd = C[t + 1:t + FWD + 1][:, j]
            fmax = np.nanmax(fwd, 0) / c[j] - 1
            f["fmax"] = fmax
            f["fmin"] = np.nanmin(fwd, 0) / c[j] - 1
            f["fwd_traded"] = traded[t + 1:t + FWD + 1][:, j].sum(0)
            f["pump"] = (fmax >= PUMP) & (f["fwd_traded"] >= 23)
            f["fx25"] = np.log(C[t + FWD, j] / c[j]) - (cs_mkt[t + FWD] - cs_mkt[t])
            if t + 60 < T:
                f["fx60"] = np.log(C[t + 60, j] / c[j]) - (cs_mkt[t + 60] - cs_mkt[t])
        rows.append(pd.DataFrame(f))
panel = pd.concat(rows, ignore_index=True)
panel["date"] = pd.to_datetime(panel["date"]).astype("datetime64[ns]")
print(f"panel {len(panel)} rows, {panel['date'].nunique()} sample dates, median {panel.groupby('t').size().median():.0f}"
      f" stocks per date")

# ---- point-in-time company data (known from the first session after the notice date)
def eff_of(notice):
    return np.searchsorted(dates, pd.to_datetime(notice).values.astype("datetime64[D]"), side="right")


hc = con.execute("""select symbol, end_date, notice_date, holders, approximate, top10_free_pct
from shareholder_counts where holders > 0""").fetchdf()
hc["end_date"] = pd.to_datetime(hc["end_date"]).astype("datetime64[ns]")
hc["notice_date"] = pd.to_datetime(hc["notice_date"]).astype("datetime64[ns]")
hc["eff"] = eff_of(hc["notice_date"])
hc = hc.sort_values(["symbol", "end_date"])
q = hc[hc["end_date"].dt.is_quarter_end].copy()
q["prev_q"] = (q["end_date"] - pd.offsets.QuarterEnd(1)).astype("datetime64[ns]")
q = q.merge(q[["symbol", "end_date", "holders", "top10_free_pct"]].rename(
    columns={"end_date": "prev_q", "holders": "h0", "top10_free_pct": "t0"}), on=["symbol", "prev_q"], how="left")
q["holders_q"] = np.log(q["holders"] / q["h0"])
q["top10_free"] = q["top10_free_pct"]
q["top10_free_chg"] = q["top10_free_pct"] - q["t0"]
q = q.rename(columns={"end_date": "q_end", "holders": "holders_level"})
b = hc[~hc["approximate"].astype(bool)].copy()
b["target"] = (b["end_date"] - pd.Timedelta(days=90)).astype("datetime64[ns]")
ref = b[["symbol", "end_date", "notice_date", "holders"]].rename(
    columns={"end_date": "ref_end", "notice_date": "ref_notice", "holders": "h0"})
b = pd.merge_asof(b.sort_values("target"), ref.sort_values("ref_end"), left_on="target", right_on="ref_end",
                  by="symbol", direction="nearest", tolerance=pd.Timedelta(days=30))
gap = (b["end_date"] - b["ref_end"]).dt.days
b = b[gap.between(60, 120) & (b["ref_notice"] <= b["notice_date"])].copy()
b["holders_fresh"] = np.log(b["holders"] / b["h0"])
b = b.rename(columns={"end_date": "fresh_end"})


def asof(panel, ev, cols):
    ev = ev.dropna(subset=["eff"]).sort_values("eff")[["symbol", "eff"] + cols]
    ev["eff"] = ev["eff"].astype(np.int64)
    out = pd.merge_asof(panel.sort_values("t").assign(t=panel["t"].astype(np.int64)), ev, left_on="t",
                        right_on="eff", by="symbol", direction="backward")
    return out.drop(columns=["eff"])


panel = asof(panel, q, ["q_end", "holders_q", "holders_level", "top10_free", "top10_free_chg"])
stale = (panel["date"] - panel["q_end"]).dt.days > 240
panel.loc[stale, ["holders_q", "top10_free", "top10_free_chg", "holders_level"]] = np.nan
panel = asof(panel, b, ["fresh_end", "holders_fresh"])
panel.loc[(panel["date"] - panel["fresh_end"]).dt.days > 30, "holders_fresh"] = np.nan
panel["cap_per_holder"] = panel["float_cap"] / panel["holders_level"]

# insider increases / reductions and buybacks announced in the last 120 sessions
for name, sql in (("insider_sell", "select symbol, notice_date from holder_changes where direction = '减持'"),
                  ("insider_buy", "select symbol, notice_date from holder_changes where direction = '增持'"),
                  ("buyback", "select symbol, notice_date from buybacks")):
    ev = con.execute(sql).fetchdf().dropna()
    ev["eff"] = eff_of(ev["notice_date"])
    ev = ev[["symbol", "eff"]].drop_duplicates()
    ev["last_" + name] = ev["eff"]
    panel = asof(panel, ev, ["last_" + name])
    panel[name] = (panel["t"] - panel["last_" + name]).between(0, 120)
    panel = panel.drop(columns=["last_" + name])

panel["name"] = panel["symbol"].map(names["name"])
panel = panel.sort_values(["t", "symbol"]).reset_index(drop=True)
panel.to_parquet(f"{OUT}/panel.parquet")
print("saved", f"{OUT}/panel.parquet", panel.shape)
print("coverage:", {c: f"{panel[c].notna().mean():.0%}" for c in ("holders_q", "holders_fresh", "top10_free_chg")})
