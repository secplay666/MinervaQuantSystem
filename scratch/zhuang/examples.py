"""Robustness (without market-wide rally weeks) and examples: recent stock-specific rallies from a low base and
what the model picks at the latest session.  Reads the outputs of analyze.py."""
import os

import numpy as np
import pandas as pd

OUT = os.path.expanduser("~/L1/research/zhuang")
lab = pd.read_parquet(f"{OUT}/panel_scored.parquet")
latest = pd.read_parquet(f"{OUT}/latest_scored.parquet")
events = pd.read_parquet(f"{OUT}/events.parquet")

# market-wide waves: sample dates where the share of low-base stocks that rally is over 3x the median date
rate = lab.groupby("date")["pump"].mean()
wave = rate[rate > 3 * rate.median()].index
print(f"median weekly rate {rate.median():.2%}; wave dates {len(wave)} of {len(rate)}:",
      pd.Series(wave).dt.to_period("M").value_counts().sort_index().to_dict())
calm = lab[~lab["date"].isin(wave)]
t = calm[calm["date"] >= "2022-01-01"].copy()
t["pct"] = t.groupby("date")["score"].rank(pct=True, ascending=False)
print(f"\nwithout wave dates, test 2022+: base {t['pump'].mean():.2%}, rows {len(t)}")
for k in (0.01, 0.05, 0.10):
    s = t[t["pct"] <= k]
    print(f"  top {k:.0%}: pump {s['pump'].mean():.2%} (lift {s['pump'].mean() / t['pump'].mean():.1f}x); "
          f"25d excess mean {s['fx25'].mean():+.2%} median {s['fx25'].median():+.2%}; fell 20%+ "
          f"{(s['fmin'] <= -0.2).mean():.1%}; 60d excess mean {s['fx60'].mean():+.2%}")
print(f"  all: 25d mean {t['fx25'].mean():+.2%}; fell 20%+ {(t['fmin'] <= -0.2).mean():.1%}; "
      f"60d mean {t['fx60'].mean():+.2%}")
ce = events[~events["date"].isin(wave)]
ctrl = calm[(~calm["pump"]) & calm["date"].isin(ce["date"])]
cols = ["to60", "to_ratio", "vol60", "vol_ratio", "clv60", "up_vol_share", "holders_q", "holders_fresh",
        "top10_free", "top10_free_chg", "n_limitup250"]
print(f"\nstock-specific events {len(ce)}: medians event vs control")
print(pd.DataFrame({"event": ce[cols].median(), "control": ctrl[cols].median()}).round(3).T.to_string())

# what share of each event's stocks were in the top 10% by score at the first sample
lab["pct"] = lab.groupby("date")["score"].rank(pct=True, ascending=False)
ev = events.merge(lab[["t", "symbol", "pct"]], on=["t", "symbol"], how="left")

show = ["date", "symbol", "name", "fmax", "cap_yi", "price", "vol60", "to60", "holders_q", "holders_fresh",
        "top10_free", "pct"]
ev["cap_yi"] = ev["float_cap"] / 1e8
recent = ev[(ev["date"] >= "2025-06-01") & ~ev["date"].isin(wave)].sort_values("date")
print(f"\nrecent stock-specific events since 2025-06 ({len(recent)}), the week the window starts:")
fmt = recent[show].copy()
fmt["date"] = fmt["date"].dt.date
for c, d in (("fmax", 2), ("cap_yi", 0), ("price", 2), ("vol60", 3), ("to60", 2), ("holders_q", 3),
             ("holders_fresh", 3), ("top10_free", 1), ("pct", 2)):
    fmt[c] = fmt[c].round(d)
print(fmt.to_string(index=False))

latest["pct"] = latest["score"].rank(pct=True, ascending=False)
latest["cap_yi"] = latest["float_cap"] / 1e8
top = latest.sort_values("score", ascending=False).head(25)
print(f"\nlatest session {latest['date'].max().date()}: {len(latest)} low-base stocks; model's top 25")
print(top[["symbol", "name", "cap_yi", "price", "vol60", "to60", "holders_q", "top10_free", "star_chinext", "st"]]
      .round(3).to_string(index=False))
print("\nlatest top 5% vs all low-base: median float cap",
      f"{latest[latest['pct'] <= 0.05]['cap_yi'].median():.0f}亿 vs {latest['cap_yi'].median():.0f}亿; "
      f"median vol60 {latest[latest['pct'] <= 0.05]['vol60'].median():.3f} vs {latest['vol60'].median():.3f}")
