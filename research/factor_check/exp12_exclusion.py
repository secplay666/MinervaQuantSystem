"""Experiment 12 (2026-12-26): exp8's "overvalued + high volume" rule inside the production top-100.

exp8 found: in the most overvalued quintile of the universe (lowest composite score), the top
volume quintile falls -1.85% (abn_turn_raw) / -2.57% (turn20) / -2.76% (turnvol20) next month while
the low-volume quintile is flat; the effect vanishes in the cheap quintiles.  This script asks what
the rule does inside the production long-only top-100 (exp5 baseline: 27-factor family-equal
composite, top 100, equal weight, monthly).

The literal rule (universe bottom-20% composite AND top-20% volume) almost never fires inside the
top-100, so we test operational variants on the holdings:
  vol5_uni       holding's volume measure is in the universe's top quintile (V5)
  lowhalf_vol5   composite in the bottom half of the 100 AND volume in universe V5
  lowq20_vol5    composite in the bottom 20 of the 100 AND volume in universe V5
  vol_top20_100  volume in the top 20% of the 100 holdings
For each: drop flagged holdings and refill from the next-ranked names (keep 100), or just drop
(equal weight over the rest).  Report hit counts, excess vs baseline (paired t), turnover, MDD.

Usage: python exp12_exclusion.py [data_dir] [data2_dir]
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

TOP_N = 100
COST_PER_TURNOVER = 0.0010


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


def mdd(monthly: np.ndarray) -> float:
    eq = np.cumprod(1 + monthly)
    return float((eq / np.maximum.accumulate(eq) - 1).min())


def uni_quintile(x: np.ndarray, ok: np.ndarray) -> np.ndarray:
    lab = np.full(len(x), -1, dtype=np.int8)
    idx = np.flatnonzero(ok & np.isfinite(x))
    if len(idx) < 50:
        return lab
    order = idx[np.argsort(x[idx], kind="stable")]
    for i, c in enumerate(np.array_split(order, 5)):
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

    variants = []
    for vname in vols:
        for rule in ("vol5_uni", "lowhalf_vol5", "lowq20_vol5", "vol_top20_100"):
            variants.append((vname, rule, "refill"))
            variants.append((vname, rule, "drop"))
    out = {v: [] for v in variants}
    out["baseline"] = []
    prev_hold = {v: set() for v in out}
    flagged_ret = {"flag": [], "rest": []}
    hit_records = []

    for h in range(T):
        ok = universe[h] & np.isfinite(ret[h])
        if ok.sum() < 200:
            continue
        comp = composite(values[h], family_of, ones, {})
        okc = ok & np.isfinite(comp)
        if okc.sum() < 200:
            continue
        r = ret[h]
        bench = r[ok].mean()
        idx = np.flatnonzero(okc)
        order = idx[np.argsort(-comp[idx], kind="stable")]
        top = order[:TOP_N]

        def record(name, names):
            if len(names) < 20:
                return
            rr = r[names].mean()
            hold = set(names.tolist())
            turnover = 1.0 if not prev_hold[name] else 1.0 - len(hold & prev_hold[name]) / len(hold)
            prev_hold[name] = hold
            out[name].append({"month": months[h], "ret": rr, "bench": bench, "excess": rr - bench,
                              "turnover": turnover, "n": len(names)})

        record("baseline", top)

        for vname, vol in vols.items():
            vq = uni_quintile(vol[h], okc)
            comp_rank = np.empty(len(top), int)
            comp_rank[np.argsort(-comp[top], kind="stable")] = np.arange(len(top))  # 0 = best
            for rule in ("vol5_uni", "lowhalf_vol5", "lowq20_vol5", "vol_top20_100"):
                if rule == "vol5_uni":
                    flag = vq[top] == 5
                elif rule == "lowhalf_vol5":
                    flag = (comp_rank >= TOP_N // 2) & (vq[top] == 5)
                elif rule == "lowq20_vol5":
                    flag = (comp_rank >= int(TOP_N * 0.8)) & (vq[top] == 5)
                else:
                    tv = vol[h][top]
                    flag = tv >= np.nanquantile(tv, 0.8)
                kept = top[~flag]
                dropped = top[flag]
                if len(kept) < 20:
                    continue
                # refill from the next-ranked names that are not flagged
                if "refill" == "refill":
                    pool = order[TOP_N:]
                    pool = pool[~flag[pool]] if False else pool
                    if rule == "vol_top20_100":
                        need = TOP_N - len(kept)
                        add = []
                        for s in pool:
                            if len(add) >= need:
                                break
                            if vq[s] == 5 and False:
                                continue
                            add.append(s)
                        fill = kept.tolist() + add
                    else:
                        need = TOP_N - len(kept)
                        add = []
                        for s in pool:
                            if len(add) >= need:
                                break
                            # do not add names that themselves meet the flag condition
                            if rule == "vol5_uni" and vq[s] == 5:
                                continue
                            add.append(s)
                        fill = kept.tolist() + add
                else:
                    fill = kept.tolist()
                record((vname, rule, "refill"), np.array(fill))
                record((vname, rule, "drop"), kept)
                if rule == "vol5_uni":
                    hit_records.append({"month": months[h], "vol": vname, "n_flag": int(flag.sum()),
                                        "n_top": len(top),
                                        "flag_excess": r[dropped].mean() - bench if flag.sum() else np.nan,
                                        "rest_excess": r[kept].mean() - bench})

    H = pd.DataFrame(hit_records)
    H.to_csv(data_dir / "exp12_hits.csv", index=False)
    print("=== flagged holdings inside top-100 (vol5_uni), monthly ===")
    for vname in vols:
        d = H[H.vol == vname]
        print(f"{vname}: months={len(d)} avg flagged={d.n_flag.mean():.1f}/100, "
              f"share of months with >=1 flag {(d.n_flag>0).mean()*100:.0f}%, "
              f"flagged next-month excess {d.flag_excess.mean()*100:+.2f}% (t {nw_tstat(d.flag_excess.dropna().to_numpy()):+.2f}), "
              f"non-flagged {d.rest_excess.mean()*100:+.2f}%")

    base = pd.DataFrame(out["baseline"]).set_index("month")
    print("\n=== baseline (exp5 replication) ===")
    print(f"months={len(base)} ret {base.ret.mean()*100:.2f}% bench {base.bench.mean()*100:.2f}% "
          f"excess {base.excess.mean()*100:.2f}% t {nw_tstat(base.excess.to_numpy()):.2f} "
          f"turnover {base.turnover.mean()*100:.1f}% mdd {mdd(base.ret.to_numpy())*100:.1f}%")

    rows = []
    for vname, rule, mode in variants:
        d = pd.DataFrame(out[(vname, rule, mode)]).set_index("month")
        common = d.index.intersection(base.index)
        if len(common) < 12:
            continue
        diff = d.loc[common, "excess"] - base.loc[common, "excess"]
        for pname, a, b in (("full", "2006-01", "2026-12"), ("2017-04+", "2017-04", "2026-12"),
                            ("2017-04..2020-12", "2017-04", "2020-12"), ("2021-01..2026-10", "2021-01", "2026-12")):
            dd = d[(d.index >= a) & (d.index <= b)]
            bb = base[(base.index >= a) & (base.index <= b)]
            if len(dd) < 12:
                continue
            df = dd.excess - bb.excess.loc[dd.index]
            cost = (dd.turnover - bb.turnover).mean() * COST_PER_TURNOVER
            rows.append({"vol": vname, "rule": rule, "mode": mode, "period": pname, "months": len(dd),
                         "ret": dd.ret.mean() * 100, "excess": dd.excess.mean() * 100,
                         "excess_t": nw_tstat(dd.excess.to_numpy()),
                         "diff_vs_base": df.mean() * 100, "diff_t": nw_tstat(df.to_numpy()),
                         "diff_cost": (df.mean() - cost) * 100,
                         "turnover": dd.turnover.mean() * 100, "mdd": mdd(dd.ret.to_numpy()) * 100,
                         "n": dd.n.mean()})
    S = pd.DataFrame(rows)
    S.to_csv(data_dir / "exp12_summary.csv", index=False)
    pd.set_option("display.width", 260)
    for pname in ("full", "2017-04+", "2017-04..2020-12", "2021-01..2026-10"):
        w = S[S.period == pname].sort_values("diff_vs_base", ascending=False)
        print(f"\n=== {pname}: variants vs baseline (excess %, diff %, paired t) ===")
        print(w[["vol", "rule", "mode", "months", "excess", "excess_t", "diff_vs_base", "diff_t", "diff_cost",
                 "turnover", "mdd", "n"]].round(2).to_string(index=False))


if __name__ == "__main__":
    main()
