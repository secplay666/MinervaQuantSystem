"""Experiment 18 (2026-12-27): OSAP remaining optional signals from the original list —
EarningsSurprise, RevenueSurprise, ChTax, CompEquIss, NetEquityFinance, ShareIss5Y.

Signals (direction applied so higher = better, per SignalDoc Sign):
  EarningsSurprise  Foster, Olsen & Shevlin (1984): (eps_q - eps_{q-4} - Drift) / SD, Drift = mean of
                    (eps - eps_{q-4}) over the 8 previous quarters, SD = std of the surprise over the 8
                    previous quarters; quarterly basic EPS (single quarter, from cumulative reports);
                    sign +1; price >= 5
  RevenueSurprise   Jegadeesh & Livnat (2006): same on revenue per share (single-quarter revenue /
                    shares at quarter end); sign +1; price >= 5
  ChTax             Thomas & Zhang (2011): (tax_q - tax_{q-4}) / at(FY year(q) - 2); quarterly income tax
                    (single quarter); sign +1
  CompEquIss        Daniel & Titman (2006): log(mve_t / mve_{t-60}) - 60-month buy-and-hold return;
                    sign -1; price >= 5
  NetEquityFinance  Bradshaw, Richardson & Sloan (2006): net equity financing / avg assets; sign -1;
                    PROXY: (shares issued x month-end price - shares repurchased x price - cash dividends)
                    / (0.5 (at_t + at_{t-1})); no sstk / prstkc / dv cash fields in our data
  ShareIss5Y        Daniel & Titman (2006): split/bonus-adjusted share growth t-65 -> t-5 months; sign -1

Data: data4/fin_income_q.csv (quarterly + annual income rows, company_type G, exported read-only from the
server), data4/fin_balance_fy.csv, data4/share_capital.csv, data4/dividends.csv, data3/daily_close.npz
(hfq daily close for monthly returns, month-end unadjusted close), data/panel.npz.

PIT: every report row is usable from notice_date (version 1) or max(notice_date, update_date) (version >= 2);
share_capital rows as of change_date; dividends as of ex_date; monthly signal = latest available report.

Quarterly single-quarter values: cumulative reports (一季报 = Q1, 中报 = Q1+Q2, 三季报 = Q1..Q3,
年报 = Q1..Q4); single quarter = cumulative - previous cumulative in the same fiscal year.
Quarterly lags follow OSAP's quarterly logic (lag k = k quarters back); OSAP's monthly grid with a uniform
3-month availability lag makes its 3-month lags equal to one-quarter lags. Partial history allowed for
Drift / SD (pandas skipna), same as OSAP.

Evaluation: same as exp14/exp15/exp16 (universe pool, ret_1m_oo, decile LS all_ew + 3 variants, NW t
3 lags, periods full 2018-01..2026-12, 2018-2020, 2021-2023 (IS), 2024-2026 (OOS)).

Usage: python exp18_osap_optional.py
"""
from __future__ import annotations

import math
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import false_discovery_control, norm

MIN_POOL = 200
VARIANTS = ("all_ew", "all_vw", "ex20_ew", "large_ew")
PERIODS = (("full", "2018-01", "2026-12"), ("2018-2020", "2018-01", "2020-12"),
           ("2021-2023", "2021-01", "2023-12"), ("2024-2026", "2024-01", "2026-12"))
DECILES = 10
SIGNS = {"EarningsSurprise": 1, "RevenueSurprise": 1, "ChTax": 1, "CompEquIss": -1,
         "NetEquityFinance": -1, "ShareIss5Y": -1}
RAW = ("EarningsSurprise", "RevenueSurprise", "ChTax", "CompEquIss", "NetEquityFinance", "ShareIss5Y")
NAN = float("nan")
QM = {"一季报": 3, "中报": 6, "三季报": 9, "年报": 12}
ISSUE_WORDS = ("增发", "配股", "首发", "股权激励", "期权行权", "自主行权", "债转股", "可转债", "可交换债",
               "限制性股票", "战略配售", "网下配售", "配售", "超额配售", "权证行权", "增资", "吸收合并")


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


def f(x) -> float:
    return float(x) if x is not None and np.isfinite(x) else NAN


def nanmean(vals) -> float:
    v = [x for x in vals if np.isfinite(x)]
    return float(np.mean(v)) if v else NAN


def nanstd(vals) -> float:
    v = [x for x in vals if np.isfinite(x)]
    return float(np.std(v, ddof=1)) if len(v) >= 2 else NAN


def build_shares(sc: pd.DataFrame, symbols: np.ndarray, month_dates: list[str]) -> np.ndarray:
    """Total shares outstanding as of each month-end (latest change_date <= month-end)."""
    M, N = len(month_dates), len(symbols)
    out = np.full((M, N), np.nan, dtype=np.float64)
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


def build_cfac_sc(sc: pd.DataFrame, symbols: np.ndarray, month_dates: list[str]) -> np.ndarray:
    """Cumulative bonus/transfer (送转) share-count factor as of each month-end, from share_capital rows
    whose change_reason is purely 送股上市 / 转增股上市 (factor = total_shares / previous total_shares)."""
    M, N = len(month_dates), len(symbols)
    out = np.ones((M, N), dtype=np.float64)
    sc = sc.sort_values(["symbol", "change_date"]).drop_duplicates(["symbol", "change_date"], keep="last").copy()
    sc["prev"] = sc.groupby("symbol")["total_shares"].shift(1)
    r = sc["change_reason"].fillna("")
    has = r.str.contains("送股上市|转增股上市")
    parts = r.str.split(",")
    pure = has & parts.apply(lambda ps: all(("送股上市" in p) or ("转增股上市" in p) for p in ps))
    sc["ratio"] = sc["total_shares"] / sc["prev"]
    ev = sc[pure & (sc["ratio"] > 1) & sc["ratio"].notna()]
    pos = {str(s): j for j, s in enumerate(symbols)}
    for s, g in ev.groupby("symbol", sort=False):
        j = pos.get(str(s))
        if j is None:
            continue
        d = g["change_date"].to_numpy()
        cum = np.cumprod(g["ratio"].to_numpy(float))
        idx = np.searchsorted(d, month_dates, side="right") - 1
        ok = idx >= 0
        out[ok, j] = cum[idx[ok]]
    return out


def load_quarterly(data4_dir: Path) -> pd.DataFrame:
    q = pd.read_csv(data4_dir / "fin_income_q.csv", dtype={"symbol": str})
    q["m"] = q["report_type"].map(QM)
    q = q[q["m"].notna()].copy()
    q["year"] = q["report_date"].str[:4].astype(int)
    q["qidx"] = q["year"] * 4 + (q["m"].astype(int) // 3 - 1)
    notice = pd.to_datetime(q["notice_date"])
    update = pd.to_datetime(q["update_date"])
    later = q["version"] >= 2
    q["avail"] = notice.where(~later, np.maximum(notice, update.fillna(notice))).dt.strftime("%Y-%m-%d")
    return q


def main() -> None:
    here = Path(__file__).resolve().parent
    data_dir = here / "data"
    data4_dir = here / "data4"
    panel = np.load(data_dir / "panel.npz", allow_pickle=True)
    dc = np.load(here / "data3" / "daily_close.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    symbols = np.array([str(s) for s in panel["symbols"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    month_dates = [s[:10] for s in sessions[rows]]
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    uclose = dc["uclose_m"].astype(np.float64)
    hfq = dc["close"].astype(np.float64)
    M, N = universe.shape

    sc = pd.read_csv(data4_dir / "share_capital.csv", dtype={"symbol": str})
    dv = pd.read_csv(data4_dir / "dividends.csv", dtype={"symbol": str})
    bal = pd.read_csv(data4_dir / "fin_balance_fy.csv", dtype={"symbol": str})
    bal = bal[bal["company_type"] == "G"].copy()
    notice = pd.to_datetime(bal["notice_date"])
    update = pd.to_datetime(bal["update_date"])
    bal["avail"] = notice.where(bal["version"] < 2, np.maximum(notice, update.fillna(notice))).dt.strftime("%Y-%m-%d")
    bal["fy"] = bal["report_date"].str[:4].astype(int)

    shares = build_shares(sc, symbols, month_dates)
    cfac = build_cfac_sc(sc, symbols, month_dates)
    mve = uclose * shares
    print(f"shares finite in universe: {np.isfinite(shares[universe]).mean():.4f}, "
          f"mve finite in universe: {np.isfinite(mve[universe]).mean():.4f}", flush=True)

    sig = {k: np.full((M, N), np.nan, dtype=np.float64) for k in RAW}

    # ---------------- ShareIss5Y (monthly, no statements) --------------------------------------------
    for k in range(65, M):
        s5 = shares[k - 5]
        s65 = shares[k - 65]
        c = cfac[k - 5] / cfac[k - 65]
        with np.errstate(invalid="ignore", divide="ignore"):
            v = s5 / (s65 * c) - 1.0
        v[~(np.isfinite(s5) & np.isfinite(s65) & (s65 > 0) & np.isfinite(c))] = np.nan
        sig["ShareIss5Y"][k] = v
    print("ShareIss5Y done", flush=True)

    # ---------------- CompEquIss (monthly returns + mve) ---------------------------------------------
    mret = np.full((M, N), np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        mret[1:] = hfq[rows[1:]] / hfq[rows[:-1]] - 1.0
    for k in range(60, M):
        w = mret[k - 59:k + 1]                                   # [60, N]
        ok = np.all(np.isfinite(w), axis=0) & np.isfinite(mve[k]) & np.isfinite(mve[k - 60]) & (mve[k] > 0) & (mve[k - 60] > 0)
        bh = np.prod(1.0 + np.where(np.isfinite(w), w, 0.0), axis=0) - 1.0
        v = np.full(N, np.nan)
        v[ok] = np.log(mve[k, ok] / mve[k - 60, ok]) - bh[ok]
        v[~(np.isfinite(uclose[k]) & (uclose[k] >= 5))] = np.nan
        sig["CompEquIss"][k] = v
    print("CompEquIss done", flush=True)

    # ---------------- quarterly signals ---------------------------------------------------------------
    q = load_quarterly(data4_dir)
    q = q.sort_values(["symbol", "avail", "version"])
    # events per symbol: (avail, version, qidx, cum_eps, cum_rev, cum_tax)
    qev: dict[str, list] = {}
    for rec in q.itertuples(index=False):
        qev.setdefault(rec.symbol, []).append(
            (rec.avail, int(rec.version), int(rec.qidx), float(rec.basic_eps), float(rec.revenue), float(rec.income_tax)))
    # annual total assets events per symbol: (avail, version, fy, at)
    balev: dict[str, list] = {}
    for rec in bal.itertuples(index=False):
        balev.setdefault(rec.symbol, []).append((rec.avail, int(rec.version), int(rec.fy), float(rec.total_assets)))

    # share_capital per symbol (for cshprq and NetEquityFinance), with previous shares and delta
    sc = sc.sort_values(["symbol", "change_date"]).drop_duplicates(["symbol", "change_date"], keep="last").copy()
    sc["prev"] = sc.groupby("symbol")["total_shares"].shift(1)
    sc["delta"] = sc["total_shares"] - sc["prev"]
    sc_by_sym = {s: g for s, g in sc.groupby("symbol", sort=False)}
    dv_ex = dv[dv["ex_date"].notna()].copy()
    dv_by_sym = {s: g for s, g in dv_ex.groupby("symbol", sort=False)}
    month_index = {m: k for k, m in enumerate(months)}
    pos = {str(s): j for j, s in enumerate(symbols)}

    def shares_asof(g: pd.DataFrame, date: str) -> float:
        d = g["change_date"].to_numpy()
        i = np.searchsorted(d, date, side="right") - 1
        return float(g["total_shares"].iloc[i]) if i >= 0 else NAN

    def price_at(j: int, date: str) -> float:
        ym = date[:7]
        k = month_index.get(ym)
        if k is None:
            k = int(np.searchsorted(months, ym, side="right") - 1)
        if k < 0:
            return NAN
        return float(uclose[k, j])

    n_q = 0
    for sym, j in pos.items():
        ev = qev.get(sym)
        if not ev:
            continue
        n_q += 1
        be = balev.get(sym, [])
        g_sc = sc_by_sym.get(sym)
        g_dv = dv_by_sym.get(sym)

        # precompute per-FY equity financing components (calendar-based; availability = annual report)
        nef_components = {}
        if g_sc is not None or g_dv is not None:
            fys = sorted(set(e[2] for e in be))
            for fy in fys:
                lo, hi = f"{fy - 1}-12-31", f"{fy}-12-31"
                iss = buy = 0.0
                if g_sc is not None:
                    w = g_sc[(g_sc["change_date"] > lo) & (g_sc["change_date"] <= hi)]
                    for rec in w.itertuples(index=False):
                        reason = str(rec.change_reason) if isinstance(rec.change_reason, str) else ""
                        dlt = rec.delta
                        if not np.isfinite(dlt) or dlt == 0:
                            continue
                        pr = price_at(j, rec.change_date)
                        if not np.isfinite(pr):
                            continue
                        if dlt > 0 and any(wd in reason for wd in ISSUE_WORDS) and ("回购" not in reason):
                            iss += dlt * pr
                        elif dlt < 0 and "回购" in reason:
                            buy += (-dlt) * pr
                div_amt = 0.0
                if g_dv is not None:
                    wd = g_dv[(g_dv["ex_date"] > lo) & (g_dv["ex_date"] <= hi)]
                    cp = wd["cash_per_10"].fillna(0).to_numpy(float)
                    ts = wd["total_shares"].to_numpy(float)
                    div_amt = float(np.nansum(cp / 10.0 * ts))
                nef_components[fy] = iss - buy - div_amt

        ptr, bptr = 0, 0
        latest: dict[int, tuple] = {}
        at_latest: dict[int, float] = {}
        nef_latest = NAN
        nef_fy = None
        for k in range(M):
            while ptr < len(ev) and ev[ptr][0] <= month_dates[k]:
                _, _, qi, e_, r_, t_ = ev[ptr]
                latest[qi] = (e_, r_, t_)
                ptr += 1
            while bptr < len(be) and be[bptr][0] <= month_dates[k]:
                _, _, fy, at_ = be[bptr]
                at_latest[fy] = at_
                bptr += 1
                if fy in nef_components and (fy - 1) in at_latest and np.isfinite(at_latest[fy - 1]) and np.isfinite(at_):
                    avg = 0.5 * (at_ + at_latest[fy - 1])
                    v = nef_components[fy] / avg if avg > 0 else NAN
                    nef_latest = v if (np.isfinite(v) and abs(v) <= 1) else NAN
                    nef_fy = fy
            if not latest:
                continue
            qstar = max(latest)
            # single-quarter values for qstar .. qstar-20 (the SD lags need drift terms back to qstar-20)
            need = set()
            for d in range(0, 21):
                need.add(qstar - d)
            sq = {}
            for qi in need:
                if qi not in latest:
                    continue
                e_, r_, t_ = latest[qi]
                qpos = qi % 4
                if qpos == 0:
                    sq[qi] = (e_, r_, t_)
                elif (qi - 1) in latest:
                    pe, pr, pt = latest[qi - 1]
                    sq[qi] = (e_ - pe, r_ - pr, t_ - pt)
            # --- EarningsSurprise / RevenueSurprise
            def grtemp(arr_idx, qi):
                if qi in sq and (qi - 4) in sq:
                    return sq[qi][arr_idx] - sq[qi - 4][arr_idx]
                return NAN

            def surprise(arr_idx, sd_min):
                g = grtemp(arr_idx, qstar)
                if not np.isfinite(g):
                    return NAN
                drift = nanmean([grtemp(arr_idx, qstar - d) for d in range(1, 9)])
                if not np.isfinite(drift):
                    return NAN
                es = g - drift
                es_lags = []
                for d in range(1, 9):
                    qi = qstar - d
                    gq = grtemp(arr_idx, qi)
                    if not np.isfinite(gq):
                        continue
                    dr = nanmean([grtemp(arr_idx, qi - dd) for dd in range(1, 9)])
                    if np.isfinite(dr):
                        es_lags.append(gq - dr)
                sd = nanstd(es_lags)
                if not np.isfinite(sd) or sd <= sd_min:
                    return NAN
                return es / sd

            prc_ok = np.isfinite(uclose[k, j]) and uclose[k, j] >= 5
            if prc_ok:
                sig["EarningsSurprise"][k, j] = surprise(0, 1e-10)
                # RevenueSurprise: revps(q) = single-quarter revenue / shares at quarter end
                if g_sc is not None:
                    revps = {}
                    for qi in need:
                        if qi in sq:
                            yr, qp = qi // 4, qi % 4
                            mon = (qp + 1) * 3
                            rdate = f"{yr}-{mon:02d}-{31 if mon in (3, 12) else 30}"
                            sh = shares_asof(g_sc, rdate)
                            if np.isfinite(sh) and sh > 0 and np.isfinite(sq[qi][1]):
                                revps[qi] = sq[qi][1] / sh
                    g = revps.get(qstar, NAN) - revps.get(qstar - 4, NAN) if (qstar in revps and (qstar - 4) in revps) else NAN
                    if np.isfinite(g):
                        drift = nanmean([(revps[q] - revps[q - 4]) if (q in revps and (q - 4) in revps) else NAN
                                         for q in range(qstar - 1, qstar - 9, -1)])
                        if np.isfinite(drift):
                            es = g - drift
                            es_lags = []
                            for q in range(qstar - 1, qstar - 9, -1):
                                if q in revps and (q - 4) in revps:
                                    gq = revps[q] - revps[q - 4]
                                    dr = nanmean([(revps[qq] - revps[qq - 4]) if (qq in revps and (qq - 4) in revps) else NAN
                                                  for qq in range(q - 1, q - 9, -1)])
                                    if np.isfinite(dr):
                                        es_lags.append(gq - dr)
                            sd = nanstd(es_lags)
                            if np.isfinite(sd) and sd > 1e-8:
                                sig["RevenueSurprise"][k, j] = es / sd
            # --- ChTax: (tax_q - tax_{q-4}) / at(FY year(q) - 2)
            if (qstar in sq) and ((qstar - 4) in sq):
                tq = sq[qstar][2] - sq[qstar - 4][2]
                atv = at_latest.get(qstar // 4 - 2, NAN)
                if np.isfinite(tq) and np.isfinite(atv) and atv > 0:
                    sig["ChTax"][k, j] = tq / atv
            # --- NetEquityFinance proxy (latest available annual report)
            sig["NetEquityFinance"][k, j] = nef_latest

    print(f"quarterly loop: {n_q} symbols", flush=True)
    for name in RAW:
        sig[name] = sig[name] * SIGNS[name]
    np.savez_compressed(data_dir / "exp18_signals.npz", **{k: v.astype(np.float32) for k, v in sig.items()},
                        months=months)

    print("\nsignal coverage (first month with >= 200 names in the universe):", flush=True)
    for name in RAW:
        s = sig[name]
        cov = (np.isfinite(s) & universe & np.isfinite(ret)).sum(axis=1)
        ok_m = cov >= 200
        if ok_m.any():
            print(f"  {name:<20} {months[int(np.flatnonzero(ok_m)[0])]}  months with >=200: {int(ok_m.sum())}",
                  flush=True)
        else:
            print(f"  {name:<20} never >= 200", flush=True)

    # -- evaluation -------------------------------------------------------------------------------------
    recs, dec_rows = [], []
    for k in range(M):
        base = universe[k] & np.isfinite(ret[k])
        if base.sum() < MIN_POOL:
            continue
        capk = cap[k]
        for name in RAW:
            s = sig[name]
            ok = base & np.isfinite(s[k]) & np.isfinite(capk) & (capk > 0)
            if ok.sum() < MIN_POOL:
                continue
            idx = np.flatnonzero(ok)
            v, r, c = s[k, idx], ret[k, idx], capk[idx]
            for variant in VARIANTS:
                if variant == "all_ew":
                    sel = np.arange(len(idx)); w = None
                elif variant == "all_vw":
                    sel = np.arange(len(idx)); w = c
                elif variant == "ex20_ew":
                    sel = np.flatnonzero(c > np.quantile(c, 0.20)); w = None
                else:
                    sel = np.flatnonzero(c >= np.quantile(c, 2.0 / 3.0)); w = None
                if len(sel) < 50:
                    continue
                vs = v[sel]

                def wmean(ix):
                    return float(np.average(r[ix], weights=w[ix])) if w is not None else float(r[ix].mean())

                order = sel[np.argsort(vs, kind="stable")]
                chunks = np.array_split(order, DECILES)
                top, bot = chunks[-1], chunks[0]
                recs.append({"month": months[k], "signal": name, "variant": variant, "n": len(sel),
                             "long": wmean(top), "short": wmean(bot), "ls": wmean(top) - wmean(bot),
                             "bench": wmean(sel), "long_excess": wmean(top) - wmean(sel)})
                if variant == "all_ew":
                    for d, ch in enumerate(chunks):
                        dec_rows.append({"month": months[k], "signal": name, "decile": d + 1,
                                         "ret": float(r[ch].mean())})
    D = pd.DataFrame(recs)
    D.to_csv(data_dir / "exp18_monthly.csv", index=False)
    DEC = pd.DataFrame(dec_rows)
    DEC.to_csv(data_dir / "exp18_deciles.csv", index=False)

    out = []
    for (name, variant), g in D.groupby(["signal", "variant"], sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            out.append({"signal": name, "variant": variant, "period": pname, "months": len(w),
                        "ls_mean": w.ls.mean() * 100, "ls_t": nw_tstat(w.ls.to_numpy()),
                        "ls_pos": (w.ls > 0).mean() * 100,
                        "long_mean": w.long.mean() * 100, "bench_mean": w.bench.mean() * 100,
                        "ex_mean": w.long_excess.mean() * 100, "ex_t": nw_tstat(w.long_excess.to_numpy()),
                        "ex_pos": (w.long_excess > 0).mean() * 100})
    S = pd.DataFrame(out)
    S.to_csv(data_dir / "exp18_summary.csv", index=False)

    pd.set_option("display.width", 250)
    for pname, _, _ in PERIODS:
        part = S[(S.period == pname) & (S.variant == "all_ew")].set_index("signal").reindex(list(RAW)).dropna(how="all")
        print(f"\n=== {pname} — all_ew: decile LS (top - bottom, %/mo, NW t) and long-only excess (%, t) ===")
        print(part[["months", "ls_mean", "ls_t", "ls_pos", "long_mean", "ex_mean", "ex_t", "ex_pos"]].round(2).to_string())
    for variant in VARIANTS[1:]:
        part = S[(S.period == "full") & (S.variant == variant)].set_index("signal").reindex(list(RAW)).dropna(how="all")
        print(f"\n=== full — {variant}: LS (%, t) / long excess (%, t) ===")
        print(part[["months", "ls_mean", "ls_t", "ex_mean", "ex_t"]].round(2).to_string())

    sub = S[(S.period == "full") & (S.variant == "all_ew")].set_index("signal").reindex(list(RAW)).dropna(subset=["ls_t"])
    qv = false_discovery_control(2 * norm.sf(np.abs(sub.ls_t.to_numpy())))
    bh = pd.DataFrame({"ls_t": sub.ls_t, "bh_q_ls": qv})
    bh.to_csv(data_dir / "exp18_bh_ls.csv")
    print("\n=== full all_ew LS BH q ===")
    print(bh.round(3).to_string())

    print("\n=== decile average next-month return (%), all_ew, full period ===")
    for name in RAW:
        g = DEC[DEC.signal == name].groupby("decile")["ret"].mean() * 100
        if len(g) == 10:
            print(f"{name:<20} " + " ".join(f"{g[d]:6.2f}" for d in range(1, 11)) + f"   D10-D1 {g[10]-g[1]:6.2f}")
    print("\nwrote exp18_monthly.csv, exp18_summary.csv, exp18_deciles.csv, exp18_signals.npz")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
