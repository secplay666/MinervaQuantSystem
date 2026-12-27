"""Experiment 17 (2026-12-27): RD (R&D / market cap) in our own processed form.

The production pipeline (quant_system.features.processing, same as build_panel.py / panel.npz):
within the universe and among names with a finite raw value:
  1. winsorize: clip to median +- 3 * 1.4826 * MAD (fallback to 1%/99% percentile if MAD == 0)
  2. neutralize: OLS residual on SW level-1 industry dummies + ln(float market cap) (centered)
  3. z-score, direction applied (+1 for RD)
Industry = SW level-1 code of the month (data3/daily_close.npz ind2_names first 6 chars, -1 if unclassified),
ln size = log(float_cap) from panel.npz.

Evaluation identical to exp16 (universe pool, ret_1m_oo, decile LS all_ew + 3 variants, NW t 3 lags,
periods full / 2018-2020 / 2021-2023 / 2024-2026, IC, turnover, BH q, correlations with the 27 existing
processed factors). Also saves the processed signal and the raw-vs-processed rank correlation.

Usage: python exp17_rd_processed.py
"""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import false_discovery_control, norm

MAD_SCALE = 1.4826
RESIDUAL_TOL = 1e-10
WINSOR_K = 3.0
MIN_NAMES = 30
VARIANTS = ("all_ew", "all_vw", "ex20_ew", "large_ew")
PERIODS = (("full", "2018-01", "2026-12"), ("2018-2020", "2018-01", "2020-12"),
           ("2021-2023", "2021-01", "2023-12"), ("2024-2026", "2024-01", "2026-12"))
DECILES = 10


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
    raw = np.load(data_dir / "exp16_raw.npz", allow_pickle=True)
    dc = np.load(here / "data3" / "daily_close.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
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
    M, N = universe.shape

    rd = raw["RD"].astype(np.float64)
    with np.errstate(invalid="ignore", divide="ignore"):
        ln_size = np.where(cap > 0, np.log(cap), np.nan)
    proc = np.full((M, N), np.nan)
    for k in range(M):
        ind = np.where(ind2_id[k] >= 0, l1_code[np.clip(ind2_id[k], 0, None)], "")
        valid = universe[k] & np.isfinite(rd[k]) & np.isfinite(ln_size[k])
        if valid.sum() < MIN_NAMES:
            continue
        x = winsorize(rd[k, valid], WINSOR_K)
        x = neutralize(x, ind[valid], ln_size[k, valid])
        proc[k, valid] = zscore(x)
    np.savez_compressed(data_dir / "exp17_rd_processed.npz", RD_proc=proc.astype(np.float32), months=months)

    # -- evaluation -------------------------------------------------------------------------------------
    recs, dec_rows = [], []
    for k in range(M):
        base = universe[k] & np.isfinite(ret[k])
        if base.sum() < 200:
            continue
        capk = cap[k]
        ok = base & np.isfinite(proc[k]) & np.isfinite(capk) & (capk > 0)
        if ok.sum() < 200:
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
            recs.append({"month": months[k], "signal": "RD_proc", "variant": variant, "n": len(sel),
                         "long": wmean(top), "short": wmean(bot), "ls": wmean(top) - wmean(bot),
                         "bench": wmean(sel), "long_excess": wmean(top) - wmean(sel)})
            if variant == "all_ew":
                for d, ch in enumerate(chunks):
                    dec_rows.append({"month": months[k], "signal": "RD_proc", "decile": d + 1,
                                     "ret": float(r[ch].mean())})
    D = pd.DataFrame(recs)
    D.to_csv(data_dir / "exp17_monthly.csv", index=False)
    DEC = pd.DataFrame(dec_rows)
    DEC.to_csv(data_dir / "exp17_deciles.csv", index=False)

    out = []
    for variant, g in D.groupby("variant", sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            out.append({"signal": "RD_proc", "variant": variant, "period": pname, "months": len(w),
                        "ls_mean": w.ls.mean() * 100, "ls_t": nw_tstat(w.ls.to_numpy()),
                        "ls_pos": (w.ls > 0).mean() * 100,
                        "long_mean": w.long.mean() * 100, "bench_mean": w.bench.mean() * 100,
                        "ex_mean": w.long_excess.mean() * 100, "ex_t": nw_tstat(w.long_excess.to_numpy()),
                        "ex_pos": (w.long_excess > 0).mean() * 100})
    S = pd.DataFrame(out)
    S.to_csv(data_dir / "exp17_summary.csv", index=False)

    # -- IC, turnover, correlations with the 27 existing processed factors ------------------------------
    ic_rows, corr_rows = [], []
    prev_top = None
    for k in range(M):
        base = universe[k] & np.isfinite(ret[k])
        if base.sum() < 200:
            continue
        ok = base & np.isfinite(proc[k]) & np.isfinite(cap[k]) & (cap[k] > 0)
        if ok.sum() < 200:
            continue
        ic_rows.append({"month": months[k], "ic": rank_corr(proc[k, ok], ret[k, ok])})
        idx = np.flatnonzero(ok)
        top = idx[np.argsort(proc[k, idx], kind="stable")[-max(1, len(idx) // 10):]]
        if prev_top is not None and len(top):
            ic_rows[-1]["turnover"] = 1.0 - len(np.intersect1d(prev_top, top)) / len(top)
        else:
            ic_rows[-1]["turnover"] = np.nan
        prev_top = top
        for fi, fname in enumerate(factors):
            fv = values[k, :, fi]
            okf = ok & np.isfinite(fv)
            if okf.sum() >= 200:
                corr_rows.append({"month": months[k], "factor": fname, "corr": rank_corr(proc[k, okf], fv[okf])})
        # raw vs processed
        okr = ok & np.isfinite(rd[k])
        corr_rows.append({"month": months[k], "factor": "RD_raw", "corr": rank_corr(proc[k, okr], rd[k, okr])})
    I = pd.DataFrame(ic_rows)
    I.to_csv(data_dir / "exp17_ic.csv", index=False)
    iout = []
    for pname, a, b in PERIODS:
        w = I[(I.month >= a) & (I.month <= b)]
        if len(w) < 12:
            continue
        iout.append({"period": pname, "months": len(w), "ic_mean": w.ic.mean() * 100,
                     "ic_t": nw_tstat(w.ic.to_numpy()), "ic_pos": (w.ic > 0).mean() * 100,
                     "turnover": w.turnover.mean() * 100})
    IS = pd.DataFrame(iout)
    IS.to_csv(data_dir / "exp17_ic_summary.csv", index=False)
    C = pd.DataFrame(corr_rows).groupby("factor")["corr"].mean().sort_values(key=np.abs, ascending=False)
    C.to_csv(data_dir / "exp17_corr_existing.csv")
    full_ic = IS.set_index("period").loc["full"]
    q_ic = float(false_discovery_control(2 * norm.sf(abs(full_ic.ic_t))) if False else 2 * norm.sf(abs(full_ic.ic_t)))
    full_ls = S[(S.period == "full") & (S.variant == "all_ew")].iloc[0]

    pd.set_option("display.width", 220)
    print("=== RD processed (winsorize 3 MAD + neutralize SW L1 + ln float cap + z-score) ===")
    for pname, _, _ in PERIODS:
        part = S[S.period == pname].set_index("variant")[["months", "ls_mean", "ls_t", "ls_pos", "long_mean",
                                                           "ex_mean", "ex_t", "ex_pos"]].round(2)
        print(f"\n--- {pname} ---")
        print(part.to_string())
    print("\n=== IC / turnover ===")
    print(IS.round(2).to_string(index=False))
    print(f"\nfull all_ew LS t = {full_ls.ls_t:.3f}  (two-sided p = {2 * norm.sf(abs(full_ls.ls_t)):.4f})")
    print(f"full IC t = {full_ic.ic_t:.3f}  (two-sided p = {q_ic:.2e})")
    print("\n=== decile average next-month return (%), all_ew, full ===")
    g = DEC.groupby("decile")["ret"].mean() * 100
    print(" ".join(f"{g[d]:6.2f}" for d in range(1, 11)) + f"   D10-D1 {g[10] - g[1]:6.2f}")
    print("\n=== mean monthly rank correlation x100 with existing processed factors (full sample) ===")
    print(C.mul(100).round(1).to_string())
    print("\nwrote exp17_monthly.csv, exp17_summary.csv, exp17_deciles.csv, exp17_ic.csv, "
          "exp17_ic_summary.csv, exp17_corr_existing.csv, exp17_rd_processed.npz")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
