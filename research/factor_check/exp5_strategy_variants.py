"""Experiment 5 (2026-12-26): strategy variants suggested by experiment 1, tested in the full long-only
top-100 portfolio (same replication as exp3 Part B: family-equal composite, top 100, equal weight, monthly).

Variants:
  baseline    all 27 factors, full universe (the production score)
  drop        drop high_52w and mom_6_1 from the composite
  reverse     flip the sign of high_52w and mom_6_1 (momentum becomes reversal)
  cap20       exclude the smallest 20% of the universe by float cap
  cap40       exclude the smallest 40%
  tilt25      score = 0.75 * baseline composite + 0.25 * mean z of turn_vol_20, turn_20, pv_corr_20
  tilt50      same with 0.50 / 0.50
  tilt_fam    family weights: technical, liquidity, volatility x2, others x1
  drop_cap20  drop + cap20

Each month: return = equal-weighted ret_1m_oo of the 100 names; benchmark = equal-weight universe of the
variant's own pool (full pool for baseline/drop/reverse/tilt*); turnover = share of names replaced; cost =
0.10% per unit of turnover.

Usage: python exp5_strategy_variants.py [data_dir]
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

TOP_N = 100
COST_PER_TURNOVER = 0.0010
TILT_FACTORS = ("turn_vol_20", "turn_20", "pv_corr_20")
TILT_FAMILIES = ("technical", "liquidity", "volatility")
DROP_FACTORS = ("high_52w", "mom_6_1")


def nw_tstat(x: np.ndarray, lags: int = 3) -> float:
    x = x[np.isfinite(x)]
    n = len(x)
    if n < 12:
        return float("nan")
    e = x - x.mean()
    var = (e @ e) / n
    for lag in range(1, lags + 1):
        var += 2.0 * (1.0 - lag / (lags + 1.0)) * (e[lag:] @ e[:-lag]) / n
    return float(x.mean() / np.sqrt(var / n)) if var > 0 else float("nan")


def composite(values_row: np.ndarray, family_of: np.ndarray, factor_w: np.ndarray, fam_w: dict) -> np.ndarray:
    """Family-equal composite with per-factor and per-family weights; values_row [N, F]."""
    n = values_row.shape[0]
    families = np.unique(family_of)
    scores, weights = [], []
    for fam in families:
        cols = np.flatnonzero((family_of == fam) & (factor_w > 0))
        if len(cols) == 0:
            continue
        block = values_row[:, cols]
        w = factor_w[cols]
        fin = np.isfinite(block)
        den = (fin * w).sum(axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            s = np.where(den > 0, np.nansum(block * w, axis=1) / den, np.nan)
        scores.append(s)
        weights.append(fam_w.get(str(fam), 1.0))
    if not scores:
        return np.full(n, np.nan)
    stack = np.vstack(scores)
    weights = np.array(weights, float)
    present = np.isfinite(stack).sum(axis=0)
    wsum = (np.isfinite(stack) * weights[:, None]).sum(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        out = np.where(wsum > 0, np.nansum(stack * weights[:, None], axis=0) / wsum, np.nan)
    # same coverage rule as the production composite: at least min(4, families) family scores
    return np.where(present >= min(4, len(scores)), out, np.nan)


def top_names(score: np.ndarray, ok: np.ndarray) -> np.ndarray:
    idx = np.flatnonzero(ok & np.isfinite(score))
    if len(idx) == 0:
        return idx
    order = idx[np.argsort(-score[idx], kind="stable")]
    return order[:min(TOP_N, len(order))]


def mdd(monthly: np.ndarray) -> float:
    eq = np.cumprod(1 + monthly)
    return float((eq / np.maximum.accumulate(eq) - 1).min())


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "data"
    panel = np.load(data_dir / "panel.npz", allow_pickle=True)
    values, universe, ret = panel["values"], panel["universe"], panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    factors, families = [str(x) for x in panel["factors"]], [str(x) for x in panel["families"]]
    sessions, rows = panel["sessions"], panel["rows"]
    m, n_sym, f_count = values.shape
    keep = np.array([k for k in range(m) if np.isfinite(ret[k]).any()])
    values, universe, ret, cap = values[keep], universe[keep], ret[keep], cap[keep]
    months = np.array([sessions[r][:7] for r in np.array(rows)[keep]])
    T = len(keep)
    family_of = np.array(families)
    fidx = {f: i for i, f in enumerate(factors)}

    # float-cap percentile of each stock within the month's universe (0..1)
    cap_pct = np.full(cap.shape, np.nan)
    for k in range(T):
        u = universe[k] & np.isfinite(cap[k])
        if u.sum() == 0:
            continue
        c = cap[k, u]
        order = np.argsort(np.argsort(c, kind="stable"), kind="stable")
        cap_pct[k, u] = (order + 0.5) / u.sum()

    ones = np.ones(f_count)
    drop_w = ones.copy()
    for f in DROP_FACTORS:
        drop_w[fidx[f]] = 0.0
    fam2 = {fam: 2.0 for fam in TILT_FAMILIES}
    tilt_cols = [fidx[f] for f in TILT_FACTORS]

    variants = ["baseline", "drop", "reverse", "cap20", "cap40", "tilt25", "tilt50", "tilt_fam", "drop_cap20"]
    out = {v: [] for v in variants}
    prev_hold: dict[str, set] = {v: set() for v in variants}

    for h in range(T):
        base_ok = universe[h] & np.isfinite(ret[h])
        if base_ok.sum() < 200:
            continue
        vrow = values[h]
        comp_base = composite(vrow, family_of, ones, {})
        s3 = np.nanmean(vrow[:, tilt_cols], axis=1) if vrow[:, tilt_cols].size else None
        # s3 needs at least 2 of the 3 factors
        n3 = np.isfinite(vrow[:, tilt_cols]).sum(axis=1)
        s3 = np.where(n3 >= 2, np.nansum(vrow[:, tilt_cols], axis=1) / np.maximum(n3, 1), np.nan)

        vrow_rev = vrow.copy()
        for f in DROP_FACTORS:
            vrow_rev[:, fidx[f]] = -vrow_rev[:, fidx[f]]

        scores = {
            "baseline": (comp_base, base_ok),
            "drop": (composite(vrow, family_of, drop_w, {}), base_ok),
            "reverse": (composite(vrow_rev, family_of, ones, {}), base_ok),
            "cap20": (comp_base, base_ok & (cap_pct[h] > 0.20)),
            "cap40": (comp_base, base_ok & (cap_pct[h] > 0.40)),
            "tilt_fam": (composite(vrow, family_of, ones, fam2), base_ok),
            "drop_cap20": (composite(vrow, family_of, drop_w, {}), base_ok & (cap_pct[h] > 0.20)),
        }
        for a in (0.25, 0.50):
            sc = (1 - a) * comp_base + a * s3
            sc = np.where(np.isfinite(sc), sc, comp_base)
            scores[f"tilt{int(a * 100)}"] = (sc, base_ok)

        for v in variants:
            score, ok = scores[v]
            if ok.sum() < 200:
                continue
            names = top_names(score, ok)
            if len(names) < 20:
                continue
            r = ret[h, names].mean()
            bench = ret[h][ok].mean()                      # the variant's own pool, equal weight
            bench_full = ret[h][base_ok].mean()            # full universe, equal weight
            hold = set(names.tolist())
            turnover = 1.0 if not prev_hold[v] else 1.0 - len(hold & prev_hold[v]) / len(hold)
            prev_hold[v] = hold
            out[v].append({
                "month": months[h], "ret": r, "bench": bench, "bench_full": bench_full,
                "excess": r - bench, "excess_full": r - bench_full, "turnover": turnover,
                "n_names": len(names), "pool": int(ok.sum()),
                "top_small20_share": float((cap_pct[h, names] <= 0.20).mean()),
                "top_cap_pct_median": float(np.median(cap_pct[h, names])),
            })

    periods = (("full", "2006-01", "2026-12"), ("2006-2020", "2006-01", "2020-12"),
               ("2021-2023", "2021-01", "2023-12"), ("2024-2026", "2024-01", "2026-12"))
    rows = []
    monthly = {}
    for v in variants:
        d = pd.DataFrame(out[v])
        d.to_csv(data_dir / f"exp5_monthly_{v}.csv", index=False)
        monthly[v] = d.set_index("month")
        for pname, a, b in periods:
            w = d[(d.month >= a) & (d.month <= b)]
            if len(w) < 12:
                continue
            cost = w.turnover.mean() * COST_PER_TURNOVER
            rows.append({
                "variant": v, "period": pname, "months": len(w),
                "ret": w.ret.mean() * 100, "bench": w.bench.mean() * 100,
                "excess": w.excess.mean() * 100, "excess_t": nw_tstat(w.excess.to_numpy()),
                "excess_cost": (w.excess.mean() - cost) * 100,
                "excess_full": w.excess_full.mean() * 100, "excess_full_t": nw_tstat(w.excess_full.to_numpy()),
                "turnover": w.turnover.mean() * 100, "mdd": mdd(w.ret.to_numpy()) * 100,
                "top_small20_share": w.top_small20_share.mean() * 100,
                "top_cap_pct_median": w.top_cap_pct_median.median() * 100,
                "pool": w.pool.mean(),
            })
    S = pd.DataFrame(rows)
    S.to_csv(data_dir / "exp5_summary.csv", index=False)
    pd.set_option("display.width", 260)
    for pname, _, _ in periods:
        w = S[S.period == pname].set_index("variant").reindex(variants)
        print(f"\n=== {pname} ===")
        print(w[["months", "ret", "bench", "excess", "excess_t", "excess_cost", "excess_full", "turnover",
                 "mdd", "top_small20_share", "top_cap_pct_median", "pool"]].round(2).to_string())

    print("\nmonthly excess correlation (full period) vs baseline:")
    ex = pd.DataFrame({v: monthly[v]["excess"] for v in variants})
    print(ex.corr().round(2).to_string())


if __name__ == "__main__":
    main()
