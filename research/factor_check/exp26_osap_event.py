"""Experiment 26 (2026-12-29): the OSAP Event cluster (Cat.Data = Event, 8 predictors).

Data (all local, none in git):
  data5/em_dividends.csv      Eastmoney RPT_SHAREBONUS_DET 2003-2026 (fetch_em_dividends.py), merged with the
                              server's dividends table (data4/dividends.csv) where the vendor file lacks a row
  data5/company_profile.csv   Eastmoney RPT_F10_BASIC_ORGINFO founding dates (fetch_company_profile.py)
  data4/instruments.csv       listing / delisting dates, board
  data4/share_capital.csv     share-capital change reasons (the 新三板上市 marker)
  data4/fin_income_ext_q.csv  annual research_expense, point-in-time by notice_date
  data/panel.npz              pool universe, float cap, ret_1m_oo; data3/daily_close.npz is not needed here

Signals (name -> OSAP Sign, kind), all as of month-end t, earning the return of t+1:
  DivInit      +1 bin   1 if a cash dividend was initiated in the last 6 months (paid in month m0, nothing in
                        the 24 months before m0), 0 for every other stock
  DivOmit      -1 bin   1 if a consistent payer missed a payment in the last 2 months: the payer type is taken
                        from the payment history up to the last payment (quarterly: >= 4 payments in 18 months,
                        every gap <= 4; semi-annual: >= 3 in 18 months, gaps <= 7; annual: >= 2 in 24 months,
                        gaps 11-13), and the omission is the first month in which the interval has passed
                        without a payment (t - last payment == 3 / 6 / 12 months)
  DivSeason    +1 bin   1 in the month before an expected payment, by payer type inferred from the payment
                        history (quarterly: paid 2, 5, 8 or 11 months ago; semi-annual: 5 or 11; annual: 11;
                        and nothing paid this month); 0 for the other recognised payers that paid in the last
                        12 months; missing for every other stock. SignalDoc keys this off the third digit of
                        CRSP distcd, which A-shares do not have; the lag pattern is the part that can be
                        reproduced. A-shares pay once a year, so the signal is live only in the month before
                        the annual dividend season
  ExchSwitch   -1 bin   PROXY: 1 if the stock's current-board listing date is within the last 12 months and
                        the company was quoted on the NEEQ before it (新三板上市 in share_capital, change_date
                        earlier than list_date). A-shares have no AMEX / NASDAQ -> NYSE switch. For Beijing
                        Stock Exchange names this is the literal analogue (NEEQ -> BSE), but the pool has no
                        BSE name at all, so ExchSwitch is identically zero there; for the other boards it is
                        "an IPO with a NEEQ history", which is why ExchSwitch_main (without BSE) is a check
  IndIPO       -1 bin   1 if the stock listed 6-36 months ago, 0 otherwise
  RDIPO        -1 bin   1 if research_expense == 0 (disclosed) and IndIPO == 1, 0 otherwise; missing when the
                        annual report does not disclose research_expense (the field only exists from FY2017)
  AgeIPO       +1 cont  current year - founding year, only where IndIPO == 1 (OSAP: quintiles)
Checks (not OSAP family members, not counted in any BH):
  DivOmit_grace (omission only when a full quarter has passed: t - last payment == interval + 3),
  DivOmit_ann (literal timing, but suppressed when a cash plan has already been announced and not yet paid),
  RDIPO_nan0 (missing research_expense treated as zero), IndIPO_3 (3-36 months instead of 6-36; identical to
  IndIPO in the pool, which has no name younger than 12 months), ExchSwitch_main (ExchSwitch without the
  Beijing Stock Exchange, whose listings are the standard NEEQ route rather than a move up to a bigger board;
  BSE names leave both groups), DivSeason_wide (one month of tolerance either side on the payment lag),
  DivInit_2y (initiation only when the company was listed for the whole 24-month window)

Not built: Spinoff. It needs a spin-off event list (CRSP acquisition file); the server has none, the
announcement file only holds financial-report notices, and Eastmoney's concept boards are neither dated nor
reachable from here.

Universe. Main results use the panel pool, as in every batch so far. But the pool needs 250 listing
sessions, so it contains no name in its first 12 months after listing: the four listing-related signals
(IndIPO, RDIPO, AgeIPO, ExchSwitch) are therefore also evaluated on "listed" = every listed A-share with a
float cap and a next-month return (boards incl. BSE). In the pool ExchSwitch is identically zero.

Evaluation: ret_1m_oo, long-short top minus bottom (all_ew, all_vw, ex20_ew, large_ew), long-only excess vs
the same universe, Newey-West t (3 lags), periods full / 2006-2012 / 2013-2020 / 2021-2023 / 2024-2026,
batch BH over the counted family (pool, >= 50 evaluated months of which >= 12 before 2021).

Usage: python exp26_osap_event.py
"""
from __future__ import annotations

import json
import re
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import false_discovery_control, norm

HERE = Path(__file__).resolve().parent
MIN_POOL = 200
MIN_POOL_LOOSE = 40
MIN_GROUP = 15
MIN_MONTHS_BH = 50
MIN_MONTHS_PRE2021 = 12
VARIANTS = ("all_ew", "all_vw", "ex20_ew", "large_ew")
PERIODS = (("full", "2006-01", "2026-12"), ("2006-2012", "2006-01", "2012-12"),
           ("2013-2020", "2013-01", "2020-12"), ("2021-2023", "2021-01", "2023-12"),
           ("2024-2026", "2024-01", "2026-12"))
FAMILY = ["DivInit", "DivOmit", "DivSeason", "ExchSwitch", "IndIPO", "RDIPO", "AgeIPO"]
CHECKS = ["DivOmit_grace", "DivOmit_ann", "RDIPO_nan0", "IndIPO_3", "ExchSwitch_main", "DivSeason_wide",
          "DivInit_2y"]
SIGN = {"DivInit": 1, "DivOmit": -1, "DivSeason": 1, "ExchSwitch": -1, "IndIPO": -1, "RDIPO": -1,
        "AgeIPO": 1, "DivOmit_grace": -1, "DivOmit_ann": -1, "RDIPO_nan0": -1, "IndIPO_3": -1,
        "ExchSwitch_main": -1, "DivSeason_wide": 1, "DivInit_2y": 1}
BINARY = {"DivInit", "DivOmit", "DivSeason", "ExchSwitch", "IndIPO", "RDIPO", "DivOmit_grace",
          "DivOmit_ann", "RDIPO_nan0", "IndIPO_3", "ExchSwitch_main", "DivSeason_wide", "DivInit_2y"}
LOOSE = BINARY | {"AgeIPO"}            # signals whose sample is restricted by construction
IPO_SIGNALS = {"IndIPO", "RDIPO", "AgeIPO", "ExchSwitch", "RDIPO_nan0", "IndIPO_3", "ExchSwitch_main"}
QUANTILE = {"AgeIPO": 0.2}             # OSAP LS Quantile; everything else is deciles (0.1)
NOT_BUILT = {"Spinoff": "needs a spin-off event list (CRSP acquisition file); no A-share source available"}
GRID_START = "2003-01"
PAID = {"实施分配", "股东大会决议通过", "董事会决议通过"}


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


def load_dividends(spos: dict[str, int], gpos: dict[str, int]) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Cash dividends actually paid (ex-date in a grid month) and announced cash plans not yet paid."""
    em = pd.read_csv(HERE / "data5" / "em_dividends.csv", dtype={"symbol": str})
    sv = pd.read_csv(HERE / "data4" / "dividends.csv", dtype={"symbol": str})
    for d in (em, sv):
        d["symbol"] = d.symbol.str.zfill(6)
    em["plan_profile"] = em.plan_profile.fillna("")
    sv["plan_profile"] = ""
    sv["progress"] = "实施分配"
    sv["plan_notice_date"] = pd.NaT
    cols = ["symbol", "report_date", "plan_notice_date", "ex_date", "cash_per_10", "progress", "plan_profile"]
    for c in ("report_date", "plan_notice_date", "ex_date"):
        em[c] = pd.to_datetime(em[c], errors="coerce")
        sv[c] = pd.to_datetime(sv[c], errors="coerce")
    key = ["symbol", "report_date", "ex_date"]
    have = set(map(tuple, em[key].astype(str).to_numpy()))
    sv_only = sv[~pd.Series(list(map(tuple, sv[key].astype(str).to_numpy())), index=sv.index).isin(have)]
    both = em.merge(sv[key + ["cash_per_10"]], on=key, how="inner", suffixes=("", "_sv"))
    diff = int((both.cash_per_10.fillna(-1) - both.cash_per_10_sv.fillna(-1)).abs().gt(0.001).sum())
    facts = {"em_rows": int(len(em)), "em_symbols": int(em.symbol.nunique()),
             "em_ex_min": str(em.ex_date.min().date()), "em_ex_max": str(em.ex_date.max().date()),
             "server_rows": int(len(sv)), "matched_rows": int(len(both)), "cash_diff_rows": diff,
             "server_only_rows": int(len(sv_only)), "em_only_rows": int(len(em) - len(both))}
    allr = pd.concat([em[cols], sv_only[cols]], ignore_index=True)
    cash = pd.to_numeric(allr.cash_per_10, errors="coerce")
    miss = cash.isna() & allr.plan_profile.str.contains("派")
    cash.loc[miss] = allr.loc[miss, "plan_profile"].str.extract(r"派([\d.]+)元")[0].astype(float)
    allr["cash"] = cash
    allr["j"] = allr.symbol.map(spos)
    allr["gi"] = allr.ex_date.dt.strftime("%Y-%m").map(gpos)
    allr["pi"] = allr.plan_notice_date.dt.strftime("%Y-%m").map(gpos)
    paid = allr[(allr.cash > 0) & allr.ex_date.notna() & allr.j.notna() & allr.gi.notna()].copy()
    paid["gi"] = paid.gi.astype(int)
    paid["j"] = paid.j.astype(int)
    plans = allr[(allr.cash > 0) & allr.plan_notice_date.notna() & allr.j.notna()
                 & allr.progress.isin(PAID) & allr.pi.notna()].copy()
    plans["pi"] = plans.pi.astype(int)
    plans["j"] = plans.j.astype(int)
    facts["cash_rows"] = int(len(paid))
    facts["cash_symbols"] = int(paid.symbol.nunique())
    facts["parsed_cash_rows"] = int(miss.sum())
    facts["plans_rows"] = int(len(plans))
    return paid, plans, facts


def listed_universe(me: pd.DatetimeIndex, symbols: np.ndarray, cap: np.ndarray,
                    ret: np.ndarray) -> tuple[np.ndarray, pd.DataFrame]:
    """Every listed A-share with a float cap and a next-month return at each month end (all boards, incl.
    BSE), plus the instrument table reindexed to the panel symbols."""
    inst = pd.read_csv(HERE / "data4" / "instruments.csv", dtype={"symbol": str})
    inst["list_date"] = pd.to_datetime(inst.list_date)
    inst["delist_date"] = pd.to_datetime(inst.delist_date)
    inst = inst.set_index("symbol").reindex(symbols)
    me_ns = me.astype("int64").to_numpy()
    ldv, dlv = inst.list_date.astype("int64").to_numpy(), inst.delist_date.astype("int64").to_numpy()
    is_listed = ((inst.list_date.isna().to_numpy()[None, :] | (me_ns[:, None] >= ldv[None, :]))
                 & (inst.delist_date.isna().to_numpy()[None, :] | (me_ns[:, None] <= dlv[None, :])))
    return is_listed & np.isfinite(cap) & (cap > 0) & np.isfinite(ret), inst


def evaluate(sig: dict[str, np.ndarray], univs: dict[str, np.ndarray], ret: np.ndarray, cap: np.ndarray,
             months: np.ndarray, order: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    recs, dec_rows, deg_rows = [], [], []
    M = len(months)
    for k in range(M):
        for ukey, U in univs.items():
            base = U[k] & np.isfinite(ret[k])
            if base.sum() < MIN_POOL:
                continue
            capk = cap[k]
            for name in order:
                if ukey == "listed" and name not in IPO_SIGNALS:
                    continue
                s = sig[name][k]
                ok = base & np.isfinite(s) & np.isfinite(capk) & (capk > 0)
                if ok.sum() < (MIN_POOL_LOOSE if name in LOOSE else MIN_POOL):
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
                    if name in BINARY or len(uniq) <= 2:
                        if len(uniq) < 2:
                            continue
                        top, bot = sel[vs == uniq[-1]], sel[vs == uniq[0]]
                        if len(top) < MIN_GROUP or len(bot) < MIN_GROUP:
                            continue
                        recs.append({"month": months[k], "signal": name, "universe": ukey, "variant": variant,
                                     "split": "group", "n": len(sel), "n_top": len(top), "n_bot": len(bot),
                                     "long": wmean(top), "short": wmean(bot), "ls": wmean(top) - wmean(bot),
                                     "bench": wmean(sel), "long_excess": wmean(top) - wmean(sel)})
                        continue
                    q = QUANTILE.get(name, 0.10)
                    nq = int(round(1.0 / q))
                    o = sel[np.argsort(vs, kind="stable")]
                    chunks = np.array_split(o, nq)
                    if variant == "all_ew":
                        for d, ch in enumerate(chunks):
                            dec_rows.append({"month": months[k], "signal": name, "universe": ukey,
                                             "decile": d + 1, "ret": float(r[ch].mean())})
                    lo, hi = np.quantile(vs, [q, 1.0 - q])
                    if lo == hi:
                        deg_rows.append({"month": months[k], "signal": name, "universe": ukey,
                                         "variant": variant, "n": len(sel), "breakpoint": float(lo),
                                         "share_at_breakpoint": float(np.mean(vs == lo))})
                    for split, top, bot in (("break", sel[vs >= hi], sel[vs <= lo]),
                                            ("count", chunks[-1], chunks[0])):
                        if split == "break" and lo == hi:
                            continue
                        if len(top) < MIN_GROUP or len(bot) < MIN_GROUP:
                            continue
                        recs.append({"month": months[k], "signal": name, "universe": ukey, "variant": variant,
                                     "split": split, "n": len(sel), "n_top": len(top), "n_bot": len(bot),
                                     "long": wmean(top), "short": wmean(bot), "ls": wmean(top) - wmean(bot),
                                     "bench": wmean(sel), "long_excess": wmean(top) - wmean(sel)})
    D = pd.DataFrame(recs)
    D.attrs["degenerate"] = pd.DataFrame(deg_rows)
    return D, pd.DataFrame(dec_rows)


def main() -> None:
    t0 = time.time()

    def lap(msg: str) -> None:
        print(f"[{time.time() - t0:5.1f}s] {msg}", flush=True)

    data = HERE / "data"
    panel = np.load(data / "panel.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    symbols = np.array([str(s) for s in panel["symbols"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    me = pd.to_datetime([str(s) for s in sessions[rows]])
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    M, N = universe.shape
    spos = {s: j for j, s in enumerate(symbols)}
    mev = me.to_numpy()
    facts: dict = {"panel_months": int(M), "panel_first": str(months[0]), "panel_last": str(months[-1])}

    # -- listing dates ----------------------------------------------------------------------------------------
    listed_u, inst = listed_universe(me, symbols, cap, ret)
    ld = inst.list_date
    ld_na = ld.isna().to_numpy()
    ldv = ld.astype("int64").to_numpy()
    m_since = ((me.year.to_numpy()[:, None] - ld.dt.year.to_numpy()[None, :]) * 12
               + (me.month.to_numpy()[:, None] - ld.dt.month.to_numpy()[None, :]))
    m_since = np.where(ld_na[None, :], np.nan, m_since)
    pool_age = m_since[universe]
    facts["pool_listed_months"] = int(universe.sum())
    facts["pool_min_months_since_listing"] = int(np.nanmin(pool_age))
    facts["pool_share_first_12m"] = float(np.mean(pool_age < 12))
    facts["listed_months"] = int(listed_u.sum())
    facts["listed_median_names"] = int(np.median(listed_u.sum(axis=1)))

    # -- dividends --------------------------------------------------------------------------------------------
    grid = [str(p) for p in pd.period_range(GRID_START, "2026-12", freq="M")]
    G = len(grid)
    gpos = {m: i for i, m in enumerate(grid)}
    off = gpos[months[0]]
    assert 0 < off and np.array_equal(np.array(grid[off:off + M]), months), "grid and panel months differ"
    paid, plans, dfacts = load_dividends(spos, gpos)
    facts.update(dfacts)
    P = np.zeros((G, N), dtype=bool)
    P[paid.gi.to_numpy(), paid.j.to_numpy()] = True
    cs = np.concatenate([np.zeros((1, N), dtype=np.int64), np.cumsum(P, axis=0, dtype=np.int64)])

    def to_panel(a: np.ndarray) -> np.ndarray:
        return a[off:off + M].copy()

    # DivInit: a payment in month m0 with none in the 24 months before it
    prev24 = np.full((G, N), -1, dtype=np.int64)
    prev24[24:] = cs[24:G] - cs[:G - 24]          # payments in months m-24 .. m-1
    init = P & (prev24 == 0)
    # the file's first payment month is 2003-08, so the 24-month window is complete only from 2005-08 on;
    # an earlier "first payment in the file" is not an initiation
    clean_from = int(next(i for i, m in enumerate(grid) if P[i].any())) + 24
    facts["init_events_left_truncated"] = int(init[:clean_from].sum())
    facts["init_clean_from"] = grid[clean_from]
    init[:clean_from] = False
    # check: the company must have been listed for the whole 24-month window, otherwise "no dividend in the
    # last 24 months" only says the stock is new
    g_year = np.array([int(m[:4]) for m in grid])
    g_month = np.array([int(m[5:7]) for m in grid])
    m_since_g = ((g_year[:, None] - ld.dt.year.to_numpy()[None, :]) * 12
                 + (g_month[:, None] - ld.dt.month.to_numpy()[None, :]))
    init_2y = init & np.where(ld_na[None, :], False, m_since_g >= 24)
    facts["init_events_listed_2y"] = int(init_2y.sum())
    ci = np.concatenate([np.zeros((1, N), dtype=np.int64), np.cumsum(init, axis=0, dtype=np.int64)])
    s6 = np.zeros((G, N), dtype=np.int64)
    s6[5:] = ci[6:] - ci[:G - 5]
    divinit_g = (s6 > 0).astype(np.float64)
    c2 = np.concatenate([np.zeros((1, N), dtype=np.int64), np.cumsum(init_2y, axis=0, dtype=np.int64)])
    s6_2y = np.zeros((G, N), dtype=np.int64)
    s6_2y[5:] = c2[6:] - c2[:G - 5]
    divinit_2y_g = (s6_2y > 0).astype(np.float64)
    facts["init_events"] = int(init.sum())
    facts["init_events_pre2016"] = int(init[:off].sum())
    facts["init_events_by_year"] = {str(y): int(init[g_year == y].sum()) for y in sorted(set(g_year)) if y >= 2004}
    facts["payments_by_year"] = {str(y): int(P[g_year == y].sum()) for y in sorted(set(g_year)) if y >= 2004}
    init_p = ((to_panel(divinit_g) > 0) & universe).sum(axis=1)
    facts["divinit_pool_median"] = int(np.median(init_p))
    facts["divinit_pool_months_with_event"] = int((init_p > 0).sum())

    # payer type and omissions
    omit = np.zeros((G, N), dtype=bool)
    omit_g = np.zeros((G, N), dtype=bool)
    code = np.full((G, N), np.nan)
    types = {3: 0, 6: 0, 12: 0}
    for j, g in paid.groupby("j", sort=False):
        p = np.sort(g.gi.to_numpy())
        for i, m in enumerate(p):
            nxt = int(p[i + 1]) if i + 1 < len(p) else G
            w = p[(p >= m - 17) & (p <= m)]
            gaps = np.diff(w)
            E = 0
            if len(w) >= 4 and gaps.max() <= 4:
                E = 3
            elif len(w) >= 3 and gaps.max() <= 7:
                E = 6
            else:
                w2 = p[(p >= m - 23) & (p <= m)]
                g2 = np.diff(w2)
                if len(w2) >= 2 and g2.min() >= 11 and g2.max() <= 13:
                    E = 12
            if E == 0:
                continue
            types[E] += 1
            code[m:nxt, j] = {3: 2.0, 6: 1.0, 12: 0.0}[E]
            if m + E < nxt:
                omit[m + E, j] = True
            if m + E + 3 < nxt:
                omit_g[m + E + 3, j] = True
    facts["payer_stretches_quarterly"] = types[3]
    facts["payer_stretches_semiannual"] = types[6]
    facts["payer_stretches_annual"] = types[12]
    facts["omit_events"] = int(omit.sum())
    facts["omit_events_grace"] = int(omit_g.sum())

    def last2(a: np.ndarray) -> np.ndarray:
        out = a.copy()
        out[1:] |= a[:-1]
        return out

    # announced cash plans pending at a month end (for the DivOmit_ann check)
    pend = np.zeros((G, N), dtype=bool)
    for j, pi, gi in zip(plans.j.to_numpy(), plans.pi.to_numpy(), plans.gi.to_numpy()):
        end = int(gi) if np.isfinite(gi) else min(int(pi) + 12, G)
        if end > pi:
            pend[int(pi):end, int(j)] = True
    omit_ann = omit & ~pend
    facts["omit_events_ann"] = int(omit_ann.sum())
    facts["omit_suppressed_by_announcement"] = int((omit & pend).sum())
    divomit_g = last2(omit).astype(np.float64)
    divomit_grace_g = last2(omit_g).astype(np.float64)
    divomit_ann_g = last2(omit_ann).astype(np.float64)

    # DivSeason
    base = np.zeros((G, N), dtype=bool)
    base[11:] = (cs[12:] - cs[:G - 11]) > 0

    def ago(a: np.ndarray, k: int) -> np.ndarray:
        out = np.zeros_like(a)
        out[k:] = a[:G - k]
        return out

    lag = {k: ago(P, k) for k in range(2, 13)}
    none_now = ~P                                       # a stock that paid this month is not due next month
    one_q = (code == 2.0) & none_now & (lag[2] | lag[5] | lag[8] | lag[11])
    one_s = (code == 1.0) & none_now & (lag[5] | lag[11])
    one_a = (code == 0.0) & none_now & lag[11]
    one = one_q | one_s | one_a
    payer = np.isin(code, [0.0, 1.0, 2.0])
    zero = base & payer
    divseason_g = np.where(one, 1.0, np.where(zero, 0.0, np.nan))
    facts["divseason_one_by_type"] = {"quarterly": int(one_q.sum()), "semiannual": int(one_s.sum()),
                                      "annual": int(one_a.sum())}
    facts["divseason_one_with_payment_this_month"] = int(((one_q | one_s | one_a) & P).sum())
    # check: the same idea with one month of tolerance on either side (A-share payment dates drift)
    any_lag = lambda ks: np.logical_or.reduce([lag[k] for k in ks])
    wide = ((code == 2.0) & none_now & any_lag((2, 3, 5, 6, 8, 9, 11, 12))
            | (code == 1.0) & none_now & any_lag((4, 5, 6, 10, 11, 12))
            | (code == 0.0) & none_now & any_lag((10, 11, 12)))
    divseason_wide_g = np.where(wide, 1.0, np.where(zero, 0.0, np.nan))
    facts["divseason_wide_one_stock_months"] = int(wide.sum())
    facts["divseason_one_stock_months"] = int(one.sum())
    ds_p = (to_panel(divseason_g) == 1) & universe
    facts["divseason_one_in_pool_median"] = int(np.median(ds_p.sum(axis=1)))
    facts["divseason_covered_in_pool_median"] = int(np.median((np.isfinite(to_panel(divseason_g)) & universe)
                                                             .sum(axis=1)))

    # -- listing-related --------------------------------------------------------------------------------------
    indipo = np.where(np.isfinite(m_since), ((m_since >= 6) & (m_since <= 36)).astype(np.float64), 0.0)
    indipo3 = np.where(np.isfinite(m_since), ((m_since >= 3) & (m_since <= 36)).astype(np.float64), 0.0)
    facts["indipo_pool_median"] = int(np.median(((indipo == 1) & universe).sum(axis=1)))
    facts["indipo_listed_median"] = int(np.median(((indipo == 1) & listed_u).sum(axis=1)))

    inc = pd.read_csv(HERE / "data4" / "fin_income_ext_q.csv", dtype={"symbol": str},
                      usecols=["symbol", "report_date", "report_type", "company_type", "notice_date",
                               "research_expense"])
    inc = inc[(inc.report_type == "年报") & (inc.company_type == "G")].copy()
    inc["avail"] = pd.to_datetime(inc.notice_date, errors="coerce")
    inc = inc[inc.avail.notna() & inc.symbol.isin(spos)]
    inc["j"] = inc.symbol.map(spos).astype(int)
    inc = inc.sort_values(["j", "avail"]).drop_duplicates(["j", "report_date"], keep="first")
    xrd = np.full((M, N), np.nan)
    for j, g in inc.groupby("j", sort=False):
        a, v = g.avail.to_numpy(), g.research_expense.to_numpy(float)
        idx = np.searchsorted(a, mev, side="right") - 1
        ok = idx >= 0
        xrd[ok, int(j)] = v[idx[ok]]
    fin = np.isfinite(xrd) & universe
    m_year = np.array([m[:4] for m in months])
    share_by_year = {str(y): float(fin[m_year == str(y)].sum() / max(int(universe[m_year == str(y)].sum()), 1))
                     for y in range(2006, 2027)}
    facts["xrd_disclosed_share_pool"] = {k: round(v, 3) for k, v in share_by_year.items()}
    facts["xrd_zero_share_of_disclosed"] = float(np.mean(xrd[fin] == 0))
    rdipo = np.where(np.isfinite(xrd), ((xrd == 0) & (indipo == 1)).astype(np.float64), np.nan)
    rdipo_nan0 = ((np.nan_to_num(xrd, nan=0.0) == 0) & (indipo == 1)).astype(np.float64)
    facts["rdipo_one_pool_median"] = int(np.nanmedian(np.nansum(np.where(universe, rdipo == 1, False), axis=1)))

    cp = pd.read_csv(HERE / "data5" / "company_profile.csv", dtype={"symbol": str})
    cp["symbol"] = cp.symbol.str.zfill(6)
    fmap = dict(zip(cp.symbol, pd.to_datetime(cp.found_date, errors="coerce").dt.year))
    found_year = np.array([fmap.get(s, np.nan) for s in symbols])
    facts["found_year_missing"] = int(np.isnan(found_year).sum())
    age = me.year.to_numpy()[:, None] - found_year[None, :]
    ageipo = np.where(indipo == 1, age, np.nan)
    facts["ageipo_negative"] = int(np.nansum(ageipo < 0))
    facts["ageipo_median_pool"] = float(np.nanmedian(ageipo[universe]))

    sc = pd.read_csv(HERE / "data4" / "share_capital.csv", dtype={"symbol": str})
    sc["change_date"] = pd.to_datetime(sc.change_date, errors="coerce")
    nq = sc[sc.change_reason.fillna("").str.contains("新三板上市")][["symbol", "change_date"]]
    nq = nq.merge(inst.reset_index()[["symbol", "list_date"]], on="symbol")
    nq = nq[nq.change_date < nq.list_date]
    has_nq = np.isin(symbols, nq.symbol.unique())
    facts["neeq_then_ashare"] = int(has_nq.sum())
    facts["neeq_bse"] = int((has_nq & (inst.board.to_numpy() == "BSE")).sum())
    exch = ((m_since >= 0) & (m_since < 12) & has_nq[None, :]).astype(np.float64)
    bse = (inst.board.to_numpy() == "BSE")
    exch_main = np.where(bse[None, :], np.nan, exch)     # BSE names drop out of both groups
    facts["exch_pool_stock_months"] = int((exch[universe] == 1).sum())
    facts["listed_bse_stock_months"] = int((listed_u & bse[None, :]).sum())
    facts["exch_listed_bse_stock_months"] = int(((exch == 1) & listed_u & bse[None, :]).sum())
    facts["exch_listed_main_median"] = int(np.median(((exch_main == 1) & listed_u).sum(axis=1)))
    facts["exch_listed_median"] = int(np.median(((exch == 1) & listed_u).sum(axis=1)))

    raw = {"DivInit": to_panel(divinit_g), "DivOmit": to_panel(divomit_g),
           "DivSeason": to_panel(divseason_g), "ExchSwitch": exch, "IndIPO": indipo, "RDIPO": rdipo,
           "AgeIPO": ageipo, "DivOmit_grace": to_panel(divomit_grace_g),
           "DivOmit_ann": to_panel(divomit_ann_g), "RDIPO_nan0": rdipo_nan0, "IndIPO_3": indipo3,
           "ExchSwitch_main": exch_main, "DivSeason_wide": to_panel(divseason_wide_g),
           "DivInit_2y": to_panel(divinit_2y_g)}
    sig = {k: (v * SIGN[k]).astype(np.float32) for k, v in raw.items()}
    np.savez_compressed(data / "exp26_signals.npz", months=months, xrd=xrd.astype(np.float32),
                        found_year=found_year, m_since=m_since.astype(np.float32), **sig)
    order = FAMILY + CHECKS
    cov = {}
    for name in order:
        for ukey, U in (("pool", universe), ("listed", listed_u)):
            if ukey == "listed" and name not in IPO_SIGNALS:
                continue
            f = np.isfinite(sig[name]) & U
            per = f.sum(axis=1)
            if per.max() == 0:
                cov[f"{name}|{ukey}"] = "0 / 0 / -"
                continue
            cov[f"{name}|{ukey}"] = (f"{int(f.sum())} / {int(np.median(per[per > 0]))} / "
                                     f"{months[int(np.argmax(per > 0))]}")
    print("coverage (stock-months / median names per month / first month):")
    for k, v in cov.items():
        print(f"  {k:<26} {v}")
    lap("signals built")

    # -- evaluation -------------------------------------------------------------------------------------------
    univs = {"pool": universe, "listed": listed_u}
    D, DEC = evaluate(sig, univs, ret, cap, months, order)
    D.to_csv(data / "exp26_monthly.csv", index=False)
    DEC.to_csv(data / "exp26_deciles.csv", index=False)
    DEG = D.attrs["degenerate"]
    DEG.to_csv(data / "exp26_degenerate.csv", index=False)
    out = []
    for (name, ukey, variant, split), g in D.groupby(["signal", "universe", "variant", "split"], sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            out.append({"signal": name, "universe": ukey, "variant": variant, "split": split, "period": pname,
                        "months": len(w), "first": w.month.iloc[0], "last": w.month.iloc[-1],
                        "n_med": float(w.n.median()), "n_top_med": float(w.n_top.median()),
                        "n_bot_med": float(w.n_bot.median()),
                        "ls_mean": w.ls.mean() * 100, "ls_t": nw_tstat(w.ls.to_numpy()),
                        "ls_pos": (w.ls > 0).mean() * 100,
                        "long_mean": w.long.mean() * 100, "short_mean": w.short.mean() * 100,
                        "bench_mean": w.bench.mean() * 100,
                        "ex_mean": w.long_excess.mean() * 100, "ex_t": nw_tstat(w.long_excess.to_numpy()),
                        "ex_pos": (w.long_excess > 0).mean() * 100})
    S = pd.DataFrame(out)
    S["primary"] = S.signal.map({n: ("group" if n in BINARY else "count") for n in order})
    S.to_csv(data / "exp26_summary.csv", index=False)
    pd.set_option("display.width", 250)
    short = ["months", "first", "last", "n_med", "n_top_med", "n_bot_med", "ls_mean", "ls_t", "ls_pos",
             "long_mean", "short_mean", "ex_mean", "ex_t", "ex_pos"]
    for ukey in ("pool", "listed"):
        for pname, _, _ in PERIODS:
            part = S[(S.universe == ukey) & (S.split == S.primary) & (S.period == pname)
                     & (S.variant == "all_ew")].set_index("signal").reindex(order).dropna(how="all")
            if not len(part):
                continue
            print(f"\n=== {ukey} / {pname} — all_ew, primary split: top - bottom %/mo, NW t; long-only excess ===")
            print(part[short].round(2).to_string())
    for ukey in ("pool", "listed"):
        for variant in VARIANTS[1:]:
            part = S[(S.universe == ukey) & (S.split == S.primary) & (S.period == "full")
                     & (S.variant == variant)].set_index("signal").reindex(order).dropna(how="all")
            if len(part):
                print(f"\n=== {ukey} / full — {variant}: LS (%, t) / long excess (%, t) ===")
                print(part[["months", "n_med", "ls_mean", "ls_t", "ex_mean", "ex_t"]].round(2).to_string())
    alt = S[(S.split != S.primary) & (S.period == "full") & (S.variant == "all_ew")].set_index("signal")
    if len(alt):
        print("\n=== check: the other split (full, all_ew) ===")
        print(alt[["universe", "months", "n_top_med", "n_bot_med", "ls_mean", "ls_t", "ex_mean", "ex_t"]]
              .round(2).to_string())

    # -- batch BH over the counted family (pool) ----------------------------------------------------------------
    full = S[(S.universe == "pool") & (S.split == S.primary) & (S.period == "full")
             & (S.variant == "all_ew")].set_index("signal")
    keep, dropped = [], {}
    for s in FAMILY:
        if s not in full.index:
            dropped[s] = "no evaluated month"
            continue
        pre = int(S[(S.universe == "pool") & (S.signal == s) & (S.variant == "all_ew") & (S.split == S.primary)
                    & (S.period.isin(["2006-2012", "2013-2020"]))].months.sum())
        if full.loc[s].months < MIN_MONTHS_BH:
            dropped[s] = f"only {int(full.loc[s].months)} months"
        elif pre < MIN_MONTHS_PRE2021:
            dropped[s] = f"{int(full.loc[s].months)} months but only {pre} before 2021"
        else:
            keep.append(s)
    if keep:
        sub = full.reindex(keep)
        bh = pd.DataFrame({"months": sub.months, "n_med": sub.n_med, "ls": sub.ls_mean, "ls_t": sub.ls_t,
                           "bh_q_ls": false_discovery_control(2 * norm.sf(np.abs(sub.ls_t.to_numpy())))})
    else:
        bh = pd.DataFrame(columns=["months", "n_med", "ls", "ls_t", "bh_q_ls"])
    bh.index.name = "signal"
    bh.to_csv(data / "exp26_bh_ls.csv")
    print(f"\n=== pool / full all_ew LS BH q ({len(keep)} counted OSAP signals) ===")
    print(bh.round(4).to_string() if len(bh) else "(none: no signal satisfies the sample rule)")
    print("not counted in the BH family: " + "; ".join(f"{k} ({v})" for k, v in dropped.items()))
    for s in keep:
        print(f"  {s}: LS t {full.loc[s].ls_t:.3f} (two-sided p = {2 * norm.sf(abs(full.loc[s].ls_t)):.4f})")

    print("\n=== group average next-month return (%), all_ew, full period: signed top group vs signed bottom group ===")
    for name in order:
        g = D[(D.signal == name) & (D.split == "group") & (D.variant == "all_ew")]
        for ukey in ("pool", "listed"):
            h = g[g.universe == ukey]
            if len(h):
                print(f"{name:<16} {ukey:<7} months {len(h):3d}  top {h.long.mean() * 100:6.2f}  "
                      f"bottom {h.short.mean() * 100:6.2f}  diff {(h.long.mean() - h.short.mean()) * 100:6.2f}")
    print("\n=== quintile average next-month return (%), AgeIPO, all_ew, full period ===")
    for ukey in ("pool", "listed"):
        g = DEC[(DEC.signal == "AgeIPO") & (DEC.universe == ukey)].groupby("decile")["ret"].mean() * 100
        if len(g) == 5:
            print(f"{ukey:<7} " + " ".join(f"{g.loc[d]:6.2f}" for d in range(1, 6))
                  + f"   Q5-Q1 {g.loc[5] - g.loc[1]:6.2f}")

    facts["counted_bh"] = keep
    facts["dropped_bh"] = dropped
    (data / "exp26_facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=1, default=str),
                                           encoding="utf-8")
    print("\nwrote data/exp26_{signals.npz,monthly,deciles,summary,bh_ls,degenerate}.csv, exp26_facts.json")
    lap("done")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
