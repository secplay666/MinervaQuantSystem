"""exp22 diagnostics: rank IC (Spearman), long-leg turnover, correlations with the existing panel factors
and among the signals themselves. The 10 OSAP trading signals plus the 2 non-family extras
(ShareVol_cont, zerotrade6M_susp), signed (direction applied).

Reads data/exp22_signals.npz and data/panel.npz; writes data/exp22_ic.csv, exp22_ic_summary.csv,
exp22_corr_existing.csv, exp22_corr_signals.csv, exp22_bh_ic.csv. The batch BH q on IC is computed over
the 10 OSAP signals only (the 2 extras are not family members).
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import false_discovery_control, norm

PERIODS = (("full", "2006-01", "2026-12"), ("2006-2012", "2006-01", "2012-12"), ("2013-2020", "2013-01", "2020-12"),
           ("2021-2023", "2021-01", "2023-12"), ("2024-2026", "2024-01", "2026-12"))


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


def rank_corr(a: np.ndarray, b: np.ndarray) -> float:
    x = pd.Series(a).rank().to_numpy()
    y = pd.Series(b).rank().to_numpy()
    xc, yc = x - x.mean(), y - y.mean()
    den = np.sqrt((xc @ xc) * (yc @ yc))
    return float(xc @ yc / den) if den > 0 else np.nan


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "data"
    panel = np.load(data_dir / "panel.npz", allow_pickle=True)
    sig = np.load(data_dir / "exp22_signals.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    assert np.array_equal(months, sig["months"])
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    values = panel["values"].astype(np.float64)
    factors = [str(f) for f in panel["factors"]]
    M = len(rows)
    names = [k for k in sig.files if k != "months"]

    ic_rows, corr_rows, pair_rows = [], [], []
    prev_top: dict[str, np.ndarray] = {}
    for k in range(M):
        base = universe[k] & np.isfinite(ret[k])
        if base.sum() < 200:
            continue
        for name in names:
            s = sig[name][k].astype(np.float64)
            ok = base & np.isfinite(s) & np.isfinite(cap[k]) & (cap[k] > 0)
            if ok.sum() < 200:
                continue
            ic = rank_corr(s[ok], ret[k, ok])
            idx = np.flatnonzero(ok)
            uniq = np.unique(s[ok])
            if len(uniq) <= 2:                      # binary signal: long leg = the better (higher) group
                top = idx[s[idx] == uniq[-1]]
            else:
                top = idx[np.argsort(s[ok], kind="stable")[-max(1, len(idx) // 10):]]
            pt = prev_top.get(name)
            turn = np.nan
            if pt is not None and len(pt) and len(top):
                turn = 1.0 - len(np.intersect1d(pt, top)) / len(top)
            prev_top[name] = top
            ic_rows.append({"month": months[k], "signal": name, "ic": ic, "turnover": turn, "n": int(ok.sum())})
            for fi, fname in enumerate(factors):
                fv = values[k, :, fi]
                okf = ok & np.isfinite(fv)
                if okf.sum() >= 200:
                    corr_rows.append({"month": months[k], "signal": name, "factor": fname,
                                      "corr": rank_corr(s[okf], fv[okf])})
        for a in range(len(names)):
            for b in range(a + 1, len(names)):
                sa, sb = sig[names[a]][k].astype(np.float64), sig[names[b]][k].astype(np.float64)
                ok = base & np.isfinite(sa) & np.isfinite(sb)
                if ok.sum() >= 200:
                    pair_rows.append({"month": months[k], "a": names[a], "b": names[b],
                                      "corr": rank_corr(sa[ok], sb[ok])})

    D = pd.DataFrame(ic_rows)
    D.to_csv(data_dir / "exp22_ic.csv", index=False)
    out = []
    for name, g in D.groupby("signal", sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            out.append({"signal": name, "period": pname, "months": len(w), "ic_mean": w.ic.mean() * 100,
                        "ic_t": nw_tstat(w.ic.to_numpy()), "ic_pos": (w.ic > 0).mean() * 100,
                        "turnover": w.turnover.mean() * 100})
    S = pd.DataFrame(out)
    S.to_csv(data_dir / "exp22_ic_summary.csv", index=False)

    raw_names = ["DolVol", "Illiquidity", "ShareVol", "std_turn", "VolSD", "zerotrade1M", "zerotrade6M",
                 "zerotrade12M", "VolMkt", "VolumeTrend"]
    full = S[S.period == "full"].set_index("signal").reindex(raw_names).dropna(subset=["ic_t"])
    q = false_discovery_control(2 * norm.sf(np.abs(full.ic_t.to_numpy())))
    pd.DataFrame({"ic_t": full.ic_t, "bh_q_ic": q}).to_csv(data_dir / "exp22_bh_ic.csv")

    C = pd.DataFrame(corr_rows)
    cs = C.groupby(["signal", "factor"])["corr"].mean().unstack() * 100
    cs = cs.reindex(index=names, columns=factors)
    cs.to_csv(data_dir / "exp22_corr_existing.csv")
    P = pd.DataFrame(pair_rows)
    ps = P.groupby(["a", "b"])["corr"].mean().unstack() * 100
    ps = ps.reindex(index=names, columns=names)
    ps = ps.combine_first(ps.T)
    np.fill_diagonal(ps.values, np.nan)
    ps.to_csv(data_dir / "exp22_corr_signals.csv")

    pd.set_option("display.width", 250)
    for pname, _, _ in PERIODS:
        print(f"\n=== {pname}: rank IC (x100, NW t, % positive) and long-leg turnover % ===")
        print(S[S.period == pname].set_index("signal")[["months", "ic_mean", "ic_t", "ic_pos", "turnover"]]
              .round(2).to_string())
    print("\n=== full IC BH q ===")
    print(pd.DataFrame({"ic_t": full.ic_t, "bh_q_ic": q}).round(3).to_string())
    print("\n=== mean monthly rank correlation x100 with existing panel factors (full sample) ===")
    print(cs.round(1).to_string())
    print("\n=== mean monthly rank correlation x100 among signals (full sample) ===")
    print(ps.round(0).to_string())


if __name__ == "__main__":
    main()
