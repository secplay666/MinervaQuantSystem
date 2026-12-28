"""exp23 benchmark (2026-12-28): the 27 existing panel factors on the same pool and the same conventions
as exp23 (universe, ret_1m_oo, decile LS all_ew, long-only excess, NW t 3 lags, rank IC). The panel
values are the production ones (winsorized, neutralized, direction applied), so this is the "what we
already have" column for the exp23 report.

Usage: python exp23_existing.py
"""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata

HERE = Path(__file__).resolve().parent
PERIODS = (("full", "2006-01", "2026-12"), ("2006-2012", "2006-01", "2012-12"),
           ("2013-2020", "2013-01", "2020-12"), ("2021-2023", "2021-01", "2023-12"),
           ("2024-2026", "2024-01", "2026-12"),
           ("2013-01+", "2013-01", "2026-12"),      # the MomSeason06YrPlus sample
           ("2016-05+", "2016-05", "2026-12"))      # the IdioVol3F sample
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


def rank_corr(a: np.ndarray, b: np.ndarray) -> float:
    x, y = rankdata(a), rankdata(b)
    xc, yc = x - x.mean(), y - y.mean()
    den = np.sqrt((xc @ xc) * (yc @ yc))
    return float(xc @ yc / den) if den > 0 else np.nan


def main() -> None:
    panel = np.load(HERE / "data" / "panel.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    values = panel["values"].astype(np.float64)
    factors = [str(f) for f in panel["factors"]]
    M = len(rows)
    recs = []
    for k in range(M):
        base = universe[k] & np.isfinite(ret[k])
        if base.sum() < MIN_POOL:
            continue
        for fi, fname in enumerate(factors):
            s = values[k, :, fi]
            ok = base & np.isfinite(s)
            if ok.sum() < MIN_POOL:
                continue
            idx = np.flatnonzero(ok)
            o = idx[np.argsort(s[idx], kind="stable")]
            ch = np.array_split(o, 10)
            r = ret[k]
            recs.append({"month": months[k], "factor": fname, "n": len(idx),
                         "ls": r[ch[-1]].mean() - r[ch[0]].mean(), "ex": r[ch[-1]].mean() - r[idx].mean(),
                         "ic": rank_corr(s[idx], r[idx])})
    D = pd.DataFrame(recs)
    out = []
    for name, g in D.groupby("factor", sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            out.append({"factor": name, "period": pname, "months": len(w),
                        "ls_mean": w.ls.mean() * 100, "ls_t": nw_tstat(w.ls.to_numpy()),
                        "ex_mean": w.ex.mean() * 100, "ex_t": nw_tstat(w.ex.to_numpy()),
                        "ic_mean": w.ic.mean() * 100, "ic_t": nw_tstat(w.ic.to_numpy())})
    S = pd.DataFrame(out)
    S.to_csv(HERE / "data" / "exp23_existing.csv", index=False)
    pd.set_option("display.width", 220)
    for pname, _, _ in PERIODS:
        part = S[S.period == pname].set_index("factor").reindex(factors).dropna(how="all")
        print(f"\n=== existing panel factors, {pname} — all_ew decile LS / long-only excess / rank IC ===")
        print(part[["months", "ls_mean", "ls_t", "ex_mean", "ex_t", "ic_mean", "ic_t"]].round(2).to_string())
    print("\nwrote data/exp23_existing.csv")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
