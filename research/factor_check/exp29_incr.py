"""Experiment 29c (2026-12-29): incremental check for the batch-17 signals of exp29_osap_misc.py.

Within each month, on the pool (finite signal, all 27 panel factors finite), take ranks of the signal and of
the chosen existing panel factors, regress rank(signal) on rank(factors) by OLS and keep the residual. Then
evaluate the residual the same way as the raw signal (all_ew, NW t, rank IC), full / 2006-2012 / 2013-2020 /
2021-2023 / 2024-2026. If the signal is only a repackaging of existing factors the residual should lose its
edge.

Specs per signal, all on the same sample (the pool names for which all 27 panel factors are finite):
  ~raw     the signal itself with its primary split (break for ShortInterest and the Herf family, equal-count
           groups for betaVIX and FirmAge)
  ~count   the signal itself with equal-count groups
  ~close   residual on the five closest factors (the largest mean rank correlations in
           data/exp29_corr_existing.csv), equal-count groups
  ~all27   residual on all 27 existing panel factors at once, equal-count groups

12 of the 27 panel factors start late (bp and leverage 2016-04, seven 2017-02, the three growth factors
2017-04), so this sample begins in 2017-04 and the raw numbers here are not the full-sample numbers of the
main run (those are in data/exp29_summary.csv). The raw and the residual numbers within this script are
comparable with each other.

listed_check() does the same for the two signals that are also evaluated on every listed A-share
(ShortInterest, FirmAge), with these specs (each residual paired with the raw signal on the same sample):
  ~raw_l          all listed names, the primary split
  ~count_l        all listed names, equal-count groups (the "break" split of ShortInterest puts every
                  zero-lending name into the top leg)
  ~cap_l          all listed names, residual on ln(float cap) of the panel, equal-count groups
  ~raw_l_mcap / ~mcap_l            names with a panel ln_float_mcap value, residual on ln_float_mcap
  ~raw_l_price14 / ~price14_l      names with all 14 price / trading factors, residual on those 14
The panel's factor values exist for only 31-51% of the listed names outside the pool, so the last two pairs
are samples close to the pool; ln(float cap) is the size control that covers the whole listed universe.

Usage: python exp29_incr.py
"""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from exp29_diag import listed_universe
from exp29_osap_misc import FAMILY, MIN_POOL, NQ, PERIODS, PRIMARY, SIGN, nw_tstat

HERE = Path(__file__).resolve().parent
FUNDAMENTAL = ["bp", "cfp_ttm", "dy_ttm", "ep_ttm", "sp_ttm", "accruals", "gross_margin_ttm", "leverage",
               "roa_ttm", "roe_ttm", "dni_yoy", "ni_yoy", "rev_yoy"]
LISTED_SIGNALS = ["ShortInterest", "FirmAge"]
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
    """Boolean top / bottom masks: "break" = >= upper quantile vs <= lower quantile (None when the two
    quantiles coincide), "count" = equal-count groups."""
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
    s = np.load(data / "exp29_signals.npz", allow_pickle=True)
    sessions = np.array([str(x) for x in p["sessions"]])
    rows = np.asarray(p["rows"], dtype=np.int64)
    months = np.array([x[:7] for x in sessions[rows]])
    universe = p["universe"]
    ret = p["ret_1m_oo"].astype(np.float64)
    fac_names = [str(f) for f in p["factors"]]
    vals = p["values"].astype(np.float64)
    M, N = universe.shape
    all27 = list(range(len(fac_names)))

    corr = pd.read_csv(data / "exp29_corr_existing.csv", index_col=0)
    close = {}
    for name in FAMILY:
        c = corr[name].dropna()
        close[name] = [fac_names.index(f) for f in c.reindex(c.abs().sort_values(ascending=False).index).head(5).index]
    pd.DataFrame({"signal": FAMILY, "close_factors": [", ".join(fac_names[i] for i in close[n]) for n in FAMILY]}) \
        .to_csv(data / "exp29_incr_close.csv", index=False)

    recs, ic_recs, size_rows = [], [], []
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
            specs = [(sig + "~raw", [], PRIMARY[sig]), (sig + "~count", [], "count"),
                     (sig + "~close", close[sig], "count"), (sig + "~all27", all27, "count")]
            for label, fidx, split in specs:
                F = vals[k][idx][:, fidx] if fidx else np.empty((len(idx), 0))
                r = residual(sv[idx], F)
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
    S.to_csv(data / "exp29_incr.csv", index=False)
    Z = pd.DataFrame(size_rows)
    Z.to_csv(data / "exp29_incr_sample.csv", index=False)
    pd.set_option("display.width", 220)
    print("=== closest five factors per signal (mean rank correlation with the signal) ===")
    print(pd.read_csv(data / "exp29_incr_close.csv").to_string(index=False))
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
    print("\nwrote data/exp29_incr.csv, data/exp29_incr_sample.csv, data/exp29_incr_close.csv")


def listed_check() -> None:
    """ShortInterest and FirmAge on every listed A-share: the raw signal and its rank-residual on ln(float cap)
    (all listed names), on the panel's ln_float_mcap and on the 14 price / trading factors (those two samples
    are close to the pool, because the panel's factor values exist for only 31-51% of the names outside the
    pool), each residual paired with the raw signal on the same sample. Also the equal-count version of the raw
    signal on all listed names (the "break" split of ShortInterest puts every zero-lending name, 45-88% of the
    market, into one leg) and the yearly share of zero-lending names."""
    data = HERE / "data"
    p = np.load(data / "panel.npz", allow_pickle=True)
    s = np.load(data / "exp29_signals.npz", allow_pickle=True)
    sessions = np.array([str(x) for x in p["sessions"]])
    rows = np.asarray(p["rows"], dtype=np.int64)
    months = np.array([x[:7] for x in sessions[rows]])
    symbols = np.array([str(x) for x in p["symbols"]])
    month_dates = pd.to_datetime([str(x) for x in sessions[rows]]).to_numpy("datetime64[ns]")
    ret = p["ret_1m_oo"].astype(np.float64)
    cap = p["float_cap"].astype(np.float64)
    fac_names = [str(f) for f in p["factors"]]
    vals = p["values"].astype(np.float64)
    M = len(rows)
    L = listed_universe(symbols, month_dates, cap, ret)
    # the listed universe is defined by cap > 0, so the log is finite for every name in it
    ln_cap = np.where(cap > 0, np.log(np.where(cap > 0, cap, 1.0)), np.nan)
    mcap_i = fac_names.index("ln_float_mcap")
    price_i = [i for i, f in enumerate(fac_names) if f not in FUNDAMENTAL]
    assert len(price_i) == 14, f"expected 14 price / trading factors, got {len(price_i)}"

    recs, ic_recs, size_rows, tie_rows = [], [], [], []
    for k in range(M):
        for sig in LISTED_SIGNALS:
            sv = s[sig + "_raw"][k].astype(np.float64) * SIGN[sig]
            base = L[k] & np.isfinite(ret[k]) & np.isfinite(sv)
            samples = {"all": base,
                       "mcap": base & np.isfinite(vals[k, :, mcap_i]),
                       "price14": base & np.all(np.isfinite(vals[k][:, price_i]), axis=1)}
            for skey, ok in samples.items():
                if ok.sum() >= MIN_POOL:
                    size_rows.append({"month": months[k], "signal": sig, "sample": skey, "n": int(ok.sum())})
                    if skey == "all" and sig == "ShortInterest":
                        tie_rows.append({"month": months[k], "n": int(ok.sum()),
                                         "zero_share": float((sv[ok] == 0).mean())})
            # with the "break" split the top leg of ShortInterest is every name with zero lending (45-88% of the
            # listed universe), so the same sample is also evaluated with equal-count groups. The panel's
            # ln_float_mcap exists for roughly the pool only (mcap sample), so the size control for the whole
            # listed universe uses ln(float_cap) of the panel, which every listed name has ("cap_l").
            specs = [(sig + "~raw_l", [], PRIMARY[sig], "all"),
                     (sig + "~count_l", [], "count", "all"),
                     (sig + "~cap_l", "cap", "count", "all"),
                     (sig + "~raw_l_mcap", [], "count", "mcap"),
                     (sig + "~mcap_l", [mcap_i], "count", "mcap"),
                     (sig + "~raw_l_price14", [], "count", "price14"),
                     (sig + "~price14_l", price_i, "count", "price14")]
            for label, fidx, split, skey in specs:
                ok = samples[skey]
                if ok.sum() < MIN_POOL:
                    continue
                idx = np.flatnonzero(ok)
                if isinstance(fidx, str):
                    F = ln_cap[k, idx][:, None]
                else:
                    F = vals[k][idx][:, fidx] if fidx else np.empty((len(idx), 0))
                r = residual(sv[idx], F)
                lg = legs(r, sig, split)
                if lg is None or lg[0].sum() < 5 or lg[1].sum() < 5:
                    continue
                top, bot = lg
                rr = ret[k, idx]
                recs.append({"month": months[k], "signal": sig, "spec": label, "n": len(idx),
                             "n_top": int(top.sum()), "n_bot": int(bot.sum()),
                             "ls": rr[top].mean() - rr[bot].mean(),
                             "long_excess": rr[top].mean() - rr.mean()})
                ic_recs.append({"month": months[k], "signal": sig, "spec": label,
                                "ic": float(np.corrcoef(rankdata(r), rankdata(rr))[0, 1])})
    S = summarize(recs, ic_recs)
    S.to_csv(data / "exp29_incr_listed.csv", index=False)
    Z = pd.DataFrame(size_rows)
    Z.to_csv(data / "exp29_incr_listed_sample.csv", index=False)
    T = pd.DataFrame(tie_rows)
    T["year"] = T.month.str[:4]
    T.to_csv(data / "exp29_incr_listed_ties.csv", index=False)
    pd.set_option("display.width", 220)
    print("\n=== listed: share of names with zero lending (ShortInterest, every listed A-share) ===")
    print(T.groupby("year").agg(months=("month", "size"), n_med=("n", "median"),
                                zero_share=("zero_share", "mean")).round(3).to_string())
    print("\n=== listed: sample of the residual check (months, first month, median names) ===")
    print(Z.groupby(["signal", "sample"]).agg(months=("month", "size"), first=("month", "min"),
                                              n_med=("n", "median")).to_string())
    for pname in ("full", "2013-2020", "2021-2023", "2024-2026"):
        part = S[S.period == pname].set_index(["signal", "spec"])[
            ["months", "first", "n_med", "n_top_med", "n_bot_med", "ls_mean", "ls_t", "ex_mean", "ex_t",
             "ic_mean", "ic_t"]].round(2)
        if len(part):
            print(f"\n=== listed / {pname}: top - bottom of the raw signal and of its rank-residual (all_ew, "
                  f"%/mo, NW t) and IC ===")
            print(part.to_string())
    print("\nwrote data/exp29_incr_listed.csv, data/exp29_incr_listed_sample.csv, "
          "data/exp29_incr_listed_ties.csv")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
    listed_check()
