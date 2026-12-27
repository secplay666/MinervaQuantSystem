"""Experiment 13 (2026-12-26): "大A 动量去哪了" (Bilibili BV1FSxS6VEUy) — news-day vs non-news-day returns.

Paper: A-share momentum is weak because on news days retail chase the winners (continuation) while
on non-news days institutions sell them back (reversal); the two cancel.  Decompose returns into a
news-day part and a non-news-day part:
  * sort stocks by past-6-month news-day return (quintiles);
  * next-month TOTAL return: top vs bottom about the same (no momentum);
  * next-month NEWS-DAY return: top > bottom (continuation);
  * next-month NON-NEWS-DAY return: top < bottom (winners fall back).
A "good news ratio" (positive news / all news) filter is said to restore a stable return.

Data limits: there is no stock-level news history (the news feed started 2026-11-24).  Proxy for a
"news day": the reaction session of a financial-report announcement (fin_income notice_date -> first
session after; 2016-04..2026-10, 16% of stock-months).  There is no text sentiment: "good news" is
proxied by the announcement reaction-day return > 0 (and the overnight gap > 0).

Monthly returns: ret21 (close-to-close, 21 sessions, from daily_monthly.npz) decomposed into
ann_ret1 (sum of reaction-day returns in the month) and ret21 - ann_ret1.  Next-month total also
shown as panel ret_1m_oo (open-to-open).

Usage: python exp13_news_momentum.py [data_dir] [data2_dir]
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

MIN_POOL = 200


def nw_tstat(x: np.ndarray, lags: int = 3) -> float:
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n < 12:
        return float("nan")
    e = x - x.mean()
    var = (e @ e) / n
    for lag in range(1, lags + 1):
        var += 2.0 * (1.0 - lag / (lags + 1.0)) * (e[lag:] @ e[:-lag]) / n
    return float(x.mean() / np.sqrt(var / n)) if var > 0 else float("nan")


def qcut(x: np.ndarray, ok: np.ndarray, nq: int = 5) -> np.ndarray:
    lab = np.full(len(x), -1, dtype=np.int8)
    idx = np.flatnonzero(ok & np.isfinite(x))
    if len(idx) < MIN_POOL:
        return lab
    order = idx[np.argsort(x[idx], kind="stable")]
    for i, c in enumerate(np.array_split(order, nq)):
        lab[c] = i + 1
    return lab


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "data"
    data2_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent / "data2"
    panel = np.load(data_dir / "panel.npz", allow_pickle=True)
    dm = np.load(data2_dir / "daily_monthly.npz", allow_pickle=True)
    universe, ret = panel["universe"], panel["ret_1m_oo"].astype(np.float64)
    fcap = panel["float_cap"].astype(np.float64)
    symbols, rows, sessions = [str(s) for s in panel["symbols"]], np.asarray(panel["rows"]), panel["sessions"]
    T, N = ret.shape
    months = np.array([sessions[r][:7] for r in rows])
    ret21 = dm["ret21"].astype(np.float64)
    n_ann = dm["n_ann"].astype(np.float64)
    ann_ret1 = dm["ann_ret1"].astype(np.float64)

    # announcement reaction-day signs per month (assigned like export_group2: r in (rows[k-1], rows[k]])
    ev = pd.read_csv(data2_dir / "announce_events.csv", parse_dates=["notice_date", "reaction_date"])
    sdates = np.array([str(s)[:10] for s in sessions])
    ridx = np.searchsorted(sdates, ev["reaction_date"].dt.strftime("%Y-%m-%d").to_numpy())
    si = pd.Series(symbols).reset_index().set_index(0)["index"]
    sii = ev["symbol"].astype(int).astype(str).str.zfill(6).map(si).to_numpy()
    kk = np.searchsorted(rows, ridx, side="left")
    keep = (kk < T) & (kk > 0) & (ridx > rows[np.maximum(kk - 1, 0)]) & np.isfinite(sii)
    pos_day = np.zeros((T, N), dtype=np.float32)
    pos_gap = np.zeros((T, N), dtype=np.float32)
    cnt_ev = np.zeros((T, N), dtype=np.float32)
    for k_, s_, d_, g_ in zip(kk[keep], sii[keep].astype(int), ev["day_ret"].to_numpy()[keep],
                               ev["gap"].to_numpy()[keep]):
        cnt_ev[k_, s_] += 1
        if np.isfinite(d_) and d_ > 0:
            pos_day[k_, s_] += 1
        if np.isfinite(g_) and g_ > 0:
            pos_gap[k_, s_] += 1

    # 6-month trailing sums (months h-5..h)
    def trail(x: np.ndarray, w: int = 6) -> np.ndarray:
        out = np.full_like(x, np.nan, dtype=np.float64)
        for h in range(w - 1, T):
            out[h] = x[h - w + 1:h + 1].sum(axis=0)
        return out

    valid = np.isfinite(ret21) & np.isfinite(ann_ret1)
    tot6 = trail(np.where(valid, ret21, 0.0))
    news6 = trail(np.where(valid, ann_ret1, 0.0))
    nonnews6 = tot6 - news6
    cnt6 = trail(cnt_ev.astype(np.float64))
    posd6 = trail(pos_day.astype(np.float64))
    posg6 = trail(pos_gap.astype(np.float64))
    nvalid6 = trail(valid.astype(np.float64))
    ok6 = valid & (nvalid6 >= 5)
    for a in (tot6, news6, nonnews6):
        a[~ok6] = np.nan

    scores = {
        "news_mom6": news6,
        "tot_mom6": tot6,
        "nonnews_mom6": nonnews6,
        "gnews_day": np.where(cnt6 >= 1, posd6 / np.maximum(cnt6, 1), np.nan),
        "gnews_gap": np.where(cnt6 >= 1, posg6 / np.maximum(cnt6, 1), np.nan),
    }

    recs = []
    quint_tables = {}
    for h in range(6, T - 1):
        ok = universe[h] & np.isfinite(ret[h]) & np.isfinite(tot6[h])
        if ok.sum() < MIN_POOL or months[h] < "2016-05":
            continue
        tot_n = ret[h]
        r21_n = ret21[h + 1]
        news_n = np.where(np.isfinite(ann_ret1[h + 1]), ann_ret1[h + 1], np.nan)
        nonnews_n = r21_n - news_n
        has_ann = n_ann[h + 1] > 0
        for sname, sc in scores.items():
            lab = qcut(sc[h], ok, 5)
            for q in range(1, 6):
                m = lab == q
                if m.sum() < 10:
                    continue
                ma = m & has_ann & np.isfinite(news_n)
                recs.append({"month": months[h], "score": sname, "q": q, "n": int(m.sum()),
                             "tot_oo": np.nanmean(tot_n[m]), "ret21": np.nanmean(r21_n[m]),
                             "news_all": np.nanmean(news_n[m]), "nonnews": np.nanmean(nonnews_n[m]),
                             "news_cond": np.nanmean(news_n[ma]) if ma.sum() >= 10 else np.nan,
                             "share_ann": has_ann[m].mean(), "n_cond": int(ma.sum())})
    R = pd.DataFrame(recs)
    R.to_csv(data_dir / "exp13_quintiles.csv", index=False)

    periods = {"2016-05..2026-10": ("2016-05", "2026-12"), "2016-05..2020-12": ("2016-05", "2020-12"),
               "2021-01..2026-10": ("2021-01", "2026-12")}
    summ = []
    for pname, (a, b) in periods.items():
        for sname in scores:
            d = R[(R.score == sname) & (R.month >= a) & (R.month <= b)]
            if d.empty:
                continue
            for col in ("tot_oo", "ret21", "news_all", "nonnews", "news_cond"):
                hi = d[d.q == 5].set_index("month")[col]
                lo = d[d.q == 1].set_index("month")[col]
                common = hi.index.intersection(lo.index)
                diff = (hi.loc[common] - lo.loc[common]).to_numpy()
                summ.append({"period": pname, "score": sname, "metric": col, "months": len(common),
                             "q5": hi.loc[common].mean() * 100, "q1": lo.loc[common].mean() * 100,
                             "q5_q1": diff.mean() * 100, "t": nw_tstat(diff)})
    S = pd.DataFrame(summ)
    S.to_csv(data_dir / "exp13_summary.csv", index=False)

    pd.set_option("display.width", 220)
    print("=== quintile means by score (2016-05..2026-10, % per month) ===")
    for sname in scores:
        d = R[(R.score == sname) & (R.month >= "2016-05")].groupby("q")[["n", "tot_oo", "ret21", "news_all", "nonnews", "news_cond", "share_ann"]].mean()
        print(f"\n-- {sname} (Q1 lowest, Q5 highest) --")
        print((d * 100).round(2).assign(n=d.n.round(0), share_ann=(d.share_ann * 100).round(1)).to_string())
    print("\n=== Q5 - Q1 (%, monthly; t) ===")
    print(S.round(2).to_string(index=False))

    # tug of war by size (proxy for price level): within news_mom6 Q5, small vs large float cap
    tug = []
    for h in range(6, T - 1):
        ok = universe[h] & np.isfinite(ret[h]) & np.isfinite(tot6[h]) & np.isfinite(fcap[h]) & (fcap[h] > 0)
        if ok.sum() < MIN_POOL or months[h] < "2016-05":
            continue
        lab = qcut(news6[h], ok, 5)
        m = lab == 5
        if m.sum() < 50:
            continue
        cap = fcap[h][m]
        small = cap <= np.nanquantile(cap, 0.3)
        large = cap >= np.nanquantile(cap, 0.7)
        r21_n = ret21[h + 1][m]
        news_n = ann_ret1[h + 1][m]
        nonnews_n = r21_n - news_n
        for grp, sel in (("small", small), ("large", large)):
            tug.append({"month": months[h], "group": grp, "n": int(sel.sum()),
                        "tot": np.nanmean(r21_n[sel]), "news": np.nanmean(news_n[sel]),
                        "nonnews": np.nanmean(nonnews_n[sel])})
    G = pd.DataFrame(tug)
    G.to_csv(data_dir / "exp13_tug.csv", index=False)
    print("\n=== news_mom6 top quintile: small vs large float cap, next month (%) ===")
    print((G.groupby("group")[["tot", "news", "nonnews"]].mean() * 100).round(2).to_string())
    for grp in ("small", "large"):
        d = G[G.group == grp]
        print(grp, "nonnews mean %.2f%% t %.2f" % (d.nonnews.mean() * 100, nw_tstat(d.nonnews.to_numpy())))


if __name__ == "__main__":
    main()
