"""Experiment 28e (2026-12-29): the remaining checks for the exp28 13F signals.

1. cost     gross vs net long-short and long-only excess with the project's A-share fee schedule (as in
            exp23_cost.py), and the monthly turnover of each leg
2. hold     holding period 1 / 3 / 6 / 12 months (overlapping monthly portfolios, compounded, NW t with h
            lags), as in exp22_hold.py; DelBreadth is a 3-month signal in SignalDoc
3. stale    the annual reports of FY2005-FY2009 carry a vendor notice date about a year late (exp21_robust),
            so book equity is stale until 2011-02; the summary is recomputed excluding months before 2011-03
4. lag      RIO_MB with the six-month lag of the RIO replaced by zero, three and twelve months (the stored
            results of the checks RIO_MB_nolag, RIO_MB_lag3 and RIO_MB_lag12)

Everything is evaluated on the pool, all_ew, primary split. Usage: python exp28_checks.py
"""
from __future__ import annotations

import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from exp28_osap_13f import (CHECKS, FAMILY, KIND, LOOSE, MIN_GROUP, MIN_POOL, MIN_POOL_LOOSE, MIN_POOL_THIN,
                            THIN, nw_tstat, select_quarter, take)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SIGNALS = ["RIO_MB", "RIO_Volatility", "RIO_Turnover", "DelBreadth", "IO_ShortInterest"]
PERIODS = (("full", "2006-01", "2026-12"), ("2006-2012", "2006-01", "2012-12"),
           ("2013-2020", "2013-01", "2020-12"), ("2021-2023", "2021-01", "2023-12"),
           ("2024-2026", "2024-01", "2026-12"))
HOLDS = (1, 3, 6, 12)
STALE_CUT = "2011-03"
STALE_PERIODS = (("2011-2026", STALE_CUT, "2026-12"), ("2011-2020", STALE_CUT, "2020-12"),
                 ("2021-2023", "2021-01", "2023-12"), ("2024-2026", "2024-01", "2026-12"))
COMMISSION = 0.00025
SLIPPAGE = 0.0005


def round_trip_cost(trade_month: str, rules: dict) -> float:
    """Buy cost + sell cost as a fraction, for a trade in the given month (YYYY-MM)."""
    d = pd.Timestamp(trade_month + "-01")
    stamp = float(next(r["rate"] for r in rules["stamp_duty"] if r["side"] == "sell"
                       and d >= pd.Timestamp(r.get("from", "1900-01-01"))
                       and d <= pd.Timestamp(r.get("to", "2999-12-31"))))
    transfer = max(float(r["rate"]) for r in rules["transfer_fee"]
                   if d >= pd.Timestamp(r.get("from", "1900-01-01"))
                   and d <= pd.Timestamp(r.get("to", "2999-12-31")))
    buy = COMMISSION + SLIPPAGE + transfer
    sell = COMMISSION + SLIPPAGE + transfer + stamp
    return buy + sell


def legs(v: np.ndarray, kind: str) -> tuple[np.ndarray, np.ndarray] | None:
    """Boolean top / bottom masks for the primary split (quintile groups, otherwise deciles / terciles)."""
    uniq = np.unique(v)
    if kind == "quint":
        if len(uniq) < 2:
            return None
        return v == uniq[-1], v == uniq[0]
    nq = 3 if kind == "tercile" else 10
    ch = np.array_split(np.argsort(v, kind="stable"), nq)
    top = np.zeros(len(v), bool); top[ch[-1]] = True
    bot = np.zeros(len(v), bool); bot[ch[0]] = True
    return top, bot


def main() -> None:
    data = HERE / "data"
    rules = json.loads((ROOT / "configs" / "market_rules" / "cn_a_share.json").read_text(encoding="utf-8"))
    panel = np.load(data / "panel.npz", allow_pickle=True)
    sig = np.load(data / "exp28_signals.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    M, N = universe.shape
    cost_by_month = {m: round_trip_cost(str(pd.Period(m, freq="M") + 1), rules) for m in months}
    pd.set_option("display.width", 240)

    # -- 1. cost -------------------------------------------------------------------------------------------
    recs = []
    for name in SIGNALS:
        s = sig[name].astype(np.float64)
        prev_long = prev_short = None
        for k in range(M):
            base = universe[k] & np.isfinite(ret[k])
            ok = base & np.isfinite(s[k])
            need = MIN_POOL_THIN if name in THIN else MIN_POOL_LOOSE if name in LOOSE else MIN_POOL
            if base.sum() < MIN_POOL or ok.sum() < need:
                prev_long = prev_short = None
                continue
            idx = np.flatnonzero(ok)
            lg = legs(s[k, idx], KIND[name])
            if lg is None or lg[0].sum() < 5 or lg[1].sum() < 5:
                prev_long = prev_short = None
                continue
            long, short = idx[lg[0]], idx[lg[1]]
            r = ret[k]
            tl = np.nan if prev_long is None else 1.0 - len(np.intersect1d(prev_long, long)) / len(long)
            ts = np.nan if prev_short is None else 1.0 - len(np.intersect1d(prev_short, short)) / len(short)
            prev_long, prev_short = long, short
            c = cost_by_month[months[k]]
            gross_ls = r[long].mean() - r[short].mean()
            gross_ex = r[long].mean() - r[idx].mean()
            recs.append({"month": months[k], "signal": name, "turn_long": tl, "turn_short": ts,
                         "gross_ls": gross_ls, "gross_ex": gross_ex,
                         "net_ls": gross_ls - (np.nan_to_num(tl) + np.nan_to_num(ts)) * c,
                         "net_ex": gross_ex - np.nan_to_num(tl) * c})
    C = pd.DataFrame(recs)
    C.to_csv(data / "exp28_cost_monthly.csv", index=False)
    out = []
    for name, g in C.groupby("signal", sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            out.append({"signal": name, "period": pname, "months": len(w),
                        "turn_long": w.turn_long.mean() * 100, "turn_short": w.turn_short.mean() * 100,
                        "gross_ls": w.gross_ls.mean() * 100, "net_ls": w.net_ls.mean() * 100,
                        "net_ls_t": nw_tstat(w.net_ls.to_numpy()),
                        "gross_ex": w.gross_ex.mean() * 100, "net_ex": w.net_ex.mean() * 100,
                        "net_ex_t": nw_tstat(w.net_ex.to_numpy())})
    CS = pd.DataFrame(out)
    CS.to_csv(data / "exp28_cost.csv", index=False)
    first = min(cost_by_month.values()) * 100
    last = max(cost_by_month.values()) * 100
    print(f"round-trip cost: {first:.3f}% (after 2023-08) to {last:.3f}% (before 2022-04) of notional")
    for pname, _, _ in PERIODS:
        part = CS[CS.period == pname].set_index("signal").reindex(SIGNALS).dropna(how="all")
        if len(part):
            print(f"\n=== cost / {pname}: gross vs net (%/mo, NW t on the net series) ===")
            print(part[["months", "turn_long", "turn_short", "gross_ls", "net_ls", "net_ls_t", "gross_ex",
                        "net_ex", "net_ex_t"]].round(2).to_string())

    # -- 2. holding period -----------------------------------------------------------------------------------
    log1p = np.log1p(ret)
    fwd = {}
    for h in HOLDS:
        cs = np.concatenate([np.zeros((1, N)), np.cumsum(np.where(np.isfinite(log1p), log1p, 0.0), axis=0)])
        cnt = np.concatenate([np.zeros((1, N)), np.cumsum(np.isfinite(log1p).astype(float), axis=0)])
        sm = cs[h:] - cs[:-h]
        n_ok = cnt[h:] - cnt[:-h]
        f = np.full((M, N), np.nan)
        f[:M + 1 - h] = np.where(n_ok == h, np.expm1(sm), np.nan)
        fwd[h] = f
    recs = []
    for k in range(M):
        for h in HOLDS:
            f = fwd[h][k]
            base = universe[k] & np.isfinite(f)
            if base.sum() < MIN_POOL:
                continue
            for name in SIGNALS:
                sv = sig[name][k].astype(np.float64)
                ok = base & np.isfinite(sv)
                need = MIN_POOL_THIN if name in THIN else MIN_POOL_LOOSE if name in LOOSE else MIN_POOL
                if ok.sum() < need:
                    continue
                idx = np.flatnonzero(ok)
                lg = legs(sv[idx], KIND[name])
                if lg is None or lg[0].sum() < 5 or lg[1].sum() < 5:
                    continue
                r = f[idx]
                recs.append({"month": months[k], "signal": name, "hold": h, "n": len(idx),
                             "ls": r[lg[0]].mean() - r[lg[1]].mean(),
                             "long_excess": r[lg[0]].mean() - r.mean()})
    Hd = pd.DataFrame(recs)
    Hd.to_csv(data / "exp28_hold_monthly.csv", index=False)
    out = []
    for (name, h), g in Hd.groupby(["signal", "hold"], sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            out.append({"signal": name, "hold": h, "period": pname, "months": len(w),
                        "ls_mean": w.ls.mean() * 100, "ls_t": nw_tstat(w.ls.to_numpy(), lags=max(3, h)),
                        "ex_mean": w.long_excess.mean() * 100,
                        "ex_t": nw_tstat(w.long_excess.to_numpy(), lags=max(3, h))})
    HS = pd.DataFrame(out)
    HS.to_csv(data / "exp28_hold.csv", index=False)
    for pname, _, _ in PERIODS:
        part = HS[HS.period == pname].set_index(["signal", "hold"])
        if len(part):
            print(f"\n=== hold / {pname}: top - bottom and long-only excess per holding period "
                  f"(%/h months, NW t with h lags) ===")
            print(part[["months", "ls_mean", "ls_t", "ex_mean", "ex_t"]].round(2).to_string())

    # -- 3. stale book equity: exclude the months before 2011-03 --------------------------------------------
    S = pd.read_csv(data / "exp28_summary.csv")
    I = pd.read_csv(data / "exp28_ic_summary.csv")
    S = S[(S.universe == "pool") & (S.variant == "all_ew") & (S.split == S.primary) & (S.months >= 0)]
    D = pd.read_csv(data / "exp28_monthly.csv")
    D = D[(D.universe == "pool") & (D.variant == "all_ew") & (D.split == D.signal.map(KIND).map(
        {"quint": "group", "count": "count", "tercile": "count"})) & (D.month >= STALE_CUT)]
    IC = pd.read_csv(data / "exp28_ic.csv")
    IC = IC[(IC.universe == "pool") & (IC.month >= STALE_CUT)]
    rows = []
    for name in SIGNALS:
        g = D[D.signal == name].sort_values("month")
        gi = IC[IC.signal == name].sort_values("month")
        for pname, a, b in STALE_PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            wi = gi[(gi.month >= a) & (gi.month <= b)]
            if len(w) < 12:
                continue
            rows.append({"signal": name, "period": pname, "months": len(w), "first": w.month.iloc[0],
                         "n_med": float(w.n.median()),
                         "ls_mean": w.ls.mean() * 100, "ls_t": nw_tstat(w.ls.to_numpy()),
                         "ex_mean": w.long_excess.mean() * 100, "ex_t": nw_tstat(w.long_excess.to_numpy()),
                         "ic_mean": wi.ic.mean() * 100, "ic_t": nw_tstat(wi.ic.to_numpy())})
    RS = pd.DataFrame(rows)
    RS.to_csv(data / "exp28_stale.csv", index=False)
    print("\n=== stale: months before 2011-03 excluded (pool, all_ew) ===")
    print(RS.set_index(["signal", "period"])[
        ["months", "first", "n_med", "ls_mean", "ls_t", "ex_mean", "ex_t", "ic_mean", "ic_t"]].round(2).to_string())

    # -- 4. length of the RIO lag -----------------------------------------------------------------------------
    facts = json.loads((data / "exp28_facts.json").read_text(encoding="utf-8"))
    print("\n=== lag: RIO_MB with the RIO lagged by 0 / 3 / 6 / 12 months (pool, all_ew, full period) ===")
    for lab, name in (("0 months (check)", "RIO_MB_nolag"), ("3 months (check)", "RIO_MB_lag3"),
                      ("6 months (main)", "RIO_MB"), ("12 months (check)", "RIO_MB_lag12")):
        r = S[(S.signal == name) & (S.period == "full")]
        if len(r):
            r = r.iloc[0]
            print(f"  {lab:<20} months {int(r.months)}  LS {r.ls_mean:.2f} (t {r.ls_t:.2f})  "
                  f"long excess {r.ex_mean:.2f} (t {r.ex_t:.2f})")
    print("\nwrote data/exp28_cost.csv, data/exp28_hold.csv, data/exp28_stale.csv "
          "(+ _monthly files for cost and hold)")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
