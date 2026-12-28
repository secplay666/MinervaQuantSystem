"""Experiment 21c (2026-12-28): processed (production-pipeline) form of the two exp21 signals the user
asked to retest — OperProfRD and DelDRC.

Production processing (quant_system.features.processing, same as build_panel.py / panel.npz, and the
same as exp17 / exp19): within the universe and among names with a finite raw value
  1. winsorize: clip to median +- 3 * 1.4826 * MAD (fallback to 1%/99% percentile if MAD == 0)
  2. neutralize: OLS residual on SW level-1 industry dummies + ln(float market cap) (centered)
  3. z-score, direction applied (+1 for both signals)
Industry = SW level-1 code of the month (data3/daily_close.npz ind2_names first 6 chars),
ln size = log(float_cap) from panel.npz.

Three specs:
  OperProfRD_proc          processed OperProfRD, same pool as exp21
  DelDRC_proc              processed DelDRC, same pool as exp21
  OperProfRD_proc_rdonly   same, but the pool is restricted to names whose latest available annual report
                           discloses a positive research_expense. Exploratory diagnostic: research_expense
                           is missing for almost every name before FY2016, so the raw definition
                           (missing -> 0) is plain operating profitability / assets for most of 2007-2016.

Evaluation identical to exp21 (universe pool, ret_1m_oo, decile LS all_ew + 3 variants, NW t 3 lags,
periods full / 2006-2012 / 2013-2020 / 2021-2023 / 2024-2026, IC, turnover, correlations with the 27
existing processed factors), plus
  - a same-pool raw benchmark (the raw signal on exactly the names / months used by each spec),
  - the 2011-03 robustness cut (see exp21_robust.py: FY2005-2009 notice dates are ~1 year late),
  - the rank-residual check of exp21_incr.py on the 2017-04+ sample (all 27 factors finite):
    ~raw, ~proc, ~close (closest existing factors), ~all27.

Usage: python exp21_processed.py
"""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm, rankdata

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
ROBUST_PERIODS = (("2011-2026", "2011-03", "2026-12"), ("2011-2020", "2011-03", "2020-12"))
SPECS = {
    # name: (raw key, sign, closest existing factors, pool restriction)
    "OperProfRD_proc": ("OperProfRD", 1, ("roa_ttm", "roe_ttm", "gross_margin_ttm", "ep_ttm"), None),
    "DelDRC_proc": ("DelDRC", 1, ("rev_yoy", "ni_yoy", "dni_yoy", "roe_ttm"), None),
    "OperProfRD_proc_rdonly": ("OperProfRD", 1, ("roa_ttm", "roe_ttm", "gross_margin_ttm", "ep_ttm"), "rd"),
}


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


def winsorize(x: np.ndarray, k: float) -> np.ndarray:
    median = np.median(x)
    mad = np.median(np.abs(x - median)) * MAD_SCALE
    if mad > 0:
        low, high = median - k * mad, median + k * mad
    else:
        low, high = np.percentile(x, [1, 99])
    return np.clip(x, low, high)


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


def build_rd_mask(data4: Path, symbols: np.ndarray, month_dates: list[str]) -> np.ndarray:
    """True where the latest annual report available at the month-end (same rule as exp21: notice_date,
    report_type 年报, company_type G) discloses a positive research_expense."""
    cols = ["symbol", "report_date", "company_type", "report_type", "notice_date"]

    def annual_g(df: pd.DataFrame) -> pd.DataFrame:
        return df[(df.report_type == "年报") & (df.company_type == "G")
                  & df.notice_date.notna() & df.report_date.notna()].copy()

    bal = annual_g(pd.read_csv(data4 / "fin_balance_ext_q.csv", usecols=cols, dtype={"symbol": str}))
    inc = annual_g(pd.read_csv(data4 / "fin_income_ext_q.csv", usecols=cols + ["research_expense"],
                               dtype={"symbol": str}))
    bal["fy"] = bal.report_date.str[:4]
    inc["fy"] = inc.report_date.str[:4]
    inc["rd"] = inc.research_expense.fillna(0.0) > 0
    inc = inc.drop_duplicates(["symbol", "fy"], keep="last")
    rd = {(s, f): bool(v) for s, f, v in zip(inc.symbol, inc.fy, inc.rd)}
    bal = bal.sort_values(["symbol", "notice_date"])
    pos = {str(s): j for j, s in enumerate(symbols)}
    md = np.asarray(month_dates)
    out = np.zeros((len(md), len(symbols)), dtype=bool)
    for sym, g in bal.groupby("symbol", sort=False):
        j = pos.get(str(sym))
        if j is None:
            continue
        idx = np.searchsorted(g.notice_date.to_numpy(), md, side="right") - 1
        ok = idx >= 0
        fys = g.fy.to_numpy()[idx[ok]]
        out[ok, j] = [rd.get((sym, f), False) for f in fys]
    return out


def main() -> None:
    here = Path(__file__).resolve().parent
    data_dir, data4 = here / "data", here / "data4"
    panel = np.load(data_dir / "panel.npz", allow_pickle=True)
    raw = np.load(data_dir / "exp21_raw.npz", allow_pickle=True)
    sig = np.load(data_dir / "exp21_signals.npz", allow_pickle=True)
    dc = np.load(here / "data3" / "daily_close.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    symbols = np.array([str(s) for s in panel["symbols"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    month_dates = [s[:10] for s in sessions[rows]]
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    values = panel["values"].astype(np.float64)
    factors = [str(f) for f in panel["factors"]]
    ind2_id = np.asarray(dc["ind2_id"])
    ind2_names = np.array([str(n) for n in dc["ind2_names"]])
    l1_code = np.array([n[:6] if len(n) >= 6 and n[:6].isdigit() else "" for n in ind2_names])
    M, N = universe.shape
    with np.errstate(invalid="ignore", divide="ignore"):
        ln_size = np.where(cap > 0, np.log(cap), np.nan)

    # neither signal has a cross-sectional filter and both have sign +1, so the stored signal must be
    # identical to the raw value: the raw benchmark below is the exp21 signal itself.
    for key in ("OperProfRD", "DelDRC"):
        a, b = raw[key].astype(np.float64), sig[key].astype(np.float64)
        same = np.array_equal(np.isfinite(a), np.isfinite(b)) and np.allclose(a[np.isfinite(a)], b[np.isfinite(b)])
        print(f"check {key}: raw == stored signed signal: {same}", flush=True)
        if not same:
            raise SystemExit(f"{key}: raw and stored signal differ, stop")

    rd_mask = build_rd_mask(data4, symbols, month_dates)
    share = np.array([(rd_mask[k] & universe[k]).sum() / max(universe[k].sum(), 1) for k in range(M)])
    first200 = next((months[k] for k in range(M) if (rd_mask[k] & universe[k]).sum() >= MIN_POOL), None)
    print(f"rd-disclosing share of the universe: 2007-04 {share[months == '2007-04'][0]:.3f}, "
          f"2016-06 {share[months == '2016-06'][0]:.3f}, 2017-06 {share[months == '2017-06'][0]:.3f}, "
          f"2018-06 {share[months == '2018-06'][0]:.3f}, 2024-06 {share[months == '2024-06'][0]:.3f}; "
          f"first month with >= {MIN_POOL} such names: {first200}", flush=True)

    proc_all: dict[str, np.ndarray] = {}
    recs, dec_rows, ic_rows, corr_rows = [], [], [], []
    for name, (key, sign, _close, maskname) in SPECS.items():
        x0 = raw[key].astype(np.float64) * sign
        extra = rd_mask if maskname == "rd" else None
        proc = np.full((M, N), np.nan)
        for k in range(M):
            valid = universe[k] & np.isfinite(x0[k]) & np.isfinite(ln_size[k])
            if extra is not None:
                valid &= extra[k]
            if valid.sum() < MIN_NAMES:
                continue
            ind = np.where(ind2_id[k] >= 0, l1_code[np.clip(ind2_id[k], 0, None)], "")
            x = winsorize(x0[k, valid], WINSOR_K)
            x = neutralize(x, ind[valid], ln_size[k, valid])
            proc[k, valid] = zscore(x)
        proc_all[name] = proc

        prev_top = None
        for k in range(M):
            base = universe[k] & np.isfinite(ret[k])
            if extra is not None:
                base &= extra[k]
            if base.sum() < MIN_POOL:
                continue
            capk = cap[k]
            ok = base & np.isfinite(proc[k]) & np.isfinite(capk) & (capk > 0)
            if ok.sum() < MIN_POOL:
                continue
            idx = np.flatnonzero(ok)
            v, r, c = proc[k, idx], ret[k, idx], capk[idx]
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
            ic_rows.append({"month": months[k], "signal": name, "ic": rank_corr(proc[k, ok], ret[k, ok])})
            top = idx[np.argsort(v, kind="stable")[-max(1, len(idx) // 10):]]
            ic_rows[-1]["turnover"] = (1.0 - len(np.intersect1d(prev_top, top)) / len(top)
                                       if prev_top is not None and len(top) else np.nan)
            prev_top = top
            for fi, fname in enumerate(factors):
                fv = values[k, :, fi]
                okf = ok & np.isfinite(fv)
                if okf.sum() >= MIN_POOL:
                    corr_rows.append({"month": months[k], "signal": name, "factor": fname,
                                      "corr": rank_corr(proc[k, okf], fv[okf])})
            okr = ok & np.isfinite(x0[k])
            corr_rows.append({"month": months[k], "signal": name, "factor": "raw",
                              "corr": rank_corr(proc[k, okr], x0[k, okr])})
    np.savez_compressed(data_dir / "exp21_processed.npz", months=months,
                        **{k: v.astype(np.float32) for k, v in proc_all.items()})

    D = pd.DataFrame(recs)
    D.to_csv(data_dir / "exp21_processed_monthly.csv", index=False)
    DEC = pd.DataFrame(dec_rows)
    DEC.to_csv(data_dir / "exp21_processed_deciles.csv", index=False)
    out = []
    for (sname, variant), g in D.groupby(["signal", "variant"], sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS + ROBUST_PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            out.append({"signal": sname, "variant": variant, "period": pname, "months": len(w),
                        "ls_mean": w.ls.mean() * 100, "ls_t": nw_tstat(w.ls.to_numpy()),
                        "ls_pos": (w.ls > 0).mean() * 100,
                        "long_mean": w.long.mean() * 100, "bench_mean": w.bench.mean() * 100,
                        "ex_mean": w.long_excess.mean() * 100, "ex_t": nw_tstat(w.long_excess.to_numpy()),
                        "ex_pos": (w.long_excess > 0).mean() * 100})
    S = pd.DataFrame(out)
    S.to_csv(data_dir / "exp21_processed_summary.csv", index=False)

    I = pd.DataFrame(ic_rows)
    I.to_csv(data_dir / "exp21_processed_ic.csv", index=False)
    iout = []
    for sname, g in I.groupby("signal", sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS + ROBUST_PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            iout.append({"signal": sname, "period": pname, "months": len(w), "ic_mean": w.ic.mean() * 100,
                         "ic_t": nw_tstat(w.ic.to_numpy()), "ic_pos": (w.ic > 0).mean() * 100,
                         "turnover": w.turnover.mean() * 100})
    IS = pd.DataFrame(iout)
    IS.to_csv(data_dir / "exp21_processed_ic_summary.csv", index=False)
    C = pd.DataFrame(corr_rows).groupby(["signal", "factor"])["corr"].mean().unstack("signal")
    C.to_csv(data_dir / "exp21_processed_corr_existing.csv")

    # -- rank-residual check on the 2017-04+ sample (all 27 existing factors finite) --------------------
    rrecs, ric = [], []
    for name, (key, sign, close, maskname) in SPECS.items():
        x0 = raw[key].astype(np.float64) * sign
        extra = rd_mask if maskname == "rd" else None
        proc = proc_all[name]
        fidx_close = [factors.index(f) for f in close]
        for k in range(M):
            base = universe[k] & np.isfinite(ret[k]) & np.all(np.isfinite(values[k]), axis=1) \
                & np.isfinite(proc[k])
            if extra is not None:
                base &= extra[k]
            if base.sum() < MIN_POOL:
                continue
            idx = np.flatnonzero(base)
            for label, src, fidx in (("~raw", x0, []), ("~proc", proc, []), ("~close", proc, fidx_close),
                                     ("~all27", proc, list(range(len(factors))))):
                F = values[k][idx][:, fidx] if fidx else np.empty((len(idx), 0))
                r = residual(src[k, idx], F)
                rr = ret[k, idx]
                order = idx[np.argsort(r, kind="stable")]
                chunks = np.array_split(order, DECILES)
                rrecs.append({"month": months[k], "signal": name, "spec": label,
                              "ls": ret[k, chunks[-1]].mean() - ret[k, chunks[0]].mean()})
                ric.append({"month": months[k], "signal": name, "spec": label, "ic": np.corrcoef(r, rr)[0, 1]})
    R = pd.DataFrame(rrecs)
    RI = pd.DataFrame(ric)
    rout = []
    for (sname, label), g in R.groupby(["signal", "spec"], sort=False):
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
    RS.to_csv(data_dir / "exp21_processed_incr.csv", index=False)

    pd.set_option("display.width", 240)
    cols = ["months", "ls_mean", "ls_t", "ls_pos", "long_mean", "bench_mean", "ex_mean", "ex_t", "ex_pos"]
    for name in SPECS:
        print(f"\n################ {name} ################")
        for pname, _, _ in PERIODS + ROBUST_PERIODS:
            part = S[(S.signal == name) & (S.period == pname)].set_index("variant")[cols].round(2)
            rawrow = S[(S.signal == name + "~raw") & (S.period == pname)].set_index("variant")[cols].round(2)
            print(f"\n--- {pname} ---")
            print(pd.concat([part, rawrow]).to_string())
        print("\n--- IC / turnover ---")
        print(IS[IS.signal == name].set_index("period")[["months", "ic_mean", "ic_t", "ic_pos", "turnover"]]
              .round(2).to_string())
        full = S[(S.signal == name) & (S.period == "full") & (S.variant == "all_ew")].iloc[0]
        fic = IS[(IS.signal == name) & (IS.period == "full")].iloc[0]
        print(f"\nfull all_ew LS t = {full.ls_t:.3f} (two-sided p = {2 * norm.sf(abs(full.ls_t)):.4f}); "
              f"IC t = {fic.ic_t:.3f} (p = {2 * norm.sf(abs(fic.ic_t)):.2e})")
        g = DEC[DEC.signal == name].groupby("decile")["ret"].mean() * 100
        print("deciles: " + " ".join(f"{g[d]:6.2f}" for d in range(1, 11)) + f"   D10-D1 {g[10] - g[1]:6.2f}")
        cc = C[name].drop(labels=["raw"], errors="ignore").sort_values(key=np.abs, ascending=False)
        print("top rank corr x100 with existing factors: " + ", ".join(f"{k} {v * 100:.1f}" for k, v in cc.head(8).items())
              + f" | raw {C.loc['raw', name] * 100:.1f}")
        print("\n--- rank-residual, 2017-04+ sample (all 27 factors finite) ---")
        print(RS[RS.signal == name].set_index(["spec", "period"]).round(2).to_string())
    print("\nwrote exp21_processed_{monthly,deciles,summary,ic,ic_summary,corr_existing,incr}.csv, "
          "exp21_processed.npz")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
