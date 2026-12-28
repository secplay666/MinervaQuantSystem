"""Experiment 23b (2026-12-28): backtest of the exp23 OSAP price signals.

Reads data/exp23_signals.npz (signed, higher = better) and data/panel.npz. Same evaluation as
exp14/exp15/exp16/exp20/exp21/exp22: universe pool, ret_1m_oo, decile long-short (top - bottom 10%,
equal weight) plus all_vw / ex20_ew / large_ew, long-only excess vs the pool, Newey-West t (3 lags),
periods full / 2006-2012 / 2013-2020 / 2021-2023 / 2024-2026.

Two-valued signals (MomRev, MomRev_noov) are compared group against group. MomRev is 1 for the top Mom6m
quintile with the bottom Mom36m quintile and 0 for the reverse, so only a few percent of the pool has a
value and the usual pool minimum of 200 names leaves almost no month. Those two are therefore evaluated
with a looser minimum (MIN_POOL_LOOSE names in total and MIN_GROUP in each group) and are reported
separately, as a thin sample.

The batch BH q is computed over the OSAP family signals with at least MIN_MONTHS_BH evaluated months of
which at least MIN_MONTHS_PRE2021 lie before 2021, so that both a pre-2021 and a post-2021 period exist.
NOT_COUNTED is excluded from the family whatever the sample: the two 16-20 year seasonal signals (first
months 2022-07 and 2023-01, nothing before 2021) and MomRev (evaluated with the looser pool minimum, a
median of two dozen names in the long leg). They are printed but not counted. The checks
(<seasonal>_A, FirmAgeMom_pool, MomRev_noov, AnnouncementReturn_shift, AnnouncementReturn_zero) are not
family members and are never counted.

Usage: python exp23_eval.py
"""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import false_discovery_control, norm

HERE = Path(__file__).resolve().parent
MIN_POOL = 200
MIN_POOL_LOOSE = {"MomRev": 40, "MomRev_noov": 40}
MIN_GROUP = 15
DECILES = 10
MIN_MONTHS_BH = 50
MIN_MONTHS_PRE2021 = 12
VARIANTS = ("all_ew", "all_vw", "ex20_ew", "large_ew")
PERIODS = (("full", "2006-01", "2026-12"), ("2006-2012", "2006-01", "2012-12"),
           ("2013-2020", "2013-01", "2020-12"), ("2021-2023", "2021-01", "2023-12"),
           ("2024-2026", "2024-01", "2026-12"))
SEASON = ["MomSeasonShort", "MomSeason", "MomSeason06YrPlus", "MomSeason11YrPlus", "MomSeason16YrPlus",
          "Mom12mOffSeason", "MomOffSeason", "MomOffSeason06YrPlus", "MomOffSeason11YrPlus",
          "MomOffSeason16YrPlus"]
REST = ["Mom12m", "Mom6m", "MRreversal", "MomVol", "MomRev", "FirmAgeMom", "STreversal", "High52",
        "MaxRet", "RealizedVol", "IdioVol3F", "BetaFP", "PriceDelaySlope", "PriceDelayTstat", "Price",
        "Size", "AnnouncementReturn"]
FAMILY = SEASON + REST
EXTRA = [n + "_A" for n in SEASON] + ["FirmAgeMom_pool", "MomRev_noov", "AnnouncementReturn_shift",
                                      "AnnouncementReturn_zero"]
NOT_COUNTED = {"MomSeason16YrPlus": "16-20 year window: starts 2023-01, nothing before 2021",
               "MomOffSeason16YrPlus": "16-20 year window: starts 2022-07, nothing before 2021",
               "MomRev": "two-valued, thin groups (evaluated with the looser pool minimum)"}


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


def bh_set(summary: pd.DataFrame) -> tuple[list[str], dict[str, str]]:
    """Family signals with >= MIN_MONTHS_BH evaluated months, >= MIN_MONTHS_PRE2021 of them before 2021,
    minus NOT_COUNTED. Every other family signal must satisfy the sample rule (asserted)."""
    full = summary[(summary.period == "full") & (summary.variant == "all_ew")].set_index("signal")
    keep, dropped = [], {}
    for s in FAMILY:
        if s not in full.index:
            dropped[s] = "no evaluated month"
            continue
        row = full.loc[s]
        if s in NOT_COUNTED:
            dropped[s] = f"{NOT_COUNTED[s]}; {int(row.months)} months, first {row['first']}"
            continue
        pre = int(summary[(summary.signal == s) & (summary.variant == "all_ew")
                          & (summary.period.isin(["2006-2012", "2013-2020"]))].months.sum())
        if row.months < MIN_MONTHS_BH:
            dropped[s] = f"only {int(row.months)} months"
        elif pre < MIN_MONTHS_PRE2021:
            dropped[s] = f"{int(row.months)} months but only {pre} before 2021 (first {row['first']})"
        else:
            keep.append(s)
    return keep, dropped


def main() -> None:
    data_dir = HERE / "data"
    panel = np.load(data_dir / "panel.npz", allow_pickle=True)
    sig = np.load(data_dir / "exp23_signals.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    assert np.array_equal(months, sig["months"])
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    M = len(rows)
    order = [k for k in FAMILY + EXTRA if k in sig.files]
    missing = [k for k in FAMILY + EXTRA if k not in sig.files]
    assert not missing, f"signals missing from exp23_signals.npz: {missing}"

    recs, dec_rows = [], []
    for k in range(M):
        base = universe[k] & np.isfinite(ret[k])
        if base.sum() < MIN_POOL:
            continue
        capk = cap[k]
        for name in order:
            s = sig[name][k].astype(np.float64)
            ok = base & np.isfinite(s) & np.isfinite(capk) & (capk > 0)
            if ok.sum() < MIN_POOL_LOOSE.get(name, MIN_POOL):
                continue
            idx = np.flatnonzero(ok)
            v, r, c = s[idx], ret[k, idx], capk[idx]
            for variant in VARIANTS:
                if variant == "all_ew":
                    sel = np.arange(len(idx)); w = None
                elif variant == "all_vw":
                    sel = np.arange(len(idx)); w = c
                elif variant == "ex20_ew":
                    sel = np.flatnonzero(c > np.quantile(c, 0.20)); w = None
                else:
                    sel = np.flatnonzero(c >= np.quantile(c, 2.0 / 3.0)); w = None
                if len(sel) < 30:
                    continue
                vs = v[sel]

                def wmean(ix):
                    return float(np.average(r[ix], weights=w[ix])) if w is not None else float(r[ix].mean())

                uniq = np.unique(vs)
                if len(uniq) <= 2:
                    if len(uniq) < 2:
                        continue
                    top, bot = sel[vs == uniq[-1]], sel[vs == uniq[0]]
                    if len(top) < MIN_GROUP or len(bot) < MIN_GROUP:
                        continue
                    recs.append({"month": months[k], "signal": name, "variant": variant, "n": len(sel),
                                 "n_top": len(top), "n_bot": len(bot),
                                 "long": wmean(top), "short": wmean(bot), "ls": wmean(top) - wmean(bot),
                                 "bench": wmean(sel), "long_excess": wmean(top) - wmean(sel)})
                    continue
                o = sel[np.argsort(vs, kind="stable")]
                chunks = np.array_split(o, DECILES)
                top, bot = chunks[-1], chunks[0]
                recs.append({"month": months[k], "signal": name, "variant": variant, "n": len(sel),
                             "n_top": len(top), "n_bot": len(bot),
                             "long": wmean(top), "short": wmean(bot), "ls": wmean(top) - wmean(bot),
                             "bench": wmean(sel), "long_excess": wmean(top) - wmean(sel)})
                if variant == "all_ew":
                    for d, ch in enumerate(chunks):
                        dec_rows.append({"month": months[k], "signal": name, "decile": d + 1,
                                         "ret": float(r[ch].mean())})
    D = pd.DataFrame(recs)
    D.to_csv(data_dir / "exp23_monthly.csv", index=False)
    DEC = pd.DataFrame(dec_rows)
    DEC.to_csv(data_dir / "exp23_deciles.csv", index=False)

    out = []
    for (name, variant), g in D.groupby(["signal", "variant"], sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            out.append({"signal": name, "variant": variant, "period": pname, "months": len(w),
                        "first": w.month.iloc[0], "last": w.month.iloc[-1],
                        "n_med": float(w.n.median()), "n_top_med": float(w.n_top.median()),
                        "ls_mean": w.ls.mean() * 100, "ls_t": nw_tstat(w.ls.to_numpy()),
                        "ls_pos": (w.ls > 0).mean() * 100,
                        "long_mean": w.long.mean() * 100, "short_mean": w.short.mean() * 100,
                        "bench_mean": w.bench.mean() * 100,
                        "ex_mean": w.long_excess.mean() * 100, "ex_t": nw_tstat(w.long_excess.to_numpy()),
                        "ex_pos": (w.long_excess > 0).mean() * 100})
    S = pd.DataFrame(out)
    S.to_csv(data_dir / "exp23_summary.csv", index=False)

    pd.set_option("display.width", 250)
    cols = ["months", "first", "last", "n_med", "ls_mean", "ls_t", "ls_pos", "long_mean", "short_mean",
            "ex_mean", "ex_t", "ex_pos"]
    for pname, _, _ in PERIODS:
        part = S[(S.period == pname) & (S.variant == "all_ew")].set_index("signal").reindex(order).dropna(how="all")
        print(f"\n=== {pname} — all_ew: decile LS (top - bottom, %/mo, NW t) and long-only excess (%, t) ===")
        print(part[cols].round(2).to_string())
    for variant in VARIANTS[1:]:
        part = S[(S.period == "full") & (S.variant == variant)].set_index("signal").reindex(order).dropna(how="all")
        print(f"\n=== full — {variant}: LS (%, t) / long excess (%, t) ===")
        print(part[["months", "n_med", "ls_mean", "ls_t", "ex_mean", "ex_t"]].round(2).to_string())

    keep, dropped = bh_set(S)
    sub = S[(S.period == "full") & (S.variant == "all_ew")].set_index("signal").reindex(keep)
    q = false_discovery_control(2 * norm.sf(np.abs(sub.ls_t.to_numpy())))
    bh = pd.DataFrame({"months": sub.months, "n_med": sub.n_med, "ls": sub.ls_mean, "ls_t": sub.ls_t,
                       "bh_q_ls": q})
    bh.to_csv(data_dir / "exp23_bh_ls.csv")
    print(f"\n=== full all_ew LS BH q ({len(keep)} OSAP signals) ===")
    print(bh.round(3).to_string())
    print("not counted in the BH family: " + "; ".join(f"{k} ({v})" for k, v in dropped.items()))

    print("\n=== two-valued signals: group sizes (all_ew, full period) ===")
    for name in MIN_POOL_LOOSE:
        g = D[(D.signal == name) & (D.variant == "all_ew")]
        if len(g):
            print(f"  {name:<14} months {len(g)}  median n {int(g.n.median())}  "
                  f"median top group {int(g.n_top.median())}  median bottom group {int(g.n_bot.median())}")

    print("\n=== decile average next-month return (%), all_ew, full period ===")
    for name in order:
        g = DEC[DEC.signal == name].groupby("decile")["ret"].mean() * 100
        if len(g) == 10:
            print(f"{name:<20} " + " ".join(f"{g[d]:6.2f}" for d in range(1, 11)) + f"   D10-D1 {g[10]-g[1]:6.2f}")
    print("\nwrote exp23_monthly.csv, exp23_summary.csv, exp23_deciles.csv, exp23_bh_ls.csv")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
