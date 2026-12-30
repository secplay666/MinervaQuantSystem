"""Experiment 30g (2026-12-30): BidAskSpread on unadjusted prices (robustness check of the price base).

The Corwin-Schultz prep script of the OSAP library (PrepScripts/corwin_schultz_edit.sas) works on unadjusted
daily high / low / close: its overnight step compares the previous close with today's range. The main
specification (exp30_osap_final.py) uses the hfq-adjusted bars of data8/daily_ohlc.npz, where the ex-dividend /
ex-rights gap of the unadjusted price is removed, so the step fires less often there. The ratio high / low
within a day is the same in both bases, so only the overnight step can differ. Its two branches ("previous
close below today's low", "previous close above today's high") are counted separately; a cell can fire in one
branch on one base and in the other branch on the other base, so the per-branch counts do not partition the
de-duplicated totals.

This script rebuilds the unadjusted open / high / low / close as hfq price / hfq_factor (the factor is exported
at its change points by export_group9.py and carried forward here), checks the rebuilt close against the
month-end unadjusted close of data3/daily_close.npz, recomputes the spread on both bases (the hfq one must
reproduce the stored series of exp30_osap_final.py), and evaluates the unadjusted version exactly like the
main specification: seven groups, equal-count split (and the breakpoint split), production pool, four
weightings, the five periods, rank IC.

Usage: python exp30_rawprice.py
"""
from __future__ import annotations

import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix

import exp30_osap_final as m
from exp30_diag import fast_rank_corr
from exp30_osap_final import CS_MIN_DAYS, MIN_POOL, PERIODS, corwin_schultz, evaluate, nw_tstat

HERE = Path(__file__).resolve().parent
NAME = "BidAskSpread_rawprice"
CHUNK = 1000          # columns per call: every column is computed on its own, so blocks give the same numbers
m.NQ[NAME] = m.NQ["BidAskSpread"]      # evaluate() reads the module-level NQ / BINARY tables


def spread_all(H: np.ndarray, L: np.ndarray, C: np.ndarray) -> tuple[np.ndarray, dict, dict]:
    """corwin_schultz on column blocks; returns the daily estimates, the summed counts and the masks."""
    out = np.full(H.shape, np.nan)
    stats: dict[str, int] = {}
    masks = {k: np.zeros(H.shape, bool) for k in ("below_low", "above_high", "overnight")}
    for a in range(0, H.shape[1], CHUNK):
        b = min(a + CHUNK, H.shape[1])
        st, mk = {}, {}
        out[:, a:b] = corwin_schultz(H[:, a:b], L[:, a:b], C[:, a:b], st, mk)
        for k, v in st.items():
            stats[k] = stats.get(k, 0) + v
        for k in masks:
            masks[k][:, a:b] = mk[k]
    return out, stats, masks


def monthly_mean(sp: np.ndarray, dates: np.ndarray, month_i: dict[str, int], n_months: int) -> tuple[np.ndarray, np.ndarray]:
    """Monthly mean of the daily estimates, months with fewer than CS_MIN_DAYS estimates are missing."""
    mi = np.array([month_i.get(str(d)[:7], -1) for d in dates])
    keep = mi >= 0
    T = len(dates)
    S = csr_matrix((np.ones(int(keep.sum()), dtype=np.float32), (mi[keep], np.flatnonzero(keep))), shape=(n_months, T))
    msum = S @ np.nan_to_num(sp, nan=0.0).astype(np.float32)
    mcnt = S @ np.isfinite(sp).astype(np.float32)
    with np.errstate(invalid="ignore", divide="ignore"):
        hl = np.where(mcnt >= CS_MIN_DAYS, msum / np.maximum(mcnt, 1.0), np.nan)
    return hl, mcnt


def summarize(D: pd.DataFrame) -> pd.DataFrame:
    out = []
    for (variant, split), g in D.groupby(["variant", "split"], sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            out.append({"signal": NAME, "variant": variant, "split": split, "period": pname, "months": len(w),
                        "first": w.month.iloc[0], "last": w.month.iloc[-1], "n_med": float(w.n.median()),
                        "n_top_med": float(w.n_top.median()), "n_bot_med": float(w.n_bot.median()),
                        "ls_mean": w.ls.mean() * 100, "ls_t": nw_tstat(w.ls.to_numpy()),
                        "ls_t_nw6": nw_tstat(w.ls.to_numpy(), 6), "ls_pos": (w.ls > 0).mean() * 100,
                        "long_mean": w.long.mean() * 100, "short_mean": w.short.mean() * 100,
                        "bench_mean": w.bench.mean() * 100, "ex_mean": w.long_excess.mean() * 100,
                        "ex_t": nw_tstat(w.long_excess.to_numpy())})
    return pd.DataFrame(out)


def main() -> None:
    data = HERE / "data"
    panel = np.load(data / "panel.npz", allow_pickle=True)
    dc = np.load(HERE / "data3" / "daily_close.npz", allow_pickle=True)
    ohlc = np.load(HERE / "data8" / "daily_ohlc.npz", allow_pickle=False)
    sessions = np.array([str(s) for s in panel["sessions"]])
    symbols = np.array([str(s) for s in panel["symbols"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    M, N = universe.shape
    month_i = {x: i for i, x in enumerate(months)}
    dates = ohlc["dates"]
    T = len(dates)
    assert np.array_equal(ohlc["symbols"], symbols), "daily_ohlc.npz symbols differ from the panel"
    di = np.searchsorted(dates, np.array([s[:10] for s in sessions]))
    assert np.array_equal(dates[di], np.array([s[:10] for s in sessions])), "a panel session is missing from daily_ohlc.npz"
    H, L, C = ohlc["high"], ohlc["low"], ohlc["close"]
    fin = np.isfinite(H)
    facts: dict = {"ohlc_rows": int(fin.sum()), "ohlc_dates": [str(dates[0]), str(dates[-1])], "bars": int(T),
                   "symbols": int(N)}

    # ---- the factor path: hfq_factor at its change points, carried forward ---------------------------
    fp = pd.read_csv(HERE / "data8" / "hfq_factor_points.csv", dtype={"symbol": str})
    fp["d"] = fp.trade_date.astype(str)
    ti = np.searchsorted(dates, fp.d.to_numpy())
    assert np.array_equal(dates[ti], fp.d.to_numpy()), "a factor change point is not a trade date"
    sj = pd.Index(symbols).get_indexer(fp.symbol)
    assert (sj >= 0).all(), "a factor symbol is not in the panel"
    F = np.full((T, N), np.nan)
    F[ti, sj] = fp.factor.to_numpy(float)
    first_pt = fp.groupby("symbol", sort=False).trade_date.min()
    first_bar = pd.Series(dates[np.argmax(fin, axis=0)], index=symbols)
    facts["factor_points"] = int(len(fp))
    facts["factor_symbols"] = int(fp.symbol.nunique())
    facts["factor_changes"] = int(len(fp) - fp.symbol.nunique())
    facts["factor_min"], facts["factor_max"] = float(fp.factor.min()), float(fp.factor.max())
    facts["symbols_factor_after_first_bar"] = int((first_pt.reindex(symbols).to_numpy() != first_bar.to_numpy()).sum())
    F = m.ffill0(F)
    facts["bars_without_factor"] = int((fin & ~np.isfinite(F)).sum())
    facts["factor_not_positive"] = int((fin & ~(F > 0)).sum())
    assert facts["symbols_factor_after_first_bar"] == 0 and facts["bars_without_factor"] == 0 \
        and facts["factor_not_positive"] == 0, facts

    # the rebuilt unadjusted close must be the month-end unadjusted close of data3/daily_close.npz
    rebuilt = C[di[rows]].astype(np.float64) / F[di[rows]]
    ref = dc["uclose_m"].astype(np.float64)
    both = np.isfinite(rebuilt) & np.isfinite(ref)
    diff = np.abs(rebuilt - ref)[both]
    facts["rebuilt_close_cells"] = int(both.sum())
    facts["rebuilt_close_max_abs_diff"] = float(diff.max())
    facts["rebuilt_close_p99_abs_diff"] = float(np.percentile(diff, 99))
    facts["rebuilt_close_median"] = float(np.median(rebuilt[both]))
    assert facts["rebuilt_close_max_abs_diff"] < 0.01, facts

    # ---- the spread on both bases -------------------------------------------------------------------
    sp_h, st_h, mk_h = spread_all(H, L, C)
    hl_h, cnt_h = monthly_mean(sp_h, dates, month_i, M)
    stored = np.load(data / "exp30_signals.npz", allow_pickle=True)["BidAskSpread_raw"].astype(np.float64)
    same = np.isfinite(hl_h) == np.isfinite(stored)
    both = same & np.isfinite(hl_h)
    dmax = float(np.abs(hl_h - stored)[both].max()) if both.any() else float("nan")
    assert same.all() and dmax <= 1e-7, \
        (f"the block-wise hfq spread does not reproduce the stored series: {int((~same).sum())} cells with a "
         f"different missing pattern, largest absolute difference {dmax:.3e}")
    facts["reproduces_stored_hfq_series"] = True
    del sp_h
    Hr, Lr, Cr = (a.astype(np.float64) / F for a in (H, L, C))
    sp_r, st_r, mk_r = spread_all(Hr, Lr, Cr)
    hl_r, cnt_r = monthly_mean(sp_r, dates, month_i, M)
    del sp_r, Hr, Lr, Cr

    facts["stats_hfq"], facts["stats_raw"] = st_h, st_r
    facts["overnight_hfq_only"] = int((mk_h["overnight"] & ~mk_r["overnight"]).sum())
    facts["overnight_raw_only"] = int((mk_r["overnight"] & ~mk_h["overnight"]).sum())
    facts["overnight_both"] = int((mk_h["overnight"] & mk_r["overnight"]).sum())
    # per-branch counts are not a partition of the de-duplicated totals: a cell can fire in one branch on one
    # base and in the other branch on the other base (an ex-date drops the raw price, which lifts the raw
    # previous close above today's high, while the adjusted previous close falls below today's adjusted low),
    # and the two branches are applied one after the other. Only the sums over the two bases are additive.
    assert (st_r["overnight_above_high"] - st_h["overnight_above_high"]
            + st_r["overnight_below_low"] - st_h["overnight_below_low"]
            == facts["overnight_raw_only"] - facts["overnight_hfq_only"])
    del mk_h, mk_r
    facts["daily_estimates_raw"] = st_r["estimates"]
    facts["zero_share_raw"] = st_r["zeroed_estimates"] / st_r["estimates"]
    in_pool_r = np.isfinite(hl_r) & universe
    facts["pool_median_raw"] = float(np.median(hl_r[in_pool_r]))
    facts["pool_p10_raw"] = float(np.percentile(hl_r[in_pool_r], 10))
    facts["pool_p90_raw"] = float(np.percentile(hl_r[in_pool_r], 90))
    facts["pool_months_below_12_raw"] = int(((cnt_r < CS_MIN_DAYS) & universe).sum())
    facts["pool_median_days_raw"] = float(np.median(cnt_r[in_pool_r]))

    # ---- how close are the two monthly series -------------------------------------------------------
    in_pool_h = np.isfinite(hl_h) & universe
    both_pool = in_pool_h & in_pool_r
    rc = np.array([fast_rank_corr(hl_h[k][both_pool[k]], hl_r[k][both_pool[k]])
                   for k in range(M) if both_pool[k].sum() >= MIN_POOL])
    rel = np.abs(hl_r - hl_h)[both_pool]
    pos = both_pool & (hl_h > 0)
    rel_pos = np.abs(hl_r - hl_h)[pos] / hl_h[pos]
    facts["pool_cells_hfq"], facts["pool_cells_raw"] = int(in_pool_h.sum()), int(in_pool_r.sum())
    facts["pool_cells_only_hfq"], facts["pool_cells_only_raw"] = int((in_pool_h & ~in_pool_r).sum()), \
        int((in_pool_r & ~in_pool_h).sum())
    facts["pool_cells_hfq_zero"] = int((in_pool_h & (hl_h == 0)).sum())
    facts["pool_cells_both"] = int(both_pool.sum())
    facts["rank_corr_median"], facts["rank_corr_min"] = float(np.median(rc)), float(rc.min())
    facts["abs_diff_median"], facts["abs_diff_p99"] = float(np.median(rel)), float(np.percentile(rel, 99))
    facts["rel_diff_median"], facts["rel_diff_p99"] = float(np.median(rel_pos)), float(np.percentile(rel_pos, 99))

    # ---- evaluation of the unadjusted version ---------------------------------------------------------
    D, GRP, DEG = evaluate({NAME: hl_r}, {"pool": universe}, ret, cap, months, [NAME])
    S = summarize(D)
    S.to_csv(data / "exp30_rawprice_summary.csv", index=False)
    ic_rows = []
    for k in range(M):
        base = universe[k] & np.isfinite(ret[k])
        ok = base & np.isfinite(hl_r[k]) & np.isfinite(cap[k]) & (cap[k] > 0)
        if base.sum() < MIN_POOL or ok.sum() < MIN_POOL:
            continue
        ic_rows.append({"month": months[k], "n": int(ok.sum()), "ic": fast_rank_corr(hl_r[k][ok], ret[k][ok])})
    I = pd.DataFrame(ic_rows)
    I.to_csv(data / "exp30_rawprice_ic_monthly.csv", index=False)
    ic_out = []
    for pname, a, b in PERIODS:
        w = I[(I.month >= a) & (I.month <= b)]
        if len(w) < 12:
            continue
        e = w.ic.to_numpy()
        var = float(np.var(e, ddof=1))
        ic_out.append({"signal": NAME, "period": pname, "months": len(w), "n_med": float(w.n.median()),
                       "ic_mean": w.ic.mean() * 100, "ic_t": w.ic.mean() / np.sqrt(var / len(e)),
                       "ic_pos": (w.ic > 0).mean() * 100})
    IS = pd.DataFrame(ic_out)
    IS.to_csv(data / "exp30_rawprice_ic.csv", index=False)
    np.savez_compressed(data / "exp30_rawprice.npz", months=months, BidAskSpread_rawprice=hl_r.astype(np.float32))
    (data / "exp30_rawprice_facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=1), encoding="utf-8")

    pd.set_option("display.width", 240)
    print("=== factor path ===")
    for k in ("factor_points", "factor_symbols", "factor_changes", "factor_min", "factor_max",
              "symbols_factor_after_first_bar", "bars_without_factor", "rebuilt_close_cells",
              "rebuilt_close_max_abs_diff", "rebuilt_close_p99_abs_diff", "rebuilt_close_median"):
        print(f"{k:<32} {facts[k]}")
    print("\n=== Corwin-Schultz step counts (day x stock) ===")
    keys = ["bars", "valid_ranges", "bad_ranges", "bad_without_history", "dropped_ratio_gt_8",
            "overnight_below_low", "overnight_above_high", "estimates", "zeroed_estimates"]
    print(pd.DataFrame({"hfq": [st_h[k] for k in keys], "raw": [st_r[k] for k in keys]}, index=keys).to_string())
    print(f"overnight step fires (de-duplicated): hfq only {facts['overnight_hfq_only']:,}, "
          f"raw only {facts['overnight_raw_only']:,}, both {facts['overnight_both']:,}")
    print("\n=== the two monthly series in the pool ===")
    for k in ("pool_cells_hfq", "pool_cells_raw", "pool_cells_only_hfq", "pool_cells_only_raw",
              "pool_cells_hfq_zero", "rank_corr_median", "rank_corr_min", "abs_diff_median", "abs_diff_p99",
              "rel_diff_median", "rel_diff_p99", "pool_median_raw", "pool_p10_raw", "pool_p90_raw",
              "pool_months_below_12_raw", "pool_median_days_raw", "zero_share_raw"):
        print(f"{k:<28} {facts[k]}")
    cols = ["months", "first", "last", "n_med", "n_top_med", "n_bot_med", "ls_mean", "ls_t", "ls_t_nw6", "ls_pos",
            "long_mean", "short_mean", "ex_mean", "ex_t"]
    for pname, _, _ in PERIODS:
        part = S[(S.period == pname) & (S.variant == "all_ew") & (S.split == "count")].set_index("signal")
        if len(part):
            print(f"\n=== {NAME} / pool / {pname} — all_ew, equal-count seven groups ===")
            print(part[cols].round(2).to_string())
    for variant in m.VARIANTS[1:]:
        part = S[(S.period == "full") & (S.variant == variant) & (S.split == "count")].set_index("signal")
        if len(part):
            print(f"\n=== {NAME} / full / {variant} ===")
            print(part[["months", "n_med", "ls_mean", "ls_t", "ex_mean", "ex_t"]].round(2).to_string())
    alt = S[(S.period == "full") & (S.variant == "all_ew") & (S.split == "break")].set_index("signal")
    if len(alt):
        print(f"\n=== {NAME} / full / all_ew, breakpoint split ===")
        print(alt[["months", "n_top_med", "n_bot_med", "ls_mean", "ls_t", "ex_mean", "ex_t"]].round(2).to_string())
    print("\n=== rank IC x100 (simple t) ===")
    print(IS.set_index(["signal", "period"]).round(2).to_string())
    print("\nwrote data/exp30_rawprice_{summary,ic,ic_monthly}.csv, data/exp30_rawprice.npz, "
          "data/exp30_rawprice_facts.json")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
