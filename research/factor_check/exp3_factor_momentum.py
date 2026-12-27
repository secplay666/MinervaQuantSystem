"""Experiment 3 (2026-12-26): factor momentum on our 27 factors (after the Xiamen paper, 计量经济学报).

    python exp3_factor_momentum.py data

Part A - the paper's factor-level test, on our factor long-short returns (top minus bottom decile, equal weight):
  TSMOM  at month end h: look at the mean factor return over the 11 months F[h-12]..F[h-2] (the last month is
         skipped: F[h-1] is only realised at the open after h).  Past return > 0 -> long the factor in month h,
         < 0 -> short.  The strategy return is the equal-weighted average over the factors with a signal.
  CSMOM  same window, long the factors above the cross-sectional median, short those below.
  Reported: mean monthly return, Newey-West t, long leg and short leg separately, and the "always long all
  factors" average for comparison.

Part B - the long-only version we could actually run, at the stock level:
  baseline   composite of all 27 factors, family equal (the strategy's score), top 100 stocks, equal weight
  TSMOM      composite of the factors with a positive 11-month return, family equal, top 100
  CSMOM      composite of the factors above the median past return, family equal, top 100
  no-fin     the 15 price-volume factors only (exists 2006-2026)
  Each month: return = equal-weighted ret_1m_oo of the 100 names (bought at the open after the month end),
  excess over the equal-weight universe; turnover = share of names replaced; cost = 0.10% per unit of turnover
  (5 bp slippage + 2.5 bp commission + 5 bp stamp duty on sells).

Look-back variants checked for TSMOM: 11 months (h-12..h-2), 12 months (h-13..h-2), 6 months (h-7..h-2).
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

TOP_N = 100
COST_PER_TURNOVER = 0.0010
DECILES = 10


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


def factor_returns(values: np.ndarray, universe: np.ndarray, ret: np.ndarray) -> np.ndarray:
    """Top decile minus bottom decile, equal weighted; [T, F]."""
    t_count, _, f_count = values.shape
    out = np.full((t_count, f_count), np.nan)
    for k in range(t_count):
        ok = universe[k] & np.isfinite(ret[k])
        for f in range(f_count):
            sel = ok & np.isfinite(values[k, :, f])
            if sel.sum() < 50:
                continue
            v, r = values[k, sel, f], ret[k, sel]
            order = np.argsort(v, kind="stable")
            groups = np.array_split(order, DECILES)
            out[k, f] = r[groups[-1]].mean() - r[groups[0]].mean()
    return out


def past_mean(F: np.ndarray, h: int, lookback: int) -> np.ndarray:
    """Mean factor return over F[h-lookback] .. F[h-2] (the most recent lookback-1 months, skipping h-1)."""
    lo = h - lookback
    if lo < 0:
        return np.full(F.shape[1], np.nan)
    return np.nanmean(F[lo:h - 1], axis=0)


def family_composite(values_row: np.ndarray, family_of: np.ndarray, selected: np.ndarray) -> np.ndarray:
    """Family-equal composite of the selected factors; values_row [N, F] (NaN outside universe)."""
    n = values_row.shape[0]
    families = np.unique(family_of)
    scores = []
    for fam in families:
        cols = np.flatnonzero((family_of == fam) & selected)
        if len(cols) == 0:
            continue
        block = values_row[:, cols]
        with np.errstate(invalid="ignore"):
            counts = np.isfinite(block).sum(axis=1)
            scores.append(np.where(counts > 0, np.nansum(block, axis=1) / np.maximum(counts, 1), np.nan))
    if not scores:
        return np.full(n, np.nan)
    stack = np.vstack(scores)
    present = np.isfinite(stack).sum(axis=0)
    out = np.nansum(stack, axis=0) / len(scores)
    return np.where(present >= min(4, len(scores)), out, np.nan)


def top_names(score: np.ndarray, ok: np.ndarray) -> np.ndarray:
    idx = np.flatnonzero(ok & np.isfinite(score))
    if len(idx) == 0:
        return idx
    order = idx[np.argsort(-score[idx], kind="stable")]
    return order[:min(TOP_N, len(order))]


def main() -> None:
    data_dir = Path(sys.argv[1])
    panel = np.load(data_dir / "panel.npz", allow_pickle=True)
    values, universe, ret = panel["values"], panel["universe"], panel["ret_1m_oo"].astype(np.float64)
    factors, families = [str(x) for x in panel["factors"]], [str(x) for x in panel["families"]]
    sessions, rows = panel["sessions"], panel["rows"]
    m, n_sym, f_count = values.shape
    keep = np.array([k for k in range(m) if np.isfinite(ret[k]).any()])
    values, universe, ret = values[keep], universe[keep], ret[keep]
    months = np.array([sessions[r][:7] for r in np.array(rows)[keep]])
    T = len(keep)
    family_of = np.array(families)
    mkt = np.array([ret[k][universe[k] & np.isfinite(ret[k])].mean() for k in range(T)])

    F = factor_returns(values, universe, ret)
    F_vw = None  # equal-weight factor returns only; the long-only part uses the stock-level composite

    # ---------------------------------------------------------------- Part A: factor-level
    print("=== Part A: factor-level momentum (long-short across factors), monthly % ===")
    rows_a = []
    for lookback in (12, 13, 7):          # h-12..h-2 (11 months), h-13..h-2 (12), h-7..h-2 (6)
        for scheme in ("tsmom", "csmom"):
            series = []
            for h in range(lookback, T):
                past = past_mean(F, h, lookback)
                avail = np.isfinite(past) & np.isfinite(F[h])
                if avail.sum() < 3:
                    continue
                p = past[avail]
                if scheme == "tsmom":
                    s = np.where(p > 0, 1.0, -1.0)
                else:
                    s = np.where(p > np.median(p), 1.0, -1.0)
                f = F[h, avail]
                long_leg = f[s > 0].mean() if (s > 0).any() else np.nan
                short_leg = f[s < 0].mean() if (s < 0).any() else np.nan
                series.append({"month": months[h], "all": f.mean(), "ls": (s * f).mean(), "long": long_leg,
                               "short": short_leg, "n": int(avail.sum()), "n_long": int((s > 0).sum())})
            d = pd.DataFrame(series)
            rows_a.append(d.assign(lookback=lookback, scheme=scheme))
    A = pd.concat(rows_a)
    for (lookback, scheme), d in A.groupby(["lookback", "scheme"]):
        if lookback != 12:
            continue
        for name, start, end in (("full", "2007-01", "2026-12"), ("2007-2020", "2007-01", "2020-12"),
                                 ("2021-2026", "2021-01", "2026-12")):
            w = d[(d.month >= start) & (d.month <= end)]
            if len(w) < 12:
                continue
            print(f"{scheme:<6} lb{lookback} {name:<10} n={len(w):3d}  all={w['all'].mean()*100:5.2f}  "
                  f"ls={w['ls'].mean()*100:5.2f} (t {nw_tstat(w['ls'].to_numpy()):4.2f})  "
                  f"long={w['long'].mean()*100:5.2f}  short={w['short'].mean()*100:5.2f}  "
                  f"avg factors {w['n'].mean():.1f}, long {w['n_long'].mean():.1f}")
    print("\nlook-back sensitivity (ls mean % / t), full sample:")
    for (lookback, scheme), d in A.groupby(["lookback", "scheme"]):
        print(f"  {scheme:<6} lb{lookback}: {d['ls'].mean()*100:5.2f} (t {nw_tstat(d['ls'].to_numpy()):4.2f})")
    A.to_csv(data_dir / "exp3_partA.csv", index=False)

    # ---------------------------------------------------------------- Part B: long-only, stock level
    print("\n=== Part B: long-only top-100 portfolios ===")
    strategies = ("baseline", "tsmom", "csmom", "tsmom_lo", "no_fin")
    out = {s: [] for s in strategies}
    prev_hold: dict[str, set] = {s: set() for s in strategies}
    for h in range(13, T):
        ok = universe[h] & np.isfinite(ret[h])
        if ok.sum() < 200:
            continue
        past = past_mean(F, h, 12)                 # F[h-12]..F[h-2]
        avail = np.isfinite(past)
        fin = np.isin(family_of, ("value", "quality", "growth"))
        sel = {
            "baseline": np.ones(f_count, dtype=bool),
            "no_fin": ~fin,
            "tsmom": avail & (past > 0),
            "csmom": avail & (past > np.median(past[avail])),
        }
        # tsmom_lo: the strategy keeps the families with a positive family momentum; here: factors selected as
        # tsmom, but a stock is only scored if at least 4 families survive
        sel["tsmom_lo"] = sel["tsmom"]
        for s in strategies:
            if sel[s].sum() == 0:
                continue
            score = family_composite(values[h], family_of, sel[s])
            names = top_names(score, ok)
            if len(names) < 20:
                continue
            r = ret[h, names].mean()
            hold = set(names.tolist())
            turnover = 1.0 if not prev_hold[s] else 1.0 - len(hold & prev_hold[s]) / len(hold)
            prev_hold[s] = hold
            out[s].append({"month": months[h], "ret": r, "bench": mkt[h], "excess": r - mkt[h],
                           "turnover": turnover, "n_factors": int(sel[s].sum())})
    for s in strategies:
        d = pd.DataFrame(out[s])
        d.to_csv(data_dir / f"exp3_partB_{s}.csv", index=False)
        for name, start, end in (("full", "2007-01", "2026-12"), ("2007-2020", "2007-01", "2020-12"),
                                 ("2021-2023", "2021-01", "2023-12"), ("2024-2026", "2024-01", "2026-12")):
            w = d[(d.month >= start) & (d.month <= end)]
            if len(w) < 12:
                continue
            cost = w.turnover.mean() * COST_PER_TURNOVER
            print(f"{s:<10} {name:<10} n={len(w):3d}  ret={w.ret.mean()*100:5.2f}  bench={w.bench.mean()*100:5.2f}  "
                  f"excess={w.excess.mean()*100:5.2f} (t {nw_tstat(w.excess.to_numpy()):4.2f})  "
                  f"excess-cost={w.excess.mean()*100 - cost*100:5.2f}  turnover={w.turnover.mean()*100:4.1f}%/mo  "
                  f"factors={w.n_factors.mean():4.1f}")

    print("\nmonthly excess correlation (full):")
    ex = pd.DataFrame({s: pd.DataFrame(out[s]).set_index("month")["excess"] for s in strategies})
    print(ex.corr().round(2).to_string())


if __name__ == "__main__":
    main()
