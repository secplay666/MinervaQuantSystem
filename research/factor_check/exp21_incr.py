"""Experiment 21b (2026-12-28): incremental check for the exp21 OSAP accounting-cluster-3 signals.

Within each month, on the universe (finite signal, finite factors), take ranks of the signal and of the
closest existing panel factors (chosen from data/exp21_corr_existing.csv), regress rank(signal) on
rank(factors) by OLS and keep the residual. Then evaluate the residual the same way as exp21
(decile LS all_ew, NW t, IC), full / 2013-2020 / 2021-2023 / 2024-2026. If the signal is only a
repackaging of existing factors the residual should lose its edge.

Also: "all27" = residual on all 27 existing panel factors at once. Because the fundamental panel factors
only start in 2016-04 / 2017-03, every spec is restricted to the months where ALL 27 factors are finite
(the same ~114 months, 2017-04..2026-10) and a "~raw" spec (rank of the signal itself, no residual) is
evaluated on exactly that sample, so raw and residual numbers are directly comparable.

Usage: python exp21_incr.py
"""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata

HERE = Path(__file__).resolve().parent
SIGNALS = ["Accruals", "PctAcc", "PctTotAcc", "ChInv", "ChNWC", "ChNNCOA", "DelLTI", "DelNetFin",
           "InvestPPEInv", "GrLTNOA", "DelDRC", "grcapx", "OperProf", "OperProfRD", "CashProd", "Tax",
           "NetDebtPrice", "EBM", "BPEBM", "tang"]
NEUTRAL = {
    "Accruals": ["accruals", "leverage", "roa_ttm"],
    "PctAcc": ["accruals", "cfp_ttm", "roa_ttm"],
    "PctTotAcc": ["accruals", "roa_ttm", "leverage"],
    "ChInv": ["rev_yoy", "accruals", "roa_ttm"],
    "ChNWC": ["accruals", "cfp_ttm", "rev_yoy"],
    "ChNNCOA": ["rev_yoy", "ni_yoy", "accruals"],
    "DelLTI": ["ln_float_mcap", "accruals", "ep_ttm"],
    "DelNetFin": ["leverage", "cfp_ttm", "roa_ttm"],
    "InvestPPEInv": ["rev_yoy", "roa_ttm", "accruals", "bp"],
    "GrLTNOA": ["roa_ttm", "roe_ttm", "accruals"],
    "DelDRC": ["rev_yoy", "ni_yoy", "dni_yoy", "roe_ttm"],
    "grcapx": ["roa_ttm", "roe_ttm", "accruals", "bp"],
    "OperProf": ["roe_ttm", "roa_ttm", "ep_ttm", "gross_margin_ttm"],
    "OperProfRD": ["roa_ttm", "roe_ttm", "gross_margin_ttm", "ep_ttm"],
    "CashProd": ["bp", "sp_ttm", "cfp_ttm"],
    "Tax": ["roa_ttm", "roe_ttm", "ep_ttm", "accruals"],
    "NetDebtPrice": ["leverage", "roa_ttm", "ep_ttm", "bp"],
    "EBM": ["bp", "sp_ttm", "ep_ttm", "cfp_ttm"],
    "BPEBM": ["leverage", "roa_ttm", "ep_ttm", "bp"],
    "tang": ["roa_ttm", "roe_ttm", "leverage"],
}
PERIODS = (("full", "2006-01", "2026-12"), ("2013-2020", "2013-01", "2020-12"),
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


def rank01(v: np.ndarray) -> np.ndarray:
    return (rankdata(v) - 0.5) / len(v)


def residual(sig: np.ndarray, facs: np.ndarray) -> np.ndarray:
    """OLS residual of rank(sig) on rank(facs) (facs [n, k]; k = 0 -> rank(sig) itself)."""
    y = rank01(sig)
    X = np.column_stack([np.ones(len(y))] + [rank01(f) for f in facs.T])
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    return y - X @ beta


def main() -> None:
    p = np.load(HERE / "data" / "panel.npz", allow_pickle=True)
    s = np.load(HERE / "data" / "exp21_signals.npz", allow_pickle=True)
    sessions = np.array([str(x) for x in p["sessions"]])
    rows = np.asarray(p["rows"], dtype=np.int64)
    months = np.array([x[:7] for x in sessions[rows]])
    universe = p["universe"]
    ret = p["ret_1m_oo"].astype(np.float64)
    fac_names = [str(f) for f in p["factors"]]
    vals = p["values"].astype(np.float64)
    M, N = universe.shape

    all27 = list(range(len(fac_names)))
    specs = []
    for sig in SIGNALS:
        specs.append((sig, sig + "~raw", []))
        specs.append((sig, sig + "~close", [fac_names.index(f) for f in NEUTRAL[sig]]))
        specs.append((sig, sig + "~all27", all27))
    # DelDRC is the only signal of the batch that passes the gate on its raw value: check which single
    # existing factor its edge depends on (same sample as every other spec).
    for f in ("rev_yoy", "ni_yoy", "dni_yoy", "roe_ttm"):
        specs.append(("DelDRC", f"DelDRC~{f}", [fac_names.index(f)]))
    specs.append(("DelDRC", "DelDRC~growth3",
                  [fac_names.index(f) for f in ("rev_yoy", "ni_yoy", "dni_yoy")]))

    recs, ic_recs = [], []
    for k in range(M):
        base = universe[k] & np.isfinite(ret[k]) & np.all(np.isfinite(vals[k]), axis=1)
        if base.sum() < 200:
            continue
        for sig, label, fidx in specs:
            sv = s[sig][k].astype(np.float64)
            ok = base & np.isfinite(sv)
            if ok.sum() < 200:
                continue
            idx = np.flatnonzero(ok)
            F = vals[k][idx][:, fidx] if fidx else np.empty((len(idx), 0))
            r = residual(sv[idx], F)
            rr = ret[k, idx]
            order = idx[np.argsort(r, kind="stable")]
            chunks = np.array_split(order, 10)
            ls = ret[k, chunks[-1]].mean() - ret[k, chunks[0]].mean()
            ic = np.corrcoef(r, rr)[0, 1]
            recs.append({"month": months[k], "signal": sig, "spec": label, "n": len(idx), "ls": ls})
            ic_recs.append({"month": months[k], "signal": sig, "spec": label, "ic": ic})
    D = pd.DataFrame(recs)
    I = pd.DataFrame(ic_recs)
    out = []
    for (sig, spec), g in D.groupby(["signal", "spec"], sort=False):
        g = g.sort_values("month")
        gi = I[(I.signal == sig) & (I.spec == spec)].sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            wi = gi[(gi.month >= a) & (gi.month <= b)]
            if len(w) < 12:
                continue
            out.append({"signal": sig, "spec": spec, "period": pname, "months": len(w),
                        "ls_mean": w.ls.mean() * 100, "ls_t": nw_tstat(w.ls.to_numpy()),
                        "ls_pos": (w.ls > 0).mean() * 100,
                        "ic_mean": wi.ic.mean() * 100, "ic_t": nw_tstat(wi.ic.to_numpy())})
    S = pd.DataFrame(out)
    S.to_csv(HERE / "data" / "exp21_incr.csv", index=False)
    pd.set_option("display.width", 220)
    for pname, _, _ in PERIODS:
        part = S[S.period == pname].set_index(["signal", "spec"])[
            ["months", "ls_mean", "ls_t", "ls_pos", "ic_mean", "ic_t"]].round(2)
        print(f"\n=== {pname}: decile LS of rank-residual (all_ew, %/mo, NW t) and IC ===")
        print(part.to_string())
    print("\nwrote data/exp21_incr.csv")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
