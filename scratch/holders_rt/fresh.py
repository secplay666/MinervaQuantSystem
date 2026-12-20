"""Does a fresher 90-day 股东户数 change (from the between-quarter counts) beat the quarterly one we use?

At each month end t (last session of the month):
  A = the current factor: latest quarter-end count known at t vs the quarter end before it (stale after 240 days);
  B = log(latest count known at t / the count about 90 days before it), any count date, non-approximate,
      only when the latest count date is within 30 days of t ("fresh"), the reference 60-120 days earlier and
      published no later than the latest one.
Compared on the same stocks (those with a fresh B), rank IC against the next 60 sessions' excess return.
B_resid = B after a monthly cross-sectional regression on the last 60 sessions' excess return, abnormal
turnover and volatility (the part price and volume can't see).  Rules fixed before running.
"""
import duckdb
import numpy as np
import pandas as pd

con = duckdb.connect("data/market.duckdb", read_only=True)
START = "2018-01-01"
bars = con.execute(f"""select symbol, trade_date, pct_change, turnover_rate_pct from daily_bars
where trade_date >= DATE '{START}' and pct_change is not null""").fetchdf()
bars["lr"] = np.log1p(bars["pct_change"].clip(-25, 25) / 100.0)
lr = bars.pivot(index="trade_date", columns="symbol", values="lr").sort_index()
to = bars.pivot(index="trade_date", columns="symbol", values="turnover_rate_pct").reindex_like(lr)
del bars
dates = lr.index.values.astype("datetime64[D]")
symbols = list(lr.columns)
syms = {s: j for j, s in enumerate(symbols)}
x = lr.sub(lr.mean(axis=1), axis=0)
cs_x = x.fillna(0).cumsum().to_numpy()
LR, TO = lr.to_numpy(), to.to_numpy()

c = con.execute(f"""select symbol, end_date, notice_date, holders, approximate from shareholder_counts
where holders > 0 and end_date >= DATE '{START}' - INTERVAL 400 DAY""").fetchdf()
c = c[c["symbol"].isin(syms)].copy()
c["end_date"] = pd.to_datetime(c["end_date"]).astype("datetime64[ns]")
c["notice_date"] = pd.to_datetime(c["notice_date"]).astype("datetime64[ns]")
c["eff"] = np.searchsorted(dates, c["notice_date"].values.astype("datetime64[D]"), side="right")
c = c.sort_values(["symbol", "end_date"]).reset_index(drop=True)

# A: quarter-end change
qa = c[c["end_date"].dt.is_quarter_end].copy()
qa["prev_q"] = qa["end_date"] - pd.offsets.QuarterEnd(1)
qa = qa.merge(qa[["symbol", "end_date", "holders"]].rename(columns={"end_date": "prev_q", "holders": "h0"}),
              on=["symbol", "prev_q"], how="left")
qa["A"] = np.log(qa["holders"] / qa["h0"])
qa = qa.dropna(subset=["A"])

# B: 90-day change from any counts
cb = c[~c["approximate"].astype(bool)].copy()
cb["target"] = (cb["end_date"] - pd.Timedelta(days=90)).astype("datetime64[ns]")
ref = cb[["symbol", "end_date", "notice_date", "holders"]].rename(
    columns={"end_date": "ref_end", "notice_date": "ref_notice", "holders": "h0"})
cb = pd.merge_asof(cb.sort_values("target"), ref.sort_values("ref_end"), left_on="target", right_on="ref_end",
                   by="symbol", direction="nearest", tolerance=pd.Timedelta(days=30))
gap = (cb["end_date"] - cb["ref_end"]).dt.days
cb = cb[gap.between(60, 120) & (cb["ref_notice"] <= cb["notice_date"])].copy()
cb["B"] = np.log(cb["holders"] / cb["h0"])

month_end = np.array([i for i in range(len(dates) - 1)
                      if pd.Timestamp(dates[i]).month != pd.Timestamp(dates[i + 1]).month])
month_end = month_end[(month_end >= 130) & (month_end + 60 < len(dates)) & (dates[month_end] >= np.datetime64("2019-06-01"))]


def latest_known(frame, col, t):
    f = frame[frame["eff"] <= t].sort_values(["symbol", "eff", "end_date"])
    return f.groupby("symbol").tail(1).set_index("symbol")


rows = []
for t in month_end:
    day = pd.Timestamp(dates[t])
    a = latest_known(qa, "A", t)
    a = a[(day - a["end_date"]).dt.days <= 240]["A"]
    b = latest_known(cb, "B", t)
    b_fresh = b[(day - b["end_date"]).dt.days <= 30]
    j = np.array([syms[s] for s in symbols])
    fwd = pd.Series(cs_x[t + 60] - cs_x[t], index=symbols)
    x60 = pd.Series(cs_x[t] - cs_x[t - 60], index=symbols)
    to60 = np.nanmean(TO[t - 59:t + 1], axis=0)
    to_base = np.nanmean(TO[t - 179:t - 59], axis=0)
    abto = pd.Series(np.log((to60 + 1e-3) / (to_base + 1e-3)), index=symbols)
    vol = pd.Series(np.nanstd(LR[t - 59:t + 1], axis=0), index=symbols)
    df = pd.DataFrame({"A": a, "fwd": fwd, "x60": x60, "abto": abto, "vol": vol})
    df["B"] = b_fresh["B"]
    df["B_age"] = (day - b_fresh["end_date"]).dt.days
    df["A_age"] = (day - latest_known(qa, "A", t)["end_date"]).dt.days
    df["t"] = day
    rows.append(df.dropna(subset=["fwd", "x60", "abto", "vol"]))
panel = pd.concat(rows).rename_axis("symbol").reset_index()


def resid(m, col):
    k = m[[col, "x60", "abto", "vol"]].dropna()
    if len(k) < 50:
        return pd.Series(np.nan, index=m.index)
    A = np.column_stack([np.ones(len(k)), k[["x60", "abto", "vol"]].to_numpy()])
    beta, *_ = np.linalg.lstsq(A, k[col].to_numpy(), rcond=None)
    return pd.Series(k[col].to_numpy() - A @ beta, index=k.index)


def ic(d, col):
    s = d.groupby("t").apply(lambda m: m[col].corr(m["fwd"], method="spearman")
                             if m[col].notna().sum() >= 50 else np.nan, include_groups=False).dropna()
    return f"{s.mean():+.3f} (t {s.mean() / s.std() * np.sqrt(len(s)):+.1f}, {len(s)} months, " \
           f"{(s < 0).mean():.0%} months negative)"


both = panel.dropna(subset=["A", "B"]).copy()
both["A_resid"] = both.groupby("t", group_keys=False).apply(lambda m: resid(m, "A"), include_groups=False)
both["B_resid"] = both.groupby("t", group_keys=False).apply(lambda m: resid(m, "B"), include_groups=False)
allA = panel.dropna(subset=["A"])
print(f"month ends {len(month_end)}: {pd.Timestamp(dates[month_end[0]]).date()} .. {pd.Timestamp(dates[month_end[-1]]).date()}")
print(f"all stocks with A: {allA.groupby('t').size().median():.0f} per month; IC A {ic(allA, 'A')}")
print(f"stocks with a fresh B: {both.groupby('t').size().median():.0f} per month; "
      f"median age of the data: A {both['A_age'].median():.0f} d, B {both['B_age'].median():.0f} d; "
      f"corr(A, B) {both['A'].corr(both['B'], method='spearman'):.2f}")
for col in ("A", "B", "A_resid", "B_resid", "x60"):
    print(f"  same stocks, IC {col:8s} {ic(both, col)}")
for half, d in (("2019-06..2022-12", both[both["t"] < "2023-01-01"]), ("2023-01..", both[both["t"] >= "2023-01-01"])):
    print(f"  {half}: A {ic(d, 'A')}; B {ic(d, 'B')}")
both["qB"] = both.groupby("t")["B"].transform(lambda s: pd.qcut(s.rank(method="first"), 5, labels=False))
both["qA"] = both.groupby("t")["A"].transform(lambda s: pd.qcut(s.rank(method="first"), 5, labels=False))
print("next 60d excess % by quintile (0 = most decrease)  A:",
      both.groupby("qA")["fwd"].mean().mul(100).round(2).to_dict())
print("                                                  B:",
      both.groupby("qB")["fwd"].mean().mul(100).round(2).to_dict())
print("all stocks' mean next 60d excess %:", round(panel["fwd"].mean() * 100, 2),
      "; these stocks':", round(both["fwd"].mean() * 100, 2))
