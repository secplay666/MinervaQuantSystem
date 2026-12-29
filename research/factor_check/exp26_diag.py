"""Experiment 26b (2026-12-29): rank IC and correlations with the 27 existing panel factors for the Event
signals of exp26_osap_event.py.

Reads data/exp26_signals.npz and data/panel.npz. For every month with at least MIN_POOL names in the
universe and in the signal (MIN_POOL_LOOSE for the signals whose sample is restricted by construction):
rank IC of the signed signal against ret_1m_oo, and the rank correlation of the signal with each of the 27
processed factors (pool only, continuous signals only). Also writes data/exp26_bh_ic.csv for the signals
counted in the batch BH family (pool, full period), for exp26_bh_combined.py.

Usage: python exp26_diag.py
"""
from __future__ import annotations

import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from exp26_osap_event import (BINARY, CHECKS, FAMILY, IPO_SIGNALS, LOOSE, MIN_POOL, MIN_POOL_LOOSE, PERIODS,
                              listed_universe, rank_corr)

HERE = Path(__file__).resolve().parent


def main() -> None:
    data = HERE / "data"
    panel = np.load(data / "panel.npz", allow_pickle=True)
    sig = np.load(data / "exp26_signals.npz", allow_pickle=True)
    facts = json.loads((data / "exp26_facts.json").read_text(encoding="utf-8"))
    sessions = np.array([str(s) for s in panel["sessions"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    symbols = np.array([str(s) for s in panel["symbols"]])
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    values = panel["values"].astype(np.float64)
    factors = [str(f) for f in panel["factors"]]
    M, N = universe.shape

    me = pd.to_datetime([str(s) for s in sessions[rows]])
    listed_u, _ = listed_universe(me, symbols, cap, ret)
    univs = {"pool": universe, "listed": listed_u}

    names = [n for n in FAMILY + CHECKS if n in sig.files]
    missing = [n for n in FAMILY + CHECKS if n not in sig.files]
    assert not missing, f"signals missing from exp26_signals.npz: {missing}"
    assert facts["counted_bh"] == [n for n in FAMILY if n not in ("ExchSwitch", "RDIPO")], facts["counted_bh"]

    ic_rows, corr_rows = [], []
    for k in range(M):
        for ukey, U in univs.items():
            base = U[k] & np.isfinite(ret[k])
            if base.sum() < MIN_POOL:
                continue
            for name in names:
                if ukey == "listed" and name not in IPO_SIGNALS:
                    continue
                s = sig[name][k].astype(np.float64)
                ok = base & np.isfinite(s) & np.isfinite(cap[k]) & (cap[k] > 0)
                if ok.sum() < (MIN_POOL_LOOSE if name in LOOSE else MIN_POOL):
                    continue
                ic = rank_corr(s[ok], ret[k, ok])
                if not np.isfinite(ic):        # the signal is constant in this month (e.g. no event)
                    continue
                ic_rows.append({"month": months[k], "signal": name, "universe": ukey, "n": int(ok.sum()),
                                "ic": ic})
                if ukey != "pool" or name in BINARY:
                    continue
                for fi, fname in enumerate(factors):
                    fv = values[k, :, fi]
                    okf = ok & np.isfinite(fv)
                    if okf.sum() >= MIN_POOL:
                        corr_rows.append({"month": months[k], "signal": name, "factor": fname,
                                          "corr": rank_corr(s[okf], fv[okf])})
    I = pd.DataFrame(ic_rows)
    I.to_csv(data / "exp26_ic.csv", index=False)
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
    IS.to_csv(data / "exp26_ic_summary.csv", index=False)
    C = pd.DataFrame(corr_rows).groupby(["signal", "factor"])["corr"].mean().unstack("signal")
    C.to_csv(data / "exp26_corr_existing.csv")

    # IC on the months that have a long-short record (all_ew, primary split) and on the months that do not:
    # the two can disagree when the event group is too small for a group comparison
    L = pd.read_csv(data / "exp26_monthly.csv")
    L = L[(L.variant == "all_ew") & (L.split.isin(["group", "count"]))][["month", "signal", "universe"]]
    L = L.drop_duplicates().assign(has_ls=1)
    I = I.merge(L, on=["month", "signal", "universe"], how="left")
    I["has_ls"] = I.has_ls.fillna(0).astype(int)
    I.to_csv(data / "exp26_ic.csv", index=False)
    part = []
    for (name, ukey, has), g in I.groupby(["signal", "universe", "has_ls"], sort=False):
        e = g.ic.to_numpy()
        var = float(np.var(e, ddof=1)) if len(e) > 1 else np.nan
        part.append({"signal": name, "universe": ukey, "has_ls": bool(has), "months": len(e),
                     "ic_mean": float(e.mean() * 100),
                     "ic_t": (float(e.mean() / np.sqrt(var / len(e))) if len(e) > 1 and var > 0 else np.nan),
                     "n_med": float(g.n.median())})
    PART = pd.DataFrame(part)
    PART.to_csv(data / "exp26_ic_by_ls.csv", index=False)

    keep = facts["counted_bh"]
    full = IS[(IS.universe == "pool") & (IS.period == "full")].set_index("signal").reindex(keep)
    assert full.months.notna().all(), f"IC rows missing for counted signals: {full[full.months.isna()].index.tolist()}"
    bh_ic = pd.DataFrame({"signal": keep, "ic": full.ic_mean.to_numpy(), "ic_t": full.ic_t.to_numpy()})
    bh_ic.to_csv(data / "exp26_bh_ic.csv", index=False)

    pd.set_option("display.width", 240)
    print("=== rank IC x100 (simple t) by period ===")
    print(IS.set_index(["signal", "universe", "period"])[["months", "first", "n_med", "ic_mean", "ic_t", "ic_pos"]]
          .round(2).to_string())
    print("\n=== rank IC x100 (simple t) on months with a long-short record vs months without ===")
    print(PART.set_index(["signal", "universe", "has_ls"])[["months", "n_med", "ic_mean", "ic_t"]]
          .round(2).to_string())
    print("\n=== top rank correlations x100 with the 27 existing factors (pool, mean over months) ===")
    for name in names:
        if name not in C.columns:
            continue
        c = C[name].dropna().reindex(C[name].dropna().abs().sort_values(ascending=False).index)
        print(f"{name:<12} " + ", ".join(f"{k} {v * 100:.1f}" for k, v in c.head(5).items()))
    print("\nwrote data/exp26_ic.csv, data/exp26_ic_summary.csv, data/exp26_ic_by_ls.csv, "
          "data/exp26_corr_existing.csv, data/exp26_bh_ic.csv")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
