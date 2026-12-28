"""Experiment 25b (2026-12-28): rank IC and correlations with the 27 existing panel factors for the
analyst signals of exp25_osap_analyst.py.

Reads data/exp25_signals.npz and data/panel.npz. For every month with at least MIN_POOL names in the pool
and in the signal (MIN_POOL_LOOSE for the binary ones): rank IC of the signed signal against ret_1m_oo, and
the rank correlation of the signal with each of the 27 processed factors (months with at least MIN_POOL
names having both).

Also checks that exp25_bh_ls.csv is empty (no analyst signal satisfies the sample rule), so the cumulative
BH families are unchanged.

Usage: python exp25_diag.py
"""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from exp25_osap_analyst import BINARY, CHECKS, FAMILY, MIN_POOL, MIN_POOL_LOOSE, PERIODS, rank_corr

HERE = Path(__file__).resolve().parent


def main() -> None:
    data = HERE / "data"
    panel = np.load(data / "panel.npz", allow_pickle=True)
    sig = np.load(data / "exp25_signals.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    values = panel["values"].astype(np.float64)
    factors = [str(f) for f in panel["factors"]]
    M = len(rows)
    names = [n for n in FAMILY + CHECKS if n in sig.files]
    missing = [n for n in FAMILY + CHECKS if n not in sig.files]
    assert not missing, f"signals missing from exp25_signals.npz: {missing}"

    ic_rows, corr_rows = [], []
    for k in range(M):
        base = universe[k] & np.isfinite(ret[k])
        if base.sum() < MIN_POOL:
            continue
        for name in names:
            s = sig[name][k].astype(np.float64)
            ok = base & np.isfinite(s) & np.isfinite(cap[k]) & (cap[k] > 0)
            if ok.sum() < (MIN_POOL_LOOSE if name in BINARY else MIN_POOL):
                continue
            ic_rows.append({"month": months[k], "signal": name, "n": int(ok.sum()),
                            "ic": rank_corr(s[ok], ret[k, ok])})
            if name in BINARY:
                continue
            for fi, fname in enumerate(factors):
                fv = values[k, :, fi]
                okf = ok & np.isfinite(fv)
                if okf.sum() >= MIN_POOL:
                    corr_rows.append({"month": months[k], "signal": name, "factor": fname,
                                      "corr": rank_corr(s[okf], fv[okf])})
    I = pd.DataFrame(ic_rows)
    I.to_csv(data / "exp25_ic.csv", index=False)
    out = []
    for name in names:
        g = I[I.signal == name].sort_values("month")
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
    IS.to_csv(data / "exp25_ic_summary.csv", index=False)
    C = pd.DataFrame(corr_rows).groupby(["signal", "factor"])["corr"].mean().unstack("signal")
    C.to_csv(data / "exp25_corr_existing.csv")

    bh = pd.read_csv(data / "exp25_bh_ls.csv")
    assert len(bh) == 0, f"exp25_bh_ls.csv is not empty: {bh.signal.tolist()}"
    print("exp25_bh_ls.csv is empty: no analyst signal satisfies the sample rule -> the cumulative BH "
          "families are unchanged")

    pd.set_option("display.width", 240)
    print("\n=== rank IC x100 (simple t) by period, primary signals ===")
    print(IS.set_index(["signal", "period"])[["months", "first", "n_med", "ic_mean", "ic_t", "ic_pos"]]
          .round(2).to_string())
    print("\n=== top rank correlations x100 with the 27 existing factors (mean over months) ===")
    for name in names:
        if name not in C.columns:
            continue
        c = C[name].dropna().reindex(C[name].dropna().abs().sort_values(ascending=False).index)
        print(f"{name:<26} " + ", ".join(f"{k} {v * 100:.1f}" for k, v in c.head(5).items()))
    print("\nwrote data/exp25_ic.csv, data/exp25_ic_summary.csv, data/exp25_corr_existing.csv")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
