"""Experiment 10 (2026-12-26): "follow the social security funds" (Bilibili BV1g7421d79s).

Rule from the video: hold a stock while >= 3 全国社保基金 portfolios are among its top-10 float
holders (十大流通股东); sell when the count drops below 3. The video rebalances weekly, equal
weight, 2014-2024: +140% vs CSI300 +52%, max drawdown 49%, almost all excess in 2017.

Our test (monthly, point-in-time): data2/holders/em_*.csv = Eastmoney top-10 float holders per
report period END_DATE with UPDATE_DATE = disclosure date. A stock's count for a report is known
from the latest UPDATE_DATE of that report. At each month-end h we use, for each stock, the latest
report (max END_DATE) whose disclosure date <= month-end. Holdings = stocks in the panel universe
with count >= 3; equal weight; next-month return = panel ret_1m_oo. Benchmark = equal-weight universe.

Also reported: thresholds 1..5 and count==0, subperiods, yearly excess, drawdown.

Usage: python exp10_social_security.py [data_dir] [data2_dir]
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

THRESH = 3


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


def mdd(monthly: np.ndarray) -> float:
    eq = np.cumprod(1 + monthly)
    return float((eq / np.maximum.accumulate(eq) - 1).min())


def load_ssf(holders_dir: Path) -> pd.DataFrame:
    parts = []
    for f in sorted(holders_dir.glob("em_*.csv")):
        h = pd.read_csv(f, dtype=str, usecols=["SECURITY_CODE", "HOLDER_NAME", "HOLDER_TYPE", "END_DATE", "UPDATE_DATE"])
        m = (h.HOLDER_TYPE == "全国社保基金") | h.HOLDER_NAME.str.contains("社保基金", na=False)
        h = h[m]
        if len(h):
            parts.append(h)
    s = pd.concat(parts, ignore_index=True)
    s["code"] = s["SECURITY_CODE"].str.zfill(6)
    s["END_DATE"] = s["END_DATE"].str[:10]
    s["UPDATE_DATE"] = s["UPDATE_DATE"].str[:10]
    g = s.groupby(["code", "END_DATE"]).agg(cnt=("HOLDER_NAME", "size"),
                                            disclosed=("UPDATE_DATE", "max")).reset_index()
    return g


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "data"
    data2_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent / "data2"
    panel = np.load(data_dir / "panel.npz", allow_pickle=True)
    ret = panel["ret_1m_oo"].astype(np.float64)
    universe = panel["universe"]
    sessions, rows = panel["sessions"], np.asarray(panel["rows"])
    syms = [str(s) for s in panel["symbols"]]
    sym_index = {s: i for i, s in enumerate(syms)}
    T, N = ret.shape
    months = np.array([sessions[r][:7] for r in rows])
    month_end = np.array([sessions[r] for r in rows])

    g = load_ssf(data2_dir / "holders")
    g = g[g.code.isin(sym_index)].copy()
    g["col"] = g.code.map(sym_index)
    g = g.sort_values(["disclosed", "END_DATE"]).reset_index(drop=True)
    print(f"social-security holder records: {len(g)} stock-reports, "
          f"{g.END_DATE.min()}..{g.END_DATE.max()}, disclosure {g.disclosed.min()}..{g.disclosed.max()}")
    print("reports per END_DATE (last 4):", g.END_DATE.value_counts().sort_index().tail(4).to_dict())
    print("count distribution (all stock-reports):", g.cnt.value_counts().sort_index().head(8).to_dict())
    print(f"share with count>=3: {(g.cnt >= 3).mean()*100:.1f}%")

    # walk forward point-in-time
    cur_cnt = np.full(N, -1, dtype=np.int16)   # -1 = no report known yet
    cur_end = np.full(N, "", dtype=object)
    ptr = 0
    recs = []
    disc = g.disclosed.to_numpy()
    for h in range(T):
        while ptr < len(g) and disc[ptr] <= month_end[h]:
            row = g.iloc[ptr]
            c = row.col
            if row.END_DATE >= cur_end[c]:
                cur_end[c] = row.END_DATE
                cur_cnt[c] = row.cnt
            ptr += 1
        ok = universe[h] & np.isfinite(ret[h])
        if ok.sum() < 200:
            continue
        known = ok & (cur_cnt >= 0)
        bench = ret[h][ok].mean()
        for th in (1, 2, 3, 4, 5):
            names = np.flatnonzero(known & (cur_cnt >= th))
            if len(names) < 5:
                continue
            r = ret[h, names].mean()
            recs.append({"month": months[h], "th": th, "ret": r, "bench": bench, "excess": r - bench,
                         "n": len(names), "n_known": int(known.sum())})
        names0 = np.flatnonzero(known & (cur_cnt == 0))
        if len(names0) >= 5:
            r = ret[h, names0].mean()
            recs.append({"month": months[h], "th": 0, "ret": r, "bench": bench, "excess": r - bench,
                         "n": len(names0), "n_known": int(known.sum())})
        # overlap with production top-100 not needed

    D = pd.DataFrame(recs)
    D.to_csv(data_dir / "exp10_monthly.csv", index=False)

    print("\n=== strategy by threshold (count >= th), equal weight, monthly ===")
    periods = (("2010-06..2026-10", "2010-06", "2026-12"), ("2010-06..2016-12", "2010-06", "2016-12"),
               ("2017-01..2020-12", "2017-01", "2020-12"), ("2021-01..2026-10", "2021-01", "2026-12"))
    rows_out = []
    for pname, a, b in periods:
        for th in (0, 1, 2, 3, 4, 5):
            w = D[(D.th == th) & (D.month >= a) & (D.month <= b)]
            if len(w) < 12:
                continue
            rows_out.append({
                "period": pname, "th": th, "months": len(w), "n_names": w.n.mean(),
                "ret": w.ret.mean() * 100, "bench": w.bench.mean() * 100,
                "excess": w.excess.mean() * 100, "excess_t": nw_tstat(w.excess.to_numpy()),
                "winrate": (w.excess > 0).mean() * 100,
                "cum": (np.prod(1 + w.ret) - 1) * 100, "bench_cum": (np.prod(1 + w.bench) - 1) * 100,
                "mdd": mdd(w.ret.to_numpy()) * 100,
            })
    S = pd.DataFrame(rows_out)
    S.to_csv(data_dir / "exp10_summary.csv", index=False)
    pd.set_option("display.width", 240)
    for pname, _, _ in periods:
        w = S[S.period == pname].set_index("th")
        print(f"\n--- {pname} ---")
        print(w[["months", "n_names", "ret", "bench", "excess", "excess_t", "winrate", "cum", "bench_cum",
                 "mdd"]].round(2).to_string())

    # yearly excess for threshold 3
    d3 = D[D.th == THRESH].copy()
    d3["year"] = d3.month.str[:4]
    yr = d3.groupby("year").agg(ret=("ret", lambda x: (np.prod(1 + x) - 1) * 100),
                                bench=("bench", lambda x: (np.prod(1 + x) - 1) * 100), months=("ret", "size"))
    yr["excess"] = yr.ret - yr.bench
    print(f"\n=== yearly returns, count >= {THRESH} ===")
    print(yr.round(1).to_string())

    # count distribution among known stocks, latest
    print("\nlatest month count distribution among known universe stocks:",
          pd.Series(cur_cnt[universe[T - 1] & (cur_cnt >= 0)]).value_counts().sort_index().to_dict())


if __name__ == "__main__":
    main()
