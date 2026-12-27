"""Experiment 19 (2026-12-27): RevenueSurprise and ChTax in our own processed form, plus the
3-month holding test for ChTax (OSAP's Period = 3m for ChTax).

Part A — processed form (same as exp17 / production quant_system.features.processing):
  within the universe and among names with a finite raw value:
    1. winsorize: clip to median +- 3 * 1.4826 * MAD (fallback to 1%/99% percentile if MAD == 0)
    2. neutralize: OLS residual on SW level-1 industry dummies + ln(float market cap) (centered)
    3. z-score (signals already carry OSAP's Sign: RevenueSurprise +1, ChTax +1)
  Industry = SW level-1 code (data3/daily_close.npz ind2_names first 6 chars, -1 -> ""), ln size =
  log(float_cap). Raw signals: data/exp18_signals.npz (signed). Evaluation identical to exp17
  (universe pool, ret_1m_oo, decile LS all_ew + 3 variants, NW t 3 lags, periods full / 2018-2020 /
  2021-2023 / 2024-2026, IC, turnover, correlations with the 27 existing processed factors).

Part B — ChTax 3-month holding (raw and processed):
  signal at month t, hold months t+1..t+3 (compounded ret_1m_oo, all 3 finite required), decile LS
  rebalanced every month (overlapping 3-month windows; NW t with 6 lags). Also a non-overlapping
  version: signal at quarter-end months (Mar/Jun/Sep/Dec), hold the next 3 months (simple t).

Usage: python exp19_processed.py
"""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm

MAD_SCALE = 1.4826
RESIDUAL_TOL = 1e-10
WINSOR_K = 3.0
MIN_NAMES = 30
VARIANTS = ("all_ew", "all_vw", "ex20_ew", "large_ew")
PERIODS = (("full", "2018-01", "2026-12"), ("2018-2020", "2018-01", "2020-12"),
           ("2021-2023", "2021-01", "2023-12"), ("2024-2026", "2024-01", "2026-12"))
DECILES = 10
SIGNALS = {"RevenueSurprise": "RevenueSurprise_proc", "ChTax": "ChTax_proc"}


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
    residual = x - design @ beta
    residual[np.abs(residual) <= RESIDUAL_TOL * np.abs(x).max()] = 0.0
    return residual


def zscore(x: np.ndarray) -> np.ndarray:
    std = x.std()
    return (x - x.mean()) / std if std > 0 else np.zeros_like(x)


def main() -> None:
    here = Path(__file__).resolve().parent
    data_dir = here / "data"
    panel = np.load(data_dir / "panel.npz", allow_pickle=True)
    sig = np.load(data_dir / "exp18_signals.npz", allow_pickle=True)
    dc = np.load(here / "data3" / "daily_close.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    assert np.array_equal(months, sig["months"])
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

    # ---------------- Part A: processed signals -------------------------------------------------------
    proc = {}
    for raw_name, out_name in SIGNALS.items():
        raw = sig[raw_name].astype(np.float64)
        p = np.full((M, N), np.nan)
        for k in range(M):
            ind = np.where(ind2_id[k] >= 0, l1_code[np.clip(ind2_id[k], 0, None)], "")
            valid = universe[k] & np.isfinite(raw[k]) & np.isfinite(ln_size[k])
            if valid.sum() < MIN_NAMES:
                continue
            x = winsorize(raw[k, valid], WINSOR_K)
            x = neutralize(x, ind[valid], ln_size[k, valid])
            p[k, valid] = zscore(x)
        proc[out_name] = p
    np.savez_compressed(data_dir / "exp19_processed.npz",
                        **{k: v.astype(np.float32) for k, v in proc.items()}, months=months)
    print("processed: " + ", ".join(f"{k} finite-in-univ {int((np.isfinite(v) & universe).sum())}" for k, v in proc.items()))

    # ---------------- Part A: evaluation --------------------------------------------------------------
    recs, dec_rows, ic_rows, corr_rows = [], [], [], []
    prev_top: dict[str, np.ndarray] = {}
    for k in range(M):
        base = universe[k] & np.isfinite(ret[k])
        if base.sum() < 200:
            continue
        capk = cap[k]
        for raw_name, out_name in SIGNALS.items():
            ok = base & np.isfinite(proc[out_name][k]) & np.isfinite(capk) & (capk > 0)
            if ok.sum() < 200:
                continue
            idx = np.flatnonzero(ok)
            v, r, c = proc[out_name][k, idx], ret[k, idx], capk[idx]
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
                recs.append({"month": months[k], "signal": out_name, "variant": variant, "n": len(sel),
                             "long": wmean(top), "short": wmean(bot), "ls": wmean(top) - wmean(bot),
                             "bench": wmean(sel), "long_excess": wmean(top) - wmean(sel)})
                if variant == "all_ew":
                    for d, ch in enumerate(chunks):
                        dec_rows.append({"month": months[k], "signal": out_name, "decile": d + 1,
                                         "ret": float(r[ch].mean())})
            # IC / turnover / correlations (all_ew pool)
            ic_rows.append({"month": months[k], "signal": out_name, "ic": rank_corr(v, r)})
            top = idx[np.argsort(v, kind="stable")[-max(1, len(idx) // 10):]]
            pt = prev_top.get(out_name)
            ic_rows[-1]["turnover"] = (1.0 - len(np.intersect1d(pt, top)) / len(top)) if (pt is not None and len(top)) else np.nan
            prev_top[out_name] = top
            for fi, fname in enumerate(factors):
                fv = values[k, :, fi]
                okf = ok & np.isfinite(fv)
                if okf.sum() >= 200:
                    corr_rows.append({"month": months[k], "signal": out_name, "factor": fname,
                                      "corr": rank_corr(proc[out_name][k, okf], fv[okf])})
            rawv = sig[raw_name][k].astype(np.float64)
            okr = ok & np.isfinite(rawv)
            corr_rows.append({"month": months[k], "signal": out_name, "factor": raw_name + "_raw",
                              "corr": rank_corr(proc[out_name][k, okr], rawv[okr])})

    D = pd.DataFrame(recs)
    D.to_csv(data_dir / "exp19_monthly.csv", index=False)
    DEC = pd.DataFrame(dec_rows)
    DEC.to_csv(data_dir / "exp19_deciles.csv", index=False)
    out = []
    for (sname, variant), g in D.groupby(["signal", "variant"], sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS:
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
    S.to_csv(data_dir / "exp19_summary.csv", index=False)

    I = pd.DataFrame(ic_rows)
    I.to_csv(data_dir / "exp19_ic.csv", index=False)
    iout = []
    for sname, g in I.groupby("signal", sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            iout.append({"signal": sname, "period": pname, "months": len(w), "ic_mean": w.ic.mean() * 100,
                         "ic_t": nw_tstat(w.ic.to_numpy()), "ic_pos": (w.ic > 0).mean() * 100,
                         "turnover": w.turnover.mean() * 100})
    IS = pd.DataFrame(iout)
    IS.to_csv(data_dir / "exp19_ic_summary.csv", index=False)
    C = pd.DataFrame(corr_rows).groupby(["signal", "factor"])["corr"].mean().unstack() * 100
    C.to_csv(data_dir / "exp19_corr_existing.csv")

    # ---------------- Part B: ChTax 3-month holding --------------------------------------------------
    # r3[k] = compounded return of months k+1..k+3 (ret_1m_oo[k], ret[k+1], ret[k+2])
    r3 = np.full((M, N), np.nan)
    with np.errstate(invalid="ignore"):
        for k in range(M - 2):
            a, b, c = ret[k], ret[k + 1], ret[k + 2]
            ok3 = np.isfinite(a) & np.isfinite(b) & np.isfinite(c)
            r3[k, ok3] = (1 + a[ok3]) * (1 + b[ok3]) * (1 + c[ok3]) - 1.0
    ch_variants = {"ChTax_raw": sig["ChTax"].astype(np.float64), "ChTax_proc": proc["ChTax_proc"]}
    m3_rows, d3_rows = [], []
    for name, sv in ch_variants.items():
        for k in range(M - 2):
            base = universe[k] & np.isfinite(r3[k])
            ok = base & np.isfinite(sv[k]) & np.isfinite(cap[k]) & (cap[k] > 0)
            if ok.sum() < 200:
                continue
            idx = np.flatnonzero(ok)
            order = idx[np.argsort(sv[k, ok], kind="stable")]
            chunks = np.array_split(order, DECILES)
            top, bot = chunks[-1], chunks[0]
            r = r3[k, idx]
            m3_rows.append({"month": months[k], "signal": name, "n": len(idx),
                            "long": float(r3[k, top].mean()), "short": float(r3[k, bot].mean()),
                            "ls": float(r3[k, top].mean() - r3[k, bot].mean()),
                            "bench": float(r3[k, idx].mean()),
                            "long_excess": float(r3[k, top].mean() - r3[k, idx].mean())})
            for d, ch in enumerate(chunks):
                d3_rows.append({"month": months[k], "signal": name, "decile": d + 1, "ret": float(r3[k, ch].mean())})
    M3 = pd.DataFrame(m3_rows)
    M3.to_csv(data_dir / "exp19_chtax_3m_monthly.csv", index=False)
    D3 = pd.DataFrame(d3_rows)
    D3.to_csv(data_dir / "exp19_chtax_3m_deciles.csv", index=False)
    o3 = []
    for name, g in M3.groupby("signal", sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            o3.append({"signal": name, "period": pname, "months": len(w),
                       "ls_mean": w.ls.mean() * 100, "ls_t": nw_tstat(w.ls.to_numpy(), lags=6),
                       "ls_t3": nw_tstat(w.ls.to_numpy(), lags=3),
                       "ls_pos": (w.ls > 0).mean() * 100,
                       "long_mean": w.long.mean() * 100, "bench_mean": w.bench.mean() * 100,
                       "ex_mean": w.long_excess.mean() * 100, "ex_t": nw_tstat(w.long_excess.to_numpy(), lags=6),
                       "ex_pos": (w.long_excess > 0).mean() * 100})
    S3 = pd.DataFrame(o3)
    S3.to_csv(data_dir / "exp19_chtax_3m_summary.csv", index=False)

    # non-overlapping: signal at quarter-end months (Mar/Jun/Sep/Dec), hold next 3 months
    qm = np.array([m[5:7] in ("03", "06", "09", "12") for m in months])
    no_rows = []
    for name, sv in ch_variants.items():
        for k in range(M - 2):
            if not qm[k]:
                continue
            base = universe[k] & np.isfinite(r3[k])
            ok = base & np.isfinite(sv[k]) & np.isfinite(cap[k]) & (cap[k] > 0)
            if ok.sum() < 200:
                continue
            idx = np.flatnonzero(ok)
            order = idx[np.argsort(sv[k, ok], kind="stable")]
            chunks = np.array_split(order, DECILES)
            top, bot = chunks[-1], chunks[0]
            no_rows.append({"month": months[k], "signal": name,
                            "ls": float(r3[k, top].mean() - r3[k, bot].mean()),
                            "ex": float(r3[k, top].mean() - r3[k, idx].mean())})
    NO = pd.DataFrame(no_rows)
    NO.to_csv(data_dir / "exp19_chtax_3m_nonoverlap.csv", index=False)

    pd.set_option("display.width", 220)
    print("\n=== processed signals: full all_ew ===")
    print(S[(S.period == "full") & (S.variant == "all_ew")].round(2).to_string(index=False))
    for sname in SIGNALS.values():
        print(f"\n=== {sname}: all_ew by period ===")
        print(S[(S.signal == sname) & (S.variant == "all_ew")].round(2).to_string(index=False))
        print(f"=== {sname}: full variants ===")
        print(S[(S.signal == sname) & (S.period == "full")].round(2).to_string(index=False))
    print("\n=== IC / turnover ===")
    print(IS.round(2).to_string(index=False))
    print("\n=== deciles (full, %) ===")
    for sname in SIGNALS.values():
        g = DEC[DEC.signal == sname].groupby("decile")["ret"].mean() * 100
        print(f"{sname:<22}" + " ".join(f"{g[d]:6.2f}" for d in range(1, 11)) + f"   D10-D1 {g[10] - g[1]:6.2f}")
    print("\n=== correlations x100 with existing processed factors (full) ===")
    print(C.round(1).to_string())
    print("\n=== ChTax 3-month holding (compounded, overlapping monthly, NW lags 6) ===")
    print(S3.round(2).to_string(index=False))
    print("\n=== ChTax 3-month non-overlapping (quarter-end signal months) ===")
    for name, g in NO.groupby("signal"):
        t = g.ls.mean() / g.ls.std(ddof=1) * np.sqrt(len(g))
        print(f"{name:<12} months {len(g):3d}  LS {g.ls.mean() * 100:6.2f}%/3m  t {t:5.2f}  pos {(g.ls > 0).mean() * 100:5.1f}%  excess {g.ex.mean() * 100:5.2f}")
    print("\nwrote exp19_processed.npz, exp19_monthly.csv, exp19_summary.csv, exp19_deciles.csv, exp19_ic.csv, "
          "exp19_ic_summary.csv, exp19_corr_existing.csv, exp19_chtax_3m_*.csv")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
