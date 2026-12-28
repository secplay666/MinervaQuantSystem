"""exp23 seasonality diagnostics (2026-12-28).

1. Calendar-month breakdown: the Heston-Sadka signals are defined relative to the holding month, so the
   question is whether the long-short return is spread over the year or concentrated in one month
   (January in the original paper). Uses data/exp23_monthly.csv (all_ew, full period).
2. Strict windows: the same signals with every year of the window required (5 of 5 same-month returns,
   44 of 44 off-season months) instead of the family version's 3 of 5 / 22 of 44.
3. Pool composition: the multi-year windows only keep stocks listed long enough, so the pool is smaller
   and more seasoned. Reports the median pool size per year and how far the signal pool sits in the
   float-cap distribution of the whole universe.

Usage: python exp23_season.py
"""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd

import exp23_osap_price as B

HERE = Path(__file__).resolve().parent
PERIODS = (("full", "2006-01", "2026-12"), ("2006-2012", "2006-01", "2012-12"),
           ("2013-2020", "2013-01", "2020-12"), ("2021-2023", "2021-01", "2023-12"),
           ("2024-2026", "2024-01", "2026-12"))
SEASON = ["MomSeasonShort", "MomSeason", "MomSeason06YrPlus", "MomSeason11YrPlus", "MomSeason16YrPlus",
          "Mom12mOffSeason", "MomOffSeason", "MomOffSeason06YrPlus", "MomOffSeason11YrPlus",
          "MomOffSeason16YrPlus"]
STRICT = {"MomSeason": (2, 5, True), "MomSeason06YrPlus": (6, 10, True), "MomSeason11YrPlus": (11, 15, True),
          "MomOffSeason": (2, 5, False), "MomOffSeason06YrPlus": (6, 10, False)}
MIN_POOL = 200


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


def seasonal_need(R: np.ndarray, pk: np.ndarray, y1: int, y2: int, same_month: bool, need: int) -> np.ndarray:
    """B.seasonal with an explicit minimum number of observations."""
    M = len(pk)
    Mm, N = R.shape
    out = np.full((M, N), np.nan)
    for k in range(M):
        ref = int(pk[k]) + 1
        if same_month:
            lags = [ref - 12 * i for i in range(y1, y2 + 1)]
            lags = [l for l in lags if 1 <= l < Mm]
            if len(lags) < need:
                continue
            out[k] = B.masked_mean(R[lags], need)
        else:
            lo = max(ref - 12 * y2, 1)
            hi = min(ref - 12 * y1 + 11, ref - 1)
            if lo > hi:
                continue
            idx = np.arange(lo, hi + 1)
            keep = (idx - ref) % 12 != 0
            if keep.sum() < need:
                continue
            out[k] = B.masked_mean(R[idx[keep]], need)
    return out


def monthly_series(sig: np.ndarray, universe: np.ndarray, ret: np.ndarray, months: np.ndarray) -> pd.DataFrame:
    """One row per month with at least MIN_POOL names in the pool and in the signal: n, decile LS, long-leg
    excess over the signal pool."""
    M = len(months)
    recs = []
    for k in range(M):
        base = universe[k] & np.isfinite(ret[k])
        ok = base & np.isfinite(sig[k])
        if base.sum() < MIN_POOL or ok.sum() < MIN_POOL:
            continue
        idx = np.flatnonzero(ok)
        o = idx[np.argsort(sig[k, idx], kind="stable")]
        ch = np.array_split(o, 10)
        r = ret[k]
        recs.append({"month": months[k], "n": len(idx), "ls": r[ch[-1]].mean() - r[ch[0]].mean(),
                     "ex": r[ch[-1]].mean() - r[idx].mean()})
    return pd.DataFrame(recs)


def evaluate(sig: np.ndarray, universe: np.ndarray, ret: np.ndarray, months: np.ndarray) -> pd.DataFrame:
    """Period summaries of monthly_series."""
    D = monthly_series(sig, universe, ret, months)
    out = []
    for pname, a, b in PERIODS:
        w = D[(D.month >= a) & (D.month <= b)]
        if len(w) < 12:
            continue
        out.append({"period": pname, "months": len(w), "first": w.month.iloc[0], "n_med": float(w.n.median()),
                    "ls_mean": w.ls.mean() * 100, "ls_t": nw_tstat(w.ls.to_numpy()),
                    "ex_mean": w.ex.mean() * 100, "ex_t": nw_tstat(w.ex.to_numpy())})
    return pd.DataFrame(out)


def main() -> None:
    data = HERE / "data"
    panel = np.load(data / "panel.npz", allow_pickle=True)
    dc = np.load(HERE / "data3" / "daily_close.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    close = dc["close"]
    T, N, M = len(sessions), len(panel["symbols"]), len(rows)
    ym = np.array([s[:7] for s in sessions])
    me = np.flatnonzero(ym[:-1] != ym[1:])
    pk = np.searchsorted(me, rows)
    assert np.array_equal(me[pk], rows) and np.array_equal(pk, pk[0] + np.arange(M))

    # -- 1. calendar-month breakdown -----------------------------------------------------------------------
    D = pd.read_csv(data / "exp23_monthly.csv")
    D = D[D.variant == "all_ew"].copy()
    hold = pd.PeriodIndex(D.month, freq="M") + 1                 # the return month the signal predicts
    D["cal"] = hold.month
    print("=== 1. decile LS (%/mo) by calendar month of the holding month; all_ew, full period ===")
    print("(each cell: mean over the years; the last row is the NW t over all non-January months)")
    rows_out = []
    for name in SEASON:
        g = D[D.signal == name]
        cells = [g[g.cal == c].ls.mean() * 100 if (g.cal == c).any() else np.nan for c in range(1, 13)]
        nj = g[g.cal != 1]
        rows_out.append([name, len(g)] + cells + [nj.ls.mean() * 100, nw_tstat(nj.ls.to_numpy()),
                                                 g[g.cal == 1].ls.mean() * 100])
    cols = ["signal", "months"] + [f"m{c}" for c in range(1, 13)] + ["nonJan", "nonJan_t", "Jan"]
    print(pd.DataFrame(rows_out, columns=cols).round(2).to_string(index=False))
    D.to_csv(data / "exp23_season_monthly.csv", index=False)

    # -- 2. strict windows ---------------------------------------------------------------------------------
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
    stored = np.load(data / "exp23_signals.npz", allow_pickle=True)
    print("\n=== 2. strict windows (every year / month of the window required) vs the family version ===")
    recs = []
    for name, (y1, y2, same) in STRICT.items():
        need = (y2 - y1 + 1) if same else 11 * (y2 - y1 + 1)
        v = seasonal_need(R, pk, y1, y2, same, need) * B.SIGNS[name]
        for label, arr in (("family", stored[name].astype(np.float64)), ("strict", v)):
            e = evaluate(arr, universe, ret, months)
            for r in e.itertuples():
                recs.append({"signal": name, "version": label, "period": r.period, "months": r.months,
                             "first": r.first, "n_med": r.n_med, "ls_mean": r.ls_mean, "ls_t": r.ls_t,
                             "ex_mean": r.ex_mean, "ex_t": r.ex_t})
    ST = pd.DataFrame(recs)
    ST.to_csv(data / "exp23_season_strict.csv", index=False)
    pd.set_option("display.width", 250)
    print(ST[ST.period == "full"].round(2).to_string(index=False))
    print("\n--- strict, by period")
    print(ST[ST.version == "strict"].round(2).to_string(index=False))

    # -- 2b. the two versions on the same months (the strict version starts later and has a smaller pool,
    #        so the unpaired table above compares different samples) ------------------------------------
    print("\n--- 2b. family vs strict on the same months (paired): LS / long excess of each and the "
          "difference with its NW t")
    rows_out = []
    for name, (y1, y2, same) in STRICT.items():
        need = (y2 - y1 + 1) if same else 11 * (y2 - y1 + 1)
        v = seasonal_need(R, pk, y1, y2, same, need) * B.SIGNS[name]
        a = monthly_series(stored[name].astype(np.float64), universe, ret, months).set_index("month")
        b = monthly_series(v, universe, ret, months).set_index("month")
        both = a.join(b, how="inner", lsuffix="_fam", rsuffix="_str").dropna()
        if len(both) < 24:
            continue
        d_ls = (both.ls_fam - both.ls_str).to_numpy()
        d_ex = (both.ex_fam - both.ex_str).to_numpy()
        row = {"signal": name, "months": len(both), "first": both.index[0],
               "n_fam": float(both.n_fam.median()), "n_str": float(both.n_str.median())}
        for pname, lo, hi in PERIODS:
            w = both[(both.index >= lo) & (both.index <= hi)]
            if len(w) < 12:
                continue
            row[f"ls_fam_{pname}"] = w.ls_fam.mean() * 100
            row[f"ls_str_{pname}"] = w.ls_str.mean() * 100
        row.update({"ls_fam": both.ls_fam.mean() * 100, "ls_str": both.ls_str.mean() * 100,
                    "ls_diff": d_ls.mean() * 100, "ls_diff_t": nw_tstat(d_ls),
                    "ex_fam": both.ex_fam.mean() * 100, "ex_str": both.ex_str.mean() * 100,
                    "ex_diff": d_ex.mean() * 100, "ex_diff_t": nw_tstat(d_ex)})
        rows_out.append(row)
    SP = pd.DataFrame(rows_out)
    SP.to_csv(data / "exp23_season_strict_paired.csv", index=False)
    print(SP.round(2).to_string(index=False))

    # -- 3. pool composition -------------------------------------------------------------------------------
    print("\n=== 3. pool composition: median pool size and mean float-cap percentile of the signal pool "
          "(0 = smallest, 100 = largest; the whole universe averages 50) ===")
    year = np.array([int(m[:4]) for m in months])
    rows_out = []
    for name in SEASON:
        s = stored[name].astype(np.float64)
        for y in sorted(set(year)):
            ks = np.flatnonzero(year == y)
            n_sig, n_uni, pct = [], [], []
            for k in ks:
                base = universe[k] & np.isfinite(ret[k]) & np.isfinite(cap[k]) & (cap[k] > 0)
                ok = base & np.isfinite(s[k])
                if base.sum() < MIN_POOL or ok.sum() < 50:
                    continue
                n_sig.append(int(ok.sum()))
                n_uni.append(int(base.sum()))
                rank = pd.Series(cap[k, base]).rank(pct=True).to_numpy() * 100
                pct.append(float(rank[ok[base]].mean()))
            if n_sig:
                rows_out.append({"signal": name, "year": y, "months": len(n_sig),
                                 "pool_median": int(np.median(n_sig)),
                                 "universe_median": int(np.median(n_uni)),
                                 "share_of_universe": float(np.median(n_sig)) / float(np.median(n_uni)),
                                 "size_pct": float(np.mean(pct))})
    PC = pd.DataFrame(rows_out)
    PC.to_csv(data / "exp23_season_pool.csv", index=False)
    piv_n = PC.pivot(index="signal", columns="year", values="pool_median").reindex(SEASON)
    piv_s = PC.pivot(index="signal", columns="year", values="size_pct").reindex(SEASON)
    print("--- median pool size")
    print(piv_n.to_string())
    print("--- mean float-cap percentile of the signal pool")
    print(piv_s.round(1).to_string())
    # -- 4. alignment: the family version against the one-month-shifted check -----------------------------
    print("\n=== 4. alignment: the family version (reference = holding month) against the <signal>_A check "
          "(reference = signal month), paired by month, all_ew, full period ===")
    rows_out = []
    for name in SEASON:
        fam = D[D.signal == name].set_index("month")[["ls", "long_excess"]]
        alt = D[D.signal == name + "_A"].set_index("month")[["ls", "long_excess"]]
        both = fam.join(alt, how="inner", lsuffix="_fam", rsuffix="_alt").dropna()
        if len(both) < 24:
            continue
        d_ls = (both.ls_fam - both.ls_alt).to_numpy()
        d_ex = (both.long_excess_fam - both.long_excess_alt).to_numpy()
        rows_out.append({"signal": name, "months": len(both),
                         "ls_fam": both.ls_fam.mean() * 100, "ls_alt": both.ls_alt.mean() * 100,
                         "ls_diff": d_ls.mean() * 100, "ls_diff_t": nw_tstat(d_ls),
                         "ex_fam": both.long_excess_fam.mean() * 100,
                         "ex_alt": both.long_excess_alt.mean() * 100,
                         "ex_diff": d_ex.mean() * 100, "ex_diff_t": nw_tstat(d_ex),
                         "corr_ls": float(np.corrcoef(both.ls_fam, both.ls_alt)[0, 1])})
    AL = pd.DataFrame(rows_out)
    AL.to_csv(data / "exp23_season_align.csv", index=False)
    print(AL.round(2).to_string(index=False))

    # -- 5. the signal pool against the whole universe -----------------------------------------------------
    print("\n=== 5. the signal pool against the whole universe: pool equal-weight mean minus universe "
          "equal-weight mean, and the long leg minus the universe mean (%/mo, NW t) ===")
    uni = np.array([ret[k][universe[k] & np.isfinite(ret[k])].mean()
                    if (universe[k] & np.isfinite(ret[k])).sum() >= MIN_POOL else np.nan for k in range(M)])
    rows_out = []
    for name in SEASON:
        s = stored[name].astype(np.float64)
        recs = []
        for k in range(M):
            base = universe[k] & np.isfinite(ret[k])
            ok = base & np.isfinite(s[k])
            if base.sum() < MIN_POOL or ok.sum() < MIN_POOL:
                continue
            idx = np.flatnonzero(ok)
            top = np.array_split(idx[np.argsort(s[k, idx], kind="stable")], 10)[-1]
            recs.append({"month": months[k], "pool": ret[k, idx].mean() - uni[k],
                         "top": ret[k, top].mean() - uni[k]})
        R5 = pd.DataFrame(recs)
        for pname, a, b in PERIODS:
            w = R5[(R5.month >= a) & (R5.month <= b)]
            if len(w) < 12:
                continue
            rows_out.append({"signal": name, "period": pname, "months": len(w),
                             "pool_vs_uni": w.pool.mean() * 100, "pool_t": nw_tstat(w.pool.to_numpy()),
                             "top_vs_uni": w.top.mean() * 100, "top_t": nw_tstat(w.top.to_numpy())})
    PU = pd.DataFrame(rows_out)
    PU.to_csv(data / "exp23_season_pool_vs_universe.csv", index=False)
    print(PU[PU.period == "full"].round(2).to_string(index=False))
    print("\n--- MomSeason06YrPlus and MomSeason, by period")
    print(PU[PU.signal.isin(["MomSeason", "MomSeason06YrPlus", "MomSeason11YrPlus"])].round(2).to_string(index=False))

    print("\nwrote exp23_season_monthly.csv, exp23_season_strict.csv, exp23_season_pool.csv, "
          "exp23_season_align.csv, exp23_season_pool_vs_universe.csv")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
