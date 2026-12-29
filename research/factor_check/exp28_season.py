"""Experiment 28g (2026-12-29): does the RIO_MB result depend on which report date the RIO comes from?

A-share funds disclose their full holdings only in the semi-annual and annual reports; in the Q1 and Q3
reports each fund shows its ten largest holdings.  The five-type institution count is therefore much smaller
at report dates 03-31 and 09-30 (median 4 institutions per stock) than at 06-30 and 12-31 (median 24).  The
main RIO_MB spec takes the RIO from the latest report date at least six months old, so half of the month-ends
use a full (06 / 12) and half a partial (03 / 09) report date.  This script splits the months by the type of
report date and evaluates the RIO_MB spread in each half, for

  RIO_MB       the main signal
  RIO_MB_full  the check that always takes the RIO from a 06-30 / 12-31 report date (three months older in
               the months that would otherwise use a partial one)

The report date is the same for practically the whole market at a given month-end, so the split is by
calendar month: months 1, 2, 6, 7, 8, 12 use a full report date, months 3, 4, 5, 9, 10, 11 a partial one
(asserted below: at least 90% of the names with a finite RIO_MB use the same type).  The two halves are
compared with a dummy regression of the monthly spread on an intercept and a "full" dummy (Newey-West
standard error, 3 lags).  Each half is also shown without the names that hold no institution of the five
types at the report date the RIO comes from (dropzero = True).

The report-date selection is recomputed here with the main script's own functions and checked against the
saved own_lag matrix, so the classification is the one the main run used.

Usage: python exp28_season.py
"""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from exp28_osap_13f import (LAG_MONTHS, MIN_GROUP, MIN_POOL_LOOSE, load_holdings, nw_tstat, select_quarter,
                            take)

HERE = Path(__file__).resolve().parent
PERIODS = (("full", "2006-01", "2026-12"), ("2006-2012", "2006-01", "2012-12"),
           ("2013-2020", "2013-01", "2020-12"), ("2021-2023", "2021-01", "2023-12"),
           ("2024-2026", "2024-01", "2026-12"))
KINDS = ("full", "partial", "all")
SIGNALS = ("RIO_MB", "RIO_MB_full")
OWN_KEY = {"RIO_MB": "own_lag", "RIO_MB_full": "own_full"}


def nw_se(X: np.ndarray, e: np.ndarray, idx: int, lags: int = 3) -> float:
    """Newey-West standard error of coefficient idx in y = X beta + e (Bartlett weights): the square root
    of ((X'X)^-1 S (X'X)^-1)[idx, idx] with S the lag-weighted sum of the score outer products."""
    Z = X * e[:, None]
    S = Z.T @ Z
    for lag in range(1, lags + 1):
        w = 1.0 - lag / (lags + 1.0)
        S += w * (Z[lag:].T @ Z[:-lag] + Z[:-lag].T @ Z[lag:])
    a = np.linalg.inv(X.T @ X)
    return float(np.sqrt((a @ S @ a)[idx, idx]))


def evaluate(port: np.ndarray, own: np.ndarray, is_full: np.ndarray, months: np.ndarray,
             universe: np.ndarray, ret: np.ndarray, cap: np.ndarray) -> pd.DataFrame:
    """is_full is [M, N]: whether the RIO of that stock-month comes from a 06-30 / 12-31 report date.
    For every kind the spread is also computed without the names whose five-type ownership is zero at the
    report date the RIO comes from (dropzero = True; the benchmark is then the non-zero names)."""
    recs, skipped = [], []
    for k in range(len(months)):
        base = universe[k] & np.isfinite(ret[k]) & np.isfinite(port[k]) & np.isfinite(cap[k]) & (cap[k] > 0)
        if base.sum() < MIN_POOL_LOOSE:
            continue
        r = ret[k]
        has_k = np.nan_to_num(own[k], nan=0.0) > 0
        for kind in KINDS:
            if kind == "all":
                ok = base
            else:
                ok = base & (is_full[k] if kind == "full" else ~is_full[k])
            idx = np.flatnonzero(ok)
            if len(idx) < 30:
                if kind != "all":
                    skipped.append({"month": months[k], "kind": kind, "dropzero": False, "n": len(idx), "n_top": 0,
                                    "n_bot": 0,
                                    "reason": "fewer than 30 names"})
                continue
            v = port[k, idx]
            top, bot = idx[v == 5], idx[v == 1]
            if len(top) < MIN_GROUP or len(bot) < MIN_GROUP:
                if kind != "all":
                    skipped.append({"month": months[k], "kind": kind, "dropzero": False, "n": len(idx), "n_top": len(top),
                                    "n_bot": len(bot), "reason": "a leg has fewer than 15 names"})
                continue
            has = has_k[idx]
            for dropzero in (False, True):
                t, b = (top[has_k[top]], bot[has_k[bot]]) if dropzero else (top, bot)
                if len(t) < MIN_GROUP or len(b) < MIN_GROUP:
                    if dropzero:
                        skipped.append({"month": months[k], "kind": kind, "dropzero": True, "n": len(idx),
                                        "n_top": len(t), "n_bot": len(b),
                                        "reason": "after dropping zero-ownership names a leg has fewer than 15"})
                    continue
                bench = r[idx[has]] if dropzero else r[idx]
                recs.append({"month": months[k], "kind": kind, "dropzero": dropzero, "n": len(idx),
                             "n_top": len(t), "n_bot": len(b),
                             "ls": r[t].mean() - r[b].mean(), "long_excess": r[t].mean() - bench.mean(),
                             "zero_all": float((~has).mean()), "zero_top": float((~has[v == 5]).mean()),
                             "zero_bot": float((~has[v == 1]).mean())})
    return pd.DataFrame(recs), skipped


def main() -> None:
    p = np.load(HERE / "data" / "panel.npz", allow_pickle=True)
    s = np.load(HERE / "data" / "exp28_signals.npz", allow_pickle=True)
    sessions = np.array([str(x) for x in p["sessions"]])
    rows = np.asarray(p["rows"], dtype=np.int64)
    months = np.array([x[:7] for x in sessions[rows]])
    symbols = np.array([str(x) for x in p["symbols"]])
    universe = p["universe"]
    ret = p["ret_1m_oo"].astype(np.float64)
    cap = p["float_cap"].astype(np.float64)
    M, N = universe.shape

    # the monthly grid of the main script (calendar month-ends), to get the same month-end days
    ym = np.array([x[:7] for x in sessions])
    me_idx = np.flatnonzero(ym[:-1] != ym[1:])
    grid = ym[me_idx]
    pk = np.searchsorted(me_idx, rows)
    assert np.array_equal(me_idx[pk], rows), "panel rows are not month ends"
    mend = pd.to_datetime([str(pd.Period(m, freq="M").end_time.date()) for m in grid]).to_numpy("datetime64[ns]")
    mend_days_p = mend.astype("datetime64[D]").astype("int64")[pk]

    H = load_holdings(symbols)
    qdates = H["qdates"]
    qdays = pd.to_datetime(qdates).to_numpy("datetime64[D]").astype("int64")
    qmonth = np.array([int(str(d)[5:7]) for d in qdates])
    qsel = select_quarter(H["notice"], qdays, mend_days_p, LAG_MONTHS)
    own = take(H["rat_five"], qsel).astype(np.float64)
    saved = s["own_lag"].astype(np.float64)
    assert np.array_equal(np.nan_to_num(own, nan=-1.0), np.nan_to_num(saved, nan=-1.0)), \
        "the recomputed report-date selection does not reproduce the saved ownership matrix"

    is_full_q = np.isin(qmonth, (6, 12))
    sel_full = np.where(qsel >= 0, is_full_q[np.maximum(qsel, 0)], False)
    port = s["RIO_MB"].astype(np.float64)

    # which report date each calendar month-end uses (share of the pool names with a finite RIO_MB)
    cal, month_is_full = [], np.zeros(M, dtype=bool)
    for k in range(M):
        ok = universe[k] & np.isfinite(port[k])
        if ok.sum() < MIN_POOL_LOOSE:
            continue
        qs = qsel[k, ok]
        share = float(sel_full[k, ok].mean())
        assert share <= 0.10 or share >= 0.90, f"{months[k]}: {share:.3f} of the names use a full report date"
        month_is_full[k] = share > 0.5
        cal.append({"month": months[k], "calendar_month": int(months[k][5:7]), "n": int(ok.sum()),
                    "share_full": share, "report_date": str(qdates[int(np.bincount(qs[qs >= 0]).argmax())])})
    CAL = pd.DataFrame(cal)
    CAL.to_csv(HERE / "data" / "exp28_season_calendar.csv", index=False)

    # RIO_MB: classified name by name (the report date the RIO was taken from).  RIO_MB_full: its RIO always
    # comes from a full report date, so it is split by the calendar months of the main spec, to see the same
    # six calendar months.
    month_mask = np.broadcast_to(month_is_full[:, None], (M, N))
    parts, skipped = [], []
    for name in SIGNALS:
        d, sk = evaluate(s[name].astype(np.float64), s[OWN_KEY[name]].astype(np.float64),
                         sel_full if name == "RIO_MB" else month_mask, months, universe, ret, cap)
        parts.append(d.assign(signal=name))
        skipped += [{**x, "signal": name} for x in sk]
    D = pd.concat(parts, ignore_index=True)
    D.to_csv(HERE / "data" / "exp28_season_monthly.csv", index=False)
    SK = pd.DataFrame(skipped)
    SK.to_csv(HERE / "data" / "exp28_season_skipped.csv", index=False)
    # every month that has an "all" record must be in exactly one of the two halves or be listed as skipped
    for name in SIGNALS:
        w = D[(D.signal == name) & (~D.dropzero)]
        have = {k: set(w[w.kind == k].month) for k in KINDS}
        assert not (have["full"] & have["partial"])
        lost = have["all"] - have["full"] - have["partial"]
        sk = SK[SK.signal == name]
        # a lost month belongs to one half, where a leg is too small; its other half has too few names
        own = sk[sk.reason == "a leg has fewer than 15 names"]
        assert lost == set(own[own.month.isin(have["all"])].month) and own.month.is_unique, (name, lost, own)

    out = []
    for (name, kind, dz), g in D.groupby(["signal", "kind", "dropzero"], sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            out.append({"signal": name, "kind": kind, "dropzero": dz, "period": pname, "months": len(w),
                        "first": w.month.iloc[0],
                        "n_med": float(w.n.median()), "n_top_med": float(w.n_top.median()),
                        "n_bot_med": float(w.n_bot.median()), "ls_mean": w.ls.mean() * 100,
                        "ls_t": nw_tstat(w.ls.to_numpy()), "ls_pos": float((w.ls > 0).mean() * 100),
                        "ex_mean": w.long_excess.mean() * 100, "ex_t": nw_tstat(w.long_excess.to_numpy()),
                        "zero_all": w.zero_all.mean(), "zero_top": w.zero_top.mean(), "zero_bot": w.zero_bot.mean()})
    S = pd.DataFrame(out)

    # full vs partial: dummy regression on the stacked monthly spread (the two never share a month)
    diff_rows = []
    for name in SIGNALS:
      for dropzero in (False, True):
        piv = D[(D.signal == name) & (D.dropzero == dropzero)].pivot(index="month", columns="kind", values="ls")
        assert piv["full"].notna().sum() > 0 and piv["partial"].notna().sum() > 0, (name, dropzero)
        both = piv["full"].notna() & piv["partial"].notna()
        assert not both.any(), "a month has a record of both kinds"
        stacked = pd.DataFrame({"y": piv["full"].fillna(piv["partial"]),
                                "is_full": piv["full"].notna().astype(float)}).dropna(subset=["y"]).sort_index()
        for pname, a, b in PERIODS:
            w = stacked[(stacked.index >= a) & (stacked.index <= b)]
            if len(w) < 12 or w.is_full.nunique() < 2:
                continue
            y, x = w.y.to_numpy(), w.is_full.to_numpy()
            X = np.column_stack([np.ones(len(x)), x])
            beta, *_ = np.linalg.lstsq(X, y, rcond=None)
            se = nw_se(X, y - X @ beta, 1)
            diff_rows.append({"signal": name, "dropzero": dropzero, "period": pname, "months": int(len(w)),
                              "months_full": int(x.sum()), "months_partial": int((1 - x).sum()),
                              "full": float(beta[0] + beta[1]) * 100, "partial": float(beta[0]) * 100,
                              "diff": float(beta[1]) * 100, "se": se * 100,
                              "diff_t": float(beta[1] / se) if se > 0 else float("nan")})
    DF = pd.DataFrame(diff_rows)
    assert (DF.months_full + DF.months_partial == DF.months).all()
    S.to_csv(HERE / "data" / "exp28_season.csv", index=False)
    DF.to_csv(HERE / "data" / "exp28_season_diff.csv", index=False)

    # the "all" rows must be the main run's numbers
    ref = pd.read_csv(HERE / "data" / "exp28_summary.csv")
    for name in SIGNALS:
        q = ref[(ref.signal == name) & (ref.universe == "pool") & (ref.variant == "all_ew")
                & (ref.split == ref.primary) & (ref.period == "full")].iloc[0]
        mine = S[(S.signal == name) & (S.kind == "all") & (S.period == "full") & (~S.dropzero)].iloc[0]
        assert int(mine.months) == int(q.months) and abs(mine.ls_mean - q.ls_mean) < 0.01, (name, mine, q)

    pd.set_option("display.width", 220)
    print("=== which report date each calendar month-end uses (share of the pool names) ===")
    print(CAL.groupby("calendar_month").agg(months=("month", "size"), share_full=("share_full", "mean"),
                                            report_dates=("report_date", lambda x: ", ".join(sorted(set(x)))))
          .round(3).to_string())
    cols = ["months", "first", "n_med", "n_top_med", "n_bot_med", "ls_mean", "ls_t", "ls_pos", "ex_mean", "ex_t",
            "zero_all", "zero_top", "zero_bot"]
    print(f"\nshare of the names using a full report date in a month: min {CAL.share_full.min():.3f} (months "
          f"using a partial date: max {CAL[CAL.share_full < 0.5].share_full.max():.3f})")
    print("\n=== RIO_MB quintile 5 - 1 by the type of the report date the RIO comes from (pool, all_ew) ===")
    order = [(n, dz, k, p) for n in SIGNALS for dz in (False, True) for k in KINDS for p, _, _ in PERIODS
             if ((S.signal == n) & (S.dropzero == dz) & (S.kind == k) & (S.period == p)).any()]
    print(S.set_index(["signal", "dropzero", "kind", "period"]).reindex(order)[cols].round(2).to_string())
    print("\n=== full report date vs partial report date: dummy regression on the stacked monthly spread ===")
    print(DF.set_index(["signal", "dropzero", "period"]).round(2).to_string())
    print("\n=== months that have an 'all' record but no record in either half (listed in "
          "data/exp28_season_skipped.csv) ===")
    print(SK.to_string(index=False))
    print("\nwrote data/exp28_season.csv, data/exp28_season_diff.csv, data/exp28_season_monthly.csv, "
          "data/exp28_season_calendar.csv, data/exp28_season_skipped.csv")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
