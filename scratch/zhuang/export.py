import os, numpy as np, pandas as pd
OUT = os.path.expanduser("~/L1/research/zhuang")
lab = pd.read_parquet(f"{OUT}/panel_scored.parquet"); ev = pd.read_parquet(f"{OUT}/events.parquet")
latest = pd.read_parquet(f"{OUT}/latest_scored.parquet")
rate = lab.groupby("date")["pump"].mean(); wave = set(rate[rate > 3 * rate.median()].index)
lab["pct"] = lab.groupby("date")["score"].rank(pct=True, ascending=False)
ev = ev.merge(lab[["t", "symbol", "pct"]], on=["t", "symbol"], how="left")
ev["全市场普涨期"] = ev["date"].isin(wave)
def tidy(d, extra):
    o = pd.DataFrame({"代码": d["symbol"], "名称": d["name"]})
    for k, v in extra.items(): o[k] = v
    o["流通市值(亿)"] = (d["float_cap"] / 1e8).round(1); o["股价"] = d["price"].round(2)
    o["60日波动率%"] = (d["vol60"] * 100).round(2); o["60日日均换手%"] = d["to60"].round(2)
    o["换手相对一年"] = np.exp(d["to_ratio"]).round(2); o["户数季度变化%"] = (d["holders_q"] * 100).round(1)
    o["户数近90天变化%"] = (d["holders_fresh"] * 100).round(1); o["十大流通股东%"] = d["top10_free"].round(1)
    o["一年内涨停天数"] = d["n_limitup250"]; o["ST"] = d["st"]; o["创业板/科创板"] = d["star_chinext"]
    o["模型排名(前%)"] = (d["pct"] * 100).round(0)
    return o
e = ev[ev["date"] >= "2025-01-01"].sort_values("date")
tidy(e, {"窗口起点周": e["date"].dt.date, "25日内最高涨幅%": (e["fmax"] * 100).round(0),
         "全市场普涨期": e["全市场普涨期"]}).to_csv(f"{OUT}/recent_events_2025_2026.csv", index=False, encoding="utf-8-sig")
latest["pct"] = latest["score"].rank(pct=True, ascending=False)
l = latest.sort_values("score", ascending=False).head(50)
tidy(l, {"日期": l["date"].dt.date}).to_csv(f"{OUT}/model_top50_20261218.csv", index=False, encoding="utf-8-sig")
print(len(e), len(l))
