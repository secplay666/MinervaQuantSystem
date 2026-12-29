"""Experiment 28b (2026-12-29): rank IC and correlations with the 27 existing panel factors for the 13F
signals of exp28_osap_13f.py.

Reads data/exp28_signals.npz and data/panel.npz. For every month with at least the sample minimum in the
universe and in the signal (MIN_POOL, MIN_POOL_LOOSE for the RIO family whose sample is one quintile of the
market, MIN_POOL_THIN for the two thin signals): rank IC of the signal against ret_1m_oo, and the rank
correlation of the signal with each of the 27 processed factors (pool only). Also writes data/exp28_bh_ic.csv
for the signals counted in the batch BH family (pool, full period), for exp28_bh_combined.py.

Usage: python exp28_diag.py
"""
from __future__ import annotations

import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from exp28_osap_13f import (CHECKS, FAMILY, LISTED_SIGNALS, LOOSE, MIN_POOL, MIN_POOL_LOOSE, MIN_POOL_THIN,
                            PERIODS, THIN, listed_universe, rank_corr)

HERE = Path(__file__).resolve().parent


def main() -> None:
    data = HERE / "data"
    panel = np.load(data / "panel.npz", allow_pickle=True)
    sig = np.load(data / "exp28_signals.npz", allow_pickle=True)
    facts = json.loads((data / "exp28_facts.json").read_text(encoding="utf-8"))
    sessions = np.array([str(s) for s in panel["sessions"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    values = panel["values"].astype(np.float64)
    factors = [str(f) for f in panel["factors"]]
    symbols = np.array([str(s) for s in panel["symbols"]])
    month_dates = pd.to_datetime([str(s) for s in sessions[rows]]).to_numpy("datetime64[ns]")
    M = len(rows)
    univs = {"pool": universe, "listed": listed_universe(symbols, month_dates, cap, ret)}

    names = [n for n in FAMILY + CHECKS if n in sig.files]
    missing = [n for n in FAMILY + CHECKS if n not in sig.files]
    assert not missing, f"signals missing from exp28_signals.npz: {missing}"
    assert facts["counted_bh"] == [n for n in FAMILY if n != "RIO_Disp"], facts["counted_bh"]

    ic_rows, corr_rows = [], []
    for k in range(M):
        for ukey, U in univs.items():
            base = U[k] & np.isfinite(ret[k])
            if base.sum() < MIN_POOL:
                continue
            for name in names:
                if ukey == "listed" and name not in LISTED_SIGNALS:
                    continue
                s = sig[name][k].astype(np.float64)
                ok = base & np.isfinite(s) & np.isfinite(cap[k]) & (cap[k] > 0)
                need = MIN_POOL_THIN if name in THIN else MIN_POOL_LOOSE if name in LOOSE else MIN_POOL
                if ok.sum() < need:
                    continue
                ic = rank_corr(s[ok], ret[k, ok])
                if not np.isfinite(ic):
                    continue
                ic_rows.append({"month": months[k], "signal": name, "universe": ukey, "n": int(ok.sum()),
                                "ic": ic})
                if ukey != "pool":
                    continue
                for fi, fname in enumerate(factors):
                    fv = values[k, :, fi]
                    okf = ok & np.isfinite(fv)
                    if okf.sum() >= need:
                        corr_rows.append({"month": months[k], "signal": name, "factor": fname,
                                          "corr": rank_corr(s[okf], fv[okf])})
    I = pd.DataFrame(ic_rows)
    I.to_csv(data / "exp28_ic.csv", index=False)
    out = []
    for (name, ukey), g in I.groupby(["signal", "universe"], sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            e = w.ic.to_numpy()
            e = e[np.isfinite(e)]
            var = float(np.var(e, ddof=1)) if len(e) > 1 else np.nan
            out.append({"signal": name, "universe": ukey, "period": pname, "months": len(w),
                        "first": w.month.iloc[0], "n_med": float(w.n.median()), "ic_mean": w.ic.mean() * 100,
                        "ic_t": (w.ic.mean() / np.sqrt(var / len(e))) if len(e) > 1 and var > 0 else np.nan,
                        "ic_pos": (w.ic > 0).mean() * 100})
    IS = pd.DataFrame(out)
    IS.to_csv(data / "exp28_ic_summary.csv", index=False)
    C = pd.DataFrame(corr_rows).groupby(["signal", "factor"])["corr"].mean().unstack("signal")
    C.to_csv(data / "exp28_corr_existing.csv")

    keep = facts["counted_bh"]
    full = IS[(IS.universe == "pool") & (IS.period == "full")].set_index("signal").reindex(keep)
    assert full.months.notna().all(), f"IC rows missing for counted signals: {full[full.months.isna()].index.tolist()}"
    bh_ic = pd.DataFrame({"signal": keep, "ic": full.ic_mean.to_numpy(), "ic_t": full.ic_t.to_numpy()})
    bh_ic.to_csv(data / "exp28_bh_ic.csv", index=False)

    pd.set_option("display.width", 240)
    print("=== rank IC x100 (simple t) by period ===")
    print(IS.set_index(["signal", "universe", "period"])[["months", "first", "n_med", "ic_mean", "ic_t", "ic_pos"]]
          .round(2).to_string())
    print("\n=== top rank correlations x100 with the 27 existing factors (pool, mean over months) ===")
    for name in names:
        if name not in C.columns:
            continue
        c = C[name].dropna().reindex(C[name].dropna().abs().sort_values(ascending=False).index)
        print(f"{name:<22} " + ", ".join(f"{k} {v * 100:.1f}" for k, v in c.head(5).items()))
    print("\nwrote data/exp28_ic.csv, data/exp28_ic_summary.csv, data/exp28_corr_existing.csv, "
          "data/exp28_bh_ic.csv")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
