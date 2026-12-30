"""Experiment 29b (2026-12-29): rank IC and correlations with the 27 existing panel factors for the batch-17
signals of exp29_osap_misc.py.

Reads data/exp29_signals.npz (raw values; the sign of SignalDoc is applied here) and data/panel.npz. For every
month with at least MIN_POOL names in the universe and in the signal: rank IC of the signal against
ret_1m_oo, and the rank correlation of the signal with each of the 27 processed factors (pool only). The
"listed" universe (every listed A-share) is used for the FirmAge and ShortInterest signals. Also writes
data/exp29_bh_ic.csv for the six family signals counted in the batch BH family (pool, full period).

Usage: python exp29_diag.py
"""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from exp29_osap_misc import (CHECKS, FAMILY, LISTED_SIGNALS, LOOSE, MIN_POOL, MIN_POOL_LOOSE, MIN_POOL_THIN,
                            PERIODS, SIGN, THIN)

HERE = Path(__file__).resolve().parent


def fast_rank_corr(a: np.ndarray, b: np.ndarray) -> float:
    x = rankdata(a)
    y = rankdata(b)
    xc, yc = x - x.mean(), y - y.mean()
    den = np.sqrt((xc @ xc) * (yc @ yc))
    return float(xc @ yc / den) if den > 0 else np.nan


def listed_universe(symbols: np.ndarray, month_dates: np.ndarray, cap: np.ndarray,
                    ret: np.ndarray) -> np.ndarray:
    """Every listed A-share with a float cap and a next-month return at each month end (all boards)."""
    inst = pd.read_csv(HERE / "data4" / "instruments.csv", dtype={"symbol": str})
    inst["list_date"] = pd.to_datetime(inst.list_date, errors="coerce")
    inst["delist_date"] = pd.to_datetime(inst.delist_date, errors="coerce")
    inst = inst.set_index("symbol").reindex(symbols)
    ld, dl = inst.list_date, inst.delist_date
    is_listed = ((ld.isna().to_numpy()[None, :] | (month_dates[:, None] >= ld.to_numpy("datetime64[ns]")[None, :]))
                 & (dl.isna().to_numpy()[None, :] | (month_dates[:, None] <= dl.to_numpy("datetime64[ns]")[None, :])))
    return is_listed & np.isfinite(cap) & (cap > 0) & np.isfinite(ret)


def main() -> None:
    data = HERE / "data"
    panel = np.load(data / "panel.npz", allow_pickle=True)
    sig = np.load(data / "exp29_signals.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    assert np.array_equal(np.array([str(x) for x in sig["months"]]), months), "exp29 months differ"
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    values = panel["values"].astype(np.float64)
    factors = [str(f) for f in panel["factors"]]
    symbols = np.array([str(s) for s in panel["symbols"]])
    month_dates = pd.to_datetime([str(s) for s in sessions[rows]]).to_numpy("datetime64[ns]")
    M = len(rows)
    univs = {"pool": universe, "listed": listed_universe(symbols, month_dates, cap, ret)}

    order = FAMILY + CHECKS
    missing = [n for n in order if n + "_raw" not in sig.files]
    assert not missing, f"signals missing from exp29_signals.npz: {missing}"
    S = {n: sig[n + "_raw"].astype(np.float64) * SIGN[n] for n in order}

    ic_rows, corr_rows = [], []
    for k in range(M):
        for ukey, U in univs.items():
            base = U[k] & np.isfinite(ret[k])
            if base.sum() < MIN_POOL:
                continue
            for name in order:
                if ukey == "listed" and name not in LISTED_SIGNALS:
                    continue
                s = S[name][k]
                ok = base & np.isfinite(s) & np.isfinite(cap[k]) & (cap[k] > 0)
                need = MIN_POOL_THIN if name in THIN else MIN_POOL_LOOSE if name in LOOSE else MIN_POOL
                if ok.sum() < need:
                    continue
                ic = fast_rank_corr(s[ok], ret[k, ok])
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
                                          "corr": fast_rank_corr(s[okf], fv[okf])})
    I = pd.DataFrame(ic_rows)
    I.to_csv(data / "exp29_ic.csv", index=False)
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
    IS.to_csv(data / "exp29_ic_summary.csv", index=False)
    C = pd.DataFrame(corr_rows).groupby(["signal", "factor"])["corr"].mean().unstack("signal")
    C.to_csv(data / "exp29_corr_existing.csv")

    full = IS[(IS.universe == "pool") & (IS.period == "full")].set_index("signal").reindex(FAMILY)
    assert full.months.notna().all(), f"IC rows missing for family signals: {full[full.months.isna()].index.tolist()}"
    bh_ic = pd.DataFrame({"signal": FAMILY, "ic": full.ic_mean.to_numpy(), "ic_t": full.ic_t.to_numpy()})
    bh_ic.to_csv(data / "exp29_bh_ic.csv", index=False)

    pd.set_option("display.width", 240)
    print("=== rank IC x100 (simple t) by period, pool ===")
    print(IS[IS.universe == "pool"].set_index(["signal", "period"])[
        ["months", "first", "n_med", "ic_mean", "ic_t", "ic_pos"]].round(2).to_string())
    print("\n=== rank IC x100 (simple t) by period, listed ===")
    print(IS[IS.universe == "listed"].set_index(["signal", "period"])[
        ["months", "first", "n_med", "ic_mean", "ic_t", "ic_pos"]].round(2).to_string())
    print("\n=== top rank correlations x100 with the 27 existing factors (pool, mean over months) ===")
    for name in order:
        if name not in C.columns:
            continue
        c = C[name].dropna()
        c = c.reindex(c.abs().sort_values(ascending=False).index)
        print(f"{name:<22} " + ", ".join(f"{k} {v * 100:.1f}" for k, v in c.head(5).items()))
    print("\nwrote data/exp29_ic.csv, data/exp29_ic_summary.csv, data/exp29_corr_existing.csv, "
          "data/exp29_bh_ic.csv")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
