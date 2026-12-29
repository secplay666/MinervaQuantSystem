"""Experiment 28d (2026-12-29): incremental check for the exp28 13F signals.

Within each month, on the pool (finite signal, finite factors), take ranks of the signal and of the chosen
existing panel factors, regress rank(signal) on rank(factors) by OLS and keep the residual. Then evaluate the
residual the same way as the raw signal (group top - bottom for the RIO family, deciles for DelBreadth;
all_ew, NW t, rank IC), full / 2006-2012 / 2013-2020 / 2021-2023 / 2024-2026. If the signal is only a
repackaging of existing factors the residual should lose its edge.

Specs per signal, all on the same sample (the pool names for which all 27 panel factors are finite):
  ~raw     the signal itself with its own split (quintile groups for the RIO family, deciles for DelBreadth,
           terciles for IO_ShortInterest)
  ~raw10   the signal itself with deciles
  ~close   residual on the closest factors (from data/exp28_corr_existing.csv), deciles
  ~all27   residual on all 27 existing panel factors at once, deciles
  ~<name>  RIO_MB only: residual on that single factor, deciles

The 27 fundamental panel factors only start in 2016-04 / 2017-03, so this sample begins in 2017-04 and the
raw numbers here are not the full-sample numbers of the main run (those are in data/exp28_summary.csv). The
raw and the residual numbers within this script are comparable with each other. The residual of a five-valued
signal is continuous, so the residual specs are evaluated with deciles; ~raw10 is the raw signal with the
same split.

Usage: python exp28_incr.py
"""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from exp28_osap_13f import KIND, LOOSE, MIN_POOL, MIN_POOL_LOOSE, MIN_POOL_THIN, THIN, nw_tstat

HERE = Path(__file__).resolve().parent
SIGNALS = ["RIO_MB", "RIO_Volatility", "RIO_Turnover", "DelBreadth", "IO_ShortInterest"]
NEUTRAL = {
    "RIO_MB": ["roa_ttm", "roe_ttm", "gross_margin_ttm", "pv_corr_20", "bp"],
    "RIO_Volatility": ["roe_ttm", "pv_corr_20", "roa_ttm", "gross_margin_ttm", "vol_60"],
    "RIO_Turnover": ["roe_ttm", "roa_ttm", "ep_ttm", "turn_20"],
    "DelBreadth": ["mom_12_1", "ni_yoy", "dni_yoy", "ln_float_mcap"],
    "IO_ShortInterest": ["ln_float_mcap", "roe_ttm", "roa_ttm", "ep_ttm"],
}
# single-factor probes for the one signal that passes the gate on its raw value
PROBES = {"RIO_MB": ["bp", "roa_ttm", "roe_ttm", "pv_corr_20", "high_52w", "ln_float_mcap", "ep_ttm",
                     "gross_margin_ttm"]}
PERIODS = (("full", "2006-01", "2026-12"), ("2006-2012", "2006-01", "2012-12"),
           ("2013-2020", "2013-01", "2020-12"), ("2021-2023", "2021-01", "2023-12"),
           ("2024-2026", "2024-01", "2026-12"))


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
    s = np.load(HERE / "data" / "exp28_signals.npz", allow_pickle=True)
    sessions = np.array([str(x) for x in p["sessions"]])
    rows = np.asarray(p["rows"], dtype=np.int64)
    months = np.array([x[:7] for x in sessions[rows]])
    universe = p["universe"]
    ret = p["ret_1m_oo"].astype(np.float64)
    fac_names = [str(f) for f in p["factors"]]
    vals = p["values"].astype(np.float64)
    M, N = universe.shape
    all27 = list(range(len(fac_names)))

    def specs_for(sig: str) -> list[tuple[str, list[int], str]]:
        """(label, factor columns, split): split "primary" is the signal's own split, "decile" is deciles."""
        out = [(sig + "~raw", [], "primary"), (sig + "~raw10", [], "decile"),
               (sig + "~close", [fac_names.index(f) for f in NEUTRAL[sig]], "decile"),
               (sig + "~all27", all27, "decile")]
        for f in PROBES.get(sig, []):
            out.append((f"{sig}~{f}", [fac_names.index(f)], "decile"))
        return out

    recs, ic_recs, size_rows = [], [], []
    for k in range(M):
        # every spec of a signal uses the months in which all 27 factors are finite, so that the raw and the
        # residual numbers are computed on the same sample
        base = universe[k] & np.isfinite(ret[k]) & np.all(np.isfinite(vals[k]), axis=1)
        if base.sum() < MIN_POOL:
            continue
        for sig in SIGNALS:
            sv = s[sig][k].astype(np.float64)
            need = MIN_POOL_THIN if sig in THIN else MIN_POOL_LOOSE if sig in LOOSE else MIN_POOL
            ok = base & np.isfinite(sv)
            if ok.sum() < need:
                continue
            idx = np.flatnonzero(ok)
            size_rows.append({"month": months[k], "signal": sig, "n": len(idx)})
            rr = ret[k, idx]
            for label, fidx, split in specs_for(sig):
                F = vals[k][idx][:, fidx] if fidx else np.empty((len(idx), 0))
                r = residual(sv[idx], F)
                if split == "primary" and KIND[sig] == "quint":
                    uniq = np.unique(r)
                    if len(uniq) < 2:
                        continue
                    top, bot = r == uniq[-1], r == uniq[0]
                    n_top, n_bot = int(top.sum()), int(bot.sum())
                else:
                    nq = 3 if KIND[sig] == "tercile" else 10
                    ch = np.array_split(np.argsort(r, kind="stable"), nq)
                    top = np.zeros(len(idx), bool); top[ch[-1]] = True
                    bot = np.zeros(len(idx), bool); bot[ch[0]] = True
                    n_top, n_bot = len(ch[-1]), len(ch[0])
                if n_top < 5 or n_bot < 5:
                    continue
                recs.append({"month": months[k], "signal": sig, "spec": label, "n": len(idx),
                             "n_top": n_top, "n_bot": n_bot, "ls": rr[top].mean() - rr[bot].mean(),
                             "long_excess": rr[top].mean() - rr.mean()})
                ic_recs.append({"month": months[k], "signal": sig, "spec": label,
                                "ic": float(np.corrcoef(rankdata(r), rankdata(rr))[0, 1])})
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
                        "first": w.month.iloc[0], "n_med": float(w.n.median()),
                        "n_top_med": float(w.n_top.median()), "n_bot_med": float(w.n_bot.median()),
                        "ls_mean": w.ls.mean() * 100, "ls_t": nw_tstat(w.ls.to_numpy()),
                        "ls_pos": (w.ls > 0).mean() * 100,
                        "ex_mean": w.long_excess.mean() * 100, "ex_t": nw_tstat(w.long_excess.to_numpy()),
                        "ic_mean": wi.ic.mean() * 100, "ic_t": nw_tstat(wi.ic.to_numpy())})
    S = pd.DataFrame(out)
    S.to_csv(HERE / "data" / "exp28_incr.csv", index=False)
    Z = pd.DataFrame(size_rows)
    Z.to_csv(HERE / "data" / "exp28_incr_sample.csv", index=False)
    pd.set_option("display.width", 220)
    print("=== sample of the residual check: months and median names per signal (all 27 factors finite) ===")
    print(Z.groupby("signal").agg(months=("month", "size"), first=("month", "min"), n_med=("n", "median"))
          .reindex(SIGNALS).to_string())
    for pname, _, _ in PERIODS:
        part = S[S.period == pname].set_index(["signal", "spec"])[
            ["months", "first", "n_med", "n_top_med", "n_bot_med", "ls_mean", "ls_t", "ex_mean", "ex_t",
             "ic_mean", "ic_t"]].round(2)
        if len(part):
            print(f"\n=== {pname}: top - bottom of the raw signal and of its rank-residual (all_ew, %/mo, "
                  f"NW t) and IC ===")
            print(part.to_string())
    print("\nwrote data/exp28_incr.csv, data/exp28_incr_sample.csv")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
