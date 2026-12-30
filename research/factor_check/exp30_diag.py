"""Experiment 30b (2026-12-30): rank IC and correlations with the 27 existing panel factors for the signals
of exp30_osap_final.py.

Reads data/exp30_signals.npz (raw values; the sign of SignalDoc is applied here) and data/panel.npz. For every
month with enough names in the universe and in the signal: rank IC of the signal against ret_1m_oo, and the
rank correlation of the signal with each of the 27 processed factors (pool only). Also writes
data/exp30_bh_ic.csv for the five family signals counted in the batch BH family (pool, full period).

Usage: python exp30_diag.py
"""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from exp30_osap_final import BINARY, CHECKS, FAMILY, MIN_POOL, MIN_POOL_LOOSE, PERIODS, SIGN

HERE = Path(__file__).resolve().parent


def fast_rank_corr(a: np.ndarray, b: np.ndarray) -> float:
    x = rankdata(a)
    y = rankdata(b)
    xc, yc = x - x.mean(), y - y.mean()
    den = np.sqrt((xc @ xc) * (yc @ yc))
    return float(xc @ yc / den) if den > 0 else np.nan


def main() -> None:
    data = HERE / "data"
    panel = np.load(data / "panel.npz", allow_pickle=True)
    sig = np.load(data / "exp30_signals.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    assert np.array_equal(np.array([str(x) for x in sig["months"]]), months), "exp30 months differ"
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    values = panel["values"].astype(np.float64)
    factors = [str(f) for f in panel["factors"]]
    M = len(rows)

    order = FAMILY + CHECKS
    missing = [n for n in order if n + "_raw" not in sig.files]
    assert not missing, f"signals missing from exp30_signals.npz: {missing}"
    S = {n: sig[n + "_raw"].astype(np.float64) * SIGN[n] for n in order}

    ic_rows, corr_rows = [], []
    for k in range(M):
        base = universe[k] & np.isfinite(ret[k])
        if base.sum() < MIN_POOL:
            continue
        for name in order:
            s = S[name][k]
            ok = base & np.isfinite(s) & np.isfinite(cap[k]) & (cap[k] > 0)
            need = MIN_POOL_LOOSE if name in BINARY else MIN_POOL
            if ok.sum() < need:
                continue
            ic = fast_rank_corr(s[ok], ret[k, ok])
            if not np.isfinite(ic):
                continue
            ic_rows.append({"month": months[k], "signal": name, "n": int(ok.sum()), "ic": ic})
            for fi, fname in enumerate(factors):
                fv = values[k, :, fi]
                okf = ok & np.isfinite(fv)
                if okf.sum() >= need:
                    corr_rows.append({"month": months[k], "signal": name, "factor": fname,
                                      "corr": fast_rank_corr(s[okf], fv[okf])})
    I = pd.DataFrame(ic_rows)
    I.to_csv(data / "exp30_ic.csv", index=False)
    out = []
    for name, g in I.groupby("signal", sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            e = w.ic.to_numpy()
            e = e[np.isfinite(e)]
            var = float(np.var(e, ddof=1)) if len(e) > 1 else np.nan
            out.append({"signal": name, "period": pname, "months": len(w), "first": w.month.iloc[0],
                        "n_med": float(w.n.median()), "ic_mean": w.ic.mean() * 100,
                        "ic_t": (w.ic.mean() / np.sqrt(var / len(e))) if len(e) > 1 and var > 0 else np.nan,
                        "ic_pos": (w.ic > 0).mean() * 100})
    IS = pd.DataFrame(out)
    IS.to_csv(data / "exp30_ic_summary.csv", index=False)
    C = pd.DataFrame(corr_rows).groupby(["signal", "factor"])["corr"].mean().unstack("signal")
    C.to_csv(data / "exp30_corr_existing.csv")

    full = IS[IS.period == "full"].set_index("signal").reindex(FAMILY)
    assert full.months.notna().all(), f"IC rows missing for family signals: {full[full.months.isna()].index.tolist()}"
    bh_ic = pd.DataFrame({"signal": FAMILY, "ic": full.ic_mean.to_numpy(), "ic_t": full.ic_t.to_numpy()})
    bh_ic.to_csv(data / "exp30_bh_ic.csv", index=False)

    pd.set_option("display.width", 240)
    print("=== rank IC x100 (simple t) by period, pool ===")
    print(IS.set_index(["signal", "period"])[
        ["months", "first", "n_med", "ic_mean", "ic_t", "ic_pos"]].round(2).to_string())
    print("\n=== top rank correlations x100 with the 27 existing factors (pool, mean over months) ===")
    for name in order:
        if name not in C.columns:
            continue
        c = C[name].dropna()
        c = c.reindex(c.abs().sort_values(ascending=False).index)
        print(f"{name:<26} " + ", ".join(f"{k} {v * 100:.1f}" for k, v in c.head(6).items()))
    print("\nwrote data/exp30_ic.csv, data/exp30_ic_summary.csv, data/exp30_corr_existing.csv, "
          "data/exp30_bh_ic.csv")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
