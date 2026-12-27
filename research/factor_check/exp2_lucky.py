"""Experiment 2 (2026-12-26): the Lucky Factors test (Harvey & Liu, JFE 2021) on our 27 factors.

    cd ~/L1/MinervaQuantSystem && PYTHONPATH=src .venv/bin/python ~/L1/research/factor_check/exp2_lucky.py \
        ~/L1/research/factor_check/data [draws]

Follows the paper's individual-stock panel version (Section 2, 3.2, Table 2 Panel B):

  baseline model   R_it = a_i + b_i MKT_t + e_it                         (MKT = equal-weight universe return)
  augmented model  R_it = a+_i + b_i MKT_t + c_i F_ct + e_it            (candidate factor c)
  statistic        SI^med_ew = (med_i |a+_i|/s_i - med_i |a_i|/s_i) / med_i |a_i|/s_i
                   s_i = standard error of the intercept under the BASELINE model
  null             pseudo factor F*_ct = F_ct - delta0_c, where delta0_c is the intercept of regressing F_ct on
                   [1, MKT_t].  In the original sample F* adds nothing to the baseline, so a+ = a exactly.
  bootstrap        resample the T months with replacement (one draw shared by all factors and all stocks);
                   for every draw compute SI for all pseudo factors and record the minimum across them.
                   single-test p(c) = share of draws with SI*_c <= SI_c
                   multiple-test p   = share of draws with min_c SI*_c <= min_c SI_c

Test assets: individual stocks, universe months only (universe[k, i] and a finite return), stocks with at least
36 monthly observations.  Returns are open-to-open monthly (ret_1m_oo), the same month the factor is formed on.
Factor returns: top decile minus bottom decile, equal weighted, of the processed factor value in the universe.
Risk-free rate is taken as zero.

Two samples, because value / quality / growth only exist from 2017 on:
  common    all 27 factors, the months in which every factor has a return (about 115 months, 2017-2026)
  long      2006-2026 (250 months) for the factors that exist the whole way (price-volume families and dy_ttm)

Writes lucky_result_<sample>.csv and lucky_boot_<sample>.npy.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

MIN_OBS = 36
DECILES = 10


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
            if len(groups[0]) and len(groups[-1]):
                out[k, f] = r[groups[-1]].mean() - r[groups[0]].mean()
    return out


def si_statistic(y: np.ndarray, m: np.ndarray, x1: np.ndarray, g: np.ndarray | None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per-stock OLS on the rows where m == 1.

    y [T, N] zero where masked, m [T, N] 0/1, x1 [T] the baseline factor, g [T, F] candidate factors (None = baseline only).
    Returns (a [N] or [F, N], s [N], n [N]) where s is the baseline intercept standard error.
    """
    n = m.sum(0)
    sy = y.sum(0)
    s1 = x1 @ m
    s11 = (x1 * x1) @ m
    sy1 = x1 @ y
    syy = (y * y).sum(0)
    det = n * s11 - s1 * s1
    with np.errstate(invalid="ignore", divide="ignore"):
        a = (s11 * sy - s1 * sy1) / det
        b1 = (n * sy1 - s1 * sy) / det
        rss = syy - (a * sy + b1 * sy1)
        dof = n - 2
        s2 = np.where(dof > 0, rss / np.maximum(dof, 1), np.nan)
        var_a = s2 * s11 / det
        s = np.sqrt(np.maximum(var_a, 0))
    valid = (n >= MIN_OBS) & (det > 0) & np.isfinite(a) & (s > 0) & (rss > 0)
    a = np.where(valid, a, np.nan)
    s = np.where(valid, s, np.nan)
    if g is None:
        return a, s, n
    # augmented model with [1, x1, g]
    g = g.T  # [F, T]
    sg = g @ m                 # [F, N]
    sgg = (g * g) @ m
    s1g = (g * x1[None, :]) @ m
    syg = g @ y
    n_ = n[None, :]
    s1_ = s1[None, :]
    s11_ = s11[None, :]
    sy_ = sy[None, :]
    sy1_ = sy1[None, :]
    syy_ = syy[None, :]
    a1 = s11_ * sgg - s1g * s1g            # cofactor for (0,0)
    det3 = n_ * a1 - s1_ * (s1_ * sgg - s1g * sg) + sg * (s1_ * s1g - s11_ * sg)
    num_a = sy_ * a1 - s1_ * (sy1_ * sgg - s1g * syg) + sg * (sy1_ * s1g - s11_ * syg)
    num_b1 = n_ * (sy1_ * sgg - s1g * syg) - sy_ * (s1_ * sgg - s1g * sg) + sg * (s1_ * syg - sy1_ * sg)
    num_b2 = n_ * (s11_ * syg - sy1_ * s1g) - s1_ * (s1_ * syg - sy1_ * sg) + sy_ * (s1_ * s1g - s11_ * sg)
    with np.errstate(invalid="ignore", divide="ignore"):
        a_plus = num_a / det3
        b1p = num_b1 / det3
        b2p = num_b2 / det3
        rss3 = syy_ - (a_plus * sy_ + b1p * sy1_ + b2p * syg)
    good = valid[None, :] & (n_ >= MIN_OBS) & (det3 > 0) & np.isfinite(a_plus) & (rss3 > 0)
    return np.where(good, a_plus, np.nan), s, n


def si_from(a: np.ndarray, a_plus: np.ndarray, s: np.ndarray) -> np.ndarray:
    """SI^med_ew per candidate factor (rows of a_plus)."""
    out = np.full(a_plus.shape[0], np.nan)
    for f in range(a_plus.shape[0]):
        ok = np.isfinite(a_plus[f]) & np.isfinite(a)
        if ok.sum() < 100:
            continue
        base = np.median(np.abs(a[ok]) / s[ok])
        aug = np.median(np.abs(a_plus[f, ok]) / s[ok])
        out[f] = (aug - base) / base
    return out


def run_sample(name: str, months_mask: np.ndarray, factor_idx: list[int], F_all: np.ndarray, mkt_all: np.ndarray,
               ret_all: np.ndarray, universe_all: np.ndarray, months: np.ndarray, factors: list[str],
               families: list[str], data_dir: Path, draws: int, rng) -> pd.DataFrame:
    t_count = int(months_mask.sum())
    F = F_all[months_mask][:, factor_idx]
    mkt = mkt_all[months_mask]
    ret = ret_all[months_mask]
    universe = universe_all[months_mask]
    print(f"\n=== sample {name}: {months[months_mask][0]}..{months[months_mask][-1]}, {t_count} months, "
          f"{len(factor_idx)} factors ===", flush=True)

    mask = (universe & np.isfinite(ret)).astype(np.float64)
    obs = mask.sum(0)
    stocks = obs >= MIN_OBS
    y = np.where(mask > 0, ret, 0.0)[:, stocks]
    mm = mask[:, stocks]
    n_assets = int(stocks.sum())
    print(f"stocks with >= {MIN_OBS} universe months: {n_assets}", flush=True)

    a, s, _ = si_statistic(y, mm, mkt, None)
    a_plus, _, _ = si_statistic(y, mm, mkt, F)
    realized = si_from(a, a_plus, s)
    X = np.column_stack([np.ones(t_count), mkt])
    coef = np.linalg.lstsq(X, F, rcond=None)[0]          # [2, F]
    P = F - coef[0][None, :]

    k = len(factor_idx)
    boot = np.full((draws, k), np.nan)
    t0 = time.time()
    for w in range(draws):
        idx = rng.integers(0, t_count, size=t_count)
        aw, sw, _ = si_statistic(y[idx], mm[idx], mkt[idx], None)
        apw, _, _ = si_statistic(y[idx], mm[idx], mkt[idx], P[idx])
        boot[w] = si_from(aw, apw, sw)
        if (w + 1) % 200 == 0:
            print(f"  draw {w + 1}/{draws}  {time.time() - t0:.0f}s", flush=True)

    min_boot = np.nanmin(boot, axis=1)
    min_real = np.nanmin(realized)
    names = [factors[i] for i in factor_idx]
    fams = [families[i] for i in factor_idx]
    mean, sd = np.nanmean(F, axis=0), np.nanstd(F, axis=0, ddof=1)
    result = pd.DataFrame({
        "factor": names, "family": fams,
        "ls_mean_pct": mean * 100,
        "ls_t": mean / sd * np.sqrt(t_count),
        "si_real": realized,
        "si_boot_p05": np.nanpercentile(boot, 5, axis=0),
        "si_boot_median": np.nanmedian(boot, axis=0),
        "p_single": np.nanmean(boot <= realized[None, :], axis=0),
        "p_multiple": float(np.mean(min_boot <= min_real)),
    }).sort_values("si_real")
    result.to_csv(data_dir / f"lucky_result_{name}.csv", index=False)
    np.save(data_dir / f"lucky_boot_{name}.npy", boot)

    pd.set_option("display.width", 200)
    print(result.to_string(index=False, float_format=lambda v: f"{v:7.3f}"))
    print(f"realized min SI = {min_real:.3f} ({names[int(np.nanargmin(realized))]}); "
          f"bootstrap min SI 5th pct = {np.nanpercentile(min_boot, 5):.3f}, median = {np.nanmedian(min_boot):.3f}; "
          f"multiple-test p = {np.mean(min_boot <= min_real):.3f}")
    print(f"assets {n_assets}, months {t_count}, draws {draws}, {time.time() - t0:.0f}s for the bootstrap")
    return result


def main() -> None:
    data_dir = Path(sys.argv[1])
    draws = int(sys.argv[2]) if len(sys.argv) > 2 else 1000
    rng = np.random.default_rng(20261226)
    started = time.time()
    panel = np.load(data_dir / "panel.npz", allow_pickle=True)
    values, universe, ret = panel["values"], panel["universe"], panel["ret_1m_oo"].astype(np.float64)
    factors, families = [str(x) for x in panel["factors"]], [str(x) for x in panel["families"]]
    sessions, rows = panel["sessions"], panel["rows"]
    m, n_sym, f_count = values.shape

    keep = np.array([k for k in range(m) if np.isfinite(ret[k]).any()])   # the last month end has no return
    values, universe, ret = values[keep], universe[keep], ret[keep]
    months = np.array([sessions[r][:7] for r in np.array(rows)[keep]])
    t_count = len(keep)

    F = factor_returns(values, universe, ret)
    mkt = np.full(t_count, np.nan)
    for k in range(t_count):
        ok = universe[k] & np.isfinite(ret[k])
        if ok.sum():
            mkt[k] = ret[k, ok].mean()
    have_mkt = np.isfinite(mkt)
    valid_months = np.isfinite(F).sum(axis=0)
    print(f"months {months[0]}..{months[-1]} ({t_count}); factor months: "
          + " ".join(f"{f}:{n}" for f, n in zip(factors, valid_months)), flush=True)

    common_factors = list(range(f_count))
    common_months = have_mkt & np.isfinite(F).all(axis=1)
    run_sample("common", common_months, common_factors, F, mkt, ret, universe, months, factors, families,
               data_dir, draws, rng)

    long_factors = [i for i in range(f_count) if valid_months[i] >= t_count - 10]
    long_months = have_mkt & np.isfinite(F[:, long_factors]).all(axis=1)
    run_sample("long", long_months, long_factors, F, mkt, ret, universe, months, factors, families,
               data_dir, draws, rng)
    print(f"\ntotal {time.time() - started:.0f}s")


if __name__ == "__main__":
    main()
