"""Can price and volume nowcast the 股东户数 change, and does the predictable part carry the signal?

Pairs of consecutive counts of one company:
  * "10d": both between 5 and 35 days apart (the companies that disclose every ten days or so);
  * "qtr": consecutive quarter ends (every company).
y = log(holders / holders before).  Features over the same interval from daily bars only.
Then the rank IC of actual / fitted / residual y against the excess return of the next 60 sessions, starting at
the close of the first session after the notice date (ADR-004 timing).  Rules fixed before running.
"""
import duckdb
import numpy as np
import pandas as pd

con = duckdb.connect("data/market.duckdb", read_only=True)
START = "2018-06-01"

bars = con.execute(f"""
select symbol, trade_date, pct_change, turnover_rate_pct, turnover_cny
from daily_bars where trade_date >= DATE '{START}' and pct_change is not null""").fetchdf()
bars["lr"] = np.log1p(bars["pct_change"].clip(-25, 25) / 100.0)
lr = bars.pivot(index="trade_date", columns="symbol", values="lr").sort_index()
to = bars.pivot(index="trade_date", columns="symbol", values="turnover_rate_pct").reindex_like(lr)
amt = bars.pivot(index="trade_date", columns="symbol", values="turnover_cny").reindex_like(lr)
del bars
dates = lr.index.values.astype("datetime64[D]")
syms = {s: j for j, s in enumerate(lr.columns)}
traded = lr.notna()
mkt = lr.mean(axis=1)                                     # equal-weight market, log
x = lr.sub(mkt, axis=0)                                   # excess log return
cs_x = x.fillna(0).cumsum().to_numpy()
cs_r = lr.fillna(0).cumsum().to_numpy()
cs_to = to.fillna(0).cumsum().to_numpy()
cs_n = traded.cumsum().to_numpy()
up_to = (to.where(lr > 0).fillna(0)).cumsum().to_numpy()
fcap = (amt / (to / 100.0)).to_numpy()                    # float cap = amount / turnover rate
LR, TO = lr.to_numpy(), to.to_numpy()

counts = con.execute(f"""
select symbol, end_date, notice_date, holders, approximate from shareholder_counts
where holders > 0 and end_date >= DATE '{START}' order by symbol, end_date""").fetchdf()
counts = counts[counts["symbol"].isin(syms)]
counts["end_date"] = pd.to_datetime(counts["end_date"])
counts["notice_date"] = pd.to_datetime(counts["notice_date"])
g = counts.groupby("symbol")
for c in ("end_date", "holders", "approximate"):
    counts["prev_" + c] = g[c].shift()
counts = counts.dropna(subset=["prev_end_date"])
counts["gap"] = (counts["end_date"] - counts["prev_end_date"]).dt.days
qe = counts["end_date"].dt.is_quarter_end
counts["qe_pair"] = qe & counts["prev_end_date"].dt.is_quarter_end & counts["gap"].between(85, 95)
counts["mid_pair"] = counts["gap"].between(5, 35) & ~counts["approximate"].astype(bool) \
    & ~counts["prev_approximate"].astype(bool)


def idx(days):  # last session on or before each day
    return np.searchsorted(dates, days.values.astype("datetime64[D]"), side="right") - 1


def build(pairs):
    j = pairs["symbol"].map(syms).to_numpy()
    a, b = idx(pairs["prev_end_date"]), idx(pairs["end_date"])
    eff = np.searchsorted(dates, pairs["notice_date"].values.astype("datetime64[D]"), side="right")
    ok = (a >= 130) & (b > a) & (eff + 60 < len(dates))
    j, a, b, eff = j[ok], a[ok], b[ok], eff[ok]
    out = pairs[ok].copy()
    n = cs_n[b, j] - cs_n[a, j]
    out["n"] = n
    out["y"] = np.log(out["holders"] / out["prev_holders"])
    out["ret"] = cs_r[b, j] - cs_r[a, j]
    out["xret"] = cs_x[b, j] - cs_x[a, j]
    out["mret"] = out["ret"] - out["xret"]
    out["to"] = (cs_to[b, j] - cs_to[a, j]) / np.maximum(n, 1)
    base = (cs_to[a, j] - cs_to[a - 120, j]) / np.maximum(cs_n[a, j] - cs_n[a - 120, j], 1)
    out["abto"] = np.log((out["to"] + 1e-3) / (base + 1e-3))
    out["upshare"] = (up_to[b, j] - up_to[a, j]) / np.maximum(cs_to[b, j] - cs_to[a, j], 1e-9)
    out["pret60"] = cs_x[a, j] - cs_x[a - 60, j]
    out["pret120"] = cs_x[a, j] - cs_x[a - 120, j]
    out["size"] = np.log(np.nanmedian(np.stack([fcap[a - k, j] for k in range(5)]), axis=0))
    out["vol"] = [np.nanstd(LR[aa + 1:bb + 1, jj]) if bb > aa + 1 else np.nan for aa, bb, jj in zip(a, b, j)]
    out["fwd60"] = cs_x[eff + 60, j] - cs_x[eff, j]
    out["month"] = pd.to_datetime(dates[eff]).to_period("M")
    out = out[(out["n"] >= 3) & np.isfinite(out["size"])]
    lo, hi = out["y"].quantile([0.005, 0.995])
    return out[out["y"].between(lo, hi)].dropna(subset=["vol"])


FEATS = ["ret", "xret", "mret", "to", "abto", "upshare", "pret60", "pret120", "size", "vol"]


def design(d):
    X = d[FEATS].copy()
    X["ret_x_abto"] = d["ret"] * d["abto"]
    X["ret2"] = d["ret"] ** 2
    X["up"] = (d["ret"] > 0).astype(float)
    return X


def r2(y, f):
    return 1 - np.sum((y - f) ** 2) / np.sum((y - y.mean()) ** 2)


def rank_ic(d, col):
    ics = d.groupby("month").apply(lambda m: m[col].corr(m["fwd60"], method="spearman") if len(m) >= 30 else np.nan,
                                   include_groups=False).dropna()
    return ics.mean(), ics.mean() / ics.std() * np.sqrt(len(ics)), len(ics)


for name, mask in (("10d", "mid_pair"), ("qtr", "qe_pair")):
    d = build(counts[counts[mask]])
    train, test = d[d["end_date"] < "2023-07-01"], d[d["end_date"] >= "2023-07-01"]
    print(f"\n######## {name}: {len(d)} pairs, {d['symbol'].nunique()} stocks; train {len(train)}, test {len(test)}")
    print(f"median gap {d['gap'].median():.0f} d; y sd {d['y'].std():.3f}; median float cap "
          f"{np.exp(d['size']).median() / 1e8:.0f}亿")
    print("corr(y, feature):", {f: round(d["y"].corr(d[f]), 3) for f in FEATS})
    Xtr, Xte = design(train), design(test)
    A = np.column_stack([np.ones(len(Xtr)), Xtr.to_numpy()])
    beta, *_ = np.linalg.lstsq(A, train["y"].to_numpy(), rcond=None)
    fit_ols = np.column_stack([np.ones(len(Xte)), Xte.to_numpy()]) @ beta
    print(f"OLS   R2 train {r2(train['y'].to_numpy(), A @ beta):.3f}  test {r2(test['y'].to_numpy(), fit_ols):.3f}")
    try:
        from sklearn.ensemble import HistGradientBoostingRegressor
        gbm = HistGradientBoostingRegressor(max_iter=400, learning_rate=0.05, max_leaf_nodes=31,
                                            min_samples_leaf=100, random_state=0).fit(Xtr, train["y"])
        fit = gbm.predict(Xte)
        print(f"GBM   R2 test {r2(test['y'].to_numpy(), fit):.3f}")
    except ImportError:
        fit = fit_ols
        print("sklearn missing: OLS only")
    t = test.copy()
    t["fitted"], t["resid"] = fit, t["y"] - fit
    for col in ("y", "fitted", "resid", "xret"):
        m, tstat, k = rank_ic(t, col)
        print(f"rank IC vs next 60d excess, test period  {col:7s} {m:+.3f} (t {tstat:+.1f}, {k} months)")
    m, tstat, k = rank_ic(d, "y")
    print(f"rank IC vs next 60d excess, whole sample y       {m:+.3f} (t {tstat:+.1f}, {k} months)")
    d["q"] = d.groupby("month")["y"].transform(lambda s: pd.qcut(s.rank(method="first"), 5, labels=False)
                                               if len(s) >= 50 else np.nan)
    print("next 60d excess by y quintile (0 = most decrease):",
          d.groupby("q")["fwd60"].mean().mul(100).round(2).to_dict())
