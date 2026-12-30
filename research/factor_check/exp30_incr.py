"""Experiment 30c (2026-12-30): incremental check for the signals of exp30_osap_final.py.

Within each month, on the pool (finite signal, all 27 panel factors finite), take ranks of the signal and of
the chosen existing panel factors, regress rank(signal) on rank(factors) by OLS and keep the residual. Then
evaluate the residual the same way as the raw signal (all_ew, NW t, rank IC), full / 2006-2012 / 2013-2020 /
2021-2023 / 2024-2026. If the signal is only a repackaging of existing factors the residual should lose its
edge.

Specs per signal, all on the same sample (the pool names for which all 27 panel factors are finite):
  ~raw     the signal itself with its primary split (equal-count groups; for NumEarnIncrease the breakpoint
           split, which puts every zero-streak name in the bottom leg; for the binary ShareRepurchase the
           two groups)
  ~count   the signal itself with equal-count groups
  ~close   residual on the five closest factors (the largest mean rank correlations in
           data/exp30_corr_existing.csv), equal-count groups
  ~all27   residual on all 27 existing panel factors at once, equal-count groups

Two-valued signals (ShareRepurchase) are handled differently in ~close / ~all27. Their rank residual is the
mirror image of the fitted part inside each of the two groups (within-group rank correlation -1), so ranking
the residual measures the factors, not the signal, and neither its long-short nor its rank IC can be read.
For those the factor effect is instead taken out of the returns (OLS of the monthly return on the factor
ranks, same sample and month) and the same two groups are compared; the IC is the Pearson correlation of
the unranked residual (indicator minus its fit on the factor ranks) with the return ranks, which for the raw
0/1 signal equals its Spearman IC. data/exp30_incr_binary.csv holds the diagnostic behind this.

12 of the 27 panel factors start late (bp and leverage 2016-04, seven 2017-02, the three growth factors
2017-04), so this sample begins in 2017-04 and the raw numbers here are not the full-sample numbers of the
main run (those are in data/exp30_summary.csv). The raw and the residual numbers within this script are
comparable with each other.

Usage: python exp30_incr.py
"""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from exp30_osap_final import BINARY, FAMILY, MIN_GROUP, MIN_POOL, NQ, PERIODS, PRIMARY, SIGN, nw_tstat

HERE = Path(__file__).resolve().parent
SUMMARY_COLS = ["signal", "spec", "period", "months", "first", "n_med", "n_top_med", "n_bot_med", "ls_mean",
                "ls_t", "ls_pos", "ex_mean", "ex_t", "ic_mean", "ic_t"]


def rank01(v: np.ndarray) -> np.ndarray:
    return (rankdata(v) - 0.5) / len(v)


def residual(sig: np.ndarray, facs: np.ndarray) -> np.ndarray:
    """OLS residual of rank(sig) on rank(facs) (facs [n, k]; k = 0 -> rank(sig) itself)."""
    y = rank01(sig)
    X = np.column_stack([np.ones(len(y))] + [rank01(f) for f in facs.T])
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    return y - X @ beta


def legs(v: np.ndarray, name: str, split: str) -> tuple[np.ndarray, np.ndarray] | None:
    """Boolean top / bottom masks: "group" = the two values of a binary signal, "break" = >= upper quantile vs
    <= lower quantile (None when the two quantiles coincide), "count" = equal-count groups."""
    if split == "group":
        u = np.unique(v)
        if len(u) < 2:
            return None
        return v == u[-1], v == u[0]
    nq = NQ[name]
    if split == "break":
        lo, hi = np.quantile(v, [1.0 / nq, 1.0 - 1.0 / nq])
        if lo == hi:
            return None
        return v >= hi, v <= lo
    ch = np.array_split(np.argsort(v, kind="stable"), nq)
    top = np.zeros(len(v), bool); top[ch[-1]] = True
    bot = np.zeros(len(v), bool); bot[ch[0]] = True
    return top, bot


def design(facs: np.ndarray) -> np.ndarray:
    return np.column_stack([np.ones(len(facs))] + [rank01(f) for f in facs.T])


def pearson(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.corrcoef(a, b)[0, 1])


def within_group_rank(v: np.ndarray, one: np.ndarray) -> np.ndarray:
    out = np.zeros(len(v))
    for mask in (one, ~one):
        out[mask] = rankdata(v[mask]) / mask.sum()
    return out


def binary_residual(v: np.ndarray, facs: np.ndarray, rr: np.ndarray) -> dict | None:
    """Residual check for a two-valued signal: the factor effect is taken out of the returns (OLS of the
    return on the factor ranks, same month and sample) and the same two groups are compared."""
    top, bot = v == v.max(), v == v.min()
    if top.sum() < MIN_GROUP or bot.sum() < MIN_GROUP:
        return None
    X = design(facs)
    beta, *_ = np.linalg.lstsq(X, rr, rcond=None)
    adj = rr - X @ beta
    return {"n": len(v), "n_top": int(top.sum()), "n_bot": int(bot.sum()),
            "ls": float(adj[top].mean() - adj[bot].mean()),
            "long_excess": float(adj[top].mean() - adj.mean())}


def summarize(recs: list[dict], ic_recs: list[dict]) -> pd.DataFrame:
    """Per (signal, spec, period) summary of the monthly long-short / long-only excess / rank IC records."""
    if not recs:
        return pd.DataFrame(columns=SUMMARY_COLS)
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
    return pd.DataFrame(out)


def main() -> None:
    data = HERE / "data"
    p = np.load(data / "panel.npz", allow_pickle=True)
    s = np.load(data / "exp30_signals.npz", allow_pickle=True)
    sessions = np.array([str(x) for x in p["sessions"]])
    rows = np.asarray(p["rows"], dtype=np.int64)
    months = np.array([x[:7] for x in sessions[rows]])
    universe = p["universe"]
    ret = p["ret_1m_oo"].astype(np.float64)
    fac_names = [str(f) for f in p["factors"]]
    vals = p["values"].astype(np.float64)
    M, N = universe.shape
    all27 = list(range(len(fac_names)))

    corr = pd.read_csv(data / "exp30_corr_existing.csv", index_col=0)
    close = {}
    for name in FAMILY:
        c = corr[name].dropna()
        close[name] = [fac_names.index(f) for f in c.reindex(c.abs().sort_values(ascending=False).index).head(5).index]
    pd.DataFrame({"signal": FAMILY, "close_factors": [", ".join(fac_names[i] for i in close[n]) for n in FAMILY]}) \
        .to_csv(data / "exp30_incr_close.csv", index=False)

    recs, ic_recs, size_rows, bin_rows = [], [], [], []
    for k in range(M):
        # every spec of a signal uses the months in which all 27 factors are finite, so that the raw and the
        # residual numbers are computed on the same sample
        base = universe[k] & np.isfinite(ret[k]) & np.all(np.isfinite(vals[k]), axis=1)
        if base.sum() < MIN_POOL:
            continue
        for sig in FAMILY:
            sv = s[sig + "_raw"][k].astype(np.float64) * SIGN[sig]
            ok = base & np.isfinite(sv)
            if ok.sum() < MIN_POOL:
                continue
            idx = np.flatnonzero(ok)
            size_rows.append({"month": months[k], "signal": sig, "n": len(idx)})
            rr = ret[k, idx]
            count_split = "group" if sig in BINARY else "count"
            specs = [(sig + "~raw", [], PRIMARY[sig]), (sig + "~count", [], count_split),
                     (sig + "~close", close[sig], "count"), (sig + "~all27", all27, "count")]
            for label, fidx, split in specs:
                F = vals[k][idx][:, fidx] if fidx else np.empty((len(idx), 0))
                r = residual(sv[idx], F)
                if sig in BINARY and fidx:
                    # see the module docstring: the rank residual of a 0/1 signal is not usable
                    one = sv[idx] == sv[idx].max()
                    fit = design(F) @ np.linalg.lstsq(design(F), rank01(sv[idx]), rcond=None)[0]
                    bin_rows.append({"month": months[k], "signal": sig, "spec": label, "n": len(idx),
                                     "share_ones": float(one.mean()),
                                     "corr_fit_resid_within": pearson(within_group_rank(fit, one),
                                                                      within_group_rank(r, one)),
                                     "ic_rank_resid": pearson(rankdata(r), rankdata(rr)),
                                     "ic_level_resid": pearson(r, rankdata(rr)),
                                     "ic_raw": pearson(rankdata(sv[idx]), rankdata(rr))})
                    br = binary_residual(sv[idx], F, rr)
                    if br is None:
                        continue
                    recs.append({"month": months[k], "signal": sig, "spec": label, **br})
                    ic_recs.append({"month": months[k], "signal": sig, "spec": label,
                                    "ic": pearson(r, rankdata(rr))})
                    continue
                lg = legs(r, sig, split)
                if lg is None or lg[0].sum() < 5 or lg[1].sum() < 5:
                    continue
                top, bot = lg
                recs.append({"month": months[k], "signal": sig, "spec": label, "n": len(idx),
                             "n_top": int(top.sum()), "n_bot": int(bot.sum()),
                             "ls": rr[top].mean() - rr[bot].mean(),
                             "long_excess": rr[top].mean() - rr.mean()})
                ic_recs.append({"month": months[k], "signal": sig, "spec": label,
                                "ic": float(np.corrcoef(rankdata(r), rankdata(rr))[0, 1])})
    S = summarize(recs, ic_recs)
    S.to_csv(data / "exp30_incr.csv", index=False)
    Z = pd.DataFrame(size_rows)
    Z.to_csv(data / "exp30_incr_sample.csv", index=False)
    B = pd.DataFrame(bin_rows)
    if len(B):
        bo = B.groupby(["signal", "spec"], sort=False).agg(
            months=("month", "size"), share_ones=("share_ones", "mean"),
            corr_fit_resid_within=("corr_fit_resid_within", "mean"), corr_fit_resid_within_min=("corr_fit_resid_within", "min"),
            ic_rank_resid=("ic_rank_resid", "mean"), ic_level_resid=("ic_level_resid", "mean"),
            ic_raw=("ic_raw", "mean")).reset_index()
        for c in ("ic_rank_resid", "ic_level_resid", "ic_raw"):
            bo[c + "_t"] = bo[c] / (B.groupby(["signal", "spec"], sort=False)[c].std(ddof=1).to_numpy()
                                    / np.sqrt(bo.months.to_numpy()))
        bo.to_csv(data / "exp30_incr_binary.csv", index=False)
        assert (bo.corr_fit_resid_within_min > -1.0 - 1e-9).all() and (bo.corr_fit_resid_within < -0.999).all(), bo
    pd.set_option("display.width", 220)
    print("=== closest five factors per signal (mean rank correlation with the signal) ===")
    print(pd.read_csv(data / "exp30_incr_close.csv").to_string(index=False))
    print("\n=== sample of the residual check: months and median names per signal (all 27 factors finite) ===")
    print(Z.groupby("signal").agg(months=("month", "size"), first=("month", "min"), n_med=("n", "median"))
          .reindex(FAMILY).to_string())
    for pname, _, _ in PERIODS:
        part = S[S.period == pname].set_index(["signal", "spec"])[
            ["months", "first", "n_med", "n_top_med", "n_bot_med", "ls_mean", "ls_t", "ex_mean", "ex_t",
             "ic_mean", "ic_t"]].round(2)
        if len(part):
            print(f"\n=== {pname}: top - bottom of the raw signal and of its rank-residual (all_ew, %/mo, "
                  f"NW t) and IC ===")
            print(part.to_string())
    print("\nwrote data/exp30_incr.csv, data/exp30_incr_sample.csv, data/exp30_incr_close.csv"
          + (", data/exp30_incr_binary.csv" if len(B) else ""))
    if len(B):
        print("\n=== two-valued signals: why the rank residual is not used ===")
        print(bo.round(3).to_string(index=False))


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
