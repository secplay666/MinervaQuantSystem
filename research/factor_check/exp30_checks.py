"""Experiment 30e (2026-12-30): cost and holding-period checks for the signals of exp30_osap_final.py.

1. cost   gross vs net long-short and long-only excess with the project's A-share fee schedule (as in
          exp23_cost.py / exp29_checks.py), and the monthly turnover of each leg
2. hold   holding period 1 / 3 / 6 / 12 months (overlapping monthly portfolios, compounded, NW t with h lags),
          as in exp22_hold.py / exp29_checks.py

Everything is evaluated on the pool, all_ew, primary split (equal-count groups; the breakpoint split for
NumEarnIncrease; the two groups for the binary ShareRepurchase). Usage: python exp30_checks.py
"""
from __future__ import annotations

import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from exp30_osap_final import BINARY, FAMILY, MIN_GROUP, MIN_POOL, NQ, PERIODS, PRIMARY, SIGN, nw_tstat

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
HOLDS = (1, 3, 6, 12)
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


def legs(v: np.ndarray, name: str) -> tuple[np.ndarray, np.ndarray] | None:
    """Boolean top / bottom masks for the primary split."""
    if name in BINARY:
        u = np.unique(v)
        if len(u) < 2:
            return None
        return v == u[-1], v == u[0]
    nq = NQ[name]
    if PRIMARY[name] == "break":
        lo, hi = np.quantile(v, [1.0 / nq, 1.0 - 1.0 / nq])
        if lo == hi:
            return None
        return v >= hi, v <= lo
    ch = np.array_split(np.argsort(v, kind="stable"), nq)
    top = np.zeros(len(v), bool); top[ch[-1]] = True
    bot = np.zeros(len(v), bool); bot[ch[0]] = True
    return top, bot


def main() -> None:
    data = HERE / "data"
    rules = json.loads((ROOT / "configs" / "market_rules" / "cn_a_share.json").read_text(encoding="utf-8"))
    panel = np.load(data / "panel.npz", allow_pickle=True)
    sig = np.load(data / "exp30_signals.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    M, N = universe.shape
    cost_by_month = {m: round_trip_cost(str(pd.Period(m, freq="M") + 1), rules) for m in months}
    S = {n: sig[n + "_raw"].astype(np.float64) * SIGN[n] for n in FAMILY}
    pd.set_option("display.width", 240)

    # -- 1. cost -------------------------------------------------------------------------------------------
    recs = []
    for name in FAMILY:
        s = S[name]
        prev_long = prev_short = None
        for k in range(M):
            base = universe[k] & np.isfinite(ret[k])
            ok = base & np.isfinite(s[k])
            if base.sum() < MIN_POOL or ok.sum() < MIN_POOL:
                prev_long = prev_short = None
                continue
            idx = np.flatnonzero(ok)
            lg = legs(s[k, idx], name)
            if lg is None or lg[0].sum() < MIN_GROUP or lg[1].sum() < MIN_GROUP:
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
    C.to_csv(data / "exp30_cost_monthly.csv", index=False)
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
    CS.to_csv(data / "exp30_cost.csv", index=False)
    first = min(cost_by_month.values()) * 100
    last = max(cost_by_month.values()) * 100
    print(f"round-trip cost: {first:.3f}% (after 2023-08) to {last:.3f}% (before 2022-04) of notional")
    for pname, _, _ in PERIODS:
        part = CS[CS.period == pname].set_index("signal").reindex(FAMILY).dropna(how="all")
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
            for name in FAMILY:
                sv = S[name][k]
                ok = base & np.isfinite(sv)
                if ok.sum() < MIN_POOL:
                    continue
                idx = np.flatnonzero(ok)
                lg = legs(sv[idx], name)
                if lg is None or lg[0].sum() < MIN_GROUP or lg[1].sum() < MIN_GROUP:
                    continue
                r = f[idx]
                recs.append({"month": months[k], "signal": name, "hold": h, "n": len(idx),
                             "ls": r[lg[0]].mean() - r[lg[1]].mean(),
                             "long_excess": r[lg[0]].mean() - r.mean()})
    Hd = pd.DataFrame(recs)
    Hd.to_csv(data / "exp30_hold_monthly.csv", index=False)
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
    HS.to_csv(data / "exp30_hold.csv", index=False)
    for pname, _, _ in PERIODS:
        part = HS[HS.period == pname].set_index(["signal", "hold"])
        if len(part):
            print(f"\n=== hold / {pname}: top - bottom and long-only excess per holding period "
                  f"(%/h months, NW t with h lags) ===")
            print(part[["months", "ls_mean", "ls_t", "ex_mean", "ex_t"]].round(2).to_string())
    print("\nwrote data/exp30_cost.csv, data/exp30_hold.csv (+ _monthly files)")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
