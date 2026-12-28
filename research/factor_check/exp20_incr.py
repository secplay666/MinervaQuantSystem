"""Experiment 18b (2026-12-27): incremental check for the exp20 optional OSAP signals.

Within each month, on the universe (finite signal, finite factor), take ranks of the signal and of the
closest existing panel factors, regress rank(signal) on rank(factors) by OLS and keep the residual.
Then evaluate the residual the same way as exp16 (decile LS all_ew, NW t, IC), full / 2021-2023 /
2024-2026. If the signal is only a repackaging of existing factors the residual should lose its edge.

Also: "all27" = residual on all 27 existing panel factors at once.

Usage: python exp20_incr.py
"""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata

HERE = Path(__file__).resolve().parent
SIGNALS = ["Beta", "Coskewness", "CoskewACX", "ReturnSkew", "ReturnSkew3F", "IdioVolAHT", "BetaTailRisk"]
NEUTRAL = {
    "Beta": ["high_52w", "vol_60", "amplitude_20"],
    "Coskewness": ["high_52w", "vol_60", "amplitude_20"],
    "CoskewACX": ["ivol_60", "ln_float_mcap", "mom_12_1"],
    "ReturnSkew": ["max_20", "rev_1m", "amplitude_20"],
    "ReturnSkew3F": ["max_20", "pv_corr_20", "rev_1m"],
    "IdioVolAHT": ["ivol_60", "vol_60", "amplitude_20", "turn_20"],
    "BetaTailRisk": ["ln_float_mcap", "vol_60", "amplitude_20"],
}
PERIODS = (("full", "2006-01", "2026-12"), ("2021-2023", "2021-01", "2023-12"),
           ("2024-2026", "2024-01", "2026-12"))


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
    """OLS residual of rank(sig) on rank(facs) (facs [n, k])."""
    y = rank01(sig)
    X = np.column_stack([np.ones(len(y))] + [rank01(f) for f in facs.T])
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    return y - X @ beta


def main() -> None:
    p = np.load(HERE / "data" / "panel.npz", allow_pickle=True)
    s = np.load(HERE / "data" / "exp20_signals.npz", allow_pickle=True)
    sessions = np.array([str(x) for x in p["sessions"]])
    rows = np.asarray(p["rows"], dtype=np.int64)
    months = np.array([x[:7] for x in sessions[rows]])
    universe = p["universe"]
    ret = p["ret_1m_oo"].astype(np.float64)
    cap = p["float_cap"].astype(np.float64)
    fac_names = [str(f) for f in p["factors"]]
    vals = p["values"].astype(np.float64)
    M, N = universe.shape

    specs = []
    for sig in SIGNALS:
        specs.append((sig, sig + "~close", [fac_names.index(f) for f in NEUTRAL[sig]]))
        specs.append((sig, sig + "~all27", list(range(len(fac_names)))))

    recs, ic_recs = [], []
    for k in range(M):
        base = universe[k] & np.isfinite(ret[k])
        if base.sum() < 200:
            continue
        for sig, label, fidx in specs:
            sv = s[sig][k].astype(np.float64)
            ok = base & np.isfinite(sv)
            if ok.sum() < 200:
                continue
            F = vals[k][:, fidx]
            ok &= np.all(np.isfinite(F), axis=1)
            if ok.sum() < 200:
                continue
            idx = np.flatnonzero(ok)
            r = residual(sv[idx], F[idx])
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
    S.to_csv(HERE / "data" / "exp20_incr.csv", index=False)
    pd.set_option("display.width", 220)
    for pname, _, _ in PERIODS:
        part = S[S.period == pname].set_index(["signal", "spec"])[
            ["months", "ls_mean", "ls_t", "ls_pos", "ic_mean", "ic_t"]].round(2)
        print(f"\n=== {pname}: decile LS of rank-residual (all_ew, %/mo, NW t) and IC ===")
        print(part.to_string())
    print("\nwrote data/exp20_incr.csv")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
