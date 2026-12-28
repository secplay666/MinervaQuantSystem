"""Experiment 21d (2026-12-28): robustness of the exp21 results to the suspicious notice dates of the
early fiscal years in the extended statement files.

Finding (checked on data4/fin_*_ext_q.csv): only 2-6% of FY2005-FY2009 annual reports have a
notice_date on or before the statutory deadline (fy+1-04-30), against 60-96% from FY2010 on. For those
years the vendor's notice_date is roughly a year later than the original disclosure, so avail = notice_date
is late (stale, never look-ahead). Consequence: in the months up to 2011-02 the pool's latest report is one
fiscal year older than it would have been in reality.

This script re-runs the summary statistics on the stored monthly results (exp21_monthly.csv, exp21_ic.csv)
excluding every month before 2011-03 (the first month where the pool no longer relies on FY<=2009 reports),
for the three sub-periods that lie entirely after the cut. Nothing else changes.

Usage: python exp21_robust.py
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
CUT = "2011-03"
PERIODS = (("2011-2026", CUT, "2026-12"), ("2011-2020", CUT, "2020-12"),
           ("2021-2023", "2021-01", "2023-12"), ("2024-2026", "2024-01", "2026-12"))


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


def main() -> None:
    D = pd.read_csv(HERE / "data" / "exp21_monthly.csv")
    I = pd.read_csv(HERE / "data" / "exp21_ic.csv")
    D = D[(D.variant == "all_ew") & (D.month >= CUT)]
    I = I[I.month >= CUT]
    rows = []
    for sig, g in D.groupby("signal", sort=False):
        g = g.sort_values("month")
        gi = I[I.signal == sig].sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            wi = gi[(gi.month >= a) & (gi.month <= b)]
            if len(w) < 12:
                continue
            rows.append({"signal": sig, "period": pname, "months": len(w),
                         "ls_mean": w.ls.mean() * 100, "ls_t": nw_tstat(w.ls.to_numpy()),
                         "ex_mean": w.long_excess.mean() * 100, "ex_t": nw_tstat(w.long_excess.to_numpy()),
                         "ic_mean": wi.ic.mean() * 100, "ic_t": nw_tstat(wi.ic.to_numpy())})
    S = pd.DataFrame(rows)
    S.to_csv(HERE / "data" / "exp21_robust.csv", index=False)
    pd.set_option("display.width", 220)
    for pname, _, _ in PERIODS:
        part = S[S.period == pname].set_index("signal")[
            ["months", "ls_mean", "ls_t", "ex_mean", "ex_t", "ic_mean", "ic_t"]].round(2)
        print(f"\n=== {pname} (months >= {CUT}): all_ew LS / long-only excess / rank IC ===")
        print(part.to_string())
    print("\nwrote data/exp21_robust.csv")


if __name__ == "__main__":
    main()
