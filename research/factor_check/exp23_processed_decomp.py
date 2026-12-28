"""Experiment 23e addendum (2026-12-28): where does the processed form of MomSeason06YrPlus lose the raw
signal's long-short?

exp23_processed.py found that the processed signal (MAD winsorize -> industry + size neutralization ->
z-score) has a long-short of +0.51 (t 3.03) where the raw signal has +0.98 (t 3.71). This script runs the
steps one at a time on the same pool so that the drop can be attributed:

  raw        the raw signal
  win        MAD 3x winsorize only
  ind        industry neutralization only (SW level-1 dummies, no size)
  size       ln(float cap) neutralization only (no industry)
  win_ind    winsorize + industry
  win_size   winsorize + size
  proc       winsorize + industry + size + z-score (the production pipeline)

For each: decile LS (all_ew), NW t, long-only excess, rank IC.

The steps are computed on the production processing set (in the universe, finite raw value, finite size)
and evaluated on the subset that also has a finite next-month return, exactly as exp23_processed.py does,
so "raw" and "proc" must reproduce its numbers (asserted).

Usage: python exp23_processed_decomp.py
"""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from exp23_processed import MAD_SCALE, MIN_NAMES, MIN_POOL, WINSOR_K, nw_tstat, rank_corr, zscore

HERE = Path(__file__).resolve().parent
PERIODS = (("full", "2006-01", "2026-12"), ("2013-2020", "2013-01", "2020-12"),
           ("2021-2023", "2021-01", "2023-12"), ("2024-2026", "2024-01", "2026-12"))
STEPS = ("raw", "win", "ind", "size", "win_ind", "win_size", "proc")


def clip_mad(x: np.ndarray) -> np.ndarray:
    median = np.median(x)
    mad = np.median(np.abs(x - median)) * MAD_SCALE
    if mad > 0:
        return np.clip(x, median - WINSOR_K * mad, median + WINSOR_K * mad)
    low, high = np.percentile(x, [1, 99])
    return np.clip(x, low, high)


def resid(x: np.ndarray, design: np.ndarray) -> np.ndarray:
    beta, *_ = np.linalg.lstsq(design, x, rcond=None)
    return x - design @ beta


def industry_design(industry: np.ndarray) -> np.ndarray:
    groups, inverse = np.unique(industry, return_inverse=True)
    d = np.zeros((len(industry), len(groups)))
    d[np.arange(len(industry)), inverse] = 1.0
    return d


def main() -> None:
    data = HERE / "data"
    panel = np.load(data / "panel.npz", allow_pickle=True)
    sig = np.load(data / "exp23_signals.npz", allow_pickle=True)
    dc = np.load(HERE / "data3" / "daily_close.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    ind2_id = np.asarray(dc["ind2_id"])
    ind2_names = np.array([str(n) for n in dc["ind2_names"]])
    l1_code = np.array([n[:6] if len(n) >= 6 and n[:6].isdigit() else "" for n in ind2_names])
    x0 = sig["MomSeason06YrPlus"].astype(np.float64)
    M, N = universe.shape
    with np.errstate(invalid="ignore", divide="ignore"):
        ln_size = np.where(cap > 0, np.log(cap), np.nan)

    recs, r2 = [], []
    for k in range(M):
        base = universe[k] & np.isfinite(ret[k])
        valid = universe[k] & np.isfinite(x0[k]) & np.isfinite(ln_size[k])
        if base.sum() < MIN_POOL or valid.sum() < MIN_NAMES:
            continue
        vid = np.flatnonzero(valid)                         # the production processing set
        x = x0[k, vid]
        ind = np.where(ind2_id[k] >= 0, l1_code[np.clip(ind2_id[k], 0, None)], "")[vid]
        Dm = industry_design(ind)
        S = (ln_size[k, vid] - ln_size[k, vid].mean())[:, None]
        DS = np.hstack([Dm, S])
        w = clip_mad(x)
        steps = {"raw": x, "win": w, "ind": resid(x, Dm), "size": resid(x, S), "win_ind": resid(w, Dm),
                 "win_size": resid(w, S), "proc": zscore(resid(w, DS))}
        # share of the cross-sectional variance of the raw signal explained by industry / size
        xc = x - x.mean()
        ss = float(xc @ xc)
        for label, design in (("industry", Dm), ("size", np.hstack([np.ones((len(x), 1)), S])),
                              ("industry+size", DS)):
            fit = design @ np.linalg.lstsq(design, xc, rcond=None)[0]
            r2.append({"month": months[k], "part": label, "r2": 1.0 - float(((xc - fit) ** 2).sum()) / ss})
        idx = np.flatnonzero(base & valid)                  # the evaluation set
        pos = np.searchsorted(vid, idx)                     # positions of idx inside vid
        r = ret[k, idx]
        for name in STEPS:
            v = steps[name][pos]
            ch = np.array_split(np.argsort(v, kind="stable"), 10)
            top, bot = ch[-1], ch[0]
            recs.append({"month": months[k], "step": name, "n": len(idx), "ls": r[top].mean() - r[bot].mean(),
                         "ex": r[top].mean() - r.mean(), "ic": rank_corr(v, r)})
    D = pd.DataFrame(recs)
    R2 = pd.DataFrame(r2)
    out = []
    for name in STEPS:
        g = D[D.step == name].sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            out.append({"step": name, "period": pname, "months": len(w), "ls_mean": w.ls.mean() * 100,
                        "ls_t": nw_tstat(w.ls.to_numpy()), "ex_mean": w.ex.mean() * 100,
                        "ex_t": nw_tstat(w.ex.to_numpy()), "ic_mean": w.ic.mean() * 100,
                        "ic_t": nw_tstat(w.ic.to_numpy())})
    S = pd.DataFrame(out)
    S.to_csv(data / "exp23_processed_decomp.csv", index=False)
    ref = pd.read_csv(data / "exp23_processed_summary.csv")
    ref = ref[(ref.period == "full") & (ref.variant == "all_ew")].set_index("signal")
    for step, key in (("raw", "MomSeason06YrPlus_proc~raw"), ("proc", "MomSeason06YrPlus_proc")):
        got = S[(S.step == step) & (S.period == "full")].iloc[0]
        want = ref.loc[key]
        assert int(got.months) == int(want.months) and abs(got.ls_mean - want.ls_mean) < 1e-9, \
            f"{step}: {got.ls_mean} vs {key} {want.ls_mean}"
        print(f"check {step} == {key}: LS {got.ls_mean:.4f} (t {got.ls_t:.3f}), months {int(got.months)}")
    R2m = R2.groupby("part")["r2"].mean() * 100
    R2m.to_csv(data / "exp23_processed_decomp_r2.csv")
    pd.set_option("display.width", 200)
    print("=== MomSeason06YrPlus: the processing steps one at a time (all_ew, %/mo, NW t) ===")
    print(S[S.period == "full"].set_index("step").reindex(STEPS)[
        ["months", "ls_mean", "ls_t", "ex_mean", "ex_t", "ic_mean", "ic_t"]].round(2).to_string())
    print("\n=== full period per step: 2013-2020 / 2021-2023 / 2024-2026 LS ===")
    piv = S[S.period != "full"].pivot(index="step", columns="period", values="ls_mean").reindex(STEPS)
    print(piv.round(2).to_string())
    print("\n=== share of the raw signal's cross-sectional variance explained (mean over months, %) ===")
    print(R2m.round(1).to_string())
    print("\nwrote data/exp23_processed_decomp.csv, data/exp23_processed_decomp_r2.csv")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
