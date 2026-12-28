"""Experiment 23e (2026-12-28): processed (production-pipeline) form of MomSeason06YrPlus, the one exp23
signal that was not a repackaging of an existing factor.

Production processing (quant_system.features.processing, same as build_panel.py / panel.npz, and the same
as exp17 / exp19 / exp21_processed): within the universe and among names with a finite raw value
  1. winsorize: clip to median +- 3 * 1.4826 * MAD (fallback to 1%/99% percentile if MAD == 0)
  2. neutralize: OLS residual on SW level-1 industry dummies + ln(float market cap) (centered)
  3. z-score, direction applied (+1)
Industry = SW level-1 code of the month (data3/daily_close.npz ind2_names first 6 chars),
ln size = log(float_cap) from panel.npz.

Specs:
  MomSeason06YrPlus_proc          processed family version (same-month returns 6-10 years back, 3 of 5
                                  required)                                   -> counted in the BH family
  MomSeason06YrPlus_proc_strict   processed strict version (all 5 of 5 required)   -> check, not counted
  MomSeason06YrPlus_A_proc        processed alignment check (reference month = signal month, not holding
                                  month; the raw form loses everything)             -> check, not counted

Evaluation identical to exp23 (universe pool, ret_1m_oo, decile LS all_ew + 3 variants, NW t 3 lags,
periods full / 2006-2012 / 2013-2020 / 2021-2023 / 2024-2026, IC, turnover, correlations with the 27
existing processed factors), plus
  - a same-pool raw benchmark "<spec>~raw" (the raw signal on exactly the names / months used by the spec),
  - the rank-residual check of exp23_incr.py: ~raw, ~proc, ~close (the 4 most correlated of the 15
    long-history existing factors), and on the 2017-04+ sample (all 27 factors finite) ~raw27 / ~proc27 /
    ~all27,
  - the cost check of exp23_cost.py (the long leg turns over ~90% a month, so costs matter here),
  - the calendar-month breakdown of exp23_season.py.

Usage: python exp23_processed.py
"""
from __future__ import annotations

import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm, rankdata

from exp23_cost import round_trip_cost
from exp23_season import seasonal_need

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
MAD_SCALE = 1.4826
RESIDUAL_TOL = 1e-10
WINSOR_K = 3.0
MIN_NAMES = 30
MIN_POOL = 200
DECILES = 10
VARIANTS = ("all_ew", "all_vw", "ex20_ew", "large_ew")
PERIODS = (("full", "2006-01", "2026-12"), ("2006-2012", "2006-01", "2012-12"),
           ("2013-2020", "2013-01", "2020-12"), ("2021-2023", "2021-01", "2023-12"),
           ("2024-2026", "2024-01", "2026-12"))
SPECS = ("MomSeason06YrPlus_proc", "MomSeason06YrPlus_proc_strict", "MomSeason06YrPlus_A_proc")
COUNTED = {"MomSeason06YrPlus_proc": "MomSeason06YrPlus"}
LONG_HISTORY = ["rev_1m", "mom_12_1", "mom_6_1", "high_52w", "ivol_60", "vol_60", "max_20", "turn_20",
                "abn_turn", "amihud_20", "ln_float_mcap", "amplitude_20", "pv_corr_20", "turn_vol_20",
                "dy_ttm"]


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


def rank_corr(a: np.ndarray, b: np.ndarray) -> float:
    x = pd.Series(a).rank().to_numpy()
    y = pd.Series(b).rank().to_numpy()
    xc, yc = x - x.mean(), y - y.mean()
    den = np.sqrt((xc @ xc) * (yc @ yc))
    return float(xc @ yc / den) if den > 0 else np.nan


def rank01(v: np.ndarray) -> np.ndarray:
    return (rankdata(v) - 0.5) / len(v)


def residual(sig: np.ndarray, facs: np.ndarray) -> np.ndarray:
    """OLS residual of rank(sig) on rank(facs) (facs [n, k]; k = 0 -> rank(sig) itself)."""
    y = rank01(sig)
    X = np.column_stack([np.ones(len(y))] + [rank01(f) for f in facs.T])
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    return y - X @ beta


def winsorize(x: np.ndarray, k: float) -> tuple[np.ndarray, float]:
    median = np.median(x)
    mad = np.median(np.abs(x - median)) * MAD_SCALE
    if mad > 0:
        low, high = median - k * mad, median + k * mad
    else:
        low, high = np.percentile(x, [1, 99])
    clipped = float(((x < low) | (x > high)).mean())
    return np.clip(x, low, high), clipped


def neutralize(x: np.ndarray, industry: np.ndarray, ln_size: np.ndarray) -> np.ndarray:
    groups, inverse = np.unique(industry, return_inverse=True)
    dummies = np.zeros((len(x), len(groups)))
    dummies[np.arange(len(x)), inverse] = 1.0
    centered = ln_size - ln_size.mean()
    design = np.hstack([dummies, centered[:, None]])
    beta, *_ = np.linalg.lstsq(design, x, rcond=None)
    res = x - design @ beta
    res[np.abs(res) <= RESIDUAL_TOL * np.abs(x).max()] = 0.0
    return res


def zscore(x: np.ndarray) -> np.ndarray:
    std = x.std()
    return (x - x.mean()) / std if std > 0 else np.zeros_like(x)


def main() -> None:
    data = HERE / "data"
    panel = np.load(data / "panel.npz", allow_pickle=True)
    raw = np.load(data / "exp23_raw.npz", allow_pickle=True)
    sig = np.load(data / "exp23_signals.npz", allow_pickle=True)
    dc = np.load(HERE / "data3" / "daily_close.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    symbols = np.array([str(s) for s in panel["symbols"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    values = panel["values"].astype(np.float64)
    factors = [str(f) for f in panel["factors"]]
    ind2_id = np.asarray(dc["ind2_id"])
    ind2_names = np.array([str(n) for n in dc["ind2_names"]])
    l1_code = np.array([n[:6] if len(n) >= 6 and n[:6].isdigit() else "" for n in ind2_names])
    close = dc["close"]
    M, N = universe.shape
    T = len(sessions)
    with np.errstate(invalid="ignore", divide="ignore"):
        ln_size = np.where(cap > 0, np.log(cap), np.nan)

    # -- raw sources ---------------------------------------------------------------------------------------
    # both stored signals have sign +1, so the stored signed signal must be the raw value itself
    for key in ("MomSeason06YrPlus", "MomSeason06YrPlus_A"):
        a, b = raw[key].astype(np.float64), sig[key].astype(np.float64)
        same = np.array_equal(np.isfinite(a), np.isfinite(b)) and np.allclose(a[np.isfinite(a)], b[np.isfinite(b)])
        print(f"check {key}: raw == stored signed signal: {same}", flush=True)
        if not same:
            raise SystemExit(f"{key}: raw and stored signal differ, stop")

    # strict version: every year of the 6-10 window required (5 of 5 same-month returns), as in exp23_season
    ym = np.array([s[:7] for s in sessions])
    me = np.flatnonzero(ym[:-1] != ym[1:])
    pk = np.searchsorted(me, rows)
    assert np.array_equal(me[pk], rows) and np.array_equal(pk, pk[0] + np.arange(M))
    has_bar = np.isfinite(close)
    idx = np.where(has_bar, np.arange(T, dtype=np.int32)[:, None], 0)
    np.maximum.accumulate(idx, axis=0, out=idx)
    CFF = close[idx, np.arange(N)[None, :]]
    del idx
    first_bar = np.argmax(has_bar, axis=0)
    last_bar = T - 1 - np.argmax(has_bar[::-1], axis=0)
    never = ~has_bar.any(axis=0)
    listed = (me[:, None] >= first_bar[None, :]) & (me[:, None] <= last_bar[None, :]) & ~never[None, :]
    P = CFF[me].astype(np.float64)
    del CFF
    R = np.full((len(me), N), np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        R[1:] = P[1:] / P[:-1] - 1.0
    R = np.where(listed & np.isfinite(R), R, np.nan)
    del P
    strict = seasonal_need(R, pk, 6, 10, True, 5)
    del R
    src = {"MomSeason06YrPlus_proc": sig["MomSeason06YrPlus"].astype(np.float64),
           "MomSeason06YrPlus_proc_strict": strict,
           "MomSeason06YrPlus_A_proc": sig["MomSeason06YrPlus_A"].astype(np.float64)}

    # -- processing ----------------------------------------------------------------------------------------
    proc_all: dict[str, np.ndarray] = {}
    clip_share: dict[str, list[float]] = {}
    for name in SPECS:
        x0 = src[name]
        proc = np.full((M, N), np.nan)
        clip_share[name] = []
        for k in range(M):
            valid = universe[k] & np.isfinite(x0[k]) & np.isfinite(ln_size[k])
            if valid.sum() < MIN_NAMES:
                continue
            ind = np.where(ind2_id[k] >= 0, l1_code[np.clip(ind2_id[k], 0, None)], "")
            x, clipped = winsorize(x0[k, valid], WINSOR_K)
            clip_share[name].append(clipped)
            x = neutralize(x, ind[valid], ln_size[k, valid])
            proc[k, valid] = zscore(x)
        proc_all[name] = proc
        fin = np.isfinite(proc)
        print(f"{name}: {int(fin.sum())} name-months, median names per month "
              f"{int(np.median(fin.sum(axis=1)[fin.sum(axis=1) > 0]))}, "
              f"median share clipped by the MAD winsorize {np.median(clip_share[name]) * 100:.2f}% "
              f"(max {np.max(clip_share[name]) * 100:.2f}%)", flush=True)
    np.savez_compressed(data / "exp23_processed.npz", months=months,
                        **{k: v.astype(np.float32) for k, v in proc_all.items()})

    # -- evaluation ----------------------------------------------------------------------------------------
    recs, dec_rows, ic_rows, corr_rows = [], [], [], []
    for name in SPECS:
        x0, proc = src[name], proc_all[name]
        prev_top = prev_top_raw = None
        for k in range(M):
            base = universe[k] & np.isfinite(ret[k])
            if base.sum() < MIN_POOL:
                continue
            ok = base & np.isfinite(proc[k]) & np.isfinite(cap[k]) & (cap[k] > 0)
            if ok.sum() < MIN_POOL:
                continue
            idx = np.flatnonzero(ok)
            v, r, c = proc[k, idx], ret[k, idx], cap[k, idx]
            for variant in VARIANTS:
                if variant == "all_ew":
                    sel = np.arange(len(idx)); w = None
                elif variant == "all_vw":
                    sel = np.arange(len(idx)); w = c
                elif variant == "ex20_ew":
                    sel = np.flatnonzero(c > np.quantile(c, 0.20)); w = None
                else:
                    sel = np.flatnonzero(c >= np.quantile(c, 2.0 / 3.0)); w = None
                if len(sel) < 50:
                    continue
                vs = v[sel]

                def wmean(ix):
                    return float(np.average(r[ix], weights=w[ix])) if w is not None else float(r[ix].mean())

                order = sel[np.argsort(vs, kind="stable")]
                chunks = np.array_split(order, DECILES)
                top, bot = chunks[-1], chunks[0]
                recs.append({"month": months[k], "signal": name, "variant": variant, "n": len(sel),
                             "long": wmean(top), "short": wmean(bot), "ls": wmean(top) - wmean(bot),
                             "bench": wmean(sel), "long_excess": wmean(top) - wmean(sel)})
                if variant == "all_ew":
                    for d, ch in enumerate(chunks):
                        dec_rows.append({"month": months[k], "signal": name, "decile": d + 1,
                                         "ret": float(r[ch].mean())})
                    # same-pool raw benchmark: the raw signal on exactly these names
                    vr = x0[k, idx]
                    ch_r = np.array_split(np.argsort(vr, kind="stable"), DECILES)   # positions inside idx
                    recs.append({"month": months[k], "signal": name + "~raw", "variant": "all_ew", "n": len(idx),
                                 "long": float(r[ch_r[-1]].mean()), "short": float(r[ch_r[0]].mean()),
                                 "ls": float(r[ch_r[-1]].mean() - r[ch_r[0]].mean()),
                                 "bench": float(r.mean()),
                                 "long_excess": float(r[ch_r[-1]].mean() - r.mean())})
            top_idx = idx[np.argsort(v, kind="stable")[-max(1, len(idx) // 10):]]
            top_raw = idx[np.argsort(x0[k, idx], kind="stable")[-max(1, len(idx) // 10):]]
            for label, arr, top, prev in ((name, proc[k], top_idx, prev_top),
                                          (name + "~raw", x0[k], top_raw, prev_top_raw)):
                ic_rows.append({"month": months[k], "signal": label, "ic": rank_corr(arr[ok], ret[k, ok]),
                                "turnover": (1.0 - len(np.intersect1d(prev, top)) / len(top)
                                             if prev is not None and len(top) else np.nan)})
            prev_top, prev_top_raw = top_idx, top_raw
            for fi, fname in enumerate(factors):
                fv = values[k, :, fi]
                okf = ok & np.isfinite(fv)
                if okf.sum() >= MIN_POOL:
                    corr_rows.append({"month": months[k], "signal": name, "factor": fname,
                                      "corr": rank_corr(proc[k, okf], fv[okf])})
            corr_rows.append({"month": months[k], "signal": name, "factor": "raw",
                              "corr": rank_corr(proc[k, ok], x0[k, ok])})
    D = pd.DataFrame(recs)
    D.to_csv(data / "exp23_processed_monthly.csv", index=False)
    DEC = pd.DataFrame(dec_rows)
    DEC.to_csv(data / "exp23_processed_deciles.csv", index=False)

    out = []
    for (sname, variant), g in D.groupby(["signal", "variant"], sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            out.append({"signal": sname, "variant": variant, "period": pname, "months": len(w),
                        "first": w.month.iloc[0], "last": w.month.iloc[-1], "n_med": float(w.n.median()),
                        "ls_mean": w.ls.mean() * 100, "ls_t": nw_tstat(w.ls.to_numpy()),
                        "ls_pos": (w.ls > 0).mean() * 100,
                        "long_mean": w.long.mean() * 100, "short_mean": w.short.mean() * 100,
                        "bench_mean": w.bench.mean() * 100,
                        "ex_mean": w.long_excess.mean() * 100, "ex_t": nw_tstat(w.long_excess.to_numpy()),
                        "ex_pos": (w.long_excess > 0).mean() * 100})
    S = pd.DataFrame(out)
    S.to_csv(data / "exp23_processed_summary.csv", index=False)

    I = pd.DataFrame(ic_rows)
    I.to_csv(data / "exp23_processed_ic.csv", index=False)
    iout = []
    for sname, g in I.groupby("signal", sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            iout.append({"signal": sname, "period": pname, "months": len(w), "first": w.month.iloc[0],
                         "ic_mean": w.ic.mean() * 100, "ic_t": nw_tstat(w.ic.to_numpy()),
                         "ic_pos": (w.ic > 0).mean() * 100, "turnover": w.turnover.mean() * 100})
    IS = pd.DataFrame(iout)
    IS.to_csv(data / "exp23_processed_ic_summary.csv", index=False)
    C = pd.DataFrame(corr_rows).groupby(["signal", "factor"])["corr"].mean().unstack("signal")
    C.to_csv(data / "exp23_processed_corr_existing.csv")

    # -- cost check (project fee schedule, as in exp23_cost.py) ---------------------------------------------
    rules = json.loads((ROOT / "configs" / "market_rules" / "cn_a_share.json").read_text(encoding="utf-8"))
    cost_by_month = {m: round_trip_cost(str(pd.Period(m, freq="M") + 1), rules) for m in months}
    crecs = []
    for name in SPECS:
        for label, arr in ((name, proc_all[name]), (name + "~raw", src[name])):
            prev_long = prev_short = None
            for k in range(M):
                base = universe[k] & np.isfinite(ret[k])
                ok = base & np.isfinite(proc_all[name][k]) & np.isfinite(cap[k]) & (cap[k] > 0)
                if base.sum() < MIN_POOL or ok.sum() < MIN_POOL:
                    prev_long = prev_short = None
                    continue
                idx = np.flatnonzero(ok)
                ch = np.array_split(idx[np.argsort(arr[k, idx], kind="stable")], DECILES)
                long, short = ch[-1], ch[0]
                r = ret[k]
                tl = np.nan if prev_long is None else 1.0 - len(np.intersect1d(prev_long, long)) / len(long)
                ts = np.nan if prev_short is None else 1.0 - len(np.intersect1d(prev_short, short)) / len(short)
                prev_long, prev_short = long, short
                c = cost_by_month[months[k]]
                gross_ls = r[long].mean() - r[short].mean()
                gross_ex = r[long].mean() - r[idx].mean()
                crecs.append({"month": months[k], "signal": label, "turn_long": tl, "turn_short": ts,
                              "gross_ls": gross_ls, "gross_ex": gross_ex,
                              "net_ls": gross_ls - (np.nan_to_num(tl) + np.nan_to_num(ts)) * c,
                              "net_ex": gross_ex - np.nan_to_num(tl) * c})
    CD = pd.DataFrame(crecs)
    cout = []
    for sname, g in CD.groupby("signal", sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            cout.append({"signal": sname, "period": pname, "months": len(w),
                         "turn_long": w.turn_long.mean() * 100, "turn_short": w.turn_short.mean() * 100,
                         "gross_ls": w.gross_ls.mean() * 100, "net_ls": w.net_ls.mean() * 100,
                         "net_ls_t": nw_tstat(w.net_ls.to_numpy()),
                         "gross_ex": w.gross_ex.mean() * 100, "net_ex": w.net_ex.mean() * 100,
                         "net_ex_t": nw_tstat(w.net_ex.to_numpy())})
    CS = pd.DataFrame(cout)
    CS.to_csv(data / "exp23_processed_cost.csv", index=False)

    # -- calendar-month breakdown (holding month) ----------------------------------------------------------
    DA = D[D.variant == "all_ew"].copy()
    DA["cal"] = (pd.PeriodIndex(DA.month, freq="M") + 1).month
    cal_rows = []
    for sname in [x for name in SPECS for x in (name, name + "~raw")]:
        g = DA[DA.signal == sname]
        if not len(g):
            continue
        nj = g[g.cal != 1]
        row = {"signal": sname, "months": len(g)}
        row.update({f"m{c}": (g[g.cal == c].ls.mean() * 100 if (g.cal == c).any() else np.nan)
                    for c in range(1, 13)})
        row.update({"nonJan": nj.ls.mean() * 100, "nonJan_t": nw_tstat(nj.ls.to_numpy()),
                    "Jan": g[g.cal == 1].ls.mean() * 100})
        cal_rows.append(row)
    CAL = pd.DataFrame(cal_rows)
    CAL.to_csv(data / "exp23_processed_cal.csv", index=False)

    # -- rank-residual check -------------------------------------------------------------------------------
    f27_ok = np.array([np.all(np.isfinite(values[k]), axis=1) for k in range(M)])
    neutral = {}
    for name in SPECS:
        row = C.loc[LONG_HISTORY, name].dropna()
        neutral[name] = list(row.reindex(row.abs().sort_values(ascending=False).index).head(4).index)
    pd.DataFrame([{"signal": k, "close": ", ".join(v),
                   "corrs": ", ".join(f"{C.loc[f, k]:.2f}" for f in v)} for k, v in neutral.items()]
                 ).to_csv(data / "exp23_processed_neutral.csv", index=False)
    rrecs, ric = [], []
    for name in SPECS:
        x0, proc = src[name], proc_all[name]
        fidx_close = [factors.index(f) for f in neutral[name]]
        for k in range(M):
            base = universe[k] & np.isfinite(ret[k]) & np.isfinite(proc[k])
            if base.sum() < MIN_POOL:
                continue
            for label, s, fidx, need27 in (("~raw", x0, [], False), ("~proc", proc, [], False),
                                           ("~close", proc, fidx_close, False),
                                           ("~raw27", x0, [], True), ("~proc27", proc, [], True),
                                           ("~all27", proc, list(range(len(factors))), True)):
                ok = base.copy()
                if need27:
                    ok &= f27_ok[k]
                F = values[k][:, fidx] if fidx else np.empty((N, 0))
                if fidx:
                    ok &= np.all(np.isfinite(F), axis=1)
                if ok.sum() < MIN_POOL:
                    continue
                idx = np.flatnonzero(ok)
                r = residual(s[k, idx], F[idx])
                rr = ret[k, idx]
                order = idx[np.argsort(r, kind="stable")]
                chunks = np.array_split(order, DECILES)
                rrecs.append({"month": months[k], "signal": name, "spec": label,
                              "ls": ret[k, chunks[-1]].mean() - ret[k, chunks[0]].mean()})
                ric.append({"month": months[k], "signal": name, "spec": label, "ic": np.corrcoef(r, rr)[0, 1]})
    RR = pd.DataFrame(rrecs)
    RI = pd.DataFrame(ric)
    rout = []
    for (sname, label), g in RR.groupby(["signal", "spec"], sort=False):
        g = g.sort_values("month")
        gi = RI[(RI.signal == sname) & (RI.spec == label)].sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            wi = gi[(gi.month >= a) & (gi.month <= b)]
            if len(w) < 12:
                continue
            rout.append({"signal": sname, "spec": label, "period": pname, "months": len(w),
                         "ls_mean": w.ls.mean() * 100, "ls_t": nw_tstat(w.ls.to_numpy()),
                         "ic_mean": wi.ic.mean() * 100, "ic_t": nw_tstat(wi.ic.to_numpy())})
    RS = pd.DataFrame(rout)
    RS.to_csv(data / "exp23_processed_incr.csv", index=False)

    # -- print ----------------------------------------------------------------------------------------------
    pd.set_option("display.width", 240)
    cols = ["months", "first", "n_med", "ls_mean", "ls_t", "ls_pos", "long_mean", "short_mean", "bench_mean",
            "ex_mean", "ex_t", "ex_pos"]
    for name in SPECS:
        print(f"\n################ {name} ################")
        for pname, _, _ in PERIODS:
            part = S[(S.signal == name) & (S.period == pname)].set_index("variant")[cols].round(2)
            rawrow = S[(S.signal == name + "~raw") & (S.period == pname)].set_index("variant")[cols].round(2)
            if not len(part) and not len(rawrow):
                continue
            print(f"\n--- {pname} ---")
            print(pd.concat([part, rawrow]).to_string())
        print("\n--- IC / turnover ---")
        print(IS[IS.signal.isin([name, name + "~raw"])].set_index(["signal", "period"])[
            ["months", "first", "ic_mean", "ic_t", "ic_pos", "turnover"]].round(2).to_string())
        full = S[(S.signal == name) & (S.period == "full") & (S.variant == "all_ew")].iloc[0]
        fic = IS[(IS.signal == name) & (IS.period == "full")].iloc[0]
        print(f"\nfull all_ew LS t = {full.ls_t:.3f} (two-sided p = {2 * norm.sf(abs(full.ls_t)):.4f}); "
              f"IC t = {fic.ic_t:.3f} (p = {2 * norm.sf(abs(fic.ic_t)):.2e})")
        g = DEC[DEC.signal == name].groupby("decile")["ret"].mean() * 100
        print("deciles: " + " ".join(f"{g[d]:6.2f}" for d in range(1, 11)) + f"   D10-D1 {g[10] - g[1]:6.2f}")
        cc = C[name].drop(labels=["raw"], errors="ignore").sort_values(key=np.abs, ascending=False)
        print("top rank corr x100 with existing factors: "
              + ", ".join(f"{k} {v * 100:.1f}" for k, v in cc.head(8).items())
              + f" | raw {C.loc['raw', name] * 100:.1f}")
        print(f"~close neutralizes on: {', '.join(neutral[name])}")
        print("\n--- rank-residual ---")
        print(RS[RS.signal == name].set_index(["spec", "period"]).round(2).to_string())
        print("\n--- cost (project fee schedule) ---")
        print(CS[CS.signal.isin([name, name + "~raw"])].set_index(["signal", "period"]).round(2).to_string())
    print("\n--- calendar month of the holding month: decile LS %/mo (all_ew, full period) ---")
    print(CAL.round(2).to_string(index=False))
    print("\nwrote exp23_processed_{monthly,deciles,summary,ic,ic_summary,corr_existing,neutral,cost,cal,incr}.csv, "
          "exp23_processed.npz")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
