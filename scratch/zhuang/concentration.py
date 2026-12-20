"""The arithmetic test of 'the operator ends up with 30-50% of the float': the holder count must fall a lot over
several quarters and the top-ten float holders' share should rise.  Does a big cumulative fall over 2 or 4
quarters raise the odds of a low-base rally?  Stocks listed for under two years are left out (IPO lottery
winners selling makes the count fall by itself).  Rules fixed before running."""
import os

import duckdb
import numpy as np
import pandas as pd

OUT = os.path.expanduser("~/L1/research/zhuang")
con = duckdb.connect("data/market.duckdb", read_only=True)
p = pd.read_parquet(f"{OUT}/panel_scored.parquet")
lst = con.execute("select symbol, min(list_date) list_date from security_master group by 1").fetchdf()
p = p.merge(lst, on="symbol", how="left")
p = p[(p["date"] - pd.to_datetime(p["list_date"])).dt.days >= 730].copy()

q = con.execute("""select symbol, end_date, holders, top10_free_pct from shareholder_counts
where holders > 0""").fetchdf()
q["end_date"] = pd.to_datetime(q["end_date"]).astype("datetime64[ns]")
q = q[q["end_date"].dt.is_quarter_end]
for k in (2, 4):
    p[f"q_back{k}"] = (p["q_end"] - pd.offsets.QuarterEnd(k)).astype("datetime64[ns]")
    p = p.merge(q.rename(columns={"end_date": f"q_back{k}", "holders": f"h{k}", "top10_free_pct": f"t10_{k}"}),
                on=["symbol", f"q_back{k}"], how="left")
    p[f"hold_chg{k}q"] = p["holders_level"] / p[f"h{k}"] - 1
    p[f"top10_chg{k}q"] = p["top10_free"] - p[f"t10_{k}"]

rate = p.groupby("date")["pump"].mean()
wave = rate[rate > 3 * rate.median()].index
p["wave"] = p["date"].isin(wave)
bins = [-1, -0.4, -0.3, -0.2, -0.1, 0, 0.1, 0.3, 10]
labels = ["<=-40%", "-40~-30%", "-30~-20%", "-20~-10%", "-10~0%", "0~+10%", "+10~+30%", ">+30%"]


def table(d, col):
    d = d.dropna(subset=[col])
    g = d.groupby(pd.cut(d[col], bins, labels=labels), observed=False)
    out = pd.DataFrame({"rows": g.size(), "stocks": g["symbol"].nunique(), "pump%": g["pump"].mean() * 100,
                        "60d_excess%": g["fx60"].mean() * 100, "fell20%": (g["fmin"].apply(
                            lambda s: (s <= -0.2).mean())) * 100,
                        "top10_chg_pp": g[col.replace("hold_chg", "top10_chg")].median()})
    return out.round(2)


for name, d in (("all weeks", p), ("without market-wide waves", p[~p["wave"]])):
    print(f"\n######## {name}: base {d['pump'].mean():.2%}, rows {len(d)}")
    for col in ("hold_chg2q", "hold_chg4q"):
        print(f"\n# {col}: holder count change over {col[-2]} quarters (latest known quarter end vs earlier)")
        print(table(d, col).to_string())

# the strict version of the hypothesis: count down 30%+ over 4 quarters AND top-ten float share up 5pp+ AND
# the price roughly flat over the year
d = p[~p["wave"]].dropna(subset=["hold_chg4q", "top10_chg4q"])
strict = d[(d["hold_chg4q"] <= -0.3) & (d["top10_chg4q"] >= 5) & d["ret250"].between(-0.25, 0.25)]
print(f"\nstrict (4q count -30%+, top-ten float +5pp+, 1-year return within ±25%), no waves: rows {len(strict)}, "
      f"stocks {strict['symbol'].nunique()}, pump {strict['pump'].mean():.2%} vs base {d['pump'].mean():.2%}, "
      f"60d excess {strict['fx60'].mean():+.2%} vs {d['fx60'].mean():+.2%}, fell 20%+ "
      f"{(strict['fmin'] <= -0.2).mean():.1%} vs {(d['fmin'] <= -0.2).mean():.1%}")
ev = d[d["pump"]].sort_values(["symbol", "t"])
ev = ev[ev.groupby("symbol")["t"].diff().fillna(999) > 30]
print(f"stock-specific events with data: {len(ev)}; share with 4q count -30%+: {(ev['hold_chg4q'] <= -0.3).mean():.1%} "
      f"(controls {(d[~d['pump']]['hold_chg4q'] <= -0.3).mean():.1%}); with top-ten float +10pp+: "
      f"{(ev['top10_chg4q'] >= 10).mean():.1%} (controls {(d[~d['pump']]['top10_chg4q'] >= 10).mean():.1%})")
print("event medians: 4q count change", round(ev["hold_chg4q"].median(), 3), "controls",
      round(d[~d["pump"]]["hold_chg4q"].median(), 3), "| 4q top-ten float change pp",
      round(ev["top10_chg4q"].median(), 2), "controls", round(d[~d["pump"]]["top10_chg4q"].median(), 2))
s = strict.sort_values("date").drop_duplicates("symbol", keep="last").tail(15)
print("\nexamples of the strict pattern (latest week each, labelled rows):")
print(s[["date", "symbol", "name", "hold_chg4q", "top10_chg4q", "ret250", "pump", "fmax", "fx60"]].round(3)
      .to_string(index=False))
