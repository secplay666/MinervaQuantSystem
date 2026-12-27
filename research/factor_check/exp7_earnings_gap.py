"""Experiment 7 (2026-12-26): earnings announcement overnight gap (Bilibili BV1oe411v7As, "集合竞价与财报").

Paper (A-shares 2005-2019): for stocks that released a financial report last month, rank by the
overnight return of the first session after the notice (9:25 auction price vs previous close, AOR)
or by the intraday return (close vs open, AIR). Long top 20% / short bottom 20% of the announcers,
hold one month: ~10.86%/yr long-short; long-only top 20% alpha ~6%/yr. The overnight leg is the one
that absorbs the news; intraday is supposed to be unrelated.

Data: data2/announce_events.csv (fin_income notice_date -> reaction session r = first session after
notice; gap = open(r)/close(r-1)-1; intraday = close(r)/open(r)-1; day_ret = close(r)/close(r-1)-1).
Event assigned to month k with r in (rows[k-1], rows[k]]; next-month return = panel ret_1m_oo[k].
Only the latest notice within the month is used if a stock has several.

Signals: gap (raw), gap_adj (gap - same-day cross-sectional mean gap), intraday, intraday_adj,
day_ret, day_ret_adj.

Usage: python exp7_earnings_gap.py [data_dir] [data2_dir]
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

Q = 0.20
MIN_POOL = 40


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


def rank_ic(x: np.ndarray, y: np.ndarray) -> float:
    m = np.isfinite(x) & np.isfinite(y)
    if m.sum() < 20:
        return float("nan")
    rx = pd.Series(x[m]).rank().to_numpy()
    ry = pd.Series(y[m]).rank().to_numpy()
    if rx.std() == 0 or ry.std() == 0:
        return float("nan")
    return float(np.corrcoef(rx, ry)[0, 1])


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
    sess_index = {d: i for i, d in enumerate(sessions)}

    ev = pd.read_csv(data2_dir / "announce_events.csv", parse_dates=["notice_date", "reaction_date"])
    ev["sym"] = ev["symbol"].astype(int).astype(str).str.zfill(6)
    ev = ev[ev.sym.isin(sym_index)].copy()
    ev["col"] = ev.sym.map(sym_index)
    ev["r"] = ev["reaction_date"].dt.strftime("%Y-%m-%d").map(sess_index)
    ev = ev.dropna(subset=["r"]).copy()
    ev["r"] = ev["r"].astype(int)
    ev["k"] = np.searchsorted(rows, ev["r"].to_numpy(), side="left")
    prev_row = rows[np.maximum(ev["k"].to_numpy() - 1, 0)]
    ev = ev[(ev.k < T) & (ev.r > prev_row) & (ev.k > 0)].copy()

    # same-day market adjustment
    for col in ("gap", "intraday", "day_ret"):
        day_mean = ev.groupby("reaction_date")[col].transform("mean")
        ev[col + "_adj"] = ev[col] - day_mean

    # keep the latest notice in the month per (month row, stock); ties averaged
    ev = ev.sort_values(["k", "col", "notice_date"])
    last = ev.groupby(["k", "col"]).tail(1)[["k", "col", "notice_date"]]
    ev = ev.merge(last, on=["k", "col", "notice_date"], how="inner")
    agg = ev.groupby(["k", "col"], as_index=False)[
        ["gap", "gap_adj", "intraday", "intraday_adj", "day_ret", "day_ret_adj"]].mean()

    signals = ["gap", "gap_adj", "intraday", "intraday_adj", "day_ret", "day_ret_adj"]
    recs = []
    ic_rows = []
    for k in range(T):
        ok = universe[k] & np.isfinite(ret[k])
        if ok.sum() < 200:
            continue
        e = agg[(agg.k == k) & ok[agg.col.to_numpy()]].copy()
        if len(e) < MIN_POOL:
            continue
        e["ret"] = ret[k, e.col.to_numpy()]
        bench = ret[k][ok].mean()
        pool_bench = e.ret.mean()
        for s in signals:
            x = e[s].to_numpy()
            good = np.isfinite(x) & np.isfinite(e.ret.to_numpy())
            if good.sum() < MIN_POOL:
                continue
            xs, rs, cols = x[good], e.ret.to_numpy()[good], e.col.to_numpy()[good]
            order = np.argsort(xs, kind="stable")
            kk = max(int(round(len(order) * Q)), 1)
            lo, hi = order[:kk], order[-kk:]
            recs.append({
                "month": months[k], "signal": s, "n_pool": int(good.sum()),
                "long": rs[hi].mean(), "short": rs[lo].mean(), "ls": rs[hi].mean() - rs[lo].mean(),
                "long_excess": rs[hi].mean() - bench, "long_excess_pool": rs[hi].mean() - pool_bench,
                "bench": bench, "pool_bench": pool_bench,
            })
            ic_rows.append({"month": months[k], "signal": s, "ic": rank_ic(xs, rs)})

    D = pd.DataFrame(recs)
    IC = pd.DataFrame(ic_rows)
    D.to_csv(data_dir / "exp7_monthly.csv", index=False)
    IC.to_csv(data_dir / "exp7_ic.csv", index=False)

    periods = {"2016-05..2026-10": ("2016-05", "2026-12"),
               "2016-05..2020-12": ("2016-05", "2020-12"),
               "2021-01..2026-10": ("2021-01", "2026-12")}
    out = []
    for s in signals:
        d = D[D.signal == s]
        for pname, (a, b) in periods.items():
            w = d[(d.month >= a) & (d.month <= b)]
            if len(w) < 12:
                continue
            ic = IC[(IC.signal == s) & (IC.month >= a) & (IC.month <= b)].ic
            out.append({
                "signal": s, "period": pname, "months": len(w), "n_pool": w.n_pool.mean(),
                "long": w.long.mean() * 100, "short": w.short.mean() * 100,
                "ls": w.ls.mean() * 100, "ls_t": nw_tstat(w.ls.to_numpy()),
                "long_excess": w.long_excess.mean() * 100, "long_excess_t": nw_tstat(w.long_excess.to_numpy()),
                "long_excess_pool": w.long_excess_pool.mean() * 100,
                "long_excess_pool_t": nw_tstat(w.long_excess_pool.to_numpy()),
                "ic_mean": ic.mean() * 100, "ic_t": nw_tstat(ic.to_numpy()),
                "ls_winrate": (w.ls > 0).mean() * 100,
            })
    S = pd.DataFrame(out)
    S.to_csv(data_dir / "exp7_summary.csv", index=False)
    pd.set_option("display.width", 260)
    for pname in periods:
        w = S[S.period == pname].set_index("signal").reindex(signals).dropna(how="all")
        print(f"\n=== {pname} ===")
        print(w[["months", "n_pool", "long", "short", "ls", "ls_t", "long_excess", "long_excess_t",
                 "long_excess_pool", "long_excess_pool_t", "ic_mean", "ic_t", "ls_winrate"]].round(2).to_string())

    print("\nmean announcers per month (in universe):", D[D.signal == "gap"].n_pool.mean().round(0))
    print("months covered:", len(D[D.signal == "gap"]))


if __name__ == "__main__":
    main()
