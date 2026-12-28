"""exp23 cost check (2026-12-28): gross vs net decile long-short and long-only excess for the exp23 price
signals, using the project's own A-share fee schedule.

Fee schedule (configs/market_rules/cn_a_share.json and the backtest defaults in
src/quant_system/backtest/config.py):
  commission  0.025% per side (minimum 5 CNY per order: ignored, a decile holds ~120 names)
  slippage    5 bp per side
  stamp duty  sell side only: 0.10% through 2023-08-27, 0.05% from 2023-08-28
  transfer    both sides: 0.002% through 2022-04-28, 0.001% from 2022-04-29
A portfolio formed at the month-end of t is traded at the open after it, so the rates of month t+1 apply.

Turnover of a leg = share of its names that were not in the same leg the month before (the same
definition as the long-leg turnover in exp23_diag.py). Cost of a leg = turnover x (buy cost + sell cost);
the long-short pays for both legs, the long-only excess pays for the long leg only (the benchmark is not
traded). No market impact beyond the 5 bp slippage is modelled.

This is our own addition, not part of the ADR-009 gate. Usage: python exp23_cost.py
"""
from __future__ import annotations

import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
PERIODS = (("full", "2006-01", "2026-12"), ("2013-2020", "2013-01", "2020-12"),
           ("2021-2023", "2021-01", "2023-12"), ("2024-2026", "2024-01", "2026-12"))
MIN_POOL = 200
MIN_POOL_LOOSE = {"MomRev": 40, "MomRev_noov": 40}
MIN_GROUP = 15
COMMISSION = 0.00025
SLIPPAGE = 0.0005
FOCUS = ["MomSeasonShort", "MomSeason", "MomSeason06YrPlus", "MomSeason11YrPlus", "Mom12mOffSeason",
         "MomOffSeason", "MomOffSeason06YrPlus", "MomOffSeason11YrPlus", "Mom12m", "Mom6m", "MRreversal",
         "MomVol", "STreversal", "High52", "MaxRet", "RealizedVol", "IdioVol3F", "BetaFP",
         "PriceDelaySlope", "PriceDelayTstat", "Price", "Size", "AnnouncementReturn", "FirmAgeMom"]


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


def round_trip_cost(trade_month: str, rules: dict) -> float:
    """Buy cost + sell cost as a fraction, for a trade in the given month (YYYY-MM)."""
    d = pd.Timestamp(trade_month + "-01")
    # the rates are decimal strings in the config (parsed as Fractions by the backtester)
    stamp = float(next(r["rate"] for r in rules["stamp_duty"] if r["side"] == "sell"
                       and d >= pd.Timestamp(r.get("from", "1900-01-01"))
                       and d <= pd.Timestamp(r.get("to", "2999-12-31"))))
    transfer = max(float(r["rate"]) for r in rules["transfer_fee"]
                   if d >= pd.Timestamp(r.get("from", "1900-01-01"))
                   and d <= pd.Timestamp(r.get("to", "2999-12-31")))
    buy = COMMISSION + SLIPPAGE + transfer
    sell = COMMISSION + SLIPPAGE + transfer + stamp
    return buy + sell


def main() -> None:
    rules = json.loads((ROOT / "configs" / "market_rules" / "cn_a_share.json").read_text(encoding="utf-8"))
    panel = np.load(HERE / "data" / "panel.npz", allow_pickle=True)
    sig = np.load(HERE / "data" / "exp23_signals.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    M = len(rows)
    names = [n for n in FOCUS if n in sig.files]
    cost_by_month = {m: round_trip_cost(str(pd.Period(m, freq="M") + 1), rules) for m in months}

    recs = []
    for name in names:
        s = sig[name].astype(np.float64)
        prev_long = prev_short = None
        for k in range(M):
            base = universe[k] & np.isfinite(ret[k])
            ok = base & np.isfinite(s[k])
            if base.sum() < MIN_POOL or ok.sum() < MIN_POOL_LOOSE.get(name, MIN_POOL):
                prev_long = prev_short = None
                continue
            idx = np.flatnonzero(ok)
            v = s[k, idx]
            if len(np.unique(v)) <= 2:
                uniq = np.unique(v)
                if len(uniq) < 2:
                    prev_long = prev_short = None
                    continue
                long, short = idx[v == uniq[-1]], idx[v == uniq[0]]
                if len(long) < MIN_GROUP or len(short) < MIN_GROUP:
                    prev_long = prev_short = None
                    continue
            else:
                ch = np.array_split(idx[np.argsort(v, kind="stable")], 10)
                long, short = ch[-1], ch[0]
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
    D = pd.DataFrame(recs)
    out = []
    for name, g in D.groupby("signal", sort=False):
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
    S = pd.DataFrame(out)
    S.to_csv(HERE / "data" / "exp23_cost.csv", index=False)
    pd.set_option("display.width", 250)
    first = min(cost_by_month.values()) * 100
    last = max(cost_by_month.values()) * 100
    print(f"round-trip cost: {first:.3f}% (after 2023-08) to {last:.3f}% (before 2022-04) of notional")
    print("turnover = share of a leg's names not in the same leg the month before; net = gross - turnover"
          " x round-trip cost\n")
    for pname, _, _ in PERIODS:
        part = S[S.period == pname].set_index("signal").reindex(names).dropna(how="all")
        print(f"=== {pname}: gross vs net (%/mo, NW t on the net series) ===")
        print(part[["months", "turn_long", "turn_short", "gross_ls", "net_ls", "net_ls_t", "gross_ex",
                    "net_ex", "net_ex_t"]].round(2).to_string())
    print("\nwrote data/exp23_cost.csv")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
