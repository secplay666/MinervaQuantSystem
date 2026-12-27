"""Experiment 11 (2026-12-26): state-owned enterprises (SOE) discount (Bilibili BV1wby8YrEgL).

Paper (A-shares 2003-2021): SOEs trade at persistently lower valuations (higher EP/BP); holding
SOEs does NOT earn it back: 5-year average return 38% (SOE) vs 44% (non-SOE), Sharpe 3.2 vs 4.2.
The gap is explained by ~15 fundamentals (industry, profitability, beta, volatility, leverage,
growth, R&D, turnover, age...), not mispricing. Video's takeaway: do not treat low EP/BP of an SOE
as "cheap"; and the 15 characteristics could be used as factors.

SOE classification (data2/controller_cninfo.csv, cninfo actual-controller records, latest record
per stock): SOE if the actual controller (or direct controller) is a government agency / SASAC /
finance bureau / public institution, or a central SOE group (name starts with 中国...公司/集团,
or a short list of central groups: 招商局/华润/中粮/...). Latest record only -> classification is
not point-in-time; subperiods from 2014 are cleaner (most records are dated 2014+).

Tests:
  A  SOE share of the universe over time
  B  valuation gap: cross-sectional z of value/quality factors, SOE mean minus non-SOE mean
  C  monthly EW return spread SOE - non-SOE (full and subperiods), cumulative
  D  long-horizon holding: fixed names held 12/36/60 months (buy-and-hold with delisting dropout)
  E  is "cheap SOE" a value signal? value quintiles (ep_ttm, bp) within SOE vs within non-SOE:
     next-month Q5-Q1 and 12/60-month forward returns of the cheapest quintile vs the group

Usage: python exp11_soe.py [data_dir] [data2_dir]
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

GOV_PAT = (r"国有资产|国资委|国资|财政局|财政厅|财政|人民政府|政府|国务院|财政部|国有资本|国有|国家|中央汇金|"
           r"管理委员会|管理局|体育总局|供销合作|中国科学院|中科院|研究院|大学|事业|机关|铁路总公司|烟草")
CENTRAL_PAT = (r"招商局|华润|中粮|保利|中航|中船|中核|国药|通用技术|国投|国新|诚通|中远海运|中化|中钢|中冶|"
               r"中铁|中交|中建|中煤|中盐|华侨城|南光|中储|中旅|国航|东航|南航|中电|中能|中机|中农|中轻|中艺|"
               r"中林|中汽|中丝|中包|中诚|有研|钢研|机械总院")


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


def classify_soe(path: Path):
    c = pd.read_csv(path, dtype={"证券代码": str})
    c["code"] = c["证券代码"].str.strip()
    c = c[c.code.str.fullmatch(r"\d{6}")].drop_duplicates("code", keep="last")
    a = c["实际控制人名称"].fillna("").astype(str).str.strip()
    d = c["直接控制人名称"].fillna("").astype(str).str.strip()
    known = ~a.isin(["", "无", "未知", "不明确"])
    gov = (a + " " + d).str.contains(GOV_PAT)
    central = a.str.match(r"^中国.*(公司|集团|总社|总公司|研究院|科学院|基金会|研究所)") | \
        (a + " " + d).str.contains(CENTRAL_PAT)
    soe = gov | (central & known)
    return dict(zip(c.code, soe))


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "data"
    data2_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent / "data2"
    panel = np.load(data_dir / "panel.npz", allow_pickle=True)
    values, universe, ret = panel["values"], panel["universe"], panel["ret_1m_oo"].astype(np.float64)
    factors, families = [str(x) for x in panel["factors"]], [str(x) for x in panel["families"]]
    sessions, rows = panel["sessions"], np.asarray(panel["rows"])
    syms = [str(s) for s in panel["symbols"]]
    T, N = ret.shape
    months = np.array([sessions[r][:7] for r in rows])
    fidx = {f: i for i, f in enumerate(factors)}

    soe_map = classify_soe(data2_dir / "controller_cninfo.csv")
    matched = np.array([s in soe_map for s in syms])
    soe = np.array([soe_map.get(s, False) for s in syms])
    print(f"symbols matched to controller file: {matched.sum()}/{N}; SOE: {soe.sum()} ({soe.mean()*100:.1f}% of all)")

    def ok_mask(h):
        return universe[h] & np.isfinite(ret[h]) & matched

    # ---- A: SOE share by year
    share = []
    for h in range(T):
        ok = ok_mask(h)
        if ok.sum() < 200:
            continue
        share.append({"month": months[h], "soe_share": soe[ok].mean() * 100, "n_soe": int((ok & soe).sum()),
                      "n": int(ok.sum()), "unmatched_share": (universe[h] & np.isfinite(ret[h]) & ~matched).sum() /
                      max(universe[h].sum(), 1) * 100})
    SH = pd.DataFrame(share)
    SH["year"] = SH.month.str[:4]
    print("\n=== A: SOE share of universe by year (%) ===")
    print(SH.groupby("year")[["soe_share", "n_soe", "n"]].mean().round(1).T.to_string())
    print("unmatched (no controller record) share of universe, by year (%):")
    print(SH.groupby("year").unmatched_share.mean().round(1).to_dict())

    # ---- B: valuation / characteristic gap (z units)
    print("\n=== B: mean cross-sectional z, SOE minus non-SOE (2017-04+, financial factors present) ===")
    rows_b = []
    for f in ["ep_ttm", "bp", "sp_ttm", "cfp_ttm", "dy_ttm", "roe_ttm", "ln_float_mcap", "turn_20", "ivol_60"]:
        i = fidx[f]
        diffs = []
        for h in range(T):
            if months[h] < "2017-04":
                continue
            ok = ok_mask(h) & np.isfinite(values[h, :, i])
            if ok.sum() < 200:
                continue
            diffs.append(values[h, ok & soe, i].mean() - values[h, ok & ~soe, i].mean())
        diffs = np.array(diffs)
        rows_b.append({"factor": f, "soe_minus_non": diffs.mean(), "t": nw_tstat(diffs), "months": len(diffs),
                       "soe_positive_share": (diffs > 0).mean() * 100})
    print(pd.DataFrame(rows_b).round(3).to_string(index=False))

    # ---- C: monthly return spread
    recs = []
    for h in range(T):
        ok = ok_mask(h)
        if ok.sum() < 200:
            continue
        rs, rn = ret[h, ok & soe].mean(), ret[h, ok & ~soe].mean()
        recs.append({"month": months[h], "soe": rs, "non": rn, "diff": rs - rn,
                     "n_soe": int((ok & soe).sum()), "n_non": int((ok & ~soe).sum())})
    C = pd.DataFrame(recs)
    C.to_csv(data_dir / "exp11_monthly.csv", index=False)
    print("\n=== C: monthly EW return, SOE vs non-SOE (%) ===")
    for pname, a, b in (("full 2006-2026", "2006-01", "2026-12"), ("2006-2013", "2006-01", "2013-12"),
                        ("2014-2019", "2014-01", "2019-12"), ("2020-2026", "2020-01", "2026-12"),
                        ("2017-04..2026-10", "2017-04", "2026-12")):
        w = C[(C.month >= a) & (C.month <= b)]
        print(f"  {pname}: months={len(w)} SOE {w.soe.mean()*100:.2f}%  non-SOE {w.non.mean()*100:.2f}%  "
              f"diff {w['diff'].mean()*100:+.2f}%/mo  t={nw_tstat(w['diff'].to_numpy()):+.2f}  "
              f"cum SOE {(np.prod(1+w.soe)-1)*100:+.0f}% non {(np.prod(1+w.non)-1)*100:+.0f}%")

    # ---- D: long-horizon holding (fixed names at h, buy-and-hold with dropout)
    def fwd(mask_h: np.ndarray, h: int, L: int) -> float:
        if h + L > T:
            return np.nan
        eq = 1.0
        for t in range(h, h + L):
            ok = universe[t] & np.isfinite(ret[t]) & mask_h
            if ok.sum() == 0:
                return np.nan
            eq *= 1.0 + ret[t, ok].mean()
        return eq - 1.0

    print("\n=== D: average total return of holding SOE vs non-SOE for 1/3/5 years (fixed names) ===")
    rows_d = []
    for L, lab in ((12, "1y"), (36, "3y"), (60, "5y")):
        for start in ("2006-01", "2014-01"):
            d_soe, d_non, diffs = [], [], []
            for h in range(T):
                if months[h] < start:
                    continue
                ok = ok_mask(h)
                if ok.sum() < 200:
                    continue
                a_ = fwd(ok & soe, h, L)
                b_ = fwd(ok & ~soe, h, L)
                if np.isfinite(a_) and np.isfinite(b_):
                    d_soe.append(a_); d_non.append(b_); diffs.append(a_ - b_)
            rows_d.append({"hold": lab, "start_from": start, "windows": len(diffs),
                           "soe": np.mean(d_soe) * 100, "non_soe": np.mean(d_non) * 100,
                           "diff": np.mean(diffs) * 100, "diff_t_overlap": nw_tstat(np.array(diffs)),
                           "soe_win_share": np.mean(np.array(diffs) > 0) * 100})
    print(pd.DataFrame(rows_d).round(1).to_string(index=False))

    # ---- E: value inside SOE vs non-SOE (2017-04+)
    print("\n=== E: value quintiles within SOE vs within non-SOE (2017-04+) ===")
    rows_e = []
    for f in ("ep_ttm", "bp"):
        i = fidx[f]
        for gname, gmask in (("SOE", soe), ("non-SOE", ~soe)):
            ls_next, q5_next, q1_next, q5_12m, q5_60m, grp_12m, grp_60m, q5_60_vs_grp = [], [], [], [], [], [], [], []
            q5_nexts = []
            for h in range(T):
                if months[h] < "2017-04":
                    continue
                ok = ok_mask(h) & gmask & np.isfinite(values[h, :, i])
                if ok.sum() < 50:
                    continue
                idx = np.flatnonzero(ok)
                x = values[h, idx, i]
                order = idx[np.argsort(x, kind="stable")]
                chunks = np.array_split(order, 5)
                q1, q5 = chunks[0], chunks[-1]
                ls_next.append(ret[h, q5].mean() - ret[h, q1].mean())
                q5_nexts.append(ret[h, q5].mean())
                q5_12m.append(fwd(np.isin(np.arange(N), q5), h, 12))
                q5_60m.append(fwd(np.isin(np.arange(N), q5), h, 60))
                grp_12m.append(fwd(ok, h, 12))
                grp_60m.append(fwd(ok, h, 60))
            ls_next = np.array(ls_next)
            rows_e.append({
                "factor": f, "group": gname, "months": len(ls_next),
                "q5_minus_q1_next1m": ls_next.mean() * 100, "t": nw_tstat(ls_next),
                "q5_next1m": np.mean(q5_nexts) * 100,
                "q5_12m": np.nanmean(q5_12m) * 100, "group_12m": np.nanmean(grp_12m) * 100,
                "q5_60m": np.nanmean(q5_60m) * 100, "group_60m": np.nanmean(grp_60m) * 100,
                "q5_minus_grp_60m": (np.nanmean(q5_60m) - np.nanmean(grp_60m)) * 100,
                "q5_win_share_1m": (ls_next > 0).mean() * 100,
            })
    E = pd.DataFrame(rows_e)
    E.to_csv(data_dir / "exp11_value_within.csv", index=False)
    print(E.round(1).to_string(index=False))

    pd.DataFrame(rows_b).to_csv(data_dir / "exp11_valuation_gap.csv", index=False)
    pd.DataFrame(rows_d).to_csv(data_dir / "exp11_longhold.csv", index=False)


if __name__ == "__main__":
    main()
