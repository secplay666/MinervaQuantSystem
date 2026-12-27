"""Experiment 1 (2026-12-26): do the 27 factors survive value weighting and the removal of small caps?

    cd ~/L1/MinervaQuantSystem && PYTHONPATH=src .venv/bin/python ~/L1/research/factor_check/exp1_microcap.py \
        ~/L1/research/factor_check/data

Reads data/panel.npz; writes exp1_monthly.csv (month x factor x variant x decile) and exp1_summary.csv
(factor x variant x period statistics).  This is not a backtest: positions are formed at the open after each
month end from the factors of that month end and held to the open after the next month end (ret_1m_oo), so a
month is one observation.  Fills at limit-up opens and the engine's locks are not applied.

The question is the one Hou / Xue / Zhang ask in "Replicating Anomalies": equal-weighted sorts on a
micro-cap-heavy universe overstate what a factor earns.  Our strategy sorts equal-weighted inside the top-1800
liquidity universe, so the baseline here is ``all_ew``.  Variants:

  all_ew / all_vw     every valid name, equal / float-cap weighted
  ex20_ew / ex20_vw   the same without the smallest 20% by float cap
  large_ew / large_vw only the largest 30% by float cap (the size tercile's top)
  mid_ew, small_ew    the other two size terciles, equal weighted (where does the return come from?)
  bigbp_ew            decile cutoffs taken from the large-cap tercile only, then applied to every name
                      (their "NYSE breakpoints"); the extreme deciles then hold few small caps
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

VARIANTS = ("all_ew", "all_vw", "ex20_ew", "ex20_vw", "large_ew", "large_vw", "mid_ew", "small_ew", "bigbp_ew")
PERIODS = (("full", "2005-01-01", "2026-12-31"), ("2005-2020", "2005-01-01", "2020-12-31"),
           ("2021-2023", "2021-01-01", "2023-12-31"), ("2024-2026", "2024-01-01", "2026-12-31"))
DECILES = 10


def nw_tstat(x: np.ndarray, lags: int = 3) -> float:
    """t-statistic of the mean with a Newey-West (Bartlett) variance, ``lags`` lags."""
    x = x[np.isfinite(x)]
    n = len(x)
    if n < 12:
        return float("nan")
    e = x - x.mean()
    var = (e @ e) / n
    for lag in range(1, lags + 1):
        if lag >= n:
            break
        var += 2.0 * (1.0 - lag / (lags + 1.0)) * (e[lag:] @ e[:-lag]) / n
    if var <= 0:
        return float("nan")
    return float(x.mean() / np.sqrt(var / n))


def weighted_mean(values: np.ndarray, weights: np.ndarray | None) -> float:
    if weights is None:
        return float(values.mean())
    total = weights.sum()
    return float((values * weights).sum() / total) if total > 0 else float("nan")


def decile_returns(values: np.ndarray, returns: np.ndarray, caps: np.ndarray, weighted: bool,
                   breakpoints: np.ndarray | None) -> tuple[np.ndarray, list[np.ndarray]]:
    """Return per-decile returns (low to high) and the index arrays of each decile."""
    if breakpoints is None:
        order = np.argsort(values, kind="stable")
        groups = np.array_split(order, DECILES)
    else:
        # cutoffs are the (1/10 .. 9/10) quantiles of the large-cap cross-section
        groups = [np.flatnonzero((values > low) & (values <= high))
                  for low, high in zip(np.concatenate([[-np.inf], breakpoints]), np.concatenate([breakpoints, [np.inf]]))]
    out = np.full(DECILES, np.nan)
    members: list[np.ndarray] = []
    for d, members_d in enumerate(groups):
        members.append(members_d)
        if len(members_d):
            out[d] = weighted_mean(returns[members_d], caps[members_d] if weighted else None)
    return out, members


def main() -> None:
    data_dir = Path(sys.argv[1])
    panel = np.load(data_dir / "panel.npz", allow_pickle=True)
    sessions, rows = panel["sessions"], panel["rows"]
    values, universe, caps = panel["values"], panel["universe"], panel["float_cap"].astype(np.float64)
    ret = panel["ret_1m_oo"].astype(np.float64)
    factors, families = [str(x) for x in panel["factors"]], [str(x) for x in panel["families"]]
    months = np.array([f"{sessions[r][:7]}" for r in rows])
    m, _, f_count = values.shape

    monthly = []          # long-format monthly decile returns
    composition = []      # per month / factor / variant: names and small-cap share of the top decile
    for k in range(m):
        if not np.isfinite(ret[k]).any():
            continue
        base = universe[k] & np.isfinite(caps[k]) & (caps[k] > 0) & np.isfinite(ret[k])
        if base.sum() < 200:
            continue
        cap_k = caps[k]
        small_cut, large_cut = np.quantile(cap_k[base], [1 / 3, 2 / 3])
        is_small, is_large = cap_k <= small_cut, cap_k >= large_cut
        for f in range(f_count):
            ok = base & np.isfinite(values[k, :, f])
            if ok.sum() < 200:
                continue
            idx = np.flatnonzero(ok)
            v, r, c = values[k, idx, f], ret[k, idx], cap_k[idx]
            small, large = is_small[idx], is_large[idx]
            sets = {"all": np.arange(len(idx)), "bigbp": np.arange(len(idx)),
                    "ex20": np.flatnonzero(c > np.quantile(c, 0.20)),
                    "large": np.flatnonzero(large), "mid": np.flatnonzero(~small & ~large),
                    "small": np.flatnonzero(small)}
            big_breakpoints = np.quantile(v[large], np.arange(1, DECILES) / DECILES) if large.sum() >= 50 else None
            for variant in VARIANTS:
                name, weighting = variant.split("_")
                sel = sets[name]
                if len(sel) < 50:
                    continue
                breakpoints = big_breakpoints if name == "bigbp" else None
                dec, members = decile_returns(v[sel], r[sel], c[sel], weighting == "vw", breakpoints)
                top = sel[members[-1]]
                composition.append((months[k], factors[f], variant, len(top),
                                    float(small[top].mean()) if len(top) else np.nan))
                row = {"month": months[k], "factor": factors[f], "variant": variant}
                for d in range(DECILES):
                    row[f"d{d + 1}"] = dec[d]
                row["benchmark"] = weighted_mean(r[sel], c[sel] if weighting == "vw" else None)
                monthly.append(row)

    frame = pd.DataFrame(monthly)
    frame.to_csv(data_dir / "exp1_monthly.csv", index=False)
    comp = pd.DataFrame(composition, columns=["month", "factor", "variant", "top_names", "top_small_share"])

    summary = []
    for (factor, variant), group in frame.groupby(["factor", "variant"], sort=False):
        group = group.sort_values("month")
        long_short = (group["d10"] - group["d1"]).to_numpy()
        excess = (group["d10"] - group["benchmark"]).to_numpy()
        top = group["d10"].to_numpy()
        for period, start, end in PERIODS:
            window = (group["month"] >= start[:7]) & (group["month"] <= end[:7])
            if window.sum() < 12:
                continue
            ls, ex, long = long_short[window], excess[window], top[window]
            members = comp[(comp.factor == factor) & (comp.variant == variant)
                           & (comp.month >= start[:7]) & (comp.month <= end[:7])]
            summary.append({
                "factor": factor, "family": families[factors.index(factor)], "variant": variant, "period": period,
                "months": int(window.sum()),
                "ls_mean": float(np.nanmean(ls)), "ls_t": nw_tstat(ls), "ls_pos": float(np.nanmean(ls > 0)),
                "long_mean": float(np.nanmean(long)),
                "bench_mean": float(np.nanmean(group["benchmark"].to_numpy()[window])),
                "ex_mean": float(np.nanmean(ex)), "ex_t": nw_tstat(ex), "ex_pos": float(np.nanmean(ex > 0)),
                "top_names": float(members.top_names.mean()),
                "top_small_share": float(members.top_small_share.mean()),
            })
    summary_frame = pd.DataFrame(summary)
    summary_frame.to_csv(data_dir / "exp1_summary.csv", index=False)

    def show(period: str) -> None:
        print(f"\n=== long-short (top decile - bottom decile), monthly mean in % and Newey-West t, {period} ===")
        print("factor          family     " + "".join(f"{v:>16}" for v in VARIANTS))
        part = summary_frame[summary_frame.period == period]
        for factor in factors:
            cells = []
            for variant in VARIANTS:
                row = part[(part.factor == factor) & (part.variant == variant)]
                cells.append(f"{row.ls_mean.iloc[0] * 100:7.2f} ({row.ls_t.iloc[0]:5.2f})" if len(row) else " " * 16)
            print(f"{factor:<15} {families[factors.index(factor)]:<10} " + "".join(f"{c:>16}" for c in cells))

    for period, _, _ in PERIODS:
        show(period)
    print(f"\nmonths with a usable cross-section: {frame.month.nunique()} ({frame.month.min()}..{frame.month.max()})")
    print(f"wrote {data_dir / 'exp1_monthly.csv'} and {data_dir / 'exp1_summary.csv'}")


if __name__ == "__main__":
    main()
