"""Experiment 22c (2026-12-28): holding-period check for the zerotrade family.

SignalDoc notes for Liu (2006): "The 1-month version works for 6 or 12 month holding periods, but not
1 month" (zerotrade1M) and "Also works for longer holding period of up to 2 years" (zerotrade6M). Our
main run uses a 1-month holding period for every signal, as in exp14-exp21. Here the signal at month t is
held for h months: the h consecutive ret_1m_oo returns starting at t, compounded (overlapping monthly
portfolios), NW t with h lags, h = 1 / 3 / 6 / 12.

Usage: python exp22_hold.py
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
SIGNALS = ["zerotrade1M", "zerotrade6M", "zerotrade12M", "zerotrade6M_susp"]
HOLDS = (1, 3, 6, 12)
PERIODS = (("full", "2006-01", "2026-12"), ("2013-2020", "2013-01", "2020-12"),
           ("2021-2023", "2021-01", "2023-12"), ("2024-2026", "2024-01", "2026-12"))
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


def main() -> None:
    p = np.load(HERE / "data" / "panel.npz", allow_pickle=True)
    s = np.load(HERE / "data" / "exp22_signals.npz", allow_pickle=True)
    sessions = np.array([str(x) for x in p["sessions"]])
    rows = np.asarray(p["rows"], dtype=np.int64)
    months = np.array([x[:7] for x in sessions[rows]])
    universe = p["universe"]
    ret = p["ret_1m_oo"].astype(np.float64)
    M, N = universe.shape

    # forward h-month compounded return: ret_1m_oo[k] is earned after the signal at month-end k
    log1p = np.log1p(ret)
    fwd = {}
    for h in HOLDS:
        cs = np.concatenate([np.zeros((1, N)), np.cumsum(np.where(np.isfinite(log1p), log1p, 0.0), axis=0)])
        cnt = np.concatenate([np.zeros((1, N)), np.cumsum(np.isfinite(log1p).astype(float), axis=0)])
        sm = cs[h:] - cs[:-h]                     # sum of the h returns starting at k
        n_ok = cnt[h:] - cnt[:-h]
        f = np.full((M, N), np.nan)
        f[:M + 1 - h] = np.where(n_ok == h, np.expm1(sm), np.nan)   # k = 0..M-h uses ret[k..k+h-1]
        fwd[h] = f

    recs = []
    for k in range(M):
        for h in HOLDS:
            f = fwd[h][k]
            base = universe[k] & np.isfinite(f)
            if base.sum() < MIN_POOL:
                continue
            for name in SIGNALS:
                sv = s[name][k].astype(np.float64)
                ok = base & np.isfinite(sv)
                if ok.sum() < MIN_POOL:
                    continue
                idx = np.flatnonzero(ok)
                v, r = sv[idx], f[idx]
                uniq = np.unique(v)
                if len(uniq) <= 2:
                    if len(uniq) < 2:
                        continue
                    top, bot = v == uniq[-1], v == uniq[0]
                else:
                    o = np.argsort(v, kind="stable")
                    ch = np.array_split(o, 10)
                    top = np.zeros(len(idx), bool); top[ch[-1]] = True
                    bot = np.zeros(len(idx), bool); bot[ch[0]] = True
                recs.append({"month": months[k], "signal": name, "hold": h, "n": len(idx),
                             "ls": r[top].mean() - r[bot].mean(),
                             "long_excess": r[top].mean() - r.mean()})
    D = pd.DataFrame(recs)
    D.to_csv(HERE / "data" / "exp22_hold_monthly.csv", index=False)
    out = []
    for (name, h), g in D.groupby(["signal", "hold"], sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            out.append({"signal": name, "hold": h, "period": pname, "months": len(w),
                        "ls_mean": w.ls.mean() * 100, "ls_t": nw_tstat(w.ls.to_numpy(), lags=max(3, h)),
                        "ex_mean": w.long_excess.mean() * 100,
                        "ex_t": nw_tstat(w.long_excess.to_numpy(), lags=max(3, h))})
    S = pd.DataFrame(out)
    S.to_csv(HERE / "data" / "exp22_hold.csv", index=False)
    pd.set_option("display.width", 220)
    for pname, _, _ in PERIODS:
        part = S[S.period == pname].set_index(["signal", "hold"])[
            ["months", "ls_mean", "ls_t", "ex_mean", "ex_t"]].round(2)
        print(f"\n=== {pname}: decile LS and long-only excess per holding period "
              f"(%/h months, NW t with h lags) ===")
        print(part.to_string())
    print("\nwrote data/exp22_hold.csv, data/exp22_hold_monthly.csv")


if __name__ == "__main__":
    main()
