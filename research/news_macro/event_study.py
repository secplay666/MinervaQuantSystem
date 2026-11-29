"""Index-level event study for the 消息面 taxonomy (2026-11-29): how scheduled macro releases (surprise vs the
consensus forecast) and spikes in news-based risk indices (GPR, EPU) move Chinese and US indices, six A-share sector
groups and a few global assets.

    cd ~/L1/research/news_macro && nice -n 10 ~/L1/minerva-dev/.venv/bin/python -I event_study.py data ../macro/data

Inputs (fetch_data.py; ../macro/data from research/macro/fed_cycles.py; downloads/ by curl, see README).

Timing (Beijing dates in the release tables):
  US releases 08:30/10:00 ET on date d  -> US session d; A-share: first session after d (released after the close)
  FOMC, table date b (Beijing, 02:00)  -> US session b-1 (decision day); A-share: first session on or after b
  China releases ~09:30 on date d       -> A-share: first session on or after d; US: first session on or after d;
                                           CNY central parity (fixed 09:15): first fixing after d
  GPR / EPU, newspaper date d           -> first session on or after d; the two sessions before are shown apart
                                           because markets often moved before the papers reported it
Returns: log returns in % for indices, simple returns in % for futures (roll days with |r| > 20% dropped), changes in
basis points for yields; CNY as -log(USD/CNY), i.e. positive = the yuan strengthens.
Surprise = actual - forecast, standardised by the series' standard deviation of surprises; groups: above / in line
/ below the forecast.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

GROUPS = {
    "科技成长": ["电子", "计算机", "通信", "传媒"],
    "金融地产": ["银行", "非银金融", "房地产"],
    "周期资源": ["有色金属", "煤炭", "石油石化", "钢铁", "基础化工"],
    "消费医药": ["食品饮料", "家用电器", "医药生物", "美容护理", "纺织服饰", "商贸零售", "社会服务", "农林牧渔", "轻工制造"],
    "先进制造": ["电力设备", "机械设备", "汽车", "国防军工"],
    "基建公用": ["建筑装饰", "建筑材料", "公用事业", "交通运输", "环保"],
}
US_RELEASES = ["us_cpi_mom", "us_core_cpi_mom", "us_nfp", "us_unemployment", "us_ism_pmi"]
CN_RELEASES = ["cn_cpi_yoy", "cn_ppi_yoy", "cn_pmi", "cn_caixin_pmi", "cn_exports_yoy", "cn_gdp_yoy"]
MAIN_TARGETS = ["沪深300", "中证1000", "创业板指", "标普500", "纳斯达克", "黄金", "原油", "美债10年(bp)", "人民币"]


# -- data ---------------------------------------------------------------------------------------------------------

def load_targets(data: Path, macro: Path) -> dict[str, tuple[str, pd.Series]]:
    """name -> (calendar 'A' or 'US', daily returns indexed by session date)."""
    t: dict[str, tuple[str, pd.Series]] = {}
    a = pd.read_parquet(data / "a_indices.parquet")
    a["trade_date"] = pd.to_datetime(a["trade_date"])
    for name, g in a.groupby("name"):
        c = g.set_index("trade_date")["close"].astype(float)
        t[name] = ("A", (100 * np.log(c / c.shift(1))).dropna())
    sw = pd.read_parquet(data / "sw_l1.parquet")
    sw["trade_date"] = pd.to_datetime(sw["trade_date"])
    closes = sw.pivot_table(index="trade_date", columns="name", values="close")
    rets = 100 * np.log(closes / closes.shift(1))
    for group, members in GROUPS.items():
        cols = [m for m in members if m in rets.columns]
        missing = set(members) - set(cols)
        if missing:
            print(f"note: {group} lacks {sorted(missing)}")
        r = rets[cols]
        t[group] = ("A", r.mean(axis=1, skipna=True)[r.notna().sum(axis=1) >= max(1, len(cols) // 2)].dropna())
    us = pd.read_parquet(data / "us_indices.parquet")
    us["trade_date"] = pd.to_datetime(us["trade_date"])
    for sym, name in {".INX": "标普500", ".IXIC": "纳斯达克", ".DJI": "道琼斯"}.items():
        c = us[us.symbol == sym].set_index("trade_date")["close"].astype(float).sort_index()
        t[name] = ("US", (100 * np.log(c / c.shift(1))).dropna())
    g = pd.read_parquet(data / "global_assets.parquet")
    g["trade_date"] = pd.to_datetime(g["trade_date"])
    for sym, name in {"GC": "黄金", "CL": "原油", "HG": "铜"}.items():
        c = g[g.symbol == sym].set_index("trade_date")["close"].astype(float).sort_index()
        r = 100 * c.pct_change()
        t[name] = ("US", r[(r.abs() < 20)].dropna())
    rates = pd.read_parquet(macro / "us_cn_rates.parquet")
    rates["日期"] = pd.to_datetime(rates["日期"])
    rates = rates.set_index("日期").sort_index()
    us10 = rates["美国国债收益率10年"].dropna()
    t["美债10年(bp)"] = ("US", (100 * us10.diff()).dropna())
    cn10 = rates["中国国债收益率10年"].dropna()
    t["中债10年(bp)"] = ("A", (100 * cn10.diff()).dropna())
    fx = pd.read_parquet(macro / "usdcny.parquet")
    fx["日期"] = pd.to_datetime(fx["日期"])
    fix = fx.set_index("日期")["央行中间价"].astype(float).dropna().sort_index()
    t["人民币"] = ("CNY", (-100 * np.log(fix / fix.shift(1))).dropna())
    return t


def session_index(dates: np.ndarray, day: np.datetime64, strictly_after: bool) -> int:
    return int(np.searchsorted(dates, day, side="right" if strictly_after else "left"))


# -- event study --------------------------------------------------------------------------------------------------

def windows(r: pd.Series, i: int) -> tuple[float, float, float, float]:
    """(pre: the two sessions before, event session, next 5, next 20); NaN where the series is too short."""
    v = r.to_numpy()
    pre = v[i - 2:i].sum() if i >= 2 else np.nan
    ev = v[i] if i < len(v) else np.nan
    n5 = v[i + 1:i + 6].sum() if i + 5 < len(v) else np.nan
    n20 = v[i + 1:i + 21].sum() if i + 20 < len(v) else np.nan
    return pre, ev, n5, n20


def attach_returns(events: pd.DataFrame, targets: dict, rule) -> pd.DataFrame:
    """events need 'key' and the columns rule() reads; adds one row per (event, target)."""
    rows = []
    for name, (cal, r) in targets.items():
        dates = r.index.to_numpy()
        for e in events.itertuples(index=False):
            day, after = rule(e, cal)
            i = session_index(dates, np.datetime64(day), after)
            if i >= len(dates) or (dates[i] - np.datetime64(day)) > np.timedelta64(10, "D"):
                continue  # no session close to the event (series ended or not started)
            if i == 0:
                continue
            pre, ev, n5, n20 = windows(r, i)
            rows.append({**e._asdict(), "target": name, "session": dates[i], "pre": pre, "ret": ev,
                         "next5": n5, "next20": n20})
    return pd.DataFrame(rows)


def macro_rule(e, cal: str):
    d = pd.Timestamp(e.date)
    if e.series == "fomc":
        return (d - pd.Timedelta(days=1), False) if cal == "US" else (d, False)
    if e.series in US_RELEASES:
        return (d, False) if cal == "US" else (d, True)
    return (d, cal == "CNY")   # China releases: same day, except the CNY fixing (09:15) is next day


def tstat(x: np.ndarray) -> float:
    x = x[~np.isnan(x)]
    return float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))) if len(x) > 2 and x.std(ddof=1) > 0 else np.nan


def welch(a: np.ndarray, b: np.ndarray) -> tuple[float, float]:
    a, b = a[~np.isnan(a)], b[~np.isnan(b)]
    if len(a) < 3 or len(b) < 3:
        return np.nan, np.nan
    diff = a.mean() - b.mean()
    se = np.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
    return float(diff), float(diff / se) if se > 0 else np.nan


def slope(x: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    ok = ~(np.isnan(x) | np.isnan(y))
    x, y = x[ok], y[ok]
    if len(x) < 10 or x.std() == 0:
        return np.nan, np.nan
    xc = x - x.mean()
    b = (xc * (y - y.mean())).sum() / (xc ** 2).sum()
    resid = y - y.mean() - b * xc
    se = np.sqrt((resid ** 2).sum() / (len(x) - 2) / (xc ** 2).sum())
    return float(b), float(b / se)


def macro_events(data: Path) -> pd.DataFrame:
    m = pd.read_parquet(data / "macro_releases.parquet").dropna(subset=["actual", "forecast"])
    m = m[m.date >= "2008-01-01"].copy()
    m["surprise"] = m["actual"] - m["forecast"]
    sd = m.groupby("series")["surprise"].transform(lambda s: s.std(ddof=1))
    m["z"] = m["surprise"] / sd
    m["group"] = np.where(m["surprise"] > 1e-9, "above", np.where(m["surprise"] < -1e-9, "below", "inline"))
    m["change"] = m["actual"] - m["previous"]
    return m[["series", "label", "date", "actual", "forecast", "previous", "surprise", "z", "group", "change"]]


def abs_ratio(res: pd.DataFrame, targets: dict) -> pd.DataFrame:
    """Event-session |return| relative to sessions of the same weekday in the same span (a Friday US release meets
    the A-share market on Monday, which carries a weekend of news anyway): how much the release moves the market."""
    out = []
    for (series, target), g in res.groupby(["series", "target"]):
        r = targets[target][1]
        span = r[(r.index >= g["session"].min()) & (r.index <= g["session"].max())].abs()
        by_day = span.groupby(span.index.dayofweek).mean()
        sessions = pd.DatetimeIndex(g["session"])
        base = by_day.reindex(sessions.dayofweek).to_numpy()
        x = g["ret"].abs().to_numpy()
        out.append({"series": series, "target": target, "n": len(x), "abs_event": x.mean(), "abs_base": base.mean(),
                    "ratio": x.mean() / base.mean(), "t": tstat(x - base)})
    return pd.DataFrame(out)


def surprise_table(res: pd.DataFrame, targets: dict) -> pd.DataFrame:
    out = []
    for (series, target), g in res.groupby(["series", "target"]):
        r = targets[target][1]
        lo, hi = r.quantile(0.01), r.quantile(0.99)
        g = g.assign(wret=g["ret"].clip(lo, hi), year=pd.DatetimeIndex(g["session"]).year)
        above, below = g[g.group == "above"], g[g.group == "below"]
        d, dt = welch(above["ret"].to_numpy(), below["ret"].to_numpy())
        wd, wdt = welch(above["wret"].to_numpy(), below["wret"].to_numpy())
        split = {}
        for name, mask in {"h1": g.year <= 2016, "h2": g.year >= 2017, "s21": g.year >= 2021}.items():
            a_, b_ = above[mask[above.index]], below[mask[below.index]]
            split[name], split[name + "_t"] = welch(a_["wret"].to_numpy(), b_["wret"].to_numpy())
        b, bt = slope(g["z"].to_numpy(), g["ret"].to_numpy())
        d5, d5t = welch(above["next5"].to_numpy(), below["next5"].to_numpy())
        d20, d20t = welch(above["next20"].to_numpy(), below["next20"].to_numpy())
        out.append({"series": series, "target": target, "n": len(g), "n_above": len(above), "n_below": len(below),
                    "above": above["ret"].mean(), "inline": g[g.group == "inline"]["ret"].mean(),
                    "below": below["ret"].mean(), "diff": d, "diff_t": dt, "wdiff": wd, "wdiff_t": wdt,
                    **split, "slope": b, "slope_t": bt,
                    "diff5": d5, "diff5_t": d5t, "diff20": d20, "diff20_t": d20t})
    return pd.DataFrame(out)


def fomc_table(res: pd.DataFrame) -> pd.DataFrame:
    f = res[res.series == "fomc"].copy()
    f["action"] = np.where(f["change"] > 1e-9, "hike", np.where(f["change"] < -1e-9, "cut", "hold"))
    f["surprised"] = np.where(f["surprise"].abs() > 1e-9, np.where(f["surprise"] < 0, "dovish", "hawkish"), "none")
    rows = []
    for (target, key), g in pd.concat([f.assign(key="action:" + f["action"]),
                                       f.assign(key="surprise:" + f["surprised"])]).groupby(["target", "key"]):
        rows.append({"target": target, "key": key, "n": len(g), "ret": g["ret"].mean(), "t": tstat(g["ret"].to_numpy()),
                     "next5": g["next5"].mean(), "next20": g["next20"].mean()})
    return pd.DataFrame(rows), f


# -- risk-index spikes --------------------------------------------------------------------------------------------

def spikes(series: pd.Series, window: int, q: float, gap_days: int) -> pd.DatetimeIndex:
    """Days above the trailing-window quantile (past values only), the first of each episode."""
    thr = series.shift(1).rolling(window, min_periods=window // 2).quantile(q)
    hit = series[(series > thr)].index
    first, last = [], None
    for d in hit:
        if last is None or (d - last).days > gap_days:
            first.append(d)
        last = d
    return pd.DatetimeIndex(first)


def spike_study(days: pd.DatetimeIndex, targets: dict, label: str) -> pd.DataFrame:
    ev = pd.DataFrame({"series": label, "date": days})
    res = attach_returns(ev, targets, lambda e, cal: (pd.Timestamp(e.date), False))
    rows = []
    for target, g in res.groupby("target"):
        r = targets[target][1]
        span = r[(r.index >= g["session"].min()) & (r.index <= g["session"].max())]
        base1, base5, base20 = span.mean(), span.rolling(5).sum().mean(), span.rolling(20).sum().mean()
        rows.append({"target": target, "n": len(g), "pre2": g["pre"].mean(), "pre2_t": tstat(g["pre"].to_numpy()),
                     "ret": g["ret"].mean(), "ret_t": tstat((g["ret"] - base1).to_numpy()),
                     "next5": g["next5"].mean(), "next5_t": tstat((g["next5"] - base5).to_numpy()),
                     "next20": g["next20"].mean(), "next20_t": tstat((g["next20"] - base20).to_numpy()),
                     "base20": base20, "up20": (g["next20"] > 0).mean()})
    return pd.DataFrame(rows), res


def fmt(df: pd.DataFrame, cols: list[str], digits: int = 2) -> str:
    return df[cols].to_string(index=False, float_format=lambda v: f"{v:.{digits}f}")


def main() -> None:
    data, macro = Path(sys.argv[1]), Path(sys.argv[2])
    out = data / "results"
    out.mkdir(exist_ok=True)
    targets = load_targets(data, macro)
    for name, (cal, r) in targets.items():
        print(f"target {name:10s} {cal:3s} {r.index.min().date()}..{r.index.max().date()} n={len(r)}")

    ev = macro_events(data)
    print("\n== releases with a forecast (2008+)")
    print(ev.groupby("series").agg(n=("date", "count"), first=("date", "min"), last=("date", "max"),
                                   above=("group", lambda g: (g == "above").sum()),
                                   inline=("group", lambda g: (g == "inline").sum()),
                                   below=("group", lambda g: (g == "below").sum())).to_string())
    res = attach_returns(ev, targets, macro_rule)
    res.to_parquet(out / "macro_event_returns.parquet", index=False)

    ab = abs_ratio(res, targets)
    ab.to_csv(out / "macro_abs_ratio.csv", index=False)
    print("\n== how much a release moves the market: mean |event-session return| / mean |return| of sessions on the "
          "same weekday in the same span")
    piv = ab.pivot(index="series", columns="target", values="ratio")[[c for c in MAIN_TARGETS if c in set(ab.target)]]
    print(piv.to_string(float_format=lambda v: f"{v:.2f}"))
    print("t of the excess |return|:")
    print(ab.pivot(index="series", columns="target", values="t")[piv.columns].to_string(float_format=lambda v: f"{v:.1f}"))
    ab21 = abs_ratio(res[pd.DatetimeIndex(res["session"]).year >= 2021], targets)
    ab21.to_csv(out / "macro_abs_ratio_2021.csv", index=False)
    print("\nsame, 2021 onwards (ratio / t):")
    p21 = ab21.pivot(index="series", columns="target", values="ratio")[piv.columns]
    t21 = ab21.pivot(index="series", columns="target", values="t")[piv.columns]
    print((p21.round(2).astype(str) + " / " + t21.round(1).astype(str)).to_string())

    st = surprise_table(res, targets)
    st.to_csv(out / "macro_surprise.csv", index=False)
    print("\n== surprise direction: event-session mean return (%, bp for yields) above / in line / below the forecast")
    for series in US_RELEASES + CN_RELEASES:
        g = st[st.series == series].set_index("target").reindex([t for t in targets if t in set(st.target)])
        g = g.dropna(how="all").reset_index()
        print(f"\n-- {series}")
        g = g[g.target.isin(MAIN_TARGETS + list(GROUPS) + ["上证50"])]
        print(fmt(g, ["target", "n_above", "n_below", "diff", "diff_t", "wdiff", "wdiff_t", "h1", "h1_t", "h2", "h2_t",
                      "s21", "s21_t", "diff5", "diff5_t", "diff20", "diff20_t"]))

    ft, f = fomc_table(res)
    ft.to_csv(out / "fomc.csv", index=False)
    print("\n== FOMC (decision day for the US, next A-share session)")
    print(fmt(ft[ft.target.isin(MAIN_TARGETS + ["科技成长", "金融地产"])], ["target", "key", "n", "ret", "t", "next5", "next20"]))
    surprises = f[(f.surprised != "none") & (f.target.isin(["沪深300", "标普500", "美债10年(bp)", "黄金"]))]
    print("\nFOMC decisions that differed from the forecast:")
    print(surprises.pivot_table(index=["date", "actual", "forecast", "previous"], columns="target", values="ret")
          .to_string(float_format=lambda v: f"{v:.2f}"))

    print("\n== the largest daily moves since 2015 (anchors for strength 3); daily |return| percentiles")
    for name in ["沪深300", "标普500"]:
        r = targets[name][1]
        r15 = r[r.index >= "2015-01-01"]
        q = r15.abs().quantile([0.5, 0.75, 0.9, 0.95, 0.99])
        print(name, "|ret| percentiles 50/75/90/95/99:", " ".join(f"{v:.2f}" for v in q))
        top = r15.reindex(r15.abs().sort_values(ascending=False).index[:25])
        print(" ".join(f"{d.date()}:{v:+.1f}" for d, v in top.items()))

    gpr = pd.read_excel(data / "downloads" / "data_gpr_daily_recent.xls")
    gpr = gpr.dropna(subset=["date"]).assign(date=lambda d: pd.to_datetime(d["date"])).set_index("date").sort_index()
    gpr = gpr[gpr.index >= "2004-01-01"]
    epu = pd.read_csv(data / "downloads" / "All_Daily_Policy_Data.csv")
    epu.index = pd.to_datetime(dict(year=epu.year, month=epu.month, day=epu.day))
    epu = epu["daily_policy_index"].sort_index()
    epu = epu[epu.index >= "2004-01-01"]
    for label, series, window, gap in [("GPR", gpr["GPRD"].astype(float), 365, 20),
                                       ("GPR-act", gpr["GPRD_ACT"].astype(float), 365, 20),
                                       ("EPU", epu.rolling(7).mean().dropna(), 365, 20)]:
        days = spikes(series, window, 0.95, gap)
        tab, sres = spike_study(days, targets, label)
        tab.to_csv(out / f"spikes_{label}.csv", index=False)
        sres.to_parquet(out / f"spikes_{label}.parquet", index=False)
        print(f"\n== {label} spikes (above the trailing-year 95th percentile, first day of each episode, {gap}-day gap): "
              f"{len(days)} episodes {days.min().date()}..{days.max().date()}")
        print(fmt(tab, ["target", "n", "pre2", "pre2_t", "ret", "ret_t", "next5", "next5_t", "next20", "next20_t",
                        "base20", "up20"]))

    labelled = gpr[gpr["event"].notna() & (gpr.index >= "2005-01-01")]
    print("\n== events named in the GPR file (2005+): returns around them")
    ev2 = pd.DataFrame({"series": "GPR-named", "date": labelled.index, "event": labelled["event"].astype(str).str[:40],
                        "gprd": labelled["GPRD"].round(0)})
    r2 = attach_returns(ev2, {k: v for k, v in targets.items() if k in ["沪深300", "标普500", "黄金", "原油"]},
                        lambda e, cal: (pd.Timestamp(e.date), False))
    piv2 = r2.pivot_table(index=["date", "event", "gprd"], columns="target", values=["pre", "ret", "next20"])
    print(piv2.to_string(float_format=lambda v: f"{v:.1f}"))


if __name__ == "__main__":
    main()
