"""Experiment 6 (2026-12-26): purified reversal (Bilibili BV1HZ5K6ZEwS, "净化反转因子").

Paper: 1-month reversal mixes two noises: (1) the return earned on earnings-announcement reaction days,
(2) the industry's own past-month return. Removing them (IRX = announcement-adjusted industry-relative
reversal) raises the reversal t-stat from 1.68 to 2.54 (US data).

Signals tested each month (all "reversal scores": higher = more negative past return = long):
  REV        -ret21 (past 21 sessions, hfq close)
  REV5       -ret5  (past 5 sessions)
  INDREL     -(ret21 - industry mean ret21)
  EX         -ret21, pool = stocks that did NOT announce a financial report in the past month
  REVX       -(ret21 - announcement reaction-day return)          [announcers only adjusted]
  IRX        -(ret21 - ann reaction - industry mean)              (paper's main factor)
  IRX_noann  IRX, pool = non-announcers only
  REV_ann    -ret21, pool = announcers only (for comparison)

Announcement data (fin_income notice_date -> first session after notice) exists only from 2016-04,
so every announcement-related signal is reported from 2016-05 onward; REV/REV5/INDREL are reported
for the full sample as well.

Portfolio: decile long-short (long top 10% score, short bottom 10%, equal weight) and long-only
excess vs the equal-weight universe. Returns = panel ret_1m_oo (next-month, open to open).

Usage: python exp6_purified_reversal.py [data_dir] [data2_dir]
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

Q = 0.10
MIN_POOL = 100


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


def deciles(score: np.ndarray, ok: np.ndarray, q: float = Q):
    """Return (long mean score-rank, short...) actually returns index arrays of long (top q) and short (bottom q)."""
    idx = np.flatnonzero(ok & np.isfinite(score))
    if len(idx) < MIN_POOL:
        return None
    k = max(int(round(len(idx) * q)), 1)
    order = idx[np.argsort(score[idx], kind="stable")]
    return order[-k:], order[:k]


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "data"
    data2_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent / "data2"
    panel = np.load(data_dir / "panel.npz", allow_pickle=True)
    dm = np.load(data2_dir / "daily_monthly.npz", allow_pickle=True)
    ret = panel["ret_1m_oo"].astype(np.float64)
    universe = panel["universe"]
    sessions, rows = panel["sessions"], np.asarray(panel["rows"])
    T = ret.shape[0]
    months = np.array([sessions[r][:7] for r in rows])

    ret21 = dm["ret21"].astype(np.float64)
    ret5 = dm["ret5"].astype(np.float64)
    ind_id = dm["ind_id"].astype(np.int32)
    n_ann = dm["n_ann"].astype(np.float64)
    ann_ret1 = dm["ann_ret1"].astype(np.float64)
    assert np.array_equal(np.asarray(dm["rows"]), rows), "panel and daily_monthly rows differ"

    signals_all = ["REV", "REV5", "INDREL"]
    signals_ann = ["EX", "REVX", "IRX", "IRX_noann", "REV_ann"]
    recs = []
    decile_rows = []  # decile average returns for REV vs IRX (2016-05+)

    for h in range(T):
        ok = universe[h] & np.isfinite(ret[h]) & np.isfinite(ret21[h])
        if ok.sum() < 200:
            continue
        r = ret[h]
        ind = ind_id[h]
        # industry mean of raw ret21 among universe stocks
        ind_mean = np.full(ret.shape[1], np.nan)
        tmp = pd.Series(ret21[h][ok]).groupby(ind[ok]).transform("mean").to_numpy()
        ind_mean[ok] = tmp
        ann = n_ann[h] > 0
        ar = np.where(ann, ann_ret1[h], 0.0)

        sig = {
            "REV": (-ret21[h], ok),
            "REV5": (-ret5[h], ok),
            "INDREL": (-(ret21[h] - ind_mean), ok),
            "EX": (-ret21[h], ok & ~ann),
            "REVX": (-(ret21[h] - ar), ok),
            "IRX": (-(ret21[h] - ar - ind_mean), ok),
            "IRX_noann": (-(ret21[h] - ar - ind_mean), ok & ~ann),
            "REV_ann": (-ret21[h], ok & ann),
        }
        for name, (score, pool) in sig.items():
            d = deciles(score, pool)
            if d is None:
                continue
            long_i, short_i = d
            bench = r[pool].mean()
            rec = {
                "month": months[h], "signal": name, "n_pool": int(pool.sum()),
                "long": r[long_i].mean(), "short": r[short_i].mean(),
                "ls": r[long_i].mean() - r[short_i].mean(),
                "long_excess": r[long_i].mean() - bench,
                "bench": bench,
            }
            recs.append(rec)

        # decile table (pool = all ok) for REV and IRX, 2016-05+
        if months[h] >= "2016-05":
            for name in ("REV", "IRX"):
                score = sig[name][0]
                idx = np.flatnonzero(ok & np.isfinite(score))
                if len(idx) < MIN_POOL:
                    continue
                order = idx[np.argsort(score[idx], kind="stable")]
                for q_i, chunk in enumerate(np.array_split(order, 10)):
                    decile_rows.append({"month": months[h], "signal": name, "decile": q_i + 1,
                                        "ret": r[chunk].mean()})

    D = pd.DataFrame(recs)
    D.to_csv(data_dir / "exp6_monthly.csv", index=False)
    DEC = pd.DataFrame(decile_rows)

    periods = {
        "full 2006-2026": ("2006-01", "2026-12"),
        "2016-05..2026-10": ("2016-05", "2026-12"),
        "2016-05..2020-12": ("2016-05", "2020-12"),
        "2021-01..2026-10": ("2021-01", "2026-12"),
    }
    out = []
    for name in signals_all + signals_ann:
        d = D[D.signal == name]
        for pname, (a, b) in periods.items():
            w = d[(d.month >= a) & (d.month <= b)]
            if len(w) < 12:
                continue
            if name in signals_ann and pname == "full 2006-2026":
                continue  # announcements only exist from 2016-04; full-period rows would just repeat REV/INDREL
            out.append({
                "signal": name, "period": pname, "months": len(w), "n_pool": w.n_pool.mean(),
                "long": w.long.mean() * 100, "short": w.short.mean() * 100,
                "ls": w.ls.mean() * 100, "ls_t": nw_tstat(w.ls.to_numpy()),
                "long_excess": w.long_excess.mean() * 100, "long_excess_t": nw_tstat(w.long_excess.to_numpy()),
                "ls_winrate": (w.ls > 0).mean() * 100,
            })
    S = pd.DataFrame(out)
    S.to_csv(data_dir / "exp6_summary.csv", index=False)
    pd.set_option("display.width", 240)
    for pname in periods:
        w = S[S.period == pname].set_index("signal").reindex(signals_all + signals_ann).dropna(how="all")
        print(f"\n=== {pname} ===")
        print(w[["months", "n_pool", "long", "short", "ls", "ls_t", "long_excess", "long_excess_t",
                 "ls_winrate"]].round(2).to_string())

    # decile monotonicity (2016-05+)
    print("\n=== decile average next-month return (%) 2016-05+, pool = all universe ===")
    for name in ("REV", "IRX"):
        g = DEC[DEC.signal == name].groupby("decile").ret.mean() * 100
        print(name, g.round(2).to_dict(), "  (D1 = past winners = short end, D10 = past losers = long end)")
        print("   D10-D1 =", round(g[10] - g[1], 2))

    # average cross-sectional correlation between signals
    print("\n=== announcement share in universe ===")
    ann_share = (n_ann > 0)[universe & np.isfinite(ret)].mean()
    print(f"share of stock-months with an announcement in the past month: {ann_share*100:.1f}%")


if __name__ == "__main__":
    main()
