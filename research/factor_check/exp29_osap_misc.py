"""Experiment 29 (2026-12-29): OSAP leftovers, batch 17 — the signals of the small categories (Trading, Price,
Other) that the data now allow. Six family signals, all with a direction fixed by SignalDoc Sign; the stored
signal is raw * Sign, so a higher value always means a higher expected return.

  ShortInterest  Dechow et al. (2001): short interest / shares outstanding; sign -1; quintiles (LS Quantile 0.2)
  betaVIX        Ang et al. (2006): coefficient on the daily change in the VIX of a regression of the daily
                 stock return on the market return and the VIX change, month t daily data, >= 15 observations;
                 sign -1; quintiles (LS Quantile 0.2)
  FirmAge        Barry & Brown (1984): months since the listing date; sign -1; deciles (LS Quantile is missing)
  Herf           Hou & Robinson (2006): three-year average of the three-digit industry Herfindahl index of
                 revenue; sign -1; quintiles (LS Quantile 0.2)
  HerfAsset      the same with total assets instead of revenue; sign -1; quintiles (LS Quantile 0.2)
  HerfBE         the same with book equity instead of revenue; sign -1; quintiles (LS Quantile 0.2)

Checks (not counted in the BH family): <signal>_d10 for the five quintile signals, the same value in ten
groups instead of five (the rule of exp14-exp23, for comparison with the earlier batches); the alternative
definitions listed under each signal below.

Data:
  data5/em_margin_monthend.csv   securities-lending balance (RQYL, shares) on the second-to-last trading day of
                                 every month 2013-01..2026-12 (Eastmoney), fetched 2026-12-29
  data6/vix_daily.csv            CBOE S&P 100 volatility index (VXOCLS, 1986-01..2021-09) and S&P 500 volatility
                                 index (VIXCLS, 1990-01..2026-12) from FRED, converted by convert_fred.py
  data6/industry_sw.csv          Shenwan industry table with all three levels (export_group6.py, server read-only)
  data4/instruments.csv          listing dates; data5/company_profile.csv founding dates
  data4/fin_{income,balance}_ext_q.csv  annual statements 2005-2025 (revenue, total assets, book equity)
  data4/share_capital.csv        total shares; data3/daily_close.npz hfq daily close; data2/index_bars.csv H00300

Definitions, and where they differ from the originals (OSAP source code could not be downloaded):
  ShortInterest  the original uses the mid-month observation of a bi-weekly series; we have the month-end
                 (second-to-last session) balance, published after that session's close and therefore known
                 when the portfolio is formed at the next open. Denominator = total shares known at the month
                 end (change_date and notice_date both <= month end). A listed stock without a row in the
                 lending file is not a lending target and has no short position: 0 (check ShortInterest_elig
                 keeps only stocks with a row, ShortInterest_float uses the vendor's own float-share
                 denominator, ShortInterest_lag1 uses the previous month's balance).
  betaVIX        market = H00300 total return, rf = 0 (no risk-free series). The US series closes hours after
                 the A-share close of the same calendar date, so session d uses the change between the last two
                 US closes strictly before d (no look-ahead). The definition's S&P 100 index (VXO) ends
                 2021-09-23: the main signal stops at the 2021-09 month end; betaVIX_vix uses the S&P 500
                 index over the whole sample and betaVIX_splice switches from VXO to VIX after 2021-09.
  FirmAge        CRSP coverage start ~ listing date. The exchcd == 1 (NYSE) filter has no A-share equivalent.
                 FirmAge_found uses the founding date instead (missing for 1,624 of 5,901 symbols).
  Herf family    three-digit SIC -> Shenwan level 3 (337 names among the latest rows, 338 in the table;
                 level 2 as a check). The industry table holds
                 level-3 names with a valid date range only from 2021-12 on, so the main signal uses each
                 firm's latest level-3 name for its whole history (a back-cast: today's classification applied
                 to 2006); Herf_pit uses the level-3 classification valid at each month end from 2021-07 on
                 and Herf_l1pit the level-1 classification valid at each month end over the whole sample
                 (31 industries: coarser than three-digit SIC, but genuinely point in time). The
                 index is computed over every firm with a statement for the fiscal year (not only the pool).
                 Regulated industries (SIC 4000s / 4900-4999) -> Shenwan level 1 交通运输 / 公用事业, excluded.
                 The latest fiscal year used at a month end is fixed by the calendar (FY y is used from the
                 June month end of y+1, two months after the April 30 deadline), because the vendor notice
                 dates of the extended files are late for a large share of firms (exp21_robust); Herf_notice
                 uses the notice dates instead (a firm enters the index only once its own statement is
                 known). The three-year average is the mean of the available years of the last three (at
                 least two); Herf_3yr requires all three. A group needs at least 5 firms.

Evaluation: same as exp14-exp28 (universe pool, ret_1m_oo, top - bottom, all_ew + 3 variants, NW t 3 lags);
periods full / 2006-2012 / 2013-2020 / 2021-2023 (IS) / 2024-2026 (OOS). Two splits for every signal: "count"
(equal-count groups) and "break" (>= the upper quantile vs <= the lower quantile, the month is dropped when
the two quantiles coincide). Primary split, fixed before the run: "break" for the signals with large tie
masses (ShortInterest, the Herf family, whose value is constant inside an industry) and "count" for betaVIX
and FirmAge; both splits are reported for every signal. FirmAge and ShortInterest are also evaluated on
"listed" = every listed A-share, because the pool has no stock listed for less than 250 sessions.

Usage: python exp29_osap_misc.py
"""
from __future__ import annotations

import json
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import false_discovery_control, norm

HERE = Path(__file__).resolve().parent
MIN_POOL = 200
MIN_POOL_LOOSE = 40
MIN_POOL_THIN = 20
MIN_GROUP = 15
MIN_MONTHS_BH = 50
MIN_MONTHS_PRE2021 = 12
VARIANTS = ("all_ew", "all_vw", "ex20_ew", "large_ew")
PERIODS = (("full", "2006-01", "2026-12"), ("2006-2012", "2006-01", "2012-12"),
           ("2013-2020", "2013-01", "2020-12"), ("2021-2023", "2021-01", "2023-12"),
           ("2024-2026", "2024-01", "2026-12"))
FAMILY = ["ShortInterest", "betaVIX", "FirmAge", "Herf", "HerfAsset", "HerfBE"]
CHECKS = ["ShortInterest_elig", "ShortInterest_float", "ShortInterest_lag1", "ShortInterest_d10",
          "betaVIX_vix", "betaVIX_splice", "betaVIX_d10",
          "FirmAge_found",
          "Herf_l2", "Herf_3yr", "Herf_notice", "Herf_pit", "Herf_l1pit", "Herf_d10", "HerfAsset_d10",
          "HerfBE_d10"]
DECILE_CHECKS = ["ShortInterest_d10", "betaVIX_d10", "Herf_d10", "HerfAsset_d10", "HerfBE_d10"]
SIGN = {"ShortInterest": -1, "betaVIX": -1, "FirmAge": -1, "Herf": -1, "HerfAsset": -1, "HerfBE": -1,
        "ShortInterest_elig": -1, "ShortInterest_float": -1, "ShortInterest_lag1": -1,
        "betaVIX_vix": -1, "betaVIX_splice": -1, "FirmAge_found": -1,
        "Herf_l2": -1, "Herf_3yr": -1, "Herf_notice": -1, "Herf_pit": -1, "Herf_l1pit": -1}
SIGN.update({n: -1 for n in DECILE_CHECKS})
# OSAP LS Quantile: 0.2 -> five groups; missing (FirmAge) -> ten groups, the rule of exp14-exp23
NQ = {n: (10 if n.startswith("FirmAge") or n in DECILE_CHECKS else 5) for n in FAMILY + CHECKS}
# signals whose value has large tie masses: zero short interest, or one value per industry
PRIMARY = {n: ("break" if n.startswith(("ShortInterest", "Herf")) else "count") for n in FAMILY + CHECKS}
LISTED_SIGNALS = {n for n in FAMILY + CHECKS if n.startswith(("FirmAge", "ShortInterest"))}
LOOSE: set[str] = set()
THIN: set[str] = set()
REGULATED_L1 = {"交通运输", "公用事业"}     # proxy for OSAP's SIC 4011/4210/4213/4512/4812/4813/4900-4999
BETA_VIX_MINOBS = 15
HHI_MIN_FIRMS = 5
PIT_START = "2021-07"                        # first month end with a level-3 name valid at that date
NAN = float("nan")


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


def build_shares_pit(sc: pd.DataFrame, symbols: np.ndarray, month_dates: np.ndarray) -> np.ndarray:
    """Total shares outstanding known at each month end: among the rows whose change date and notice date are
    both on or before the month end, the one with the latest change date. (Sorting by availability instead
    would pick a stale number: e.g. 000001 has a 2011-06-30 periodic-report row carrying the pre-placement
    share count whose notice date, 2011-08-18, is later than that of the 2011-08-05 placement row.)"""
    out = np.full((len(month_dates), len(symbols)), np.nan, dtype=np.float64)
    sc = sc.copy()
    sc["change_date"] = pd.to_datetime(sc.change_date, errors="coerce")
    sc["notice_date"] = pd.to_datetime(sc.notice_date, errors="coerce")
    sc["total_shares"] = pd.to_numeric(sc.total_shares, errors="coerce")
    sc = sc[sc.change_date.notna() & sc.total_shares.notna()].copy()
    sc["avail"] = sc[["change_date", "notice_date"]].max(axis=1)
    sc = sc.sort_values(["symbol", "change_date", "avail"]).drop_duplicates(["symbol", "change_date"], keep="last")
    pos = {str(s): j for j, s in enumerate(symbols)}
    for s, g in sc.groupby("symbol", sort=False):
        j = pos.get(str(s))
        if j is None:
            continue
        cd = g.change_date.to_numpy("datetime64[ns]")
        av = g.avail.to_numpy("datetime64[ns]")
        v = g.total_shares.to_numpy(float)
        idx = np.searchsorted(cd, month_dates, side="right") - 1
        late = (idx >= 0) & (av[np.maximum(idx, 0)] > month_dates)
        for i in np.flatnonzero(late):          # the latest change is not known yet: walk back
            k = int(idx[i])
            while k >= 0 and av[k] > month_dates[i]:
                k -= 1
            idx[i] = k
        ok = idx >= 0
        out[ok, j] = v[idx[ok]]
    return out


def lagged_change(sess_days: np.ndarray, us_days: np.ndarray, level: np.ndarray) -> np.ndarray:
    """Change of a US daily series between its last two observations strictly before each session date."""
    idx = np.searchsorted(us_days, sess_days, side="left") - 1
    out = np.full(len(sess_days), np.nan)
    ok = idx >= 1
    a, b = level[idx[ok]], level[idx[ok] - 1]
    out[ok] = a - b
    return out


def ols_last_coef(Y: np.ndarray, X: np.ndarray, minobs: int) -> np.ndarray:
    """Coefficient on the last column of X in the OLS of each column of Y [S, N] on X [S, p] (intercept in X).
    Rows where X is incomplete are dropped for every stock; a stock needs >= minobs finite Y values."""
    S, N = Y.shape
    okrow = np.isfinite(X).all(axis=1)
    if okrow.sum() < minobs:
        return np.full(N, np.nan)
    Yk, Xk = Y[okrow], X[okrow]
    n = np.isfinite(Yk).sum(0)
    idx = np.flatnonzero(n >= minobs)
    out = np.full(N, np.nan)
    if len(idx) == 0:
        return out
    XtX = Xk.T @ Xk
    Yz = np.where(np.isfinite(Yk[:, idx]), Yk[:, idx], 0.0)
    try:
        B = np.linalg.solve(XtX, (Yz.T @ Xk).T).T
    except np.linalg.LinAlgError:
        return out
    out[idx] = B[:, -1]
    return out


def hhi(ok: np.ndarray, x: np.ndarray, fi: np.ndarray, g: np.ndarray, n_fy: int, n_g: int,
        min_firms: int = HHI_MIN_FIRMS) -> tuple[np.ndarray, np.ndarray]:
    """Herfindahl index sum(x^2) / sum(x)^2 by (fiscal year, group) and the number of firms behind it."""
    flat = fi[ok] * n_g + g[ok]
    size = n_fy * n_g
    s1 = np.bincount(flat, weights=x[ok], minlength=size).reshape(n_fy, n_g)
    s2 = np.bincount(flat, weights=x[ok] ** 2, minlength=size).reshape(n_fy, n_g)
    n = np.bincount(flat, minlength=size).reshape(n_fy, n_g)
    with np.errstate(invalid="ignore", divide="ignore"):
        H = np.where((n >= min_firms) & (s1 > 0), s2 / (s1 * s1), np.nan)
    return H, n


def roll3(H: np.ndarray, years: int) -> np.ndarray:
    """Mean of the available values among fiscal years f-2..f (at least `years` of them)."""
    out = np.full_like(H, np.nan)
    for i in range(H.shape[0]):
        w = H[max(i - 2, 0):i + 1]
        n = np.isfinite(w).sum(0)
        out[i] = np.where(n >= years, np.where(np.isfinite(w), w, 0.0).sum(0) / np.maximum(n, 1), np.nan)
    return out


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
                s = sig[name][k].astype(np.float64)
                ok = base & np.isfinite(s) & np.isfinite(capk) & (capk > 0)
                if ok.sum() < (MIN_POOL_THIN if name in THIN else MIN_POOL_LOOSE if name in LOOSE else MIN_POOL):
                    continue
                idx = np.flatnonzero(ok)
                v, r, c = s[idx], ret[k, idx], capk[idx]
                nq = NQ[name]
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
                        if len(top) < MIN_GROUP or len(bot) < MIN_GROUP:
                            continue
                        recs.append({"month": months[k], "signal": name, "universe": ukey, "variant": variant,
                                     "split": split, "n": len(sel), "n_top": len(top), "n_bot": len(bot),
                                     "long": wmean(top), "short": wmean(bot), "ls": wmean(top) - wmean(bot),
                                     "bench": wmean(sel), "long_excess": wmean(top) - wmean(sel)})
    deg_cols = ["month", "signal", "universe", "variant", "n", "breakpoint", "share_at_breakpoint"]
    return (pd.DataFrame(recs), pd.DataFrame(grp_rows),
            pd.DataFrame(deg_rows) if deg_rows else pd.DataFrame(columns=deg_cols))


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
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    M, N = universe.shape
    spos = {s: j for j, s in enumerate(symbols)}
    mend = pd.to_datetime([str(s) for s in sessions[rows]]).to_numpy("datetime64[ns]")
    mend_days = mend.astype("datetime64[D]").astype("int64")
    ym = np.array([s[:7] for s in sessions])
    facts: dict = {"panel_months": int(M), "panel_first": str(months[0]), "panel_last": str(months[-1])}

    # -- shares and listing status ----------------------------------------------------------------------------
    sc = pd.read_csv(HERE / "data4" / "share_capital.csv", dtype={"symbol": str})
    shares_p = build_shares_pit(sc, symbols, mend)
    inst = pd.read_csv(HERE / "data4" / "instruments.csv", dtype={"symbol": str})
    inst["list_date"] = pd.to_datetime(inst.list_date, errors="coerce")
    inst["delist_date"] = pd.to_datetime(inst.delist_date, errors="coerce")
    inst = inst.set_index("symbol").reindex(symbols)
    ld, dl = inst.list_date, inst.delist_date
    listed_p = ((ld.isna().to_numpy()[None, :] | (mend[:, None] >= ld.to_numpy("datetime64[ns]")[None, :]))
                & (dl.isna().to_numpy()[None, :] | (mend[:, None] <= dl.to_numpy("datetime64[ns]")[None, :])))
    listed_u = listed_p & np.isfinite(cap) & (cap > 0) & np.isfinite(ret)
    facts["listed_median_names"] = int(np.median(listed_u.sum(axis=1)))
    facts["list_date_missing"] = int(ld.isna().sum())
    lap("shares / listing ready")

    raw: dict[str, np.ndarray] = {}

    # -- ShortInterest ------------------------------------------------------------------------------------------
    mg = pd.read_csv(HERE / "data5" / "em_margin_monthend.csv", dtype={"SECUCODE": str},
                     usecols=["SECUCODE", "DATE", "RQYL", "SZ", "SPJ"])
    mg["symbol"] = mg.SECUCODE.str[:6]
    mg = mg[mg.symbol.isin(spos)].copy()
    kpos = {m: i for i, m in enumerate(months)}
    mg["k"] = mg.DATE.str[:7].map(kpos)
    mg = mg[mg.k.notna()].copy()
    assert not mg.duplicated(["symbol", "DATE"]).any(), "duplicate (symbol, date) in the lending file"
    mkk, mjj = mg.k.to_numpy(int), mg.symbol.map(spos).to_numpy(int)
    lent = np.zeros((M, N))
    np.maximum.at(lent, (mkk, mjj), pd.to_numeric(mg.RQYL, errors="coerce").to_numpy(float))
    has_row = np.zeros((M, N), dtype=bool)
    has_row[mkk, mjj] = True
    fsz = np.full((M, N), np.nan)       # the vendor's float shares = float market value (SZ) / close (SPJ)
    with np.errstate(invalid="ignore", divide="ignore"):
        fsz[mkk, mjj] = (pd.to_numeric(mg.SZ, errors="coerce").to_numpy(float)
                         / pd.to_numeric(mg.SPJ, errors="coerce").to_numpy(float))
    with np.errstate(invalid="ignore", divide="ignore"):
        si = np.where(shares_p > 0, lent / shares_p, np.nan)
    first_k = int(mg.k.min())
    facts["margin_first_panel_month"] = str(months[first_k])
    no_data = np.arange(M) < first_k
    si = np.where(listed_p & ~no_data[:, None], np.nan_to_num(si, nan=0.0), np.nan)
    raw["ShortInterest"] = si
    raw["ShortInterest_elig"] = np.where(listed_p & has_row, si, np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        raw["ShortInterest_float"] = np.where(listed_p & ~no_data[:, None],
                                              np.where(has_row & (fsz > 0), lent / fsz, 0.0), np.nan)
    raw["ShortInterest_lag1"] = np.vstack([np.full((1, N), np.nan), si[:-1]])
    facts["margin_rows"] = int(len(mg))
    facts["margin_symbols"] = int(mg.symbol.nunique())
    facts["margin_first"] = str(mg.DATE.min())
    facts["margin_last"] = str(mg.DATE.max())
    facts["margin_months"] = int(mg.DATE.str[:7].nunique())
    yr = np.array([m[:4] for m in months])
    in_pool = has_row & universe
    by_year = {}
    for y in sorted(set(yr)):
        w = yr == y
        if not in_pool[w].any():
            continue
        by_year[str(y)] = {
            "months": int(w.sum()),
            "pool_eligible": float(np.median(in_pool[w].sum(axis=1))),
            "pool_zero_share": float(np.mean((si[w][universe[w]] == 0))),
            "listed_eligible": float(np.median((has_row & listed_p)[w].sum(axis=1))),
            "listed_zero_share": float(np.mean((si[w][listed_p[w]] == 0))),
            "balance_bn_shares": float(np.median(lent[w].sum(axis=1)) / 1e9),
        }
    facts["margin_by_year"] = by_year
    j, kq = spos["000001"], int(np.flatnonzero(months == "2013-01")[0])
    row = mg[(mg.symbol == "000001") & (mg.DATE == "2013-01-30")].iloc[0]
    facts["check_000001"] = {"month": "2013-01", "date": str(row.DATE), "rqyl": float(row.RQYL),
                             "total_shares": float(shares_p[kq, j]),
                             "vendor_float_shares": float(row.SZ / row.SPJ),
                             "si_pct": float(si[kq, j] * 100), "si_float_pct": float(lent[kq, j] / (row.SZ / row.SPJ) * 100)}
    lap(f"ShortInterest built: {len(mg)} rows, {mg.DATE.str[:7].nunique()} months {mg.DATE.min()}..{mg.DATE.max()}; "
        f"000001 at 2013-01: {row.RQYL:.0f} / {shares_p[kq, j]:.0f} = {si[kq, j] * 100:.4f}%")

    # -- betaVIX ------------------------------------------------------------------------------------------------
    close = dc["close"]
    prev = np.vstack([np.full((1, N), np.nan, np.float32), close[:-1]])
    with np.errstate(invalid="ignore", divide="ignore"):
        dret = (close / prev - 1.0).astype(np.float32)
    del prev, close
    ib = pd.read_csv(HERE / "data2" / "index_bars.csv")
    h = ib[ib["symbol"] == "H00300"].sort_values("trade_date")
    hs = pd.Series(h["close"].to_numpy(float), index=h["trade_date"].astype(str).str[:10].to_numpy())
    mkt_close = hs.reindex(sessions).to_numpy(float)
    assert np.isfinite(mkt_close).all(), "index close has NaN on a session"
    idx_full = np.concatenate([[float(hs.loc["2004-12-31"])], mkt_close])
    mkt_d = idx_full[1:] / idx_full[:-1] - 1.0
    vx = pd.read_csv(HERE / "data6" / "vix_daily.csv")
    us_days = pd.to_datetime(vx.date).to_numpy("datetime64[D]")
    assert (us_days[1:] > us_days[:-1]).all(), "vix_daily.csv is not sorted by date"
    vxo = pd.to_numeric(vx.vxo, errors="coerce").to_numpy(float)
    vix = pd.to_numeric(vx.vix, errors="coerce").to_numpy(float)
    sess_days = pd.to_datetime(sessions).to_numpy("datetime64[D]")
    dvxo = lagged_change(sess_days, us_days, vxo)
    dvix = lagged_change(sess_days, us_days, vix)
    dsp = np.where(np.isfinite(dvxo), dvxo, dvix)
    bv = {key: np.full((M, N), np.nan) for key in ("betaVIX", "betaVIX_vix", "betaVIX_splice")}
    for k, mlab in enumerate(months):
        sel = np.flatnonzero(ym == mlab)
        Y = dret[sel].astype(np.float64)
        for key, dv in (("betaVIX", dvxo), ("betaVIX_vix", dvix), ("betaVIX_splice", dsp)):
            X = np.column_stack([np.ones(len(sel)), mkt_d[sel], dv[sel]])
            bv[key][k] = ols_last_coef(Y, X, BETA_VIX_MINOBS)
    # hand check: 600519 at 2020-06, the same regression done one stock at a time
    j, kq = spos["600519"], int(np.flatnonzero(months == "2020-06")[0])
    sel = np.flatnonzero(ym == "2020-06")
    Xh = np.column_stack([np.ones(len(sel)), mkt_d[sel], dvxo[sel]])
    yh = dret[sel, j].astype(np.float64)
    okh = np.isfinite(yh) & np.isfinite(Xh).all(axis=1)
    bh = np.linalg.lstsq(Xh[okh], yh[okh], rcond=None)[0]
    assert okh.sum() >= BETA_VIX_MINOBS, f"hand check has only {okh.sum()} observations"
    assert abs(bh[2] - bv["betaVIX"][kq, j]) < 1e-8, f"betaVIX hand check differs: {bh[2]} vs {bv['betaVIX'][kq, j]}"
    del dret
    raw.update(bv)
    okm = np.isfinite(bv["betaVIX"]).any(axis=1)
    facts["vxo_first"] = str(pd.Timestamp(us_days[np.isfinite(vxo)].min()))
    facts["vxo_last"] = str(pd.Timestamp(us_days[np.isfinite(vxo)].max()))
    facts["vix_first"] = str(pd.Timestamp(us_days[np.isfinite(vix)].min()))
    facts["vix_last"] = str(pd.Timestamp(us_days[np.isfinite(vix)].max()))
    facts["vxo_obs"] = int(np.isfinite(vxo).sum())
    facts["vix_obs"] = int(np.isfinite(vix).sum())
    facts["betavix_first"] = str(months[int(np.argmax(okm))])
    facts["betavix_last"] = str(months[len(months) - 1 - int(np.argmax(okm[::-1]))])
    facts["betavix_months"] = int(okm.sum())
    w = (sess_days >= np.datetime64("2006-01-01")) & (sess_days <= np.datetime64("2021-09-23"))
    facts["vxo_vix_change_corr"] = float(pd.Series(dvxo[w]).corr(pd.Series(dvix[w])))
    wu = (us_days >= np.datetime64("2006-01-01")) & (us_days <= np.datetime64("2021-09-23"))
    facts["vxo_vix_level_corr"] = float(pd.Series(vxo[wu]).corr(pd.Series(vix[wu])))
    facts["vxo_vix_overlap_days"] = int(wu.sum())
    facts["check_600519"] = {"month": "2020-06", "sessions": int(okh.sum()), "b0": float(bh[0]), "b1": float(bh[1]),
                             "b2": float(bh[2]), "b2_vix": float(bv["betaVIX_vix"][kq, j])}
    lap(f"betaVIX built: VXO {facts['vxo_first']}..{facts['vxo_last']} ({facts['betavix_months']} panel months), "
        f"VIX {facts['vix_first']}..{facts['vix_last']}; 600519 at 2020-06: n={okh.sum()}, b={bh[2]:.4f}")

    # -- FirmAge -------------------------------------------------------------------------------------------------
    mend_m = mend.astype("datetime64[M]").astype(int)
    age = mend_m[:, None] - ld.to_numpy("datetime64[M]").astype(int)[None, :]
    raw["FirmAge"] = np.where(listed_p & ld.notna().to_numpy()[None, :], age.astype(float), np.nan)
    prof = pd.read_csv(HERE / "data5" / "company_profile.csv", dtype={"symbol": str}).set_index("symbol").reindex(symbols)
    fd = pd.to_datetime(prof.found_date, errors="coerce")
    facts["found_date_missing"] = int(fd.isna().sum())
    raw["FirmAge_found"] = np.where(listed_p & fd.notna().to_numpy()[None, :],
                                    mend_m[:, None] - fd.to_numpy("datetime64[M]").astype(int)[None, :], np.nan)
    j, kq = spos["600519"], int(np.flatnonzero(months == "2024-06")[0])
    facts["check_600519_age"] = {"month": "2024-06", "list_date": str(ld.iloc[j].date()),
                                 "found_date": str(fd.iloc[j].date()),
                                 "age_months": float(raw["FirmAge"][kq, j]),
                                 "age_found_months": float(raw["FirmAge_found"][kq, j])}
    lap("FirmAge built")

    # -- Herf family --------------------------------------------------------------------------------------------
    ind = pd.read_csv(HERE / "data6" / "industry_sw.csv", dtype={"symbol": str})
    ind["start_date"] = pd.to_datetime(ind.start_date, errors="coerce")
    ind["end_date"] = pd.to_datetime(ind.end_date, errors="coerce")
    assert ind.start_date.notna().all() and not ind.duplicated(["symbol", "start_date"]).any()
    ind = ind.sort_values(["symbol", "start_date"]).reset_index(drop=True)
    last = ind.groupby("symbol", sort=False).tail(1).set_index("symbol")
    facts["industry_rows"] = int(len(ind))
    facts["industry_symbols"] = int(len(last))
    facts["industry_l3_names"] = int(last.l3_name.nunique())
    facts["industry_l2_names"] = int(last.l2_name.nunique())
    facts["industry_l3_missing_latest"] = int(last.l3_name.isna().sum())
    facts["industry_versions_latest"] = {str(k): int(v) for k, v in last.sw_version.value_counts().items()}

    inc = pd.read_csv(HERE / "data4" / "fin_income_ext_q.csv", dtype={"symbol": str},
                      usecols=["symbol", "report_date", "report_type", "notice_date", "revenue"])
    inc = inc[inc.report_type == "年报"].copy()
    inc["rev"] = pd.to_numeric(inc.revenue, errors="coerce").to_numpy(float)
    inc = inc[np.isfinite(inc["rev"].to_numpy()) & (inc["rev"].to_numpy() > 0)].copy()
    assert not inc.duplicated(["symbol", "report_date"]).any(), "duplicate annual income rows"
    bal = pd.read_csv(HERE / "data4" / "fin_balance_ext_q.csv", dtype={"symbol": str},
                      usecols=["symbol", "report_date", "report_type", "notice_date", "total_assets",
                               "parent_equity", "other_equity_instruments", "preferred_shares", "perpetual_bonds"])
    bal = bal[bal.report_type == "年报"].copy()
    bal["at"] = pd.to_numeric(bal.total_assets, errors="coerce").to_numpy(float)
    pe = pd.to_numeric(bal.parent_equity, errors="coerce").to_numpy(float)
    oei = pd.to_numeric(bal.other_equity_instruments, errors="coerce").to_numpy(float)
    other = np.where(np.isfinite(oei), oei,
                     np.nan_to_num(pd.to_numeric(bal.preferred_shares, errors="coerce").to_numpy(float))
                     + np.nan_to_num(pd.to_numeric(bal.perpetual_bonds, errors="coerce").to_numpy(float)))
    bal["ceq"] = pe - other
    bal = bal[np.isfinite(bal["at"].to_numpy()) & (bal["at"].to_numpy() > 0)].copy()
    assert not bal.duplicated(["symbol", "report_date"]).any(), "duplicate annual balance rows"
    ann = inc[["symbol", "report_date", "rev", "notice_date"]].merge(
        bal[["symbol", "report_date", "at", "ceq", "notice_date"]], on=["symbol", "report_date"], how="outer",
        suffixes=("_i", "_b"))
    ann["notice_date_i"] = ann.notice_date_i.fillna(ann.notice_date_b)
    ann["notice_date_b"] = ann.notice_date_b.fillna(ann.notice_date_i)
    assert (ann.report_date.str[5:] == "12-31").all(), "an annual report is not dated 12-31"
    ann["fy"] = ann.report_date.str[:4].astype(int)
    FY = sorted(ann.fy.unique())
    fy0, n_fy = FY[0], len(FY)
    ann["fi"] = ann.fy - fy0
    usym = np.array(sorted(set(ann.symbol)))
    upos = {s: i for i, s in enumerate(usym)}
    ann["u"] = ann.symbol.map(upos).to_numpy(int)
    pidx = pd.Index(usym).get_indexer(symbols)        # panel position -> position in usym (-1: none)
    upidx = pd.Index(symbols).get_indexer(usym)       # position in usym -> panel position (-1: not in panel)
    facts["panel_symbols_without_statement"] = int((pidx < 0).sum())
    facts["panel_pool_stock_months_without_statement"] = int((universe & (pidx < 0)[None, :]).sum())

    def pmap(a, fill):
        """a looked up at pidx, with one extra slot at the end for the symbols without a statement."""
        return np.append(a, fill)[np.where(pidx >= 0, pidx, len(usym))]
    ann_u = ann.u.to_numpy(int)
    ann_fi = ann.fi.to_numpy(int)
    NEVER = np.iinfo(np.int64).max

    rd_days = pd.to_datetime(ann.report_date).to_numpy("datetime64[D]").astype("int64")

    def notices(col: str) -> tuple[np.ndarray, int, int]:
        d = pd.to_datetime(ann[col], errors="coerce").to_numpy("datetime64[D]").astype("int64")
        missing = d == np.iinfo(np.int64).min
        early = ~missing & (d < rd_days)
        return np.where(missing | early, rd_days + 120, d), int(missing.sum()), int(early.sum())

    (nd_i, miss_i, early_i), (nd_b, miss_b, early_b) = notices("notice_date_i"), notices("notice_date_b")
    facts["notice_missing"] = {"income": miss_i, "balance": miss_b}
    facts["notice_before_report"] = {"income": early_i, "balance": early_b}
    years = np.array([int(m[:4]) for m in months])
    mons = np.array([int(m[5:7]) for m in months])
    yk = np.where(mons >= 6, years - 1, years - 2) - fy0          # latest fiscal year usable at each month end
    facts["statement_rows"] = int(len(ann))
    facts["statement_symbols"] = int(len(usym))
    facts["statement_fy"] = [int(fy0), int(FY[-1])]
    facts["statement_annual_rows"] = {"income": int(len(inc)), "balance": int(len(bal))}

    def static_codes(col: str) -> tuple[np.ndarray, list[str]]:
        names = sorted(ind[col].dropna().unique())
        code = {n: i for i, n in enumerate(names)}
        return last[col].reindex(usym).map(code).fillna(-1).to_numpy(int), names

    l3_u, l3_names = static_codes("l3_name")
    l2_u, l2_names = static_codes("l2_name")
    reg_u = last.l1_name.reindex(usym).isin(REGULATED_L1).to_numpy()
    l1_p = last.l1_name.reindex(symbols).to_numpy()
    facts["pool_regulated_share"] = float((universe & (l1_p == "交通运输")[None, :]).sum() / universe.sum()
                                          + (universe & (l1_p == "公用事业")[None, :]).sum() / universe.sum())
    facts["panel_l3_missing"] = int((pmap(l3_u, -1) < 0).sum())

    def var_ok(col: str) -> tuple[np.ndarray, np.ndarray]:
        x = ann[col].to_numpy(float)
        return np.isfinite(x) & (x > 0), x

    def firm_has(ok: np.ndarray) -> np.ndarray:
        out = np.zeros((n_fy, N), dtype=bool)
        sel = ok & (upidx[ann_u] >= 0)
        out[ann_fi[sel], upidx[ann_u[sel]]] = True
        return out

    def to_panel(H3: np.ndarray, codes_p: np.ndarray, has: np.ndarray) -> np.ndarray:
        out = np.full((M, N), np.nan)
        for k in range(M):
            f = int(yk[k])
            if f < 0:
                continue
            v = np.where(codes_p >= 0, H3[f, np.maximum(codes_p, 0)], np.nan)
            out[k] = np.where(has[f] & np.isfinite(v), v, np.nan)
        return out

    def static_signal(col: str, codes_u: np.ndarray, n_g: int, years_min: int):
        ok, x = var_ok(col)
        g = codes_u[ann_u]
        ok = ok & (g >= 0)
        H, n = hhi(ok, x, ann_fi, g, n_fy, n_g)
        codes_p = np.where(pmap(reg_u, False), -1, pmap(codes_u, -1))
        return to_panel(roll3(H, years_min), codes_p, firm_has(ok)), H, n, ok

    herf, H_rev, n_rev, ok_rev = static_signal("rev", l3_u, len(l3_names), 2)
    raw["Herf"] = herf
    raw["HerfAsset"], H_at, n_at, _ = static_signal("at", l3_u, len(l3_names), 2)
    raw["HerfBE"], H_be, n_be, _ = static_signal("ceq", l3_u, len(l3_names), 2)
    raw["Herf_l2"], _, _, _ = static_signal("rev", l2_u, len(l2_names), 2)
    raw["Herf_3yr"], _, _, _ = static_signal("rev", l3_u, len(l3_names), 3)
    # per fiscal year: how many firms enter the index, how many groups, how concentrated
    hhi_rows = []
    for i, fy in enumerate(FY):
        w = ok_rev & (ann_fi == i)
        used = np.isfinite(H_rev[i])
        hhi_rows.append({"fy": int(fy), "firms": int(w.sum()), "groups": int(used.sum()),
                         "firms_in_used_groups": int(n_rev[i][used].sum()),
                         "median_firms": float(np.median(n_rev[i][used])) if used.any() else np.nan,
                         "median_hhi": float(np.nanmedian(H_rev[i])) if used.any() else np.nan,
                         "p10_hhi": float(np.nanquantile(H_rev[i], 0.10)) if used.any() else np.nan,
                         "p90_hhi": float(np.nanquantile(H_rev[i], 0.90)) if used.any() else np.nan})
    facts["herf_by_fy"] = hhi_rows
    facts["herf_groups"] = int(last.l3_name.nunique())      # names among the latest rows = the groups used
    facts["herf_groups_in_table"] = len(l3_names)           # one more: a name that is no firm's latest row

    # notice-date variant: only the firms whose statement is known at the month end enter the index
    g3 = l3_u[ann_u]
    okr = ok_rev & (g3 >= 0)
    not_f = np.full((n_fy, N), NEVER, dtype=np.int64)
    sel = okr & (upidx[ann_u] >= 0)
    not_f[ann_fi[sel], upidx[ann_u[sel]]] = nd_i[sel]
    codes_p3 = np.where(pmap(reg_u, False), -1, pmap(l3_u, -1))
    x_rev = ann.rev.to_numpy(float)
    herf_notice = np.full((M, N), np.nan)
    for k in range(M):
        f = int(yk[k])
        if f < 0:
            continue
        Hk = np.full((3, len(l3_names)), np.nan)
        for t in range(3):
            if f - t < 0:
                continue
            m = okr & (ann_fi == f - t) & (nd_i <= mend_days[k])
            if not m.any():
                continue
            Hk[t] = hhi(m, x_rev, np.zeros(len(x_rev), dtype=int), g3, 1, len(l3_names))[0][0]
        nn = np.isfinite(Hk).sum(0)
        h3 = np.where(nn >= 2, np.where(np.isfinite(Hk), Hk, 0.0).sum(0) / np.maximum(nn, 1), np.nan)
        v = np.where(codes_p3 >= 0, h3[np.maximum(codes_p3, 0)], np.nan)
        herf_notice[k] = np.where((not_f[f] <= mend_days[k]) & np.isfinite(v), v, np.nan)
    raw["Herf_notice"] = herf_notice

    # point-in-time variants: the classification valid at the month end (level-3 names exist from 2021-12 on,
    # level-1 names over the whole sample)
    def pit_map(col: str) -> tuple[np.ndarray, list[str]]:
        names = sorted(ind[col].dropna().unique())
        code = {n: i for i, n in enumerate(names)}
        out = np.full((M, len(usym)), -1, np.int16)
        for s, grp in ind.groupby("symbol", sort=False):
            j2 = upos.get(s)
            if j2 is None:
                continue
            st = grp.start_date.to_numpy("datetime64[ns]")
            en = grp.end_date.to_numpy("datetime64[ns]")
            ii = np.maximum(np.searchsorted(st, mend, side="right") - 1, 0)
            valid = (st[ii] <= mend) & (np.isnat(en[ii]) | (en[ii] > mend))
            vals = grp[col].to_numpy()[ii]
            for i in np.flatnonzero(valid):
                if isinstance(vals[i], str):
                    out[i, j2] = code[vals[i]]
        return out, names

    pit_l3, pit3_names = pit_map("l3_name")
    pit_l1, pit1_names = pit_map("l1_name")
    assert pit3_names == l3_names, "level-3 codes differ between the latest-row and point-in-time maps"
    reg_pit = np.isin(pit_l1, [pit1_names.index(n) for n in REGULATED_L1])
    has_rev = firm_has(ok_rev)

    def pit_signal(codes: np.ndarray, n_g: int, start: str) -> np.ndarray:
        out = np.full((M, N), np.nan)
        for k in range(M):
            if months[k] < start:
                continue
            f = int(yk[k])
            gk = codes[k][ann_u]
            okk = ok_rev & (gk >= 0) & ~reg_pit[k][ann_u]
            Hk = np.full((3, n_g), np.nan)
            for t in range(3):
                m = okk & (ann_fi == f - t)
                if m.any():
                    Hk[t] = hhi(m, x_rev, np.zeros(len(x_rev), dtype=int), gk, 1, n_g)[0][0]
            nn = np.isfinite(Hk).sum(0)
            h3 = np.where(nn >= 2, np.where(np.isfinite(Hk), Hk, 0.0).sum(0) / np.maximum(nn, 1), np.nan)
            cp = np.where(pmap(reg_pit[k], False), -1, pmap(codes[k].astype(int), -1))
            v = np.where(cp >= 0, h3[np.maximum(cp, 0)], np.nan)
            out[k] = np.where(has_rev[f] & np.isfinite(v), v, np.nan)
        return out

    herf_pit = pit_signal(pit_l3, len(l3_names), PIT_START)
    herf_l1pit = pit_signal(pit_l1, len(pit1_names), "2006-01")
    raw["Herf_pit"] = herf_pit
    raw["Herf_l1pit"] = herf_l1pit
    facts["herf_l1pit_groups"] = len(pit1_names)
    col = np.where(pidx >= 0, pidx, len(usym))
    l1_pit = np.concatenate([pit_l1, np.full((M, 1), -1, dtype=pit_l1.dtype)], axis=1)[:, col]
    reg_pit_p = np.concatenate([reg_pit, np.zeros((M, 1), dtype=bool)], axis=1)[:, col]
    cov_l1 = (l1_pit >= 0) & ~reg_pit_p
    facts["herf_l1pit_pool_coverage"] = {
        str(y): float((cov_l1 & universe)[yr == y].sum() / universe[yr == y].sum()) for y in sorted(set(yr))}
    facts["herf_pit_first"] = str(months[int(np.argmax(np.isfinite(herf_pit).any(axis=1)))])
    facts["herf_pit_months"] = int(np.isfinite(herf_pit).any(axis=1).sum())
    facts["herf_first"] = str(months[int(np.argmax(np.isfinite(herf).any(axis=1)))])
    facts["herf_last"] = str(months[len(months) - 1 - int(np.argmax(np.isfinite(herf).any(axis=1)[::-1]))])
    # hand check: 600519 at 2024-06 (FY2023 is the latest fiscal year, index of FY2021-FY2023, latest L3 name)
    j, kq = spos["600519"], int(np.flatnonzero(months == "2024-06")[0])
    gname = str(last.l3_name.reindex(symbols).iloc[j])
    gi = l3_names.index(gname)
    hand = {}
    for fy in (2021, 2022, 2023):
        m = ok_rev & (ann_fi == fy - fy0) & (l3_u[ann_u] == gi)
        x = x_rev[m]
        o = np.argsort(-x)[:5]
        hand[str(fy)] = {"firms": int(m.sum()), "hhi": float((x ** 2).sum() / x.sum() ** 2),
                         "top5": [[str(usym[ann_u[m][i]]), float(x[i] / x.sum() * 100)] for i in o]}
    h3v = float(np.mean([hand[str(y)]["hhi"] for y in (2021, 2022, 2023)]))
    assert abs(h3v - herf[kq, j]) < 1e-12, f"Herf hand check differs: {h3v} vs {herf[kq, j]}"
    facts["check_600519_herf"] = {"month": "2024-06", "l3": gname, "years": hand, "three_year_mean": h3v,
                                  "signal": float(herf[kq, j])}
    lap(f"Herf family built: {len(l3_names)} level-3 names, index from {facts['herf_first']}; "
        f"600519 at 2024-06 ({gname}): {h3v:.4f}")

    for n in DECILE_CHECKS:
        raw[n] = raw[n[: -len("_d10")]].copy()
    sig = {k: (v * SIGN[k]).astype(np.float32) for k, v in raw.items()}
    np.savez_compressed(data / "exp29_signals.npz", months=months,
                        si=si.astype(np.float32), herf=herf.astype(np.float32),
                        **{f"{k}_raw": raw[k].astype(np.float32) for k in raw})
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

    # composition of the Herf legs by level-1 industry (pool, all_ew, primary split)
    leg_rows = []
    l1_ok = pd.notna(l1_p)
    for k in range(M):
        okk = universe[k] & np.isfinite(sig["Herf"][k]) & np.isfinite(cap[k]) & (cap[k] > 0) & l1_ok
        if okk.sum() < MIN_POOL:
            continue
        idx = np.flatnonzero(okk)
        vs = sig["Herf"][k, idx].astype(np.float64)
        lo, hi = np.quantile(vs, [0.2, 0.8])
        for leg, msk in (("top", vs >= hi), ("bottom", vs <= lo)):
            sh = pd.Series(l1_p[idx[msk]]).value_counts(normalize=True)
            for ind_name, share in sh.items():
                leg_rows.append({"month": months[k], "leg": leg, "l1": str(ind_name), "share": float(share)})
    LG = pd.DataFrame(leg_rows)
    LG.to_csv(data / "exp29_herf_legs.csv", index=False)
    n_leg_months = int(LG.month.nunique())
    leg_mean = LG.groupby(["l1", "leg"]).share.sum().unstack("leg").fillna(0.0) / n_leg_months
    assert abs(leg_mean["top"].sum() - 1.0) < 1e-6 and abs(leg_mean["bottom"].sum() - 1.0) < 1e-6, \
        f"leg shares do not sum to 1: top {leg_mean['top'].sum():.4f}, bottom {leg_mean['bottom'].sum():.4f}"
    facts["herf_leg_l1"] = {str(i): {"top": float(r.top), "bottom": float(r.bottom)} for i, r in leg_mean.iterrows()}
    facts["herf_leg_top3_share"] = {leg: float(leg_mean[leg].sort_values(ascending=False).head(3).sum())
                                    for leg in ("top", "bottom")}
    facts["herf_leg_l1_count"] = {leg: int((leg_mean[leg] > 0.005).sum()) for leg in ("top", "bottom")}

    tie_struct = {}
    for name in FAMILY:
        big, nd = [], []
        for k in range(M):
            v = sig[name][k][universe[k]].astype(np.float64)
            v = v[np.isfinite(v)]
            if len(v) < MIN_POOL:
                continue
            _, cnt = np.unique(v, return_counts=True)
            big.append(float(cnt.max() / len(v)))
            nd.append(len(cnt))
        tie_struct[name] = {"months": len(nd), "median_distinct": float(np.median(nd)) if nd else 0.0,
                            "mean_largest_tie_share": float(np.mean(big)) if big else 0.0,
                            "max_largest_tie_share": float(np.max(big)) if big else 0.0}
    facts["tie_structure"] = tie_struct

    # -- evaluation ---------------------------------------------------------------------------------------------
    univs = {"pool": universe, "listed": listed_u}
    D, GRP, DEG = evaluate(sig, univs, ret, cap, months, order)
    D.to_csv(data / "exp29_monthly.csv", index=False)
    GRP.to_csv(data / "exp29_groups.csv", index=False)
    DEG.to_csv(data / "exp29_degenerate.csv", index=False)
    ties = {}
    for name in order:
        g = DEG[(DEG.signal == name) & (DEG.universe == "pool") & (DEG.variant == "all_ew")]
        ties[name] = {"degenerate_months": int(len(g)),
                      "mean_share_at_breakpoint": float(g.share_at_breakpoint.mean()) if len(g) else 0.0}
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
    S["primary"] = S.signal.map(PRIMARY)
    S.to_csv(data / "exp29_summary.csv", index=False)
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
            dropped[s] = "no evaluated month in the pool"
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
    bh.to_csv(data / "exp29_bh_ls.csv")
    print(f"\n=== pool / full all_ew LS BH q ({len(keep)} counted OSAP signals) ===")
    print(bh.round(4).to_string() if len(bh) else "(none: no signal satisfies the sample rule)")
    print("not counted in the BH family: " + "; ".join(f"{k} ({v})" for k, v in dropped.items()))
    for s in keep:
        print(f"  {s}: LS t {full.loc[s].ls_t:.3f} (two-sided p = {2 * norm.sf(abs(full.loc[s].ls_t)):.4f})")

    print("\n=== group average next-month return (%), all_ew, full period ===")
    for name in order:
        for ukey in ("pool", "listed"):
            h2 = GRP[(GRP.signal == name) & (GRP.universe == ukey)]
            if not len(h2):
                continue
            g = h2.groupby("group")["ret"].mean() * 100
            cells = " ".join(f"{g.loc[d]:6.2f}" for d in g.index)
            print(f"{name:<22} {ukey:<7} months {h2.month.nunique():3d}  {cells}   "
                  f"top-bottom {g.loc[g.index.max()] - g.loc[g.index.min()]:6.2f}")

    facts["counted_bh"] = keep
    facts["dropped_bh"] = dropped
    (data / "exp29_facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=1, default=str),
                                           encoding="utf-8")
    print("\nwrote data/exp29_{signals.npz,monthly,groups,summary,bh_ls,degenerate}.csv, "
          "data/exp29_herf_legs.csv, data/exp29_facts.json")
    lap("done")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
