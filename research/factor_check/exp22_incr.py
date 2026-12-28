"""Experiment 22b (2026-12-28): incremental check for the exp22 OSAP trading signals.

Within each month, on the universe (finite signal, finite factors), take ranks of the signal and of the
closest existing panel factors (chosen from data/exp22_corr_existing.csv), regress rank(signal) on
rank(factors) by OLS and keep the residual. Then evaluate the residual the same way as exp22
(decile LS all_ew, NW t, IC), full / 2006-2012 / 2013-2020 / 2021-2023 / 2024-2026.

Unlike exp21, the closest existing factors here are all long-history price/volume factors (turn_20,
amihud_20, vol_60, turn_vol_20, ln_float_mcap, ...), so the "~close" specs keep the full sample.

"~all27" (residual on all 27 existing factors) can only run where every fundamental factor is finite
(2017-04..2026-10, ~115 months), so it gets its own same-sample benchmarks on that sample:
  ~raw27   the raw signal on exactly the all27 sample
  ~all27   residual on all 27

ShareVol is binary (two values), so a decile sort of its rank is not comparable with the group comparison
used in exp22; for it only "~raw" is reported, with the same long/short groups as exp22 (top = the group
with the higher signed value), and no residual specs.

Usage: python exp22_incr.py
"""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata

HERE = Path(__file__).resolve().parent
SIGNALS = ["DolVol", "Illiquidity", "ShareVol", "std_turn", "VolSD", "zerotrade1M", "zerotrade6M",
           "zerotrade12M", "VolMkt", "VolumeTrend", "ShareVol_cont", "zerotrade6M_susp"]
NEUTRAL = {
    "DolVol": ["ln_float_mcap", "amihud_20", "turn_20", "vol_60"],
    "Illiquidity": ["ln_float_mcap", "amihud_20", "turn_20"],
    "ShareVol": ["ln_float_mcap", "amihud_20", "vol_60"],
    "std_turn": ["ln_float_mcap", "amihud_20", "turn_20", "turn_vol_20"],
    "VolSD": ["roa_ttm", "roe_ttm", "ln_float_mcap", "amihud_20"],
    "zerotrade1M": ["turn_20", "turn_vol_20", "amihud_20", "vol_60"],
    "zerotrade6M": ["turn_20", "amihud_20", "vol_60", "turn_vol_20"],
    "zerotrade12M": ["turn_20", "amihud_20", "vol_60", "ln_float_mcap"],
    "VolMkt": ["amihud_20", "turn_20", "ln_float_mcap", "high_52w"],
    "VolumeTrend": ["turn_20", "amihud_20", "vol_60", "ivol_60"],
    "ShareVol_cont": ["turn_20", "amihud_20", "vol_60", "turn_vol_20"],
    "zerotrade6M_susp": ["turn_20", "amihud_20", "vol_60", "turn_vol_20"],
}
PERIODS = (("full", "2006-01", "2026-12"), ("2006-2012", "2006-01", "2012-12"),
           ("2013-2020", "2013-01", "2020-12"), ("2021-2023", "2021-01", "2023-12"),
           ("2024-2026", "2024-01", "2026-12"))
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
    s = np.load(HERE / "data" / "exp22_signals.npz", allow_pickle=True)
    sessions = np.array([str(x) for x in p["sessions"]])
    rows = np.asarray(p["rows"], dtype=np.int64)
    months = np.array([x[:7] for x in sessions[rows]])
    universe = p["universe"]
    ret = p["ret_1m_oo"].astype(np.float64)
    fac_names = [str(f) for f in p["factors"]]
    vals = p["values"].astype(np.float64)
    M, N = universe.shape
    all27 = list(range(len(fac_names)))
    f27_ok = np.array([np.all(np.isfinite(vals[k]), axis=1) for k in range(M)])

    # (signal, label, factor indices, restrict to the all-factors-finite sample)
    specs = []
    for sig in SIGNALS:
        specs.append((sig, "~raw", [], False))
        specs.append((sig, "~close", [fac_names.index(f) for f in NEUTRAL[sig]], False))
        specs.append((sig, "~raw27", [], True))
        specs.append((sig, "~all27", all27, True))

    recs, ic_recs = [], []
    for k in range(M):
        base0 = universe[k] & np.isfinite(ret[k])
        if base0.sum() < MIN_POOL:
            continue
        for sig, label, fidx, need27 in specs:
            sv = s[sig][k].astype(np.float64)
            ok = base0 & np.isfinite(sv)
            if need27:
                ok &= f27_ok[k]
            if ok.sum() < MIN_POOL:
                continue
            F = vals[k][:, fidx]
            ok &= np.all(np.isfinite(F), axis=1)
            if ok.sum() < MIN_POOL:
                continue
            idx = np.flatnonzero(ok)
            rr = ret[k, idx]
            if len(np.unique(sv[idx])) <= 2:
                # binary signal: same group comparison as exp22, no residual specs
                if label != "~raw":
                    continue
                uniq = np.unique(sv[idx])
                if len(uniq) < 2:
                    continue
                top, bot = sv[idx] == uniq[-1], sv[idx] == uniq[0]
                ls = rr[top].mean() - rr[bot].mean()
                ic = np.corrcoef(rank01(sv[idx]), rr)[0, 1]
            else:
                r = residual(sv[idx], F[idx])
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
    S.to_csv(HERE / "data" / "exp22_incr.csv", index=False)
    pd.set_option("display.width", 220)
    for pname, _, _ in PERIODS:
        part = S[S.period == pname].set_index(["signal", "spec"])[
            ["months", "ls_mean", "ls_t", "ls_pos", "ic_mean", "ic_t"]].round(2)
        print(f"\n=== {pname}: decile LS (all_ew, %/mo, NW t) and IC — raw, residual on closest factors, "
              f"and the all27 sample (raw27 / all27) ===")
        print(part.to_string())
    print("\nwrote data/exp22_incr.csv")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
