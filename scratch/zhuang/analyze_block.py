"""Block trades (大宗交易): what they look like, what follows them, and whether block buying during a low base
(the 'take big blocks off-market' route of accumulation) raises the odds of a violent rally.
Block trade details are published after the close, so a trade counts from the next session.  Rules fixed
before running."""
import os

import duckdb
import numpy as np
import pandas as pd

R = os.path.expanduser("~/L1/research")
bt = pd.read_parquet(f"{R}/blocktrade/blocktrade.parquet")
bt = bt[bt["TRADE_DATE"] >= "2010-01-01"].copy()
bt["symbol"] = bt["SECURITY_CODE"].astype(str)
bt["date"] = pd.to_datetime(bt["TRADE_DATE"]).astype("datetime64[ns]")
bt["prem"] = bt["PREMIUM_RATIO"].astype(float)          # deal price / that day's close - 1
bt["pct_float"] = bt["FREE_SHARES_RATIO"].astype(float)  # % of float shares
bt["amt"] = bt["DEAL_AMT"].astype(float)
bt["inst_buy"] = bt["BUYER_NAME"].fillna("").str.contains("机构专用")
bt["inst_sell"] = bt["SELLER_NAME"].fillna("").str.contains("机构专用")
bt["same_branch"] = bt["BUYER_CODE"].astype(str).eq(bt["SELLER_CODE"].astype(str))

# ---------------- A. what block trades look like
d = bt[bt["date"] >= "2016-01-01"]
print("## A. A-share block trades since 2016")
yr = d.groupby(d["date"].dt.year).agg(trades=("prem", "size"), stocks=("symbol", "nunique"),
                                      amount_yi=("amt", lambda s: s.sum() / 1e8))
print(yr.round(0).T.to_string())
w = d["amt"] / d["amt"].sum()
print(f"price vs close: premium (>+0.5%) {(d['prem'] > 0.005).mean():.0%}, at par (±0.5%) "
      f"{d['prem'].abs().le(0.005).mean():.0%}, discount {(d['prem'] < -0.005).mean():.0%}; "
      f"median {d['prem'].median():+.1%}, amount-weighted {(d['prem'] * w).sum():+.1%}")
print(f"discount deeper than 8%: {(d['prem'] < -0.08).mean():.0%}; premium above 2%: {(d['prem'] > 0.02).mean():.1%}")
print(f"size: median {d['pct_float'].median():.3f}% of float, 90th pct {d['pct_float'].quantile(0.9):.2f}%, "
      f"median amount {d['amt'].median() / 1e4:.0f}万")
print(f"buyer 机构专用 {d['inst_buy'].mean():.0%}, seller 机构专用 {d['inst_sell'].mean():.0%}, "
      f"buyer and seller the same branch {d['same_branch'].mean():.0%}")
top_buy = d.groupby("BUYER_NAME")["amt"].sum().sort_values(ascending=False).head(8) / 1e8
print("largest buyer branches since 2016 (亿):", top_buy.round(0).to_dict())

# ---------------- returns matrices
con = duckdb.connect(os.path.expanduser("~/L1/MinervaQuantSystem/data/market.duckdb"), read_only=True)
bars = con.execute("""select symbol, trade_date, pct_change from daily_bars
where trade_date >= DATE '2015-06-01' and pct_change is not null""").fetchdf()
bars["lr"] = np.log1p(bars["pct_change"].clip(-25, 25) / 100.0)
lr = bars.pivot(index="trade_date", columns="symbol", values="lr").sort_index()
del bars
dates = lr.index.values.astype("datetime64[D]")
cols = {s: j for j, s in enumerate(lr.columns)}
x = lr.sub(lr.mean(axis=1), axis=0).fillna(0).cumsum().to_numpy()

# ---------------- B. what follows a block trade (stock-day level)
sd = d.groupby(["symbol", "date"]).apply(lambda g: pd.Series({
    "prem": np.average(g["prem"], weights=g["amt"]), "pct_float": g["pct_float"].sum(),
    "inst_buy": g["inst_buy"].any()}), include_groups=False).reset_index()
sd = sd[sd["symbol"].isin(cols)]
i = np.searchsorted(dates, sd["date"].values.astype("datetime64[D]"))
ok = (i + 61 < len(dates)) & (i < len(dates)) & (dates[np.minimum(i, len(dates) - 1)] == sd["date"].values.astype("datetime64[D]"))
sd, i = sd[ok].copy(), i[ok]
j = sd["symbol"].map(cols).to_numpy()
sd["d1"] = x[i + 1, j] - x[i, j]           # the next session (the market learns after the close)
for k in (5, 20, 60):
    sd[f"d{k}"] = x[i + 1 + k, j] - x[i + 1, j]  # then from the close of that session
sd["pb"] = pd.cut(sd["prem"], [-1, -0.15, -0.08, -0.02, 0.02, 1], labels=["<=-15%", "-15~-8%", "-8~-2%",
                                                                         "±2%", ">+2%"])
sd["sb"] = pd.cut(sd["pct_float"], [0, 0.1, 0.5, 1, 100], labels=["<0.1%", "0.1-0.5%", "0.5-1%", ">1%"])
print("\n## B. excess return after a block trade day (stock-days since 2016; % ; d1 = next session, "
      "then 5/20/60 sessions from its close)")
for by in ("pb", "sb"):
    g = sd.groupby(by, observed=True)
    print(pd.concat([g.size().rename("n"), (g[["d1", "d5", "d20", "d60"]].mean() * 100).round(2)], axis=1)
          .to_string())
big = sd[sd["pct_float"] > 0.5]
g = big.groupby("pb", observed=True)
print("only blocks > 0.5% of float:")
print(pd.concat([g.size().rename("n"), (g[["d1", "d5", "d20", "d60"]].mean() * 100).round(2)], axis=1).to_string())

# ---------------- C. block buying during a low base and the odds of a violent rally
p = pd.read_parquet(f"{R}/zhuang/panel_scored.parquet")
rate = p.groupby("date")["pump"].mean()
wave = set(rate[rate > 3 * rate.median()].index)
bt2 = bt.copy()
# per (stock, buyer branch): what that branch bought of this stock over the 90 days up to each trade.
# Rows sorted by key then date so that the grouped rolling output lines up with the rows.
bt2["key"] = bt2["symbol"] + "|" + bt2["BUYER_CODE"].astype(str)
bt2 = bt2.sort_values(["key", "date"], kind="stable").reset_index(drop=True)
roll = bt2.set_index("date").groupby("key")["pct_float"].rolling("90D")
rsum = roll.sum()
assert (rsum.index.get_level_values(0).values == bt2["key"].values).all()
assert (rsum.index.get_level_values(1).values == bt2["date"].values).all()
bt2["buyer90_pct"] = rsum.values
bt2["buyer90_n"] = bt2.set_index("date").groupby("key")["pct_float"].rolling("90D").count() \
    .reset_index(level=0, drop=True).values
bt2["repeat_buyer"] = (~bt2["inst_buy"]) & ((bt2["buyer90_n"] >= 3) | (bt2["buyer90_pct"] >= 1.0))
daily = bt2.groupby(["symbol", "date"]).agg(
    n=("prem", "size"), pct=("pct_float", "sum"),
    prem_n=("prem", lambda s: (s > 0.005).sum()), prem_pct=("pct_float", lambda s: 0),
    deep_disc_n=("prem", lambda s: (s < -0.08).sum()), repeat=("repeat_buyer", "sum"),
    inst=("inst_buy", "sum")).reset_index()
pp = bt2[bt2["prem"] > 0.005].groupby(["symbol", "date"])["pct_float"].sum().rename("prem_pct2")
daily = daily.drop(columns="prem_pct").merge(pp, on=["symbol", "date"], how="left").fillna({"prem_pct2": 0})
daily = daily.sort_values(["symbol", "date"])
for c in ("n", "pct", "prem_n", "prem_pct2", "deep_disc_n", "repeat", "inst"):
    daily["cum_" + c] = daily.groupby("symbol")[c].cumsum()
cumcols = [c for c in daily.columns if c.startswith("cum_")]


def cum_asof(panel, when):
    left = panel[["symbol", when]].reset_index().sort_values(when)
    right = daily[["symbol", "date"] + cumcols].sort_values("date")
    m = pd.merge_asof(left, right, left_on=when, right_on="date", by="symbol", direction="backward")
    return m.set_index("index")[cumcols].reindex(panel.index).fillna(0)


p["end"] = (p["date"] - pd.Timedelta(days=1)).astype("datetime64[ns]")   # trades before the sample day
p["start"] = (p["date"] - pd.Timedelta(days=91)).astype("datetime64[ns]")
a, b = cum_asof(p, "end"), cum_asof(p, "start")
win = (a - b.values)
win.columns = [c.replace("cum_", "bt_") for c in cumcols]
p = pd.concat([p, win], axis=1)
lab = p[p["pump"].notna()].copy()
lab["pump"] = lab["pump"].astype(bool)
calm = lab[~lab["date"].isin(wave)]
print(f"\n## C. low-base panel, block trades in the 90 days before each week (without market-wide waves: base "
      f"{calm['pump'].mean():.2%}, rows {len(calm)})")
flags = {
    "any block trade": calm["bt_n"] > 0,
    "blocks >= 1% of float": calm["bt_pct"] >= 1,
    "blocks >= 3% of float": calm["bt_pct"] >= 3,
    "blocks >= 5% of float": calm["bt_pct"] >= 5,
    "any premium block (>+0.5%)": calm["bt_prem_n"] > 0,
    "premium blocks >= 0.5% of float": calm["bt_prem_pct2"] >= 0.5,
    "premium blocks >= 1% of float": calm["bt_prem_pct2"] >= 1,
    "deep-discount block (< -8%)": calm["bt_deep_disc_n"] > 0,
    "repeat branch buyer (3+ trades or 1%+ in 90d)": calm["bt_repeat"] > 0,
    "机构专用 bought": calm["bt_inst"] > 0,
    "no block trade": calm["bt_n"] == 0,
}
rows = []
for name, f in flags.items():
    s = calm[f]
    rows.append([name, len(s), s["symbol"].nunique(), s["pump"].mean() * 100, s["pump"].mean() / calm["pump"].mean(),
                 s["fx60"].mean() * 100, (s["fmin"] <= -0.2).mean() * 100])
print(pd.DataFrame(rows, columns=["condition", "rows", "stocks", "pump%", "lift", "60d_excess%", "fell20%"])
      .round(2).to_string(index=False))
print(f"all: 60d excess {calm['fx60'].mean() * 100:.2f}%, fell20% {(calm['fmin'] <= -0.2).mean() * 100:.1f}%")

ev = calm[calm["pump"]].sort_values(["symbol", "t"])
ev = ev[ev.groupby("symbol")["t"].diff().fillna(999) > 30]
ctrl = calm[~calm["pump"]]
print(f"\nstock-specific events {len(ev)} vs controls: share with ...")
for name, col, thr in (("any block trade", "bt_n", 1), ("blocks >= 1% float", "bt_pct", 1),
                       ("premium block", "bt_prem_n", 1), ("repeat branch buyer", "bt_repeat", 1)):
    print(f"  {name:22s} events {(ev[col] >= thr).mean():.1%}  controls {(ctrl[col] >= thr).mean():.1%}")
cases = ev[(ev["bt_prem_pct2"] >= 0.5) | (ev["bt_repeat"] > 0) | (ev["bt_pct"] >= 3)]
print(f"\nevents with notable block buying before the rally ({len(cases)}):")
print(cases[["date", "symbol", "name", "fmax", "bt_n", "bt_pct", "bt_prem_pct2", "bt_repeat", "bt_inst"]]
      .round(2).tail(25).to_string(index=False))
p.drop(columns=["end", "start"]).to_parquet(f"{R}/zhuang/panel_block.parquet")
