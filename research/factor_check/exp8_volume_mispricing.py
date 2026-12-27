"""Experiment 8 (2026-12-26): volume x overvaluation double sort (Bilibili BV1tHKk6SEhj).

Paper (A-shares): stocks that are overpriced and see a volume surge fall next month (-0.86%/mo),
overpriced + low volume +1.02% (low-minus-high 1.88%, t 4.37); undervalued stocks show no volume
effect. In A-shares (no short selling) the effect is strongest where shorting is hardest.

Proxy: "overvalued" = low production composite score (exp5 `composite`, higher = better);
volume = raw turnover measures from data2/daily_monthly.npz: abn_turn_raw (turn20/turn250),
turn20 (20d mean turnover %), turnvol20 (20d std of turnover). Main measure: abn_turn_raw.

Each month: quintiles of composite (MISP1 = most overvalued = lowest score ... MISP5 = most
undervalued = highest score); within each MISP quintile, volume quintiles V1..V5 (ascending).
Cells equal-weighted, next-month ret_1m_oo. Report cell means, V1-V5 spread with NW t-stat.

Usage: python exp8_volume_mispricing.py [data_dir] [data2_dir]
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

MIN_POOL = 100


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


def composite(values_row: np.ndarray, family_of: np.ndarray, factor_w: np.ndarray, fam_w: dict) -> np.ndarray:
    """Family-equal composite (same as exp5 / production)."""
    n = values_row.shape[0]
    families = np.unique(family_of)
    scores, weights = [], []
    for fam in families:
        cols = np.flatnonzero((family_of == fam) & (factor_w > 0))
        if len(cols) == 0:
            continue
        block = values_row[:, cols]
        w = factor_w[cols]
        fin = np.isfinite(block)
        den = (fin * w).sum(axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            s = np.where(den > 0, np.nansum(block * w, axis=1) / den, np.nan)
        scores.append(s)
        weights.append(fam_w.get(str(fam), 1.0))
    if not scores:
        return np.full(n, np.nan)
    stack = np.vstack(scores)
    weights = np.array(weights, float)
    present = np.isfinite(stack).sum(axis=0)
    wsum = (np.isfinite(stack) * weights[:, None]).sum(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        out = np.where(wsum > 0, np.nansum(stack * weights[:, None], axis=0) / wsum, np.nan)
    return np.where(present >= min(4, len(scores)), out, np.nan)


def qcut_idx(x: np.ndarray, ok: np.ndarray, nq: int = 5) -> np.ndarray:
    """Quintile label 1..nq (1 = lowest) for ok entries; -1 elsewhere."""
    lab = np.full(len(x), -1, dtype=np.int8)
    idx = np.flatnonzero(ok & np.isfinite(x))
    if len(idx) < nq * 10:
        return lab
    order = idx[np.argsort(x[idx], kind="stable")]
    chunks = np.array_split(order, nq)
    for i, c in enumerate(chunks):
        lab[c] = i + 1
    return lab


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "data"
    data2_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent / "data2"
    panel = np.load(data_dir / "panel.npz", allow_pickle=True)
    dm = np.load(data2_dir / "daily_monthly.npz", allow_pickle=True)
    values, universe, ret = panel["values"], panel["universe"], panel["ret_1m_oo"].astype(np.float64)
    factors, families = [str(x) for x in panel["factors"]], [str(x) for x in panel["families"]]
    sessions, rows = panel["sessions"], np.asarray(panel["rows"])
    T = ret.shape[0]
    months = np.array([sessions[r][:7] for r in rows])
    family_of = np.array(families)
    ones = np.ones(len(factors))

    vols = {
        "abn_turn_raw": dm["abn_turn_raw"].astype(np.float64),
        "turn20": dm["turn20"].astype(np.float64),
        "turnvol20": dm["turnvol20"].astype(np.float64),
    }

    recs = []
    cell_ret = {v: np.full((T, 5, 5), np.nan) for v in vols}
    for h in range(T):
        ok = universe[h] & np.isfinite(ret[h])
        if ok.sum() < 200:
            continue
        comp = composite(values[h], family_of, ones, {})
        ok = ok & np.isfinite(comp)
        if ok.sum() < 200:
            continue
        misp = qcut_idx(comp, ok, 5)
        for vname, vol in vols.items():
            for m in range(1, 6):
                sel = ok & (misp == m) & np.isfinite(vol[h])
                vlab = qcut_idx(vol[h], sel, 5)
                for v in range(1, 6):
                    names = np.flatnonzero(vlab == v)
                    if len(names) == 0:
                        continue
                    r = ret[h, names].mean()
                    cell_ret[vname][h, m - 1, v - 1] = r
                    recs.append({"month": months[h], "vol": vname, "misp": m, "volq": v, "ret": r,
                                 "n": len(names)})

    D = pd.DataFrame(recs)
    D.to_csv(data_dir / "exp8_monthly.csv", index=False)

    def period_stats(a, b):
        out = []
        for vname in vols:
            for m in range(1, 6):
                for v in range(1, 6):
                    d = D[(D.vol == vname) & (D.misp == m) & (D.volq == v) & (D.month >= a) & (D.month <= b)]
                    out.append({"vol": vname, "misp": m, "volq": v, "ret": d.ret.mean() * 100,
                                "n_stocks": d.n.mean()})
        return pd.DataFrame(out)

    for label, a, b in (("2017-04..2026-10", "2017-04", "2026-12"),
                        ("2017-04..2020-12", "2017-04", "2020-12"),
                        ("2021-01..2026-10", "2021-01", "2026-12"),
                        ("2006-01..2017-03 (no financial factors)", "2006-01", "2017-03")):
        P = period_stats(a, b)
        print(f"\n=== {label}: next-month EW return (%) ===")
        for vname in vols:
            p = P[P.vol == vname]
            tab = p.pivot(index="misp", columns="volq", values="ret").round(2)
            tab.index = [f"MISP{m} (1=most overvalued)" for m in tab.index]
            print(f"\n-- volume = {vname} --")
            print(tab.to_string())
            # V1 - V5 spread per MISP group
            for m in range(1, 6):
                d = D[(D.vol == vname) & (D.misp == m) & (D.month >= a) & (D.month <= b)]
                piv = d.pivot(index="month", columns="volq", values="ret")
                if 1 in piv and 5 in piv:
                    sp = (piv[1] - piv[5]).dropna()
                    print(f"   MISP{m}: V1-V5 = {sp.mean()*100:+.2f}%/mo  t={nw_tstat(sp.to_numpy()):+.2f}  "
                          f"months={len(sp)}")

    # summary csv: spread series for main measure
    rows_out = []
    for vname in vols:
        for m in range(1, 6):
            d = D[(D.vol == vname) & (D.misp == m)]
            piv = d.pivot(index="month", columns="volq", values="ret")
            if 1 in piv and 5 in piv:
                sp = (piv[1] - piv[5]).dropna()
                for pname, a, b in (("full", "2006-01", "2026-12"), ("2017-04..2020-12", "2017-04", "2020-12"),
                                    ("2021-01..2026-10", "2021-01", "2026-12")):
                    w = sp[(sp.index >= a) & (sp.index <= b)]
                    rows_out.append({"vol": vname, "misp": m, "period": pname, "months": len(w),
                                     "v1_minus_v5": w.mean() * 100, "t": nw_tstat(w.to_numpy()),
                                     "v1": piv.loc[w.index, 1].mean() * 100, "v5": piv.loc[w.index, 5].mean() * 100})
    pd.DataFrame(rows_out).to_csv(data_dir / "exp8_summary.csv", index=False)


if __name__ == "__main__":
    main()
