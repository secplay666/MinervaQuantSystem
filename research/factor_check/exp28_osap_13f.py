"""Experiment 28 (2026-12-29): the OSAP 13F cluster (Cat.Data = 13F, 8 predictors).

All eight signals are built on per-stock institutional ownership from US 13F filings. The server database has
no institutional-holding table, so this batch uses the Eastmoney tables fetched by fetch_em_orghold.py
(data5/, none of it in git):

  data5/em_orghold_type.csv    RPT_MAIN_ORGHOLD, one row per (stock, report date, institution type):
                               HOULD_NUM (number of institutions) and TOTALSHARES_RATIO; types 00 机构汇总,
                               01 基金, 02 QFII, 03 社保, 04 券商, 05 保险, 06 信托, 07 其他
  data5/em_orghold_sum.csv     RPT_F10_MAIN_ORGHOLD, one row per (stock, report date) with the disclosure
                               date NOTICE_DATE, which is the point-in-time key
  data5/em_margin_monthend.csv RPTA_WEB_RZRQ_GGMX, securities-lending balance (融券余量 RQYL) on the
                               second-to-last trading day of each month, 2013-01 .. 2026-11
  data/panel.npz               pool universe, float cap, ret_1m_oo; data3/daily_close.npz (uclose_m, close)
  data3/monthly_trading.csv    monthly share volume; data4/share_capital.csv total shares
  data4/fin_balance_ext_q.csv  annual book equity and total assets of every company type (the definition
                               has no industry filter; the earlier accounting batches kept general-industry
                               companies only), point-in-time by notice_date
  data/exp25_signals.npz       eps_sd (SD of the brokers' current-year EPS estimates, 2024-01 on)

Who counts as an institution. 13F filers are investment managers; a parent company that holds its own listed
subsidiary for control does not file. In the vendor tables type 07 其他 is the controlling shareholder, the
Hong Kong nominee (northbound holdings), Central Huijin and China Securities Finance, and type 05 保险 mixes
insurance products with insurance groups' control stakes. The main definition is therefore the five types
基金 + QFII + 社保 + 券商 + 信托, whose per-type rows sum exactly to the 机构汇总 row on every stock-date
(checked here); 机构汇总 and the five types plus 保险 are the checks.

Disclosure. Funds disclose their complete holdings only in the semi-annual and annual reports; in the
first-quarter and third-quarter reports they disclose their ten largest positions. The institution count is
therefore strongly seasonal, while the ownership ratio is much more stable across quarters. DelBreadth
consequently uses the change between consecutive full-disclosure report dates (06-30 and 12-31); the literal
quarterly change is a check.

Signals (name -> OSAP Sign, kind), all as of month-end t, earning the return of t+1; every sign is +1:
  DelBreadth       count   change in the number of institutional owners (five types) since the previous
                           full-disclosure report date, point-in-time by notice date; bottom quintile of
                           market value (market-wide) excluded
  RIO_MB           quint   lagged RIO quintile where the market-to-book quintile is 5
  RIO_Turnover     quint   lagged RIO quintile where the turnover quintile is 5 (Nagel 2005, Table 2 Panel D;
                           SignalDoc's definition says "Volatility quintile", which is Panel E)
  RIO_Volatility   quint   lagged RIO quintile where the volatility quintile is 5
  RIO_Disp         quint   lagged RIO quintile where the dispersion quintile is 4 or 5 (thin: EPS estimates
                           exist from 2024-01 only)
  IO_ShortInterest tercile institutional ownership among the stocks whose securities-lending balance is at or
                           above the 99th percentile of all listed A-shares, main boards only (thin)
Residual institutional ownership (RIO, Nagel 2005 section 3.2): at every report date, logit of the
institutional ownership fraction (0 when no institution is reported, clipped to [0.0001, 0.9999]) regressed
cross-sectionally on ln(market value) and its square, over the stocks above the 20th size percentile; the
residual is the RIO. "Lagged" means the report date is at least six months before the month-end (Nagel sorts
on RI as of quarter t-2), and it must have been disclosed by then. The A-share regression is re-estimated
every quarter; the US coefficients of the paper are not used.

Checks (not OSAP family members, not counted in any BH):
  DelBreadth_q (literal quarter-on-quarter change), DelBreadth_all (机构汇总 count), DelBreadth_fund (funds
  only, the paper's own variable), RIO_*_6type (five types plus 保险), RIO_*_all (机构汇总), RIO_*_full (RIO
  from full-disclosure report dates only), RIO_*_nolag (latest disclosed report instead of the six-month
  lag), RIO_only (the lagged RIO quintile on its own), IO_level (the institutional ownership fraction),
  IO_ShortInterest_p95 (the same as IO_ShortInterest with the 95th instead of the 99th percentile, because
  the literal cut leaves about thirty names), RIO_MB_lag3 / RIO_MB_lag12 (the RIO lagged by three and by
  twelve months instead of six).

Not built: Activism1 and Activism2 (both need the IRRC Governance Index and the dual-class flag).

Evaluation: ret_1m_oo, long-short top minus bottom (all_ew, all_vw, ex20_ew, large_ew), long-only excess vs
the same sample, Newey-West t (3 lags, and 6 lags because the semi-annual signals only change twice a
year), periods full / 2006-2012 / 2013-2020 / 2021-2023 / 2024-2026, batch BH over the counted family (pool,
>= 50 evaluated months of which >= 12 before 2021). IO_ShortInterest is evaluated on "listed" = every listed
A-share with a float cap and a next-month return, because the pool holds about ten of the top-percentile
short-interest names in a month.

Usage: python exp28_osap_13f.py
"""
from __future__ import annotations

import json
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import false_discovery_control, norm, rankdata

HERE = Path(__file__).resolve().parent
MIN_POOL = 200
MIN_POOL_LOOSE = 40
MIN_POOL_THIN = 20
MIN_GROUP = 15
MIN_GROUP_THIN = 5
MIN_MONTHS_BH = 50
MIN_MONTHS_PRE2021 = 12
VARIANTS = ("all_ew", "all_vw", "ex20_ew", "large_ew")
PERIODS = (("full", "2006-01", "2026-12"), ("2006-2012", "2006-01", "2012-12"),
           ("2013-2020", "2013-01", "2020-12"), ("2021-2023", "2021-01", "2023-12"),
           ("2024-2026", "2024-01", "2026-12"))
FAMILY = ["DelBreadth", "RIO_MB", "RIO_Turnover", "RIO_Volatility", "RIO_Disp", "IO_ShortInterest"]
CHECKS = ["DelBreadth_q", "DelBreadth_all", "DelBreadth_fund",
          "RIO_MB_6type", "RIO_Turnover_6type", "RIO_Volatility_6type",
          "RIO_MB_all", "RIO_Turnover_all", "RIO_Volatility_all",
          "RIO_MB_full", "RIO_Turnover_full", "RIO_Volatility_full",
          "RIO_MB_nolag", "RIO_Turnover_nolag", "RIO_Volatility_nolag",
          "RIO_only", "IO_level", "IO_ShortInterest_p95", "RIO_MB_lag3", "RIO_MB_lag12", "RIO_MB_osapcoef"]
NOT_BUILT = {
    "Activism1": "needs the IRRC Governance Index (24 provisions) and the dual-class flag; no A-share "
                 "equivalent, and a proxy governance index would be a different signal",
    "Activism2": "the sample is restricted to firms with 24 - G >= 19 and no dual share class, which "
                 "cannot be identified in A-shares",
}
KIND = {"DelBreadth": "count", "DelBreadth_q": "count", "DelBreadth_all": "count", "DelBreadth_fund": "count",
        "IO_ShortInterest": "tercile", "IO_ShortInterest_p95": "tercile", "IO_level": "count"}
KIND.update({n: "quint" for n in FAMILY + CHECKS if n.startswith("RIO")})
LOOSE = {n for n in FAMILY + CHECKS if n.startswith("RIO")}     # sample = one quintile of the market
THIN = {"RIO_Disp", "IO_ShortInterest", "IO_ShortInterest_p95"}
LISTED_SIGNALS = {"IO_ShortInterest", "IO_ShortInterest_p95"}
RIO_SUFFIX = ["", "_6type", "_all", "_full", "_nolag"]
FIVE_TYPES = (1, 2, 3, 4, 6)          # 基金 QFII 社保 券商 信托
SIX_TYPES = (1, 2, 3, 4, 5, 6)        # plus 保险
MAIN_BOARDS = ("SSE_MAIN", "SZSE_MAIN")
LAG_MONTHS = 6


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


def quintiles(v: np.ndarray, k: int = 5) -> np.ndarray:
    """Port number 1..k by rank over the finite values (top = k), NaN elsewhere."""
    out = np.full(v.shape, np.nan)
    ok = np.isfinite(v)
    n = int(ok.sum())
    if n < k:
        return out
    out[ok] = np.clip(np.ceil(rankdata(v[ok], method="average") / n * k), 1, k)
    return out


def masked_sd(y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Sample SD (ddof=1) along axis 0 ignoring NaN, plus the count of finite observations."""
    ok = np.isfinite(y)
    n = ok.sum(0)
    mean = np.where(ok, y, 0.0).sum(0) / np.maximum(n, 1)
    ss = np.where(ok, (y - mean) ** 2, 0.0).sum(0)
    return np.sqrt(ss / np.maximum(n - 1, 1)), n


def build_shares(sc: pd.DataFrame, symbols: np.ndarray, month_dates: np.ndarray) -> np.ndarray:
    """Total shares outstanding as of each month-end (latest change_date <= month-end)."""
    out = np.full((len(month_dates), len(symbols)), np.nan, dtype=np.float64)
    sc = sc.sort_values(["symbol", "change_date"]).drop_duplicates(["symbol", "change_date"], keep="last")
    pos = {str(s): j for j, s in enumerate(symbols)}
    for s, g in sc.groupby("symbol", sort=False):
        j = pos.get(str(s))
        if j is None:
            continue
        d = g["change_date"].to_numpy()
        v = g["total_shares"].to_numpy(float)
        idx = np.searchsorted(d, month_dates, side="right") - 1
        ok = idx >= 0
        out[ok, j] = v[idx[ok]]
    return out


def pit_latest(df: pd.DataFrame, value: np.ndarray, symbols: np.ndarray, month_dates: np.ndarray,
               min_age_months: int = 0) -> np.ndarray:
    """Latest disclosed value at each month-end. A row becomes usable at max(notice_date, month-end of
    report_date + min_age_months); value is the row's value as a float array aligned with df."""
    out = np.full((len(month_dates), len(symbols)), np.nan, dtype=np.float32)
    pos = {str(s): j for j, s in enumerate(symbols)}
    avail = pd.to_datetime(df.notice_date, errors="coerce")
    if min_age_months:
        rd = pd.to_datetime(df.report_date, errors="coerce")
        aged = (rd.dt.to_period("M") + min_age_months).dt.to_timestamp("M")
        avail = avail.where(avail >= aged, aged)
    keep = avail.notna().to_numpy() & np.isfinite(value)
    work = pd.DataFrame({"symbol": df.symbol.to_numpy()[keep], "avail": avail.to_numpy()[keep],
                         "report_date": df.report_date.to_numpy()[keep], "value": value[keep]})
    work = work[work.symbol.isin(pos)].sort_values(["symbol", "avail", "report_date"])
    for s, g in work.groupby("symbol", sort=False):
        a = g.avail.to_numpy("datetime64[ns]")
        idx = np.searchsorted(a, month_dates, side="right") - 1
        ok = idx >= 0
        out[ok, pos[s]] = g.value.to_numpy(float)[idx[ok]]
    return out


def listed_universe(symbols: np.ndarray, month_dates: np.ndarray, cap: np.ndarray,
                    ret: np.ndarray) -> np.ndarray:
    """Every listed A-share with a float cap and a next-month return at each month end (all boards)."""
    inst = pd.read_csv(HERE / "data4" / "instruments.csv", dtype={"symbol": str})
    inst["list_date"] = pd.to_datetime(inst.list_date)
    inst["delist_date"] = pd.to_datetime(inst.delist_date)
    inst = inst.set_index("symbol").reindex(symbols)
    ld, dl = inst.list_date, inst.delist_date
    is_listed = ((ld.isna().to_numpy()[None, :] | (month_dates[:, None] >= ld.to_numpy("datetime64[ns]")[None, :]))
                 & (dl.isna().to_numpy()[None, :] | (month_dates[:, None] <= dl.to_numpy("datetime64[ns]")[None, :])))
    return is_listed & np.isfinite(cap) & (cap > 0) & np.isfinite(ret)


def load_holdings(symbols: np.ndarray) -> dict:
    """Per (report date, stock): institution count and ownership ratio for four institution definitions,
    and the disclosure date. Counts are 0 where a listed stock has no row; ratios are NaN there."""
    cols = ["SECUCODE", "REPORT_DATE", "ORG_TYPE", "HOULD_NUM", "TOTALSHARES_RATIO"]
    T = pd.read_csv(HERE / "data5" / "em_orghold_type.csv", dtype={"SECUCODE": str}, usecols=cols)
    S = pd.read_csv(HERE / "data5" / "em_orghold_sum.csv", dtype={"SECUCODE": str},
                    usecols=["SECUCODE", "REPORT_DATE", "NOTICE_DATE", "TOTAL_ORG_NUM", "TOTAL_SHARES_RATIO"])
    symset = set(symbols)
    for d in (T, S):
        d["symbol"] = d.SECUCODE.str[:6]
    T = T[T.symbol.isin(symset)].copy()
    S = S[S.symbol.isin(symset)].copy()
    T["HOULD_NUM"] = pd.to_numeric(T.HOULD_NUM, errors="coerce")
    T["TOTALSHARES_RATIO"] = pd.to_numeric(T.TOTALSHARES_RATIO, errors="coerce")
    qdates = np.array(sorted(T.REPORT_DATE.unique()))
    Q, N = len(qdates), len(symbols)
    qi = pd.Index(qdates).get_indexer
    sj = pd.Index(symbols).get_indexer
    notice = np.full((Q, N), np.nan)
    nd = pd.to_datetime(S.NOTICE_DATE, errors="coerce")
    ok = nd.notna().to_numpy()
    notice[qi(S.REPORT_DATE.to_numpy())[ok], sj(S.symbol.to_numpy())[ok]] = (
        nd.to_numpy("datetime64[D]").astype("int64")[ok])

    def agg(types: tuple[int, ...]) -> tuple[np.ndarray, np.ndarray]:
        g = T[T.ORG_TYPE.isin(types)].groupby(["REPORT_DATE", "symbol"], sort=False)[
            ["HOULD_NUM", "TOTALSHARES_RATIO"]].sum()
        cnt = np.zeros((Q, N))
        rat = np.full((Q, N), np.nan)
        a = qi(g.index.get_level_values(0).to_numpy())
        b = sj(g.index.get_level_values(1).to_numpy())
        cnt[a, b] = g.HOULD_NUM.to_numpy()
        rat[a, b] = g.TOTALSHARES_RATIO.to_numpy()
        return cnt, rat

    out = {"qdates": qdates, "notice": notice, "type_rows": int(len(T)), "sum_rows": int(len(S)),
           "stocks": int(T.symbol.nunique()), "date_min": str(qdates[0]), "date_max": str(qdates[-1])}
    for name, types in (("five", FIVE_TYPES), ("six", SIX_TYPES), ("all", (0,)), ("fund", (1,))):
        out["cnt_" + name], out["rat_" + name] = agg(types)
    # the per-type rows must add up to the 机构汇总 row on every stock-date
    tot = out["cnt_all"], out["rat_all"]
    sub = T[T.ORG_TYPE.isin(SIX_TYPES) | (T.ORG_TYPE == 7)].groupby(["REPORT_DATE", "symbol"], sort=False)[
        ["HOULD_NUM", "TOTALSHARES_RATIO"]].sum()
    a = qi(sub.index.get_level_values(0).to_numpy())
    b = sj(sub.index.get_level_values(1).to_numpy())
    out["type_sum_count_mismatch"] = int((np.abs(tot[0][a, b] - sub.HOULD_NUM.to_numpy()) > 0).sum())
    out["type_sum_ratio_mismatch"] = int((np.abs(tot[1][a, b] - sub.TOTALSHARES_RATIO.to_numpy()) > 0.01).sum())
    out["type_rows_checked"] = int(len(sub))
    has_sum = np.zeros((Q, N), dtype=bool)
    has_sum[qi(S.REPORT_DATE.to_numpy()), sj(S.symbol.to_numpy())] = True
    out["notice_missing"] = int((has_sum & np.isnan(notice)).sum())
    out["notice_rows"] = int(has_sum.sum())
    return out


def select_quarter(notice: np.ndarray, qdays: np.ndarray, mend_days: np.ndarray, lag_months: int,
                   valid_q: np.ndarray | None = None, need_prev: int = 0) -> np.ndarray:
    """[M, N] index of the latest report date usable at each month-end, -1 if none. A report date is usable
    when it is at least `lag_months` before the month-end and its disclosure date (and that of the report
    `need_prev` quarters earlier, if asked for) is on or before the month-end."""
    M, N = len(mend_days), notice.shape[1]
    out = np.full((M, N), -1, dtype=np.int16)
    for i, d in enumerate(mend_days):
        cut = int(d)
        if lag_months:
            p = pd.Period(pd.Timestamp(int(d), unit="D"), freq="M") - lag_months
            cut = int(p.end_time.normalize().to_datetime64().astype("datetime64[D]").astype("int64"))
        m = (qdays <= cut)[:, None] & (notice <= d)
        if need_prev:
            prev = np.zeros_like(m)
            prev[need_prev:] = m[:-need_prev]
            m &= prev
        if valid_q is not None:
            m &= valid_q[:, None]
        has = m.any(axis=0)
        if has.any():
            out[i, has] = m.shape[0] - 1 - np.argmax(m[::-1, has], axis=0)
    return out


def take(arr: np.ndarray, qsel: np.ndarray, shift: int = 0) -> np.ndarray:
    """arr[quarter, stock] looked up at qsel[month, stock] - shift; NaN where that is out of range."""
    out = np.full(qsel.shape, np.nan, dtype=np.float32)
    cols = np.broadcast_to(np.arange(qsel.shape[1]), qsel.shape)
    ok = qsel >= shift
    out[ok] = arr[qsel[ok] - shift, cols[ok]]
    return out


def rio_regression(rat: np.ndarray, qgrid: np.ndarray, qdates: np.ndarray, mve: np.ndarray,
                   listed: np.ndarray) -> tuple[np.ndarray, pd.DataFrame]:
    """Residual of logit(institutional ownership) on ln(market value) and its square at every report date,
    over the stocks above the 20th size percentile of that date."""
    Q, N = rat.shape
    rio = np.full((Q, N), np.nan, dtype=np.float32)
    rows = []
    for q in range(Q):
        g = int(qgrid[q])
        if g < 0:
            continue
        s = listed[g] & np.isfinite(mve[g]) & (mve[g] > 0)
        if s.sum() < 100:
            continue
        thr = np.quantile(mve[g, s], 0.20)
        s &= mve[g] > thr
        inst = np.where(np.isfinite(rat[q, s]), rat[q, s] / 100.0, 0.0)
        inst = np.clip(inst, 0.0001, 0.9999)
        y = np.log(inst / (1.0 - inst))
        x = np.log(mve[g, s])
        X = np.column_stack([np.ones(len(x)), x, x * x])
        beta, *_ = np.linalg.lstsq(X, y, rcond=None)
        res = y - X @ beta
        rio[q, s] = res
        ss_tot = float(((y - y.mean()) ** 2).sum())
        rows.append({"report_date": str(qdates[q]), "n": int(s.sum()), "b0": beta[0], "b1": beta[1],
                     "b2": beta[2], "r2": 1.0 - float((res ** 2).sum()) / ss_tot,
                     "zero_share": float((inst <= 0.0001).mean()),
                     "mean_inst": float(inst.mean()), "size_p20": float(thr)})
    return rio, pd.DataFrame(rows)


def evaluate(sig: dict[str, np.ndarray], univs: dict[str, np.ndarray], ret: np.ndarray, cap: np.ndarray,
             months: np.ndarray, order: list[str]) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    recs, grp_rows, deg_rows = [], [], []
    for k in range(len(months)):
        for ukey, U in univs.items():
            base = U[k] & np.isfinite(ret[k])
            if base.sum() < MIN_POOL:
                continue
            capk = cap[k]
            for name in order:
                if ukey == "listed" and name not in LISTED_SIGNALS:
                    continue
                thin = name in THIN
                s = sig[name][k].astype(np.float64)
                ok = base & np.isfinite(s) & np.isfinite(capk) & (capk > 0)
                if ok.sum() < (MIN_POOL_THIN if thin else MIN_POOL_LOOSE if name in LOOSE else MIN_POOL):
                    continue
                min_group = MIN_GROUP_THIN if thin else MIN_GROUP
                min_sel = 15 if thin else 30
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
                    if len(sel) < min_sel:
                        continue
                    vs = v[sel]

                    def wmean(ix):
                        return float(np.average(r[ix], weights=w[ix])) if w is not None else float(r[ix].mean())

                    kind = KIND[name]
                    if kind == "quint":
                        uniq = np.unique(vs)
                        if len(uniq) < 2:
                            continue
                        top, bot = sel[vs == uniq[-1]], sel[vs == uniq[0]]
                        if len(top) < min_group or len(bot) < min_group:
                            continue
                        recs.append({"month": months[k], "signal": name, "universe": ukey, "variant": variant,
                                     "split": "group", "n": len(sel), "n_top": len(top), "n_bot": len(bot),
                                     "long": wmean(top), "short": wmean(bot), "ls": wmean(top) - wmean(bot),
                                     "bench": wmean(sel), "long_excess": wmean(top) - wmean(sel)})
                        if variant == "all_ew":
                            for u in uniq:
                                grp_rows.append({"month": months[k], "signal": name, "universe": ukey,
                                                 "group": int(u), "n": int((vs == u).sum()),
                                                 "ret": wmean(sel[vs == u])})
                        continue
                    nq = 3 if kind == "tercile" else 10
                    o = sel[np.argsort(vs, kind="stable")]
                    chunks = np.array_split(o, nq)
                    if variant == "all_ew":
                        for d, ch in enumerate(chunks):
                            grp_rows.append({"month": months[k], "signal": name, "universe": ukey,
                                             "group": d + 1, "n": len(ch), "ret": float(r[ch].mean())})
                    q = 1.0 / nq
                    lo, hi = np.quantile(vs, [q, 1.0 - q])
                    if lo == hi:
                        deg_rows.append({"month": months[k], "signal": name, "universe": ukey,
                                         "variant": variant, "n": len(sel), "breakpoint": float(lo),
                                         "share_at_breakpoint": float(np.mean(vs == lo))})
                    for split, top, bot in (("break", sel[vs >= hi], sel[vs <= lo]),
                                            ("count", chunks[-1], chunks[0])):
                        if split == "break" and lo == hi:
                            continue
                        if len(top) < min_group or len(bot) < min_group:
                            continue
                        recs.append({"month": months[k], "signal": name, "universe": ukey, "variant": variant,
                                     "split": split, "n": len(sel), "n_top": len(top), "n_bot": len(bot),
                                     "long": wmean(top), "short": wmean(bot), "ls": wmean(top) - wmean(bot),
                                     "bench": wmean(sel), "long_excess": wmean(top) - wmean(sel)})
    deg_cols = ["month", "signal", "universe", "variant", "n", "breakpoint", "share_at_breakpoint"]
    return (pd.DataFrame(recs), pd.DataFrame(grp_rows),
            pd.DataFrame(deg_rows) if deg_rows else pd.DataFrame(columns=deg_cols))


def rio_fixed_coefficients(rat: np.ndarray, qgrid: np.ndarray, mve: np.ndarray,
                           listed_q: np.ndarray) -> np.ndarray:
    """OSAP's own definition of RIO with the fixed US coefficients of Nagel (2005) Eq. (2), which SignalDoc
    writes as logit(inst) + 23.6 - 2.89*ln(mve) + 0.08*ln(mve)^2 (the paper: -23.66 + 2.89 x - 0.09 x^2 on
    the right-hand side). The paper re-estimates the regression every quarter; this variant keeps the US
    coefficients, so the size adjustment is whatever those coefficients give on A-shares."""
    Q, N = rat.shape
    rio = np.full((Q, N), np.nan, dtype=np.float32)
    for q in range(Q):
        g = int(qgrid[q])
        if g < 0:
            continue
        sm = listed_q[q] & np.isfinite(mve[g]) & (mve[g] > 0)
        if sm.sum() < 100:
            continue
        inst = np.clip(np.where(np.isfinite(rat[q, sm]), rat[q, sm] / 100.0, 0.0), 0.0001, 0.9999)
        x = np.log(mve[g, sm])
        rio[q, sm] = np.log(inst / (1.0 - inst)) + 23.66 - 2.89 * x + 0.09 * x * x
    return rio


def main() -> None:
    t0 = time.time()

    def lap(msg: str) -> None:
        print(f"[{time.time() - t0:5.1f}s] {msg}", flush=True)

    data = HERE / "data"
    panel = np.load(data / "panel.npz", allow_pickle=True)
    dc = np.load(HERE / "data3" / "daily_close.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    symbols = np.array([str(s) for s in panel["symbols"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    assert np.array_equal(dc["rows"], rows), "data3 rows differ"
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    uclose = dc["uclose_m"].astype(np.float64)
    M, N = universe.shape
    spos = {s: j for j, s in enumerate(symbols)}
    facts: dict = {"panel_months": int(M), "panel_first": str(months[0]), "panel_last": str(months[-1])}

    # -- monthly grid -------------------------------------------------------------------------------------
    ym = np.array([s[:7] for s in sessions])
    me_idx = np.flatnonzero(ym[:-1] != ym[1:])
    grid = ym[me_idx]
    G = len(grid)
    pk = np.searchsorted(me_idx, rows)
    assert np.array_equal(me_idx[pk], rows), "panel rows are not month ends"
    assert np.array_equal(pk, pk[0] + np.arange(M)), "panel months are not consecutive"
    gpos = {m: i for i, m in enumerate(grid)}
    mend = pd.to_datetime([str(pd.Period(m, freq="M").end_time.date()) for m in grid]).to_numpy("datetime64[ns]")
    mend_days = mend.astype("datetime64[D]").astype("int64")
    mend_days_p = mend_days[pk]
    facts["grid_months"] = int(G)
    facts["grid_first"] = str(grid[0])
    facts["grid_last"] = str(grid[-1])
    lap(f"monthly grid {G} months {grid[0]}..{grid[-1]}; panel rows {months[0]}..{months[-1]}")

    # -- shares, listing status, market value ---------------------------------------------------------------
    sc = pd.read_csv(HERE / "data4" / "share_capital.csv", dtype={"symbol": str})
    sc["change_date"] = pd.to_datetime(sc.change_date, errors="coerce")
    shares = build_shares(sc[sc.change_date.notna()], symbols, mend)
    inst = pd.read_csv(HERE / "data4" / "instruments.csv", dtype={"symbol": str})
    inst["list_date"] = pd.to_datetime(inst.list_date)
    inst["delist_date"] = pd.to_datetime(inst.delist_date)
    inst = inst.set_index("symbol").reindex(symbols)
    ld, dl = inst.list_date, inst.delist_date
    is_listed = ((ld.isna().to_numpy()[None, :] | (mend[:, None] >= ld.to_numpy("datetime64[ns]")[None, :]))
                 & (dl.isna().to_numpy()[None, :] | (mend[:, None] <= dl.to_numpy("datetime64[ns]")[None, :])))
    mve = np.full((G, N), np.nan)
    mve[pk] = uclose * shares[pk]
    shares_p, listed_p, mve_p = shares[pk], is_listed[pk], mve[pk]
    main_board = inst.board.isin(MAIN_BOARDS).to_numpy()
    facts["main_board_share_of_panel"] = float(main_board.mean())
    listed_u = listed_universe(symbols, mend[pk], cap, ret)
    assert np.array_equal(listed_u, listed_p & np.isfinite(cap) & (cap > 0) & np.isfinite(ret))
    facts["listed_median_names"] = int(np.median(listed_u.sum(axis=1)))

    def size_ok_at(mv: np.ndarray, li: np.ndarray) -> np.ndarray:
        out = np.zeros_like(li)
        for k in range(len(li)):
            s = li[k] & np.isfinite(mv[k]) & (mv[k] > 0)
            if s.sum() >= 100:
                out[k] = s & (mv[k] > np.quantile(mv[k, s], 0.20))
        return out

    size_ok = size_ok_at(mve_p, listed_p)
    facts["size_ok_pool_share"] = float(size_ok[universe].sum() / universe.sum())
    lap("shares / listing / market value ready")

    # -- institutional holdings -----------------------------------------------------------------------------
    H = load_holdings(symbols)
    qdates = H["qdates"]
    Q = len(qdates)
    qdays = pd.to_datetime(qdates).to_numpy("datetime64[D]").astype("int64")
    qgrid = np.array([gpos.get(str(d)[:7], -1) for d in qdates])
    qmonth = np.array([int(str(d)[5:7]) for d in qdates])
    is_full = np.isin(qmonth, (6, 12))
    listed_q = np.full((Q, N), False)
    ok_q = qgrid >= 0
    listed_q[ok_q] = is_listed[qgrid[ok_q]]
    cnt = {k: np.where(listed_q, np.nan_to_num(H["cnt_" + k], nan=0.0), np.nan)
           for k in ("five", "six", "all", "fund")}
    rat = {k: H["rat_" + k] for k in ("five", "six", "all", "fund")}
    assert H["type_sum_count_mismatch"] == 0 and H["type_sum_ratio_mismatch"] == 0, "type rows do not sum to 机构汇总"
    facts.update({"hold_type_rows": H["type_rows"], "hold_sum_rows": H["sum_rows"],
                  "hold_stocks": H["stocks"], "hold_first": H["date_min"], "hold_last": H["date_max"],
                  "hold_quarters": Q, "hold_notice_missing": H["notice_missing"],
                  "hold_notice_rows": H["notice_rows"],
                  "type_rows_checked": H["type_rows_checked"]})

    # seasonality and disclosure lag, for the report
    five = pd.DataFrame({"q": np.repeat(np.arange(Q), N), "j": np.tile(np.arange(N), Q),
                         "cnt": H["cnt_five"].ravel(), "rat": H["rat_five"].ravel(),
                         "all_cnt": H["cnt_all"].ravel(), "all_rat": H["rat_all"].ravel()})
    five = five[five.cnt > 0]
    # the five-type institution count by the quarter of the report date (funds disclose full holdings only in
    # the semi-annual and annual reports, so 03-31 and 09-30 carry far fewer institutions)
    by_rq = five.assign(rq=qmonth[five.q.to_numpy()]).groupby("rq").agg(
        stock_dates=("j", "size"), med_cnt=("cnt", "median"), mean_cnt=("cnt", "mean"),
        mean_rat=("rat", "mean"), share_cnt_le5=("cnt", lambda x: float((x <= 5).mean())))
    facts["five_by_report_quarter"] = {f"Q{int(k)}": {c: float(g[c]) for c in by_rq.columns}
                                       for k, g in by_rq.iterrows()}
    by_q = five.groupby("q").agg(stocks=("j", "size"), med_cnt=("cnt", "median"), mean_cnt=("cnt", "mean"),
                                 mean_rat=("rat", "mean"), mean_all_rat=("all_rat", "mean"),
                                 med_all_cnt=("all_cnt", "median"))
    by_q["report_date"] = qdates[by_q.index.to_numpy()]
    by_q["quarter"] = qmonth[by_q.index.to_numpy()]
    facts["five_stocks_by_quarter"] = {str(r.report_date): int(r.stocks) for r in by_q.itertuples()}
    y24 = by_q[by_q.report_date.str[:4] == "2024"]
    facts["five_median_count_2024"] = {str(r.report_date): float(r.med_cnt) for r in y24.itertuples()}
    facts["five_mean_ratio_2024"] = {str(r.report_date): float(r.mean_rat) for r in y24.itertuples()}
    facts["five_mean_ratio_first_last"] = {str(by_q.report_date.iloc[0]): float(by_q.mean_rat.iloc[0]),
                                           str(by_q.report_date.iloc[-1]): float(by_q.mean_rat.iloc[-1])}
    facts["all_mean_ratio_first_last"] = {str(by_q.report_date.iloc[0]): float(by_q.mean_all_rat.iloc[0]),
                                          str(by_q.report_date.iloc[-1]): float(by_q.mean_all_rat.iloc[-1])}
    facts["all_median_count_2024"] = {str(r.report_date): float(r.med_all_cnt) for r in y24.itertuples()}
    w = five.pivot(index="j", columns="q", values=["cnt", "rat"])
    pair = []
    for a, b in zip(range(Q - 1), range(1, Q)):
        d = pd.DataFrame({"ca": w[("cnt", a)], "cb": w[("cnt", b)], "ra": w[("rat", a)], "rb": w[("rat", b)]}).dropna()
        if len(d) >= 100:
            pair.append({"pair": f"{qdates[a]}->{qdates[b]}", "n": len(d),
                         "corr_cnt": d.ca.corr(d.cb, method="spearman"), "corr_rat": d.ra.corr(d.rb, method="spearman"),
                         "med_ratio_b_over_a": float((d.rb / d.ra.replace(0, np.nan)).median())})
    PR = pd.DataFrame(pair)
    PR["to_quarter"] = [int(p[5:7]) for p in PR.pair.str[-10:]]
    facts["consecutive_quarter_rank_corr"] = {str(k): {"count": float(g.corr_cnt.mean()),
                                                      "ratio": float(g.corr_rat.mean()),
                                                      "median_ratio_b_over_a": float(g.med_ratio_b_over_a.mean())}
                                              for k, g in PR.groupby("to_quarter")}
    lag_days = H["notice"] - qdays[:, None]
    facts["notice_lag_days_by_quarter"] = {f"Q{q}": float(np.nanmedian(lag_days[qmonth == m]))
                                           for q, m in ((1, 3), (2, 6), (3, 9), (4, 12))}
    facts["notice_lag_gt200_share"] = float(np.nanmean(np.where(np.isfinite(lag_days), lag_days > 200, False)))
    del five, w, PR, lag_days
    lap(f"holdings loaded: {H['type_rows']} type rows, {Q} report dates {qdates[0]}..{qdates[-1]}, "
        f"type rows sum to 机构汇总 on all {H['type_rows_checked']} stock-dates")

    # -- RIO at every report date -----------------------------------------------------------------------------
    rio, coefs = {}, {}
    for name in ("five", "six", "all"):
        rio[name], coefs[name] = rio_regression(rat[name], qgrid, qdates, mve, is_listed)
    coefs["five"].to_csv(data / "exp28_rio_coefs.csv", index=False)
    cf = coefs["five"]
    fm = {c: float(cf[c].mean() / (cf[c].std(ddof=1) / np.sqrt(len(cf)))) for c in ("b0", "b1", "b2")}
    facts["rio_regression"] = {"quarters": int(len(cf)), "first": str(cf.report_date.iloc[0]),
                               "last": str(cf.report_date.iloc[-1]), "n_median": float(cf.n.median()),
                               "b0": float(cf.b0.mean()), "b1": float(cf.b1.mean()), "b2": float(cf.b2.mean()),
                               "t_b0": fm["b0"], "t_b1": fm["b1"], "t_b2": fm["b2"],
                               "r2": float(cf.r2.mean()), "zero_share": float(cf.zero_share.mean()),
                               "mean_inst": float(cf.mean_inst.mean()), "size_p20_median": float(cf.size_p20.median())}
    for name in ("six", "all"):
        c2 = coefs[name]
        facts[f"rio_regression_{name}"] = {"r2": float(c2.r2.mean()), "mean_inst": float(c2.mean_inst.mean()),
                                           "b1": float(c2.b1.mean()), "b2": float(c2.b2.mean())}
    rio_us = rio_fixed_coefficients(rat["five"], qgrid, mve, listed_q)
    lap(f"RIO regressions: {len(cf)} quarters, mean b0 {cf.b0.mean():.2f} b1 {cf.b1.mean():.2f} "
        f"b2 {cf.b2.mean():.3f}, mean R2 {cf.r2.mean():.3f}")

    # -- conditioning variables at the panel month-ends -------------------------------------------------------
    bal = pd.read_csv(HERE / "data4" / "fin_balance_ext_q.csv", dtype={"symbol": str},
                      usecols=["symbol", "report_date", "report_type", "company_type", "notice_date",
                               "parent_equity", "other_equity_instruments", "preferred_shares",
                               "perpetual_bonds", "total_assets"])
    ann = bal[bal.report_type == "年报"]
    facts["annual_rows_by_company_type"] = {str(k): int(v) for k, v in
                                            ann.company_type.value_counts().items()}
    pe = pd.to_numeric(ann.parent_equity, errors="coerce").to_numpy(float)
    oei = pd.to_numeric(ann.other_equity_instruments, errors="coerce").to_numpy(float)
    other = np.where(np.isfinite(oei), oei, np.nan_to_num(pd.to_numeric(ann.preferred_shares, errors="coerce").to_numpy(float))
                     + np.nan_to_num(pd.to_numeric(ann.perpetual_bonds, errors="coerce").to_numpy(float)))
    ceq_ann = pe - other
    ceq = pit_latest(ann, ceq_ann, symbols, mend[pk], min_age_months=LAG_MONTHS)
    ta = pit_latest(bal, pd.to_numeric(bal.total_assets, errors="coerce").to_numpy(float), symbols, mend[pk])
    with np.errstate(invalid="ignore", divide="ignore"):
        mb = np.where(ceq >= 0, mve_p / ceq, np.nan)
    del bal, ann
    facts["ceq_rows"] = int(np.isfinite(ceq_ann).sum())
    facts["mb_pool_stock_months"] = int((np.isfinite(mb) & universe).sum())
    facts["mb_first_month"] = str(months[int(np.flatnonzero((np.isfinite(mb) & universe).sum(axis=1) > 0)[0])])

    tr = pd.read_csv(HERE / "data3" / "monthly_trading.csv", dtype={"symbol": str},
                     usecols=["month", "symbol", "vol_sum"])
    tpos = {m: i for i, m in enumerate(grid)}
    ti = tr.month.str[:7].map(tpos)
    sj = tr.symbol.map(spos)
    okr = ti.notna() & sj.notna()
    vol = np.full((G, N), np.nan)
    vol[ti[okr].to_numpy(int), sj[okr].to_numpy(int)] = pd.to_numeric(tr.vol_sum[okr], errors="coerce").to_numpy(float)
    with np.errstate(invalid="ignore", divide="ignore"):
        to = np.where((vol > 0) & (shares > 0), vol / shares, np.nan)
    turn = np.full((M, N), np.nan)
    for k in range(M):
        w3 = to[pk[k] - 2:pk[k] + 1]
        turn[k] = np.where(np.isfinite(w3).all(axis=0), w3.mean(axis=0), np.nan)
    del tr, vol

    close = dc["close"]
    T = len(sessions)
    has_bar = np.isfinite(close)
    idx = np.where(has_bar, np.arange(T, dtype=np.int32)[:, None], 0)
    np.maximum.accumulate(idx, axis=0, out=idx)
    CFF = close[idx, np.arange(N)[None, :]]
    first_bar = np.argmax(has_bar, axis=0)
    last_bar = T - 1 - np.argmax(has_bar[::-1], axis=0)
    never = ~has_bar.any(axis=0)
    bars_listed = (me_idx[:, None] >= first_bar[None, :]) & (me_idx[:, None] <= last_bar[None, :]) & ~never[None, :]
    Pm = CFF[me_idx].astype(np.float64)
    del CFF, idx, close
    R = np.full((G, N), np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        R[1:] = Pm[1:] / Pm[:-1] - 1.0
    R = np.where(bars_listed & np.isfinite(R), R, np.nan)
    del Pm
    vol12 = np.full((G, N), np.nan)
    for g in range(11, G):
        sd, n = masked_sd(R[g - 11:g + 1])
        vol12[g] = np.where(n == 12, sd, np.nan)
    vol12_p = vol12[pk]
    del R, vol12
    facts["turn_pool_stock_months"] = int((np.isfinite(turn) & universe).sum())
    facts["vol_pool_stock_months"] = int((np.isfinite(vol12_p) & universe).sum())

    e25 = np.load(data / "exp25_signals.npz", allow_pickle=True)
    assert np.array_equal(np.array([str(x) for x in e25["months"]]), months), "exp25 months differ"
    sd_eps = e25["eps_sd"].astype(np.float64)
    with np.errstate(invalid="ignore", divide="ignore"):
        disp_m = np.where((sd_eps > 0) & (ta > 0), sd_eps / ta, np.nan)
    disp = np.full((M, N), np.nan)
    for k in range(M):
        w3 = disp_m[max(k - 2, 0):k + 1]
        n3 = np.isfinite(w3).sum(axis=0)
        disp[k] = np.where(n3 > 0, np.where(np.isfinite(w3), w3, 0.0).sum(axis=0) / np.maximum(n3, 1), np.nan)
    facts["disp_pool_stock_months"] = int((np.isfinite(disp) & universe).sum())
    facts["disp_first_month"] = str(months[int(np.flatnonzero((np.isfinite(disp) & universe).sum(axis=1) > 0)[0])])

    q_mb = quintiles(np.where(size_ok, mb, np.nan))
    q_turn = quintiles(np.where(size_ok, turn, np.nan))
    q_vol = quintiles(np.where(size_ok, vol12_p, np.nan))
    q_disp = quintiles(np.where(size_ok, disp, np.nan))
    del mb, turn, vol12_p, disp, disp_m
    lap("conditioning variables ready")

    # -- signals ---------------------------------------------------------------------------------------------
    notice = H["notice"]
    qsel = {"lag": select_quarter(notice, qdays, mend_days_p, LAG_MONTHS),
            "nolag": select_quarter(notice, qdays, mend_days_p, 0),
            "full": select_quarter(notice, qdays, mend_days_p, LAG_MONTHS, valid_q=is_full)}
    q_rio, rio_lag = {}, None
    for label, rname, skey in (("", "five", "lag"), ("_6type", "six", "lag"), ("_all", "all", "lag"),
                               ("_full", "five", "full"), ("_nolag", "five", "nolag")):
        rl = take(rio[rname], qsel[skey])
        q_rio[label] = quintiles(np.where(size_ok, rl, np.nan))
        if not label:
            rio_lag = rl
    raw: dict[str, np.ndarray] = {}
    for cond, qc in (("MB", q_mb), ("Turnover", q_turn), ("Volatility", q_vol)):
        for suffix in RIO_SUFFIX:
            raw[f"RIO_{cond}{suffix}"] = np.where(qc == 5, q_rio[suffix], np.nan)
    raw["RIO_Disp"] = np.where(q_disp >= 4, q_rio[""], np.nan)
    raw["RIO_only"] = q_rio[""]
    for lag, label in ((3, "RIO_MB_lag3"), (12, "RIO_MB_lag12")):
        rl = take(rio["five"], select_quarter(notice, qdays, mend_days_p, lag))
        raw[label] = np.where(q_mb == 5, quintiles(np.where(size_ok, rl, np.nan)), np.nan)
    raw["RIO_MB_osapcoef"] = np.where(q_mb == 5, quintiles(np.where(size_ok, take(rio_us, qsel["lag"]), np.nan)),
                                      np.nan)

    for label, cname, step, valid in (("", "five", 2, is_full), ("_q", "five", 1, None),
                                      ("_all", "all", 2, is_full), ("_fund", "fund", 2, is_full)):
        qs = select_quarter(notice, qdays, mend_days_p, 0, valid_q=valid, need_prev=step)
        d = take(cnt[cname], qs) - take(cnt[cname], qs, shift=step)
        raw["DelBreadth" + label] = np.where(size_ok, d, np.nan)

    inst_level = take(rat["five"], qsel["nolag"])
    q0 = qsel["nolag"]
    known = np.zeros((M, N), dtype=bool)
    okq = q0 >= 0
    known[okq] = listed_q[q0[okq], np.broadcast_to(np.arange(N), q0.shape)[okq]]
    inst_level = np.where(known, np.nan_to_num(inst_level, nan=0.0), np.nan)
    raw["IO_level"] = inst_level

    mg = pd.read_csv(HERE / "data5" / "em_margin_monthend.csv", dtype={"SECUCODE": str},
                     usecols=["SECUCODE", "DATE", "RQYL"])
    mg["symbol"] = mg.SECUCODE.str[:6]
    mg = mg[mg.symbol.isin(spos)].copy()
    mg["k"] = mg.DATE.str[:7].map({m: i for i, m in enumerate(months)})
    mg = mg[mg.k.notna()].copy()
    mkk, mjj = mg.k.to_numpy(int), mg.symbol.map(spos).to_numpy(int)
    lent = np.zeros((M, N))
    np.maximum.at(lent, (mkk, mjj), pd.to_numeric(mg.RQYL, errors="coerce").to_numpy(float))
    with np.errstate(invalid="ignore", divide="ignore"):
        si = np.where(shares_p > 0, lent / shares_p, np.nan)
    si = np.where(listed_p, np.nan_to_num(si, nan=0.0), np.nan)
    facts["margin_rows"] = int(len(mg))
    facts["margin_first"] = str(mg.DATE.min())
    facts["margin_last"] = str(mg.DATE.max())
    io = np.full((M, N), np.nan)
    io95 = np.full((M, N), np.nan)
    top1_all, top1_main, top5_main, thr_list = [], [], [], []
    for k in range(M):
        u = listed_p[k] & np.isfinite(si[k])
        if u.sum() < 500:
            top1_all.append(0); top1_main.append(0); top5_main.append(0); thr_list.append(np.nan)
            continue
        thr = float(np.quantile(si[k, u], 0.99))
        thr_list.append(thr)
        thr95 = float(np.quantile(si[k, u], 0.95))
        keep95 = (u & (si[k] >= thr95) & main_board) if thr95 > 0 else np.zeros(N, dtype=bool)
        top5_main.append(int(keep95.sum()))
        io95[k] = np.where(keep95, inst_level[k], np.nan)
        if thr <= 0:
            top1_all.append(0); top1_main.append(0)
            continue
        keep = u & (si[k] >= thr)
        keep_main = keep & main_board
        top1_all.append(int(keep.sum())); top1_main.append(int(keep_main.sum()))
        io[k] = np.where(keep_main, inst_level[k], np.nan)
    raw["IO_ShortInterest"] = io
    raw["IO_ShortInterest_p95"] = io95
    facts["si_top5_main_median"] = float(np.median(np.array(top5_main)[np.array(top5_main) > 0]))
    yr = np.array([m[:4] for m in months])
    facts["si_top5_main_by_year"] = {str(y): float(np.mean(np.array(top5_main)[yr == y]))
                                     for y in sorted(set(yr)) if (yr == y).sum() and np.mean(np.array(top5_main)[yr == y]) > 0}
    facts["si_threshold_by_year"] = {str(y): float(np.nanmedian(np.array(thr_list)[yr == y])) for y in sorted(set(yr))}
    facts["si_top1_names_by_year"] = {str(y): {"listed": float(np.mean(np.array(top1_all)[yr == y])),
                                               "main_boards": float(np.mean(np.array(top1_main)[yr == y]))}
                                      for y in sorted(set(yr)) if (yr == y).sum() and np.mean(np.array(top1_all)[yr == y]) > 0}
    facts["si_top1_main_median"] = float(np.median(np.array(top1_main)[np.array(top1_all) > 0]))
    facts["si_top1_main_min"] = int(np.min(np.array(top1_main)[np.array(top1_all) > 0]))
    facts["si_top1_main_max"] = int(np.max(np.array(top1_main)[np.array(top1_all) > 0]))
    facts["si_threshold_zero_months"] = int(sum(1 for t in thr_list if np.isfinite(t) and t <= 0))
    del mg, lent, si
    lap("signals built")

    sig = {k: v.astype(np.float32) for k, v in raw.items()}
    own_lag = take(rat["five"], qsel["lag"])  # five-type ownership (%) at the report date the RIO is taken from
    # the same two series for the full-disclosure variant (RIO always from a 06-30 / 12-31 report date)
    rio_full = take(rio["five"], qsel["full"])
    own_full = take(rat["five"], qsel["full"])
    np.savez_compressed(data / "exp28_signals.npz", months=months, rio_lag=rio_lag.astype(np.float32),
                        inst_level=inst_level.astype(np.float32), own_lag=own_lag.astype(np.float32),
                        rio_full=rio_full.astype(np.float32), own_full=own_full.astype(np.float32), **sig)
    order = FAMILY + CHECKS
    cov = {}
    for name in order:
        for ukey, U in (("pool", universe), ("listed", listed_u)):
            if ukey == "listed" and name not in LISTED_SIGNALS:
                continue
            f = np.isfinite(sig[name]) & U
            per = f.sum(axis=1)
            cov[f"{name}|{ukey}"] = ("0 / 0 / -" if per.max() == 0 else
                                     f"{int(f.sum())} / {int(np.median(per[per > 0]))} / "
                                     f"{months[int(np.argmax(per > 0))]}")
    facts["coverage"] = cov

    # why RIO_Disp and the large-cap variant of RIO_MB have (almost) no evaluated month: leg sizes
    def leg_sizes(name: str, variant: str) -> dict:
        tops, bots, sels = [], [], []
        for k in range(M):
            okk = universe[k] & np.isfinite(sig[name][k]) & np.isfinite(cap[k]) & (cap[k] > 0)
            if okk.sum() < (MIN_POOL_THIN if name in THIN else MIN_POOL_LOOSE if name in LOOSE else MIN_POOL):
                continue
            idx = np.flatnonzero(okk)
            if variant == "large_ew":
                idx = idx[cap[k, idx] >= np.quantile(cap[k, idx], 2.0 / 3.0)]
            if len(idx) < (15 if name in THIN else 30):
                continue
            v = sig[name][k, idx].astype(np.float64)
            if KIND[name] == "quint":
                uniq = np.unique(v)
                if len(uniq) < 2:
                    continue
                t, b = int((v == uniq[-1]).sum()), int((v == uniq[0]).sum())
            else:
                nq = 3 if KIND[name] == "tercile" else 10
                ch = np.array_split(np.argsort(v, kind="stable"), nq)
                t, b = len(ch[-1]), len(ch[0])
            sels.append(len(idx)); tops.append(t); bots.append(b)
        need = MIN_GROUP_THIN if name in THIN else MIN_GROUP
        return {"months_with_names": len(sels), "median_selected": float(np.median(sels)) if sels else 0.0,
                "median_top": float(np.median(tops)) if tops else 0.0,
                "median_bottom": float(np.median(bots)) if bots else 0.0,
                "months_both_legs_ok": int(sum(t >= need and b >= need for t, b in zip(tops, bots))),
                "min_group": int(need)}
    facts["leg_sizes"] = {f"{n}|{v}": leg_sizes(n, v) for n in FAMILY for v in ("all_ew", "large_ew")}
    dl = facts["leg_sizes"]["RIO_Disp|all_ew"]
    facts["disp_legs"] = {**dl, "reason": (f"the bottom RIO quintile inside the high-dispersion group has a median of "
                                           f"{dl['median_bottom']:.0f} names (minimum group size {dl['min_group']})")}
    print("coverage (stock-months / median names per month / first month):")
    for k, v in cov.items():
        print(f"  {k:<28} {v}")

    j, kq = spos["600519"], int(np.flatnonzero(months == "2024-06")[0])
    q = int(np.flatnonzero(qdates == "2023-12-31")[0])
    c = cf[cf.report_date == "2023-12-31"].iloc[0]
    xv = np.log(mve[qgrid[q], j])
    fit = c.b0 + c.b1 * xv + c.b2 * xv * xv
    print(f"check 600519 at {months[kq]}: five-type ownership 2023-12-31 {rat['five'][q, j]:.4f}% -> logit "
          f"{np.log(rat['five'][q, j] / (100 - rat['five'][q, j])):.4f}, fitted {fit:.4f}, RIO {rio['five'][q, j]:.4f}, "
          f"quintile at {months[kq]} {q_rio[''][kq, j]}, MB quintile {q_mb[kq, j]}")
    facts["check_600519"] = {"month": str(months[kq]), "report_date": str(qdates[q]),
                             "rat": float(rat["five"][q, j]),
                             "logit": float(np.log(rat["five"][q, j] / (100 - rat["five"][q, j]))),
                             "x": float(xv), "b0": float(c.b0), "b1": float(c.b1), "b2": float(c.b2),
                             "fitted": float(fit), "rio": float(rio["five"][q, j]),
                             "quintile": float(q_rio[""][kq, j]), "mb_quintile": float(q_mb[kq, j])}

    # -- evaluation -------------------------------------------------------------------------------------------
    univs = {"pool": universe, "listed": listed_u}
    D, GRP, DEG = evaluate(sig, univs, ret, cap, months, order)
    D.to_csv(data / "exp28_monthly.csv", index=False)
    GRP.to_csv(data / "exp28_groups.csv", index=False)
    DEG.to_csv(data / "exp28_degenerate.csv", index=False)
    ties = {}
    for name in order:
        g = DEG[(DEG.signal == name) & (DEG.universe == "pool") & (DEG.variant == "all_ew")]
        ties[name] = {"degenerate_months": int(len(g)), "mean_share_at_breakpoint": float(g.share_at_breakpoint.mean()) if len(g) else 0.0}
    facts["ties"] = ties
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
                        "ls_t_nw6": nw_tstat(w.ls.to_numpy(), 6),
                        "ls_pos": (w.ls > 0).mean() * 100,
                        "long_mean": w.long.mean() * 100, "short_mean": w.short.mean() * 100,
                        "bench_mean": w.bench.mean() * 100,
                        "ex_mean": w.long_excess.mean() * 100, "ex_t": nw_tstat(w.long_excess.to_numpy()),
                        "ex_pos": (w.long_excess > 0).mean() * 100})
    S = pd.DataFrame(out)
    S["primary"] = S.signal.map({n: ("group" if KIND[n] == "quint" else "count") for n in order})
    S.to_csv(data / "exp28_summary.csv", index=False)
    pd.set_option("display.width", 250)
    short = ["months", "first", "last", "n_med", "n_top_med", "n_bot_med", "ls_mean", "ls_t", "ls_t_nw6",
             "ls_pos", "long_mean", "short_mean", "ex_mean", "ex_t", "ex_pos"]
    for ukey in ("pool", "listed"):
        for pname, _, _ in PERIODS:
            part = S[(S.universe == ukey) & (S.split == S.primary) & (S.period == pname)
                     & (S.variant == "all_ew")].set_index("signal").reindex(order).dropna(how="all")
            if not len(part):
                continue
            print(f"\n=== {ukey} / {pname} — all_ew, primary split: top - bottom %/mo, NW t (3 and 6 lags); "
                  f"long-only excess ===")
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
    lap("evaluation done")

    # -- batch BH over the counted family (pool) ----------------------------------------------------------------
    full = S[(S.universe == "pool") & (S.split == S.primary) & (S.period == "full")
             & (S.variant == "all_ew")].set_index("signal")
    keep, dropped = [], {}
    for s in FAMILY:
        if s not in full.index:
            dropped[s] = ("no evaluated month in the pool" if s != "RIO_Disp"
                          else f"no evaluated month in the pool: {facts['disp_legs']['reason']}")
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
    bh.to_csv(data / "exp28_bh_ls.csv")
    print(f"\n=== pool / full all_ew LS BH q ({len(keep)} counted OSAP signals) ===")
    print(bh.round(4).to_string() if len(bh) else "(none: no signal satisfies the sample rule)")
    print("not counted in the BH family: " + "; ".join(f"{k} ({v})" for k, v in dropped.items()))
    for s in keep:
        print(f"  {s}: LS t {full.loc[s].ls_t:.3f} (two-sided p = {2 * norm.sf(abs(full.loc[s].ls_t)):.4f})")

    print("\n=== group average next-month return (%), all_ew, full period ===")
    for name in order:
        for ukey in ("pool", "listed"):
            h = GRP[(GRP.signal == name) & (GRP.universe == ukey)]
            if not len(h):
                continue
            g = h.groupby("group")["ret"].mean() * 100
            cells = " ".join(f"{g.loc[d]:6.2f}" for d in g.index)
            print(f"{name:<22} {ukey:<7} months {h.month.nunique():3d}  {cells}   "
                  f"top-bottom {g.loc[g.index.max()] - g.loc[g.index.min()]:6.2f}")

    facts["counted_bh"] = keep
    facts["dropped_bh"] = dropped
    facts["not_built"] = NOT_BUILT
    (data / "exp28_facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=1, default=str),
                                           encoding="utf-8")
    print("\nwrote data/exp28_{signals.npz,monthly,groups,summary,bh_ls,degenerate}.csv, "
          "data/exp28_rio_coefs.csv, data/exp28_facts.json")
    lap("done")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
