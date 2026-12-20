"""Analyse the low-base panel: base rate, which pre-rally traits raise the odds, and whether a model can pick
rallies out of sample (train 2016-2021, test 2022 on).  Rules fixed before running."""
import os

import numpy as np
import pandas as pd

OUT = os.path.expanduser("~/L1/research/zhuang")
p = pd.read_parquet(f"{OUT}/panel.parquet")
p["log_cap"] = np.log(p["float_cap"])
p["log_price"] = np.log(p["price"])
p["log_cap_per_holder"] = np.log(p["cap_per_holder"])
p["year"] = p["date"].dt.year
lab = p[p["pump"].notna()].copy()
lab["pump"] = lab["pump"].astype(bool)
latest = p[p["pump"].isna() & (p["t"] == p["t"].max())].copy()

print(f"labelled rows {len(lab)}, {lab['date'].min().date()}..{lab['date'].max().date()}")
base = lab["pump"].mean()
print(f"base rate (+60% within 25 sessions): {base:.2%}")

# distinct events: consecutive pump samples of one stock form one event
ev = lab[lab["pump"]].sort_values(["symbol", "t"])
ev["new"] = ev.groupby("symbol")["t"].diff().fillna(999) > 30
ev["eid"] = ev["new"].cumsum()
first = ev[ev["new"]]
print(f"distinct events {len(first)} in {first['symbol'].nunique()} stocks")
by_year = lab.groupby("year").agg(rows=("pump", "size"), rate=("pump", "mean"))
by_year["events"] = first.groupby("year").size()
print(by_year.assign(rate=lambda d: (d["rate"] * 100).round(2)).T.to_string())

CONT = ["range60", "pos250", "to60", "to_ratio", "to10_ratio", "vol60", "vol_ratio", "ret20", "ret60", "xret250",
        "higher_lows", "up_vol_share", "clv60", "up_days60", "n_limitup60", "n_limitup250", "spike60", "log_cap",
        "log_price", "holders_q", "holders_fresh", "top10_free", "top10_free_chg", "log_cap_per_holder", "mret60"]
BIN = ["st", "star_chinext", "insider_sell", "insider_buy", "buyback"]

print("\n## pump rate (%) by within-date quintile (Q1 = lowest value); lift = Q5 / base, Q1 / base")
rows = []
for c in CONT:
    d = lab[["date", c, "pump"]].dropna()
    if c == "mret60":  # same for every stock of a date: quintiles of dates
        d["q"] = pd.qcut(d[c].rank(method="dense"), 5, labels=False)
    else:
        d["q"] = d.groupby("date")[c].transform(lambda s: pd.qcut(s.rank(method="first"), 5, labels=False)
                                                if len(s) >= 25 else np.nan)
    r = d.groupby("q")["pump"].mean() * 100
    b0 = d["pump"].mean() * 100
    rows.append([c, f"{d.shape[0] / len(lab):.0%}"] + [round(v, 2) for v in r.reindex(range(5)).to_list()]
                + [round(r.get(4, np.nan) / b0, 2), round(r.get(0, np.nan) / b0, 2)])
print(pd.DataFrame(rows, columns=["feature", "cover", "Q1", "Q2", "Q3", "Q4", "Q5", "lift_Q5", "lift_Q1"])
      .to_string(index=False))
for c in BIN:
    r = lab.groupby(c)["pump"].agg(["mean", "size"])
    print(f"{c:13s} yes {r.loc[True, 'mean'] * 100 if True in r.index else np.nan:.2f}% "
          f"(n {r.loc[True, 'size'] if True in r.index else 0}) vs no {r.loc[False, 'mean'] * 100:.2f}%")

# events vs controls on the same dates: medians
print("\n## medians: first sample of each event vs the non-pump stocks of the same dates")
ctrl = lab[(~lab["pump"]) & lab["date"].isin(first["date"])]
med = pd.DataFrame({"event": first[CONT].median(), "control": ctrl[CONT].median()})
print(med.round(3).T.to_string())


# ---- model
def ranks(d, cols):
    X = pd.DataFrame(index=d.index)
    for c in cols:
        if c == "mret60":
            X[c] = d[c]
        else:
            X[c] = d.groupby("date")[c].rank(pct=True) - 0.5
    X = X.fillna(0.0)
    X["mret60"] = (d["mret60"] - lab["mret60"].mean()) / lab["mret60"].std()
    for c in BIN:
        X[c] = d[c].astype(float)
    return X


def logit_fit(X, y, ridge=1.0):
    A = np.column_stack([np.ones(len(X)), X])
    w = np.zeros(A.shape[1])
    w[0] = np.log(y.mean() / (1 - y.mean()))
    for _ in range(50):
        z = A @ w
        pr = 1 / (1 + np.exp(-z))
        g = A.T @ (y - pr) - ridge * np.r_[0, w[1:]]
        Hm = (A * (pr * (1 - pr))[:, None]).T @ A + ridge * np.diag(np.r_[0, np.ones(len(w) - 1)])
        step = np.linalg.solve(Hm, g)
        w += step
        if np.abs(step).max() < 1e-7:
            break
    return w


def auc(score, y):
    r = pd.Series(score).rank().to_numpy()
    n1 = y.sum()
    return (r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * (len(y) - n1))


feats = [c for c in CONT if c != "holders_fresh"]
X = ranks(lab, feats)
y = lab["pump"].to_numpy(dtype=float)
train = (lab["date"] < "2022-01-01").to_numpy()
test = ~train
w = logit_fit(X[train].to_numpy(), y[train])
coef = pd.Series(w[1:], index=X.columns).sort_values()
print("\n## logistic coefficients (rank features, train 2016-2021)")
print(coef.round(2).to_string())
score = np.column_stack([np.ones(len(X)), X.to_numpy()]) @ w
lab["score"] = score
print(f"\nAUC train {auc(score[train], y[train]):.3f}  test {auc(score[test], y[test]):.3f}")
t = lab[test].copy()
t["pct"] = t.groupby("date")["score"].rank(pct=True, ascending=False)
print(f"test base rate {t['pump'].mean():.2%}, rows {len(t)}, events {first[first['date'] >= '2022-01-01'].shape[0]}")
for k in (0.01, 0.05, 0.10, 0.20):
    s = t[t["pct"] <= k]
    print(f"  top {k:.0%} by score: pump rate {s['pump'].mean():.2%} (lift {s['pump'].mean() / t['pump'].mean():.1f}x), "
          f"n {len(s)}/date≈{len(s) / t['date'].nunique():.0f}; next 25d excess mean {s['fx25'].mean():+.2%} "
          f"median {s['fx25'].median():+.2%}; fell 20%+ at some point {(s['fmin'] <= -0.2).mean():.1%}; "
          f"next 60d excess mean {s['fx60'].mean():+.2%}")
print(f"  all test rows: next 25d excess mean {t['fx25'].mean():+.2%} median {t['fx25'].median():+.2%}; "
      f"fell 20%+ {(t['fmin'] <= -0.2).mean():.1%}; next 60d mean {t['fx60'].mean():+.2%}")
share_top10 = t[t["pump"]]["pct"].le(0.10).mean()
print(f"  share of test pumps caught in the top 10% the week before: {share_top10:.0%}")

# fresh holder counts on the subset that has them
sub = lab.dropna(subset=["holders_fresh"]).copy()
sub["q"] = sub.groupby("date")["holders_fresh"].transform(
    lambda s: pd.qcut(s.rank(method="first"), 5, labels=False) if len(s) >= 25 else np.nan)
print("\n## fresh 90-day holder change (13% of rows): pump rate % by quintile (Q1 = most decrease)",
      (sub.groupby("q")["pump"].mean() * 100).round(2).to_dict(), f"subset base {sub['pump'].mean():.2%}")

lab.to_parquet(f"{OUT}/panel_scored.parquet")
Xl = ranks(latest, feats)
latest["score"] = np.column_stack([np.ones(len(Xl)), Xl.to_numpy()]) @ w
latest.to_parquet(f"{OUT}/latest_scored.parquet")
first.to_parquet(f"{OUT}/events.parquet")
pd.Series(w, index=["const"] + list(X.columns)).to_csv(f"{OUT}/coef.csv")
