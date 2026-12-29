"""Experiment 28e (2026-12-29): is RIO_MB a repackaging of existing factors? Continuous-signal checks.

exp28_incr.py tests the residual of the five-valued RIO_MB port (1..5). A five-valued signal has only five
distinct ranks, so within a port the order of the residual is decided by the control factors alone and the
residual sort mixes the signal effect with a factor tilt. This script repeats the test on the continuous
residual institutional ownership (rio_lag: the residual of logit(ownership) on ln(mve) and ln(mve)^2, the
same number the ports are cut from) and adds two tests that do not depend on a residual sort:

  sig        the stored RIO_MB ports (market-wide RIO quintile 5 - 1 inside the high-M/B quintile); reproduces
             the ~raw row of exp28_incr.csv on the same sample
  cont5      quintiles of the continuous RIO inside the high-M/B sample (top fifth - bottom fifth)
  cont10     deciles of the continuous RIO
  res_close5 rank residual of the continuous RIO on the five closest factors (exp28_incr.NEUTRAL), quintiles
  res_all27  rank residual on all 27 panel factors, quintiles
  ds_<f>     conditional double sort: RIO quintile 5 - 1 inside each tercile of factor f, averaged over the
             three terciles (so the spread is measured at comparable factor levels)
  fm         Fama-MacBeth: next-month return on rank(RIO) with and without the factor ranks as controls;
             the slope on rank(RIO) is the return of a high-minus-low RIO position at equal factor ranks
  sig_dropzero / cont5_dropzero   the same spreads without the names that hold no institution of the five
             types at the report date the RIO is taken from (own_lag in data/exp28_signals.npz)
  *_f        the same four specs on the full-disclosure variant (RIO always from a 06-30 / 12-31 report
             date: rio_full, RIO_MB_full in data/exp28_signals.npz)

A second table uses the full sample of the main run (pool, 2006 on, no factor requirement): RIO_MB with and
without the zero-ownership names, the share of such names in the top and the bottom leg, and the return of
the zero-ownership names against the rest of the high-M/B sample (full_zero_minus_rest).

Sample: pool names with a finite return, all 27 panel factors finite and RIO_MB finite (high-M/B quintile),
i.e. the same months as exp28_incr.py (2017-04 on). Numbers here are not the full-sample numbers of the main
run; raw and controlled numbers within this script are comparable with each other.

Usage: python exp28_cont.py
"""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from exp28_incr import NEUTRAL
from exp28_osap_13f import MIN_GROUP, MIN_GROUP_THIN, MIN_POOL_LOOSE, nw_tstat

HERE = Path(__file__).resolve().parent
PERIODS = (("full", "2006-01", "2026-12"), ("2006-2012", "2006-01", "2012-12"),
           ("2013-2020", "2013-01", "2020-12"), ("2021-2023", "2021-01", "2023-12"),
           ("2024-2026", "2024-01", "2026-12"))
MIN_CELL = MIN_GROUP_THIN


def rank01(v: np.ndarray) -> np.ndarray:
    return (rankdata(v) - 0.5) / len(v)


def ols(X: np.ndarray, y: np.ndarray) -> np.ndarray:
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    return beta


def split_quint(r: np.ndarray, nq: int = 5) -> tuple[np.ndarray, np.ndarray]:
    """Boolean top / bottom masks of an equal-count split into nq groups of the rank order of r."""
    ch = np.array_split(np.argsort(r, kind="stable"), nq)
    top = np.zeros(len(r), bool); top[ch[-1]] = True
    bot = np.zeros(len(r), bool); bot[ch[0]] = True
    return top, bot


def leg_rec(rr: np.ndarray, top: np.ndarray, bot: np.ndarray) -> dict | None:
    n_top, n_bot = int(top.sum()), int(bot.sum())
    if n_top < MIN_CELL or n_bot < MIN_CELL:
        return None
    return {"n": len(rr), "n_top": n_top, "n_bot": n_bot,
            "ls": rr[top].mean() - rr[bot].mean(), "long_excess": rr[top].mean() - rr.mean()}


def summarise(D: pd.DataFrame, I: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    out = []
    for key, g in D.groupby(keys, sort=False):
        if not isinstance(key, tuple):
            key = (key,)
        g = g.sort_values("month")
        gi = None
        if len(I):
            mask = np.ones(len(I), dtype=bool)
            for col, val in zip(keys, key):
                mask &= (I[col] == val).to_numpy()
            if mask.any():
                gi = I[mask].sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            wi = gi[(gi.month >= a) & (gi.month <= b)] if gi is not None else None
            row = dict(zip(keys, key))
            row.update({"period": pname, "months": len(w), "first": w.month.iloc[0], "n_med": float(w.n.median()),
                        "n_top_med": float(w.n_top.median()), "n_bot_med": float(w.n_bot.median()),
                        "ls_mean": w.ls.mean() * 100, "ls_t": nw_tstat(w.ls.to_numpy()),
                        "ex_mean": w.long_excess.mean() * 100, "ex_t": nw_tstat(w.long_excess.to_numpy())})
            if wi is not None and len(wi):
                row.update({"ic_mean": wi.ic.mean() * 100, "ic_t": nw_tstat(wi.ic.to_numpy())})
            else:
                row.update({"ic_mean": np.nan, "ic_t": np.nan})
            out.append(row)
    return pd.DataFrame(out)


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
    close5 = [fac_names.index(f) for f in NEUTRAL["RIO_MB"]]
    rio = s["rio_lag"].astype(np.float64)
    port = s["RIO_only"].astype(np.float64)
    in_mb5 = np.isfinite(s["RIO_MB"].astype(np.float64))
    rio_f = s["rio_full"].astype(np.float64)
    port_f = s["RIO_MB_full"].astype(np.float64)
    in_mb5_f = np.isfinite(port_f)

    recs, ic_recs, fm_recs, size_rows = [], [], [], []
    for k in range(M):
        base = universe[k] & np.isfinite(ret[k]) & np.all(np.isfinite(vals[k]), axis=1) & in_mb5[k]
        if base.sum() < MIN_POOL_LOOSE:
            continue
        idx = np.flatnonzero(base)
        size_rows.append({"month": months[k], "n": len(idx)})
        rr, rv, pv = ret[k, idx], rio[k, idx], port[k, idx]
        F = vals[k][idx]
        n = len(idx)

        def add(label: str, top: np.ndarray, bot: np.ndarray, signal: np.ndarray, rr: np.ndarray = rr) -> None:
            rec = leg_rec(rr, top, bot)
            if rec is None:
                return
            recs.append({"month": months[k], "spec": label, **rec})
            ic_recs.append({"month": months[k], "spec": label,
                            "ic": float(np.corrcoef(rankdata(signal), rankdata(rr))[0, 1])})

        def core(suffix: str, rr: np.ndarray, rv: np.ndarray, pv: np.ndarray, F: np.ndarray) -> None:
            """The four main specs on one sample: the stored ports, quintiles of the continuous RIO, and the
            rank residual of the continuous RIO on the five closest and on all 27 factors."""
            y = rank01(rv)
            add("sig" + suffix, pv == 5, pv == 1, pv, rr)
            add("cont5" + suffix, *split_quint(rv), rv, rr)
            for label, fidx in (("res_close5", close5), ("res_all27", all27)):
                X = np.column_stack([np.ones(len(y))] + [rank01(F[:, j]) for j in fidx])
                r = y - X @ ols(X, y)
                add(label + suffix, *split_quint(r), r, rr)

        core("", rr, rv, pv, F)
        add("cont10", *split_quint(rv, 10), rv)
        # the same without the names that no institution of the five types holds at all
        own = np.nan_to_num(s["own_lag"][k].astype(np.float64)[idx], nan=0.0)
        has = own > 0
        add("sig_dropzero", (pv == 5) & has, (pv == 1) & has, pv)
        if has.sum() >= 2 * MIN_CELL:
            sub = np.flatnonzero(has)
            ch = np.array_split(sub[np.argsort(rv[sub], kind="stable")], 5)
            top = np.zeros(n, bool); top[ch[-1]] = True
            bot = np.zeros(n, bool); bot[ch[0]] = True
            add("cont5_dropzero", top, bot, rv)
        y = rank01(rv)

        # the full-disclosure variant: RIO always from a 06-30 / 12-31 report date
        base_f = universe[k] & np.isfinite(ret[k]) & np.all(np.isfinite(vals[k]), axis=1) & in_mb5_f[k]
        if base_f.sum() >= MIN_POOL_LOOSE:
            idx_f = np.flatnonzero(base_f)
            core("_f", ret[k, idx_f], rio_f[k, idx_f], port_f[k, idx_f], vals[k][idx_f])

        # conditional double sort: RIO 5 - 1 inside each tercile of the factor
        for j in all27:
            t = np.clip(np.ceil(rank01(F[:, j]) * 3), 1, 3)
            spreads, nt, nb = [], 0, 0
            for tq in (1, 2, 3):
                a, b = (pv == 5) & (t == tq), (pv == 1) & (t == tq)
                if a.sum() < MIN_CELL or b.sum() < MIN_CELL:
                    continue
                spreads.append(rr[a].mean() - rr[b].mean())
                nt += int(a.sum()); nb += int(b.sum())
            if len(spreads) == 3:
                recs.append({"month": months[k], "spec": f"ds_{fac_names[j]}", "n": n, "n_top": nt, "n_bot": nb,
                             "ls": float(np.mean(spreads)), "long_excess": float(np.mean(spreads))})

        # Fama-MacBeth slopes
        for label, fidx in (("fm_none", []), ("fm_close5", close5), ("fm_all27", all27)):
            X = np.column_stack([np.ones(n), y] + [rank01(F[:, j]) for j in fidx])
            if n <= X.shape[1] + 10:
                continue
            beta = ols(X, rr)
            fm_recs.append({"month": months[k], "spec": label, "n": n, "slope": float(beta[1]) * 100,
                            "t_cross": float(beta[1] / np.sqrt(np.linalg.pinv(X.T @ X)[1, 1] *
                                                              ((rr - X @ beta) @ (rr - X @ beta)) / (n - X.shape[1])))
                            if n > X.shape[1] else np.nan})

    D, I = pd.DataFrame(recs), pd.DataFrame(ic_recs)
    S = summarise(D, I, ["spec"])

    # -- full sample (2006 on, no factor requirement): how much of the short leg is "no institution holds it"? --
    cap = p["float_cap"].astype(np.float64)
    sig_all = s["RIO_MB"].astype(np.float64)
    own_all = s["own_lag"].astype(np.float64)
    b_recs = []
    for k in range(M):
        ok = (universe[k] & np.isfinite(ret[k]) & np.isfinite(sig_all[k]) & np.isfinite(cap[k]) & (cap[k] > 0))
        if ok.sum() < MIN_POOL_LOOSE:
            continue
        idx = np.flatnonzero(ok)
        rr, pv = ret[k, idx], sig_all[k, idx]
        has = np.nan_to_num(own_all[k, idx], nan=0.0) > 0
        top, bot = pv == 5, pv == 1
        if top.sum() < MIN_GROUP or bot.sum() < MIN_GROUP:
            continue
        base = {"month": months[k], "n": len(idx), "zero_all": float((~has).mean()),
                "zero_top": float((~has & top).sum() / top.sum()), "zero_bot": float((~has & bot).sum() / bot.sum())}
        raw_rec = {**base, "spec": "full_sig", "n_top": int(top.sum()), "n_bot": int(bot.sum()),
                   "ls": rr[top].mean() - rr[bot].mean(), "long_excess": rr[top].mean() - rr.mean()}
        b_recs.append(raw_rec)
        t2, b2 = top & has, bot & has
        if t2.sum() >= MIN_GROUP and b2.sum() >= MIN_GROUP:
            b_recs.append({**base, "spec": "full_sig_dropzero", "n_top": int(t2.sum()), "n_bot": int(b2.sum()),
                           "ls": rr[t2].mean() - rr[b2].mean(), "long_excess": rr[t2].mean() - rr.mean()})
            # the raw spread on exactly the months in which the zero-ownership version can be formed
            b_recs.append({**raw_rec, "spec": "full_sig_same"})
        if (~has).sum() >= MIN_GROUP and has.sum() >= MIN_GROUP:
            b_recs.append({**base, "spec": "full_zero_minus_rest", "n_top": int((~has).sum()),
                           "n_bot": int(has.sum()), "ls": rr[~has].mean() - rr[has].mean(),
                           "long_excess": rr[~has].mean() - rr.mean()})
    B = pd.DataFrame(b_recs)
    SB = summarise(B, pd.DataFrame(), ["spec"])
    zs = B.groupby("spec")[["zero_all", "zero_top", "zero_bot"]].mean()
    SB = SB.merge(zs, left_on="spec", right_index=True, how="left")
    SB.to_csv(HERE / "data" / "exp28_cont_zero.csv", index=False)
    ref = pd.read_csv(HERE / "data" / "exp28_summary.csv")
    ref = ref[(ref.signal == "RIO_MB") & (ref.universe == "pool") & (ref.variant == "all_ew")
              & (ref.split == ref.primary) & (ref.period == "full")].iloc[0]
    mine = SB[(SB.spec == "full_sig") & (SB.period == "full")].iloc[0]
    assert int(mine.months) == int(ref.months) and abs(mine.ls_mean - ref.ls_mean) < 0.01, (mine, ref)
    zr = B[B.spec == "full_sig_dropzero"][["month", "ls"]].rename(columns={"ls": "ls_drop"})
    zr["ls_raw"] = B[B.spec == "full_sig_same"].set_index("month").loc[zr.month, "ls"].to_numpy()
    zr["diff"] = zr.ls_drop - zr.ls_raw
    drows = []
    for pname, a, b in PERIODS:
        w = zr[(zr.month >= a) & (zr.month <= b)]
        if len(w) >= 12:
            drows.append({"period": pname, "months": len(w), "raw": w.ls_raw.mean() * 100,
                          "raw_t": nw_tstat(w.ls_raw.to_numpy()), "drop": w.ls_drop.mean() * 100,
                          "drop_t": nw_tstat(w.ls_drop.to_numpy()), "diff": w["diff"].mean() * 100,
                          "diff_t": nw_tstat(w["diff"].to_numpy())})
    ZR = pd.DataFrame(drows)
    ZR.to_csv(HERE / "data" / "exp28_cont_zero_same.csv", index=False)
    FM = pd.DataFrame(fm_recs)
    fm_out = []
    for spec, g in FM.groupby("spec", sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            fm_out.append({"spec": spec, "period": pname, "months": len(w), "first": w.month.iloc[0],
                           "n_med": float(w.n.median()), "slope_mean": w.slope.mean(),
                           "slope_t": nw_tstat(w.slope.to_numpy())})
    FS = pd.DataFrame(fm_out)
    S.to_csv(HERE / "data" / "exp28_cont.csv", index=False)
    FS.to_csv(HERE / "data" / "exp28_cont_fm.csv", index=False)
    pd.DataFrame(size_rows).to_csv(HERE / "data" / "exp28_cont_sample.csv", index=False)
    D.to_csv(HERE / "data" / "exp28_cont_monthly.csv", index=False)

    Z = pd.DataFrame(size_rows)
    pd.set_option("display.width", 220)
    print("=== sample: high-M/B pool names with all 27 factors finite ===")
    print(Z.agg(months=("month", "size"), first=("month", "min"), last=("month", "max"), n_med=("n", "median"),
                n_min=("n", "min")).to_string())
    cols = ["months", "first", "n_med", "n_top_med", "n_bot_med", "ls_mean", "ls_t", "ex_mean", "ex_t",
            "ic_mean", "ic_t"]
    print("\n=== full period: top - bottom (all_ew, %/mo, NW t) and rank IC ===")
    print(S[S.period == "full"].set_index("spec").reindex(
        ["sig", "sig_dropzero", "cont5", "cont5_dropzero", "cont10", "res_close5", "res_all27",
         "sig_f", "cont5_f", "res_close5_f", "res_all27_f"])[cols].round(2).to_string())
    print("\n=== full sample, pool: RIO_MB with and without the names no institution holds ===")
    print(SB.set_index(["spec", "period"])[cols + ["zero_all", "zero_top", "zero_bot"]].round(2).to_string())
    print("\n=== same months: raw RIO_MB vs without the zero-ownership names (difference, NW t) ===")
    print(ZR.set_index("period").round(2).to_string())
    print("\n=== zero-ownership shares by period (spec full_sig) ===")
    print(B[B.spec == "full_sig"].assign(period=pd.cut(B[B.spec == "full_sig"].month, ["2005-12", "2012-12", "2020-12",
          "2023-12", "2026-12"], labels=["2006-2012", "2013-2020", "2021-2023", "2024-2026"]))
          .groupby("period", observed=True)[["zero_all", "zero_top", "zero_bot"]].mean().round(3).to_string())
    ds = S[S.spec.str.startswith("ds_") & (S.period == "full")].set_index("spec")
    ds.index = ds.index.str[3:]
    print("\n=== full period: RIO 5 - 1 inside each tercile of the factor, averaged over terciles (27 factors) ===")
    print(ds[["months", "n_top_med", "n_bot_med", "ls_mean", "ls_t"]].sort_values("ls_t", ascending=False)
          .round(2).to_string())
    print("\n=== by period: the five main specs and the double sorts on the closest factors ===")
    keep = ["sig", "cont5", "res_close5", "res_all27", "sig_f", "cont5_f", "res_close5_f", "res_all27_f"] + [
        f"ds_{f}" for f in NEUTRAL["RIO_MB"]]
    print(S[S.spec.isin(keep) & (S.period != "full")].set_index(["spec", "period"])[cols].round(2).to_string())
    print("\n=== Fama-MacBeth slope on rank(RIO), %/mo per unit rank (0..1) ===")
    print(FS.set_index(["spec", "period"]).round(2).to_string())
    print("\nwrote data/exp28_cont.csv, data/exp28_cont_fm.csv, data/exp28_cont_sample.csv, "
          "data/exp28_cont_monthly.csv, data/exp28_cont_zero.csv, data/exp28_cont_zero_same.csv")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
