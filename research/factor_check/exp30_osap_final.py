"""Experiment 30 (2026-12-30): the last five OSAP signals that can be built from the data we have and are not
variants of something already tested — Investment, NumEarnIncrease, OrgCap, ShareRepurchase, BidAskSpread
(Chen & Zimmermann 2022, SignalDoc 2026.10; the original code is now readable: github.com/OpenSourceAP/
CrossSection, Signals/pyCode/Predictors/*.py and PrepScripts/corwin_schultz_edit.sas).

Signals (direction applied so higher = better, per SignalDoc Sign):
  Investment       Titman, Wei & Xie (2004), sign -1. capx / revt divided by the firm's own 36-month rolling
                   mean of that ratio (at least 24 months), firms with revt < 10m USD excluded. The code uses
                   the annual statement carried on a monthly grid (each fiscal year is used for the 12 months
                   from its availability month), so the window is three fiscal years.
  NumEarnIncrease  Loh & Warachka (2012), sign +1, price >= 5. Length of the run of consecutive quarters with
                   positive year-over-year growth of single-quarter earnings (ibq - ibq four quarters ago),
                   at most 8; 0 when the latest quarter's growth is not positive. A quarter without usable
                   data ends the run (SignalDoc: "number of consecutive 4-quarter increases in ibq, up to 8").
  OrgCap           Eisfeldt & Papanikolaou (2013), sign +1. 4 * xsga in the first year, then
                   0.85 * OrgCap + xsga / deflator, divided by total assets, winsorized 1/99 each month and
                   standardized within industry (the predictor; the unadjusted ratio is a placebo there).
  ShareRepurchase  Ikenberry, Lakonishok & Vermaelen (1995), sign +1. Binary: the firm repurchased shares.
                   We have no prstkc, so the main proxy is a share-capital change whose reason is 回购 in the
                   trailing 12 months (a completed cancellation).
  BidAskSpread     Amihud & Mendelson (1986), sign +1. Corwin-Schultz (2012) effective spread from daily
                   high and low prices (the SAS prep script of the library, step by step), monthly mean of the
                   daily estimates with the negatives set to zero, months with fewer than 12 daily estimates
                   dropped. It is a fraction of the price ("hlspread already divides by price").

Data: data4/fin_{income,cashflow,balance}_ext_q.csv (extended statements 2005-2026), data4/share_capital.csv,
data4/instruments.csv, data6/industry_sw.csv, data8/daily_ohlc.npz (server read-only export of hfq daily
open/high/low/close), data8/buybacks.csv (server read-only export of the buyback plans), data9/cn_gdp_deflator.csv
(World Bank GDP deflator, China), data3/daily_close.npz (month-end unadjusted close, SW L2 ids),
data/panel.npz.

Availability (no look-ahead):
  annual rows     fiscal year y is used for the 12 months from the June month end of y+1 (the calendar rule
                  of exp29: the vendor notice dates of the extended files are a year late for most FY2005-2009
                  rows and for a fifth of the FY2010-2019 rows). The *_notice checks use the vendor notice date.
  quarterly rows  a row is known from its notice date; rows announced more than 120 days after the period end
                  are dropped (the vendor's late notice dates are artifacts), the December row (annual report)
                  follows the calendar rule. NumEarnIncrease_notice uses every row at its given notice date.
  events          share-capital changes from max(change date, notice date); buyback plans from the later of
                  their latest notice date and their finish date.

Evaluation: the production pool of data/panel.npz, ret_1m_oo, NW t with 3 lags, four weighting variants,
periods full / 2006-2012 / 2013-2020 / 2021-2023 / 2024-2026, as in exp21-exp29. Group counts follow the OSAP
LS Quantile: five groups, seven for BidAskSpread (1/7); binary signals compare the two groups.

Usage: python exp30_osap_final.py
"""
from __future__ import annotations

import json
import math
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix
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

FAMILY = ["Investment", "NumEarnIncrease", "OrgCap", "ShareRepurchase", "BidAskSpread"]
CHECKS = ["Investment_notice", "Investment_ttm",
          "NumEarnIncrease_osap", "NumEarnIncrease_notice",
          "OrgCap_d10", "OrgCap_nodefl", "OrgCap_steady", "OrgCap_pit", "OrgCap_notice", "OrgCap_noadj",
          "ShareRepurchase_plan", "ShareRepurchase_treasury",
          "BidAskSpread_d10"]
DECILE_CHECKS = ["OrgCap_d10", "BidAskSpread_d10"]
BINARY = {"ShareRepurchase", "ShareRepurchase_plan", "ShareRepurchase_treasury"}
SIGN = {"Investment": -1, "NumEarnIncrease": 1, "OrgCap": 1, "ShareRepurchase": 1, "BidAskSpread": 1}
SIGN.update({n: -1 for n in ("Investment_notice", "Investment_ttm")})
SIGN.update({n: 1 for n in CHECKS if n not in ("Investment_notice", "Investment_ttm")})
# OSAP LS Quantile: 0.2 -> five groups; 1/7 for BidAskSpread; the *_d10 checks use ten
NQ = {n: (10 if n in DECILE_CHECKS else 7 if n.startswith("BidAskSpread") else 5) for n in FAMILY + CHECKS}
# primary split: equal-count groups, except the tie-mass signal (many firms with a streak of 0) and the binary ones
PRIMARY = {n: ("group" if n in BINARY else "break" if n.startswith("NumEarnIncrease") else "count")
           for n in FAMILY + CHECKS}

REV_MIN = 7e7            # OSAP "revt < 10" (million USD) at 7 CNY per USD, as in exp21
PRICE_MIN = 5.0          # SignalDoc filter of NumEarnIncrease: abs(prc) > 5
ORG_ALPHA = 0.85
ANNUAL_WINDOW = 12       # months a fiscal year is used for on the monthly grid (m_aCompustat)
ROLL_WINDOW = 36         # Investment: 36-month rolling mean ...
ROLL_MIN = 24            # ... with at least 24 observations
STREAK_MAX = 8
EVENT_WINDOW = 12        # ShareRepurchase: trailing 12 months, the current month included
CS_MIN_DAYS = 12         # Corwin-Schultz: a month needs at least 12 daily estimates
CS_CONST = 3.0 - 2.0 * math.sqrt(2.0)
FIN_L1 = (480000, 490000)   # banks, non-bank financials (OSAP drops SIC 6000-6999)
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


def month_index(dates: pd.Series | np.ndarray, mend: np.ndarray) -> np.ndarray:
    """Month index at which a date becomes usable: the first month end on or after it (len(mend) = never)."""
    return np.searchsorted(mend, np.asarray(dates, dtype="datetime64[ns]"), side="left")


def carry_dense(val: np.ndarray, avail: np.ndarray, n_months: int, window: int = ANNUAL_WINDOW) -> np.ndarray:
    """Monthly grid of annual data: at each month the value of the latest fiscal year that is known and whose
    availability month is at most `window` months old (val / avail are [fiscal years, firms])."""
    F, N = val.shape
    out = np.full((n_months, N), np.nan)
    cols = np.arange(N)
    for k in range(n_months):
        known = (avail <= k) & (k < avail + window)
        has = known.any(axis=0)
        last = F - 1 - np.argmax(known[::-1], axis=0)
        out[k] = np.where(has, val[last, cols], np.nan)
    return out


def roll_mean(R: np.ndarray, window: int = ROLL_WINDOW, minobs: int = ROLL_MIN) -> np.ndarray:
    """Rolling mean over `window` months along axis 0, at least `minobs` finite values in the window."""
    M, N = R.shape
    fin = np.isfinite(R)
    cs = np.vstack([np.zeros((1, N)), np.cumsum(np.where(fin, R, 0.0), axis=0)])
    cn = np.vstack([np.zeros((1, N)), np.cumsum(fin.astype(np.float64), axis=0)])
    k = np.arange(M)
    lo = np.maximum(k - window + 1, 0)
    s = cs[k + 1] - cs[lo]
    n = cn[k + 1] - cn[lo]
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(n >= minobs, s / n, np.nan)


def single_quarter(cum: np.ndarray, own: np.ndarray, n_months: int) -> tuple[np.ndarray, np.ndarray]:
    """Single-quarter values from cumulative year-to-date statements and the month at which each becomes
    known (the later of the row's own and the previous row's notice, when both are needed)."""
    P, N = cum.shape
    qtr = np.arange(P) % 4                       # p = year * 4 + quarter index
    prev = np.vstack([np.full((1, N), np.nan), cum[:-1]])
    prev_a = np.vstack([np.full((1, N), n_months), own[:-1]])
    diff = (qtr != 0)[:, None]
    sq = np.where(diff, cum - prev, cum)
    avail = np.where(diff, np.fmax(own, prev_a), own)
    return sq, avail


def orgcap_recursion(X: np.ndarray, steady: np.ndarray) -> np.ndarray:
    """OrgCap before scaling: 4 * xsga in a firm's first year, 0.85 * previous + xsga afterwards (X is
    [fiscal years, firms], already deflated). A missing year is skipped and the recursion continues from the
    last value. `steady` firms start at xsga / (1 - 0.85) instead of 4 * xsga."""
    F, N = X.shape
    OC = np.full((F, N), np.nan)
    last = np.full(N, np.nan)
    started = np.zeros(N, dtype=bool)
    for f in range(F):
        x = X[f]
        ok = np.isfinite(x)
        first = ok & ~started
        init = np.where(steady, x / (1.0 - ORG_ALPHA), 4.0 * x)
        val = np.where(first, init, ORG_ALPHA * last + x)
        OC[f] = np.where(ok, val, np.nan)
        last = np.where(ok, val, last)
        started |= ok
    return OC


def xs_standardize(V: np.ndarray, ind: np.ndarray, n_ind: int) -> tuple[np.ndarray, np.ndarray]:
    """Each month: winsorize at 1% / 99% over the finite values, then (value - industry mean) / industry sd
    (industry = ind[k], -1 = not classified). Returns (standardized, winsorized)."""
    M, N = V.shape
    Z = np.full((M, N), np.nan)
    W = np.full((M, N), np.nan)
    for k in range(M):
        v = V[k]
        ok = np.isfinite(v) & (ind[k] >= 0)
        if ok.sum() < 30:
            continue
        lo = np.percentile(v[ok], 1, method="lower")
        hi = np.percentile(v[ok], 99, method="higher")
        w = np.clip(v, lo, hi)
        g = ind[k]
        cnt = np.bincount(g[ok], minlength=n_ind).astype(float)
        s1 = np.bincount(g[ok], weights=w[ok], minlength=n_ind)
        s2 = np.bincount(g[ok], weights=w[ok] ** 2, minlength=n_ind)
        with np.errstate(invalid="ignore", divide="ignore"):
            mean = np.where(cnt > 0, s1 / cnt, np.nan)
            sd = np.sqrt(np.where(cnt > 1, (s2 - cnt * mean ** 2) / (cnt - 1), np.nan))
            z = (w - mean[g]) / sd[g]
        W[k] = np.where(ok, w, np.nan)
        Z[k] = np.where(ok & (sd[g] > 0), z, np.nan)
    return Z, W


def trailing_event(months_of_events: np.ndarray, n_months: int, window: int = EVENT_WINDOW) -> np.ndarray:
    """[n_months] 1 when an event month lies in the trailing `window` months (the current one included)."""
    js = np.sort(months_of_events[months_of_events < n_months])
    t = np.arange(n_months)
    return ((np.searchsorted(js, t, side="right") > np.searchsorted(js, t - window + 1, side="left"))
            ).astype(np.float64)


def ffill0(a: np.ndarray) -> np.ndarray:
    return pd.DataFrame(a).ffill(axis=0).to_numpy()


def last_bar_index(fin: np.ndarray) -> np.ndarray:
    """[T, N] index of the most recent bar at or before each row (-1 when there is none)."""
    T, N = fin.shape
    last = np.full((T, N), -1, dtype=np.int32)
    cur = np.full(N, -1, dtype=np.int32)
    for t in range(T):
        cur = np.where(fin[t], t, cur)
        last[t] = cur
    return last


def corwin_schultz(H: np.ndarray, L: np.ndarray, C: np.ndarray, stats: dict | None = None,
                   masks: dict | None = None) -> np.ndarray:
    """Daily Corwin-Schultz spread estimates (negatives set to zero) for every (day, stock), following
    corwin_schultz_edit.sas: bad or flat ranges are replaced from the last valid range, the overnight
    adjustment shifts the current day's range onto the previous close, and each pair uses the previous bar of
    the same stock (whatever its date).
    Optional diagnostics, the estimate itself does not depend on them: `stats` receives a few counts, `masks`
    receives the overnight-step masks ("below_low", "above_high", "overnight"; [T, N] bool)."""
    T, N = H.shape
    fin = np.isfinite(H)
    valid = fin & (H > L) & (L > 0) & (H > 0) & (C > 0)
    retL = ffill0(np.where(valid, L, np.nan))
    retH = ffill0(np.where(valid, H, np.nan))
    bad = fin & ~valid
    L2 = L.copy()
    H2 = H.copy()
    within = bad & (C >= retL) & (C <= retH)
    below = bad & (C < retL)
    above = bad & (C > retH)
    L2[within], H2[within] = retL[within], retH[within]
    L2[below], H2[below] = C[below], retH[below] - (retL[below] - C[below])
    L2[above], H2[above] = retL[above] + (C[above] - retH[above]), C[above]
    noret = bad & ~np.isfinite(retL)
    n_bad, n_noret = int(bad.sum()), int(noret.sum())
    L2[noret] = np.nan
    H2[noret] = np.nan
    del retL, retH, within, below, above, noret
    big = np.isfinite(L2) & (L2 != 0) & (H2 / L2 > 8)
    L2[big] = np.nan
    H2[big] = np.nan
    n_big = int(big.sum())
    del big

    prev = last_bar_index(fin)[:-1]                     # the previous bar of the same stock
    cols = np.arange(N)
    okp = prev >= 0
    idx = np.maximum(prev, 0)

    def take(a: np.ndarray) -> np.ndarray:
        out = np.full(a.shape, np.nan, dtype=np.float64)
        out[1:] = np.where(okp, a[idx, cols], np.nan)
        return out

    LL, LH, LP = take(L2), take(H2), take(C)
    del prev, okp, idx
    TL = L2.astype(np.float64)
    TH = H2.astype(np.float64)
    del L2, H2
    m1 = (LP < TL) & (LP > 0)
    TH[m1] = TH[m1] - (TL[m1] - LP[m1])
    TL[m1] = LP[m1]
    m2 = (LP > TH) & (LP > 0)
    TL[m2] = TL[m2] + (LP[m2] - TH[m2])
    TH[m2] = LP[m2]
    if stats is not None:
        n_m1, n_m2 = int(m1.sum()), int(m2.sum())
    if masks is not None:
        masks["below_low"], masks["above_high"], masks["overnight"] = m1, m2, m1 | m2
    del m1, m2
    H2p = np.fmax(TH, LH)
    L2p = np.fmin(TL, LL)
    with np.errstate(invalid="ignore", divide="ignore"):
        beta = np.log(TH / TL) ** 2 + np.log(LH / LL) ** 2
        beta = np.where((TL > 0) & (LL > 0), beta, np.nan)
        gamma = np.log(H2p / L2p) ** 2
        gamma = np.where(L2p > 0, gamma, np.nan)
        alpha = (np.sqrt(2.0 * beta) - np.sqrt(beta)) / CS_CONST - np.sqrt(gamma / CS_CONST)
        spread = 2.0 * (np.exp(alpha) - 1.0) / (1.0 + np.exp(alpha))
    if stats is not None:
        stats.update({"bars": int(fin.sum()), "valid_ranges": int(valid.sum()), "bad_ranges": n_bad,
                      "bad_without_history": n_noret, "dropped_ratio_gt_8": n_big,
                      "overnight_below_low": n_m1, "overnight_above_high": n_m2,
                      "estimates": int(np.isfinite(spread).sum()), "zeroed_estimates": int((spread <= 0).sum())})
    return np.where(spread > 0, spread, np.where(np.isfinite(spread), 0.0, np.nan))


def corwin_schultz_slow(h: np.ndarray, l: np.ndarray, c: np.ndarray, month_of: np.ndarray) -> dict[str, float]:
    """The same estimator written as plainly as possible for one stock (floats, Python loops), for the hand
    check. Returns {month: mean of the daily estimates set to zero, NaN when fewer than 12}."""
    n = len(h)
    low: list[float | None] = [None] * n
    high: list[float | None] = [None] * n
    rl = rh = None
    for i in range(n):
        if l[i] == h[i] or l[i] <= 0 or h[i] <= 0 or c[i] <= 0:
            if rl is not None and rl <= c[i] <= rh:
                low[i], high[i] = rl, rh
            elif rl is not None and c[i] < rl:
                low[i], high[i] = c[i], rh - (rl - c[i])
            elif rl is not None and c[i] > rh:
                low[i], high[i] = rl + (c[i] - rh), c[i]
        else:
            low[i], high[i] = float(l[i]), float(h[i])
            rl, rh = float(l[i]), float(h[i])
        if low[i] is not None and low[i] != 0 and high[i] / low[i] > 8:
            low[i] = high[i] = None
    days: dict[str, list[float]] = {}
    for i in range(1, n):
        if low[i] is None or low[i - 1] is None:
            continue
        tl, th, ll, lh, lp = low[i], high[i], low[i - 1], high[i - 1], float(c[i - 1])
        if lp < tl and lp > 0:
            th, tl = th - (tl - lp), lp
        if lp > th and lp > 0:
            tl, th = tl + (lp - th), lp
        if not (tl > 0 and ll > 0):
            continue
        h2, l2 = max(th, lh), min(tl, ll)
        if not l2 > 0:
            continue
        beta = math.log(th / tl) ** 2 + math.log(lh / ll) ** 2
        gamma = math.log(h2 / l2) ** 2
        alpha = (math.sqrt(2 * beta) - math.sqrt(beta)) / CS_CONST - math.sqrt(gamma / CS_CONST)
        days.setdefault(str(month_of[i]), []).append(max(2 * (math.exp(alpha) - 1) / (1 + math.exp(alpha)), 0.0))
    return {m: (sum(v) / len(v) if len(v) >= CS_MIN_DAYS else NAN) for m, v in days.items()}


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
                s = sig[name][k].astype(np.float64)
                ok = base & np.isfinite(s) & np.isfinite(capk) & (capk > 0)
                if ok.sum() < (MIN_POOL_LOOSE if name in BINARY else MIN_POOL):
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

                    if name in BINARY:
                        uniq = np.unique(vs)
                        if len(uniq) < 2:
                            continue
                        top, bot = sel[vs == uniq[-1]], sel[vs == uniq[0]]
                        if len(top) < MIN_GROUP or len(bot) < MIN_GROUP:
                            continue
                        recs.append({"month": months[k], "signal": name, "universe": ukey, "variant": variant,
                                     "split": "group", "n": len(sel), "n_top": len(top), "n_bot": len(bot),
                                     "long": wmean(top), "short": wmean(bot), "ls": wmean(top) - wmean(bot),
                                     "bench": wmean(sel), "long_excess": wmean(top) - wmean(sel)})
                        if variant == "all_ew":
                            for d, ch in ((1, bot), (2, top)):
                                grp_rows.append({"month": months[k], "signal": name, "universe": ukey,
                                                 "group": d, "n": len(ch), "ret": float(r[ch].mean())})
                        continue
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
    mend = pd.to_datetime([str(s) for s in sessions[rows]]).to_numpy("datetime64[ns]")
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    uclose = dc["uclose_m"].astype(np.float64)
    M, N = universe.shape
    pos = {str(s): j for j, s in enumerate(symbols)}
    month_i = {m: i for i, m in enumerate(months)}
    facts: dict = {"panel_months": int(M), "panel_first": str(months[0]), "panel_last": str(months[-1]),
                   "panel_symbols": int(N)}
    raw: dict[str, np.ndarray] = {}

    # -- statements ------------------------------------------------------------------------------------------
    meta = ["symbol", "report_date", "company_type", "notice_date"]
    st: dict[str, pd.DataFrame] = {}
    for name, fn, cols in (
            ("income", "fin_income_ext_q.csv", ["revenue", "net_profit", "sale_expense", "manage_expense",
                                                "research_expense"]),
            ("cashflow", "fin_cashflow_ext_q.csv", ["capex"]),
            ("balance", "fin_balance_ext_q.csv", ["total_assets", "treasury_shares"])):
        d = pd.read_csv(HERE / "data4" / fn, dtype={"symbol": str}, usecols=meta + cols, low_memory=False)
        d = d[(d.company_type == "G") & d.symbol.isin(set(pos))].copy()
        d["rd"] = pd.to_datetime(d.report_date, errors="coerce")
        d["nd"] = pd.to_datetime(d.notice_date, errors="coerce")
        d = d[d.rd.notna() & d.nd.notna() & (d.nd.dt.year >= 1990)]
        d["fy"] = d.rd.dt.year
        d["p"] = d.rd.dt.year * 4 + (d.rd.dt.month - 1) // 3
        assert not d.duplicated(["symbol", "rd"]).any(), f"{fn}: duplicate (symbol, report_date)"
        st[name] = d
        facts[f"{name}_rows"] = int(len(d))
    ann = {k: v[v.rd.dt.month == 12].copy() for k, v in st.items()}
    fy0 = min(int(a.fy.min()) for a in ann.values())
    fy1 = max(int(a.fy.max()) for a in ann.values())
    F = fy1 - fy0 + 1
    fy_i = {y: i for i, y in enumerate(range(fy0, fy1 + 1))}
    cal = month_index(pd.to_datetime([f"{y + 1}-06-15" for y in range(fy0, fy1 + 1)]), mend)   # [F]
    facts["statement_fy"] = [fy0, fy1]
    facts["annual_rows"] = {k: int(len(a)) for k, a in ann.items()}

    def dense(d: pd.DataFrame, col: str) -> np.ndarray:
        out = np.full((F, N), np.nan)
        out[d.fy.map(fy_i).to_numpy(), d.symbol.map(pos).to_numpy()] = pd.to_numeric(d[col], errors="coerce").to_numpy(float)
        return out

    def avail_dense(d: pd.DataFrame) -> np.ndarray:
        out = np.full((F, N), M, dtype=np.int64)
        out[d.fy.map(fy_i).to_numpy(), d.symbol.map(pos).to_numpy()] = month_index(d.nd, mend)
        return out

    rev, capex = dense(ann["income"], "revenue"), dense(ann["cashflow"], "capex")
    at = dense(ann["balance"], "total_assets")
    treas = dense(ann["balance"], "treasury_shares")
    cal_dense = np.repeat(cal[:, None], N, axis=1)
    rev[rev == 0] = np.nan
    lap(f"statements: FY{fy0}-FY{fy1}; annual rows {facts['annual_rows']}")

    # -- Investment ------------------------------------------------------------------------------------------
    with np.errstate(invalid="ignore", divide="ignore"):
        ratio = capex / rev

    def investment(avail: np.ndarray) -> np.ndarray:
        R = carry_dense(ratio, avail, M)
        with np.errstate(invalid="ignore", divide="ignore"):
            out = R / roll_mean(R)
        return np.where(carry_dense(rev, avail, M) < REV_MIN, np.nan, out)

    raw["Investment"] = investment(cal_dense)
    raw["Investment_notice"] = investment(avail_dense(ann["cashflow"]))
    lap("Investment (annual, calendar and notice) built")

    # -- quarterly engine: NumEarnIncrease and the trailing-12-month Investment --------------------------------
    PAD = 8
    p0 = min(int(st[k].p.min()) for k in ("income", "cashflow"))
    p1 = max(int(st[k].p.max()) for k in ("income", "cashflow"))
    P = p1 - p0 + 1 + PAD
    facts["quarter_first"] = f"{p0 // 4}Q{p0 % 4 + 1}"
    facts["quarter_last"] = f"{p1 // 4}Q{p1 % 4 + 1}"

    def quarterly(d: pd.DataFrame, col: str, rule: str) -> tuple[np.ndarray, np.ndarray, int]:
        x = d.copy()
        late = (x.rd.dt.month != 12) & ((x.nd - x.rd).dt.days > 120)
        n_late = int(late.sum())
        if rule == "screen":
            x = x[~late]
        a = month_index(x.nd, mend)
        if rule == "screen":
            dec = (x.rd.dt.month == 12).to_numpy()
            a[dec] = month_index(pd.to_datetime((x.rd.dt.year[dec] + 1).astype(str) + "-06-15"), mend)
        cum = np.full((P, N), np.nan)
        own = np.full((P, N), M, dtype=np.int64)
        pi = x.p.to_numpy() - p0 + PAD
        si = x.symbol.map(pos).to_numpy()
        cum[pi, si] = pd.to_numeric(x[col], errors="coerce").to_numpy(float)
        own[pi, si] = a
        return cum, own, n_late

    def quarterly_set(rule: str) -> tuple[dict[str, np.ndarray], np.ndarray, int]:
        sq: dict[str, np.ndarray] = {}
        late_total = 0
        counted: set[int] = set()          # the income file is read for two columns; count its rows once
        avail = None
        for key, d, col in (("net_profit", st["income"], "net_profit"), ("revenue", st["income"], "revenue"),
                            ("capex", st["cashflow"], "capex")):
            cum, own, n_late = quarterly(d, col, rule)
            if id(d) not in counted:
                late_total += n_late
                counted.add(id(d))
            sq[key], avail = single_quarter(cum, own, M)
        return sq, avail, late_total

    def streaks(sq: dict[str, np.ndarray], avail: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """[M, N] streak length (SignalDoc reading) and the library's own rule (missing growth counts as
        positive, more than eight increases gives 0)."""
        npk = sq["net_profit"]
        out = np.full((M, N), np.nan)
        out_osap = np.full((M, N), np.nan)
        cols = np.arange(N)
        for k in range(M):
            known = avail <= k
            has = known.any(axis=0)
            pstar = P - 1 - np.argmax(known[::-1], axis=0)
            x = np.where(known, npk, np.nan)
            ch = x - np.vstack([np.full((4, N), np.nan), x[:-4]])
            C9 = np.full((STREAK_MAX + 1, N), np.nan)
            for i in range(STREAK_MAX + 1):
                ii = pstar - i
                ok = (ii >= 0) & has
                C9[i, ok] = ch[ii[ok], cols[ok]]
            c0 = C9[0]
            pos = C9[1:] > 0
            lead = np.where((~pos).any(axis=0), (~pos).argmax(axis=0), STREAK_MAX)
            s = np.minimum(1 + lead, STREAK_MAX).astype(float)
            s[c0 <= 0] = 0.0
            s[np.isnan(c0)] = np.nan
            out[k] = np.where(has, s, np.nan)
            le = C9[1:] <= 0
            so = np.where(le.any(axis=0), le.argmax(axis=0) + 1, 0).astype(float)
            so[c0 <= 0] = 0.0
            out_osap[k] = np.where(has, so, np.nan)
        return out, out_osap

    sq_s, avail_s, n_late = quarterly_set("screen")
    facts["quarter_late_rows_dropped"] = n_late
    facts["quarter_nondec_rows"] = int(((st["income"].rd.dt.month != 12)).sum()
                                       + ((st["cashflow"].rd.dt.month != 12)).sum())
    s_main, s_osap = streaks(sq_s, avail_s)
    sq_n, avail_n, _ = quarterly_set("notice")
    s_notice, _ = streaks(sq_n, avail_n)
    price_ok = np.isfinite(uclose) & (uclose >= PRICE_MIN)
    raw["NumEarnIncrease"] = np.where(price_ok, s_main, np.nan)
    raw["NumEarnIncrease_osap"] = np.where(price_ok, s_osap, np.nan)
    raw["NumEarnIncrease_notice"] = np.where(price_ok, s_notice, np.nan)
    lap(f"NumEarnIncrease built ({n_late} late quarterly rows dropped)")

    def ttm(a: np.ndarray) -> np.ndarray:
        return (a + np.vstack([np.full((1, N), np.nan), a[:-1]])
                + np.vstack([np.full((2, N), np.nan), a[:-2]]) + np.vstack([np.full((3, N), np.nan), a[:-3]]))

    ratio_ttm = np.full((M, N), np.nan)
    last_c = np.full(N, np.nan)
    last_r = np.full(N, np.nan)
    cols = np.arange(N)
    for k in range(M):
        known = avail_s <= k
        has = known.any(axis=0)
        pstar = P - 1 - np.argmax(known[::-1], axis=0)
        tc = ttm(np.where(known, sq_s["capex"], np.nan))[pstar, cols]
        tr = ttm(np.where(known, sq_s["revenue"], np.nan))[pstar, cols]
        tc = np.where(has, tc, np.nan)
        tr = np.where(has & (tr >= REV_MIN), tr, np.nan)
        last_c = np.where(np.isfinite(tr), tc, last_c)
        last_r = np.where(np.isfinite(tr), tr, last_r)
        with np.errstate(invalid="ignore", divide="ignore"):
            ratio_ttm[k] = last_c / last_r
    with np.errstate(invalid="ignore", divide="ignore"):
        raw["Investment_ttm"] = ratio_ttm / roll_mean(ratio_ttm)
    lap("Investment_ttm (trailing 12 months, quarterly) built")

    # -- OrgCap -----------------------------------------------------------------------------------------------
    inc_a = ann["income"]
    xsga = (pd.to_numeric(inc_a.sale_expense, errors="coerce").fillna(0.0)
            + pd.to_numeric(inc_a.manage_expense, errors="coerce").fillna(0.0)
            + pd.to_numeric(inc_a.research_expense, errors="coerce").fillna(0.0)).to_numpy(float)
    X = np.full((F, N), np.nan)
    X[inc_a.fy.map(fy_i).to_numpy(), inc_a.symbol.map(pos).to_numpy()] = xsga
    defl = pd.read_csv(HERE / "data9" / "cn_gdp_deflator.csv").set_index("year").gdp_deflator
    missing_defl = [y for y in range(fy0, fy1 + 1) if y not in defl.index]
    assert not missing_defl, f"no GDP deflator for fiscal years {missing_defl}"
    dl = (defl.reindex(range(fy0, fy1 + 1)).to_numpy(float) / 100.0)[:, None]
    facts["deflator_first"] = float(dl[0, 0])
    facts["deflator_last"] = float(dl[-1, 0])
    facts["deflator_years"] = [fy0, fy1]

    sw = pd.read_csv(HERE / "data6" / "industry_sw.csv", dtype={"symbol": str})
    sw = sw[sw.symbol.isin(set(pos))].copy()
    sw["start"] = pd.to_datetime(sw.start_date, errors="coerce")
    sw["end"] = pd.to_datetime(sw.end_date, errors="coerce")
    codes = sorted(c for c in sw.l1_code.unique() if c and int(c) != 0)
    code_i = {int(c): i for i, c in enumerate(codes)}
    n_ind = len(codes)
    latest = sw.sort_values("start").groupby("symbol").tail(1).set_index("symbol").reindex(symbols)
    l1_static = np.array([code_i.get(int(c), -1) if pd.notna(c) else -1 for c in latest.l1_code])
    l1_code_static = np.array([int(c) if pd.notna(c) else -1 for c in latest.l1_code])
    l1_pit = np.full((M, N), -1, dtype=np.int64)
    for k in range(M):
        w = sw[(sw.start <= mend[k]) & (sw.end.isna() | (sw.end > mend[k]))].sort_values("start")
        w = w.drop_duplicates("symbol", keep="last")
        l1_pit[k, w.symbol.map(pos).to_numpy()] = [code_i.get(int(c), -1) for c in w.l1_code]
    facts["l1_groups"] = n_ind
    facts["l1_static_unclassified"] = int((l1_static < 0).sum())
    facts["l1_pit_pool_coverage"] = {str(months[k]): float(((l1_pit[k] >= 0) & universe[k]).sum() / universe[k].sum())
                                     for k in (0, 60, 96, 120, 180, 240)}
    fin_mask = np.isin(l1_code_static, FIN_L1)
    facts["l1_static_financial"] = int(fin_mask.sum())

    inst = pd.read_csv(HERE / "data4" / "instruments.csv", dtype={"symbol": str}).set_index("symbol").reindex(symbols)
    list_date = pd.to_datetime(inst.list_date, errors="coerce")
    first_fy = np.array([fy0 + int(np.argmax(np.isfinite(X[:, j]))) if np.isfinite(X[:, j]).any() else -1
                         for j in range(N)])
    truncated = (first_fy == fy0) & (list_date < pd.Timestamp(f"{fy0}-01-01")).to_numpy()
    facts["orgcap_truncated_firms"] = int(truncated.sum())
    facts["orgcap_first_fy_firms"] = int((first_fy == fy0).sum())

    def orgcap(x: np.ndarray, avail: np.ndarray, steady: np.ndarray, ind: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        OC = orgcap_recursion(x, steady)
        with np.errstate(invalid="ignore", divide="ignore"):
            v = np.where((OC != 0) & (at != 0), OC / at, np.nan)
        v[:, fin_mask] = np.nan
        return xs_standardize(carry_dense(v, avail, M), ind, n_ind)

    z, w = orgcap(X / dl, cal_dense, np.zeros(N, bool), np.repeat(l1_static[None, :], M, axis=0))
    raw["OrgCap"], raw["OrgCap_noadj"] = z, w
    raw["OrgCap_nodefl"], _ = orgcap(X, cal_dense, np.zeros(N, bool), np.repeat(l1_static[None, :], M, axis=0))
    raw["OrgCap_steady"], _ = orgcap(X / dl, cal_dense, truncated, np.repeat(l1_static[None, :], M, axis=0))
    raw["OrgCap_pit"], _ = orgcap(X / dl, cal_dense, np.zeros(N, bool), l1_pit)
    raw["OrgCap_notice"], _ = orgcap(X / dl, avail_dense(inc_a), np.zeros(N, bool),
                                     np.repeat(l1_static[None, :], M, axis=0))
    raw["OrgCap_d10"] = raw["OrgCap"].copy()
    lap("OrgCap family built")

    # -- ShareRepurchase --------------------------------------------------------------------------------------
    # every firm with a share-capital history gets a value from its first row on (1 with a 回购 event in the
    # trailing 12 months, 0 without); a firm that never repurchased is 0, not missing
    sc_all = pd.read_csv(HERE / "data4" / "share_capital.csv", dtype={"symbol": str})
    sc_all = sc_all[sc_all.symbol.isin(set(pos))].copy()
    sc_all["cd"] = pd.to_datetime(sc_all.change_date, errors="coerce")
    sc_all["nd"] = pd.to_datetime(sc_all.notice_date, errors="coerce")
    sc_all = sc_all[sc_all.cd.notna() & sc_all.nd.notna()]
    sc_all["m"] = month_index(sc_all[["cd", "nd"]].max(axis=1), mend)
    first_known = np.full(N, M, dtype=np.int64)
    first_m = sc_all.groupby("symbol").m.min()
    first_known[[pos[sym] for sym in first_m.index]] = first_m.to_numpy()
    known = np.arange(M)[:, None] >= first_known[None, :]
    facts["share_capital_symbols"] = int(sc_all.symbol.nunique())
    facts["share_capital_first_known_missing"] = int((first_known >= M).sum())

    sc = sc_all[sc_all.change_reason.fillna("").str.contains("回购")]
    facts["buyback_events"] = int(len(sc))
    facts["buyback_event_symbols"] = int(sc.symbol.nunique())
    facts["buyback_events_by_year"] = {str(y): int(n) for y, n in sc.m.map(lambda i: months[i] if i < M else None)
                                       .dropna().str[:4].value_counts().sort_index().items()}
    rep = np.where(known, 0.0, np.nan)
    for sym, g in sc.groupby("symbol", sort=False):
        j = pos[sym]
        rep[:, j] = np.where(known[:, j], trailing_event(g.m.to_numpy(), M), np.nan)
    raw["ShareRepurchase"] = rep

    # buyback plans of the server table (completed ones); the table holds very few plans announced before 2018,
    # so the proxy is only defined from 2018-01 on
    bb = pd.read_csv(HERE / "data8" / "buybacks.csv", dtype={"symbol": str})
    for c in ("notice_date", "latest_notice_date", "finish_date"):
        bb[c] = pd.to_datetime(bb[c], errors="coerce")
    facts["plan_rows"] = int(len(bb))
    facts["plan_rows_before_2018"] = int((bb.notice_date < pd.Timestamp("2018-01-01")).sum())
    bb = bb[bb.symbol.isin(set(pos)) & (bb.done_amount.fillna(0) > 0) & (bb.notice_date >= pd.Timestamp("2018-01-01"))].copy()
    bb["ev"] = bb[["latest_notice_date", "finish_date"]].max(axis=1)
    bb = bb[bb.ev.notna()]
    bb["m"] = month_index(bb.ev, mend)
    facts["plan_events"] = int(len(bb))
    facts["plan_event_symbols"] = int(bb.symbol.nunique())
    facts["plan_first_month"] = str(months[int(bb.m[bb.m < M].min())])
    rep_plan = np.where(known & (np.array([m >= "2018-01" for m in months])[:, None]), 0.0, np.nan)
    for sym, g in bb.groupby("symbol", sort=False):
        j = pos[sym]
        rep_plan[:, j] = np.where(known[:, j] & (np.array([m >= "2018-01" for m in months])),
                                  trailing_event(g.m.to_numpy(), M), np.nan)
    raw["ShareRepurchase_plan"] = rep_plan

    # treasury shares (annual balance sheet; the line is disclosed only when there is a balance, so a missing
    # value is 0); a fiscal year without a row leaves the signal missing
    tr = np.where(np.isfinite(treas), (treas > 0).astype(float), np.nan)
    has_row = np.isfinite(at)
    tr = np.where(has_row, np.where(np.isfinite(tr), tr, 0.0), np.nan)
    raw["ShareRepurchase_treasury"] = carry_dense(tr, cal_dense, M)
    lap("ShareRepurchase proxies built")

    # -- BidAskSpread -----------------------------------------------------------------------------------------
    ohlc = np.load(HERE / "data8" / "daily_ohlc.npz", allow_pickle=False)
    dates = ohlc["dates"]
    assert np.array_equal(ohlc["symbols"], symbols), "daily_ohlc.npz symbols differ from the panel"
    H, L, C = ohlc["high"], ohlc["low"], ohlc["close"]
    T = len(dates)
    assert np.array_equal(dates[np.searchsorted(dates, np.array([s[:10] for s in sessions]))],
                          np.array([s[:10] for s in sessions])), "a panel session is missing from daily_ohlc.npz"
    facts["ohlc_rows"] = int(np.isfinite(H).sum())
    facts["ohlc_dates"] = [str(dates[0]), str(dates[-1])]
    facts["ohlc_flat_days"] = int((H[np.isfinite(H)] == L[np.isfinite(H)]).sum())
    del ohlc
    sp = corwin_schultz(H, L, C)
    facts["cs_daily_estimates"] = int(np.isfinite(sp).sum())
    facts["cs_zero_share"] = float((sp[np.isfinite(sp)] == 0).mean())
    ym = np.array([str(d)[:7] for d in dates])
    mi = np.array([month_i.get(m, -1) for m in ym])
    keep = mi >= 0
    S = csr_matrix((np.ones(int(keep.sum()), dtype=np.float32), (mi[keep], np.flatnonzero(keep))), shape=(M, T))
    msum = S @ np.nan_to_num(sp, nan=0.0).astype(np.float32)
    mcnt = S @ np.isfinite(sp).astype(np.float32)
    with np.errstate(invalid="ignore", divide="ignore"):
        hl = np.where(mcnt >= CS_MIN_DAYS, msum / np.maximum(mcnt, 1.0), np.nan)
    del sp, msum
    raw["BidAskSpread"] = hl
    raw["BidAskSpread_d10"] = hl.copy()
    in_pool = np.isfinite(hl) & universe
    facts["cs_pool_months_below_12"] = int(((mcnt < CS_MIN_DAYS) & universe).sum())
    facts["cs_pool_median_days"] = float(np.median(mcnt[in_pool]))
    facts["cs_pool_median"] = float(np.median(hl[in_pool]))

    # -- hand checks (independent, slow re-computations of one firm-month each) ---------------------------------
    j = pos["600519"]
    k20 = month_i["2020-06"]
    row = ann["income"][ann["income"].symbol == "600519"][["fy", "revenue"]].merge(
        ann["cashflow"][ann["cashflow"].symbol == "600519"][["fy", "capex"]], on="fy")
    rr = {int(r.fy): float(r.capex) / float(r.revenue) for r in row.itertuples() if float(r.revenue) != 0}
    vals = []
    for m in range(k20 - ROLL_WINDOW + 1, k20 + 1):
        y, mm = int(months[m][:4]), int(months[m][5:])
        f = y - 1 if mm >= 6 else y - 2
        if f in rr:
            vals.append(rr[f])
    hand = rr[2019] / (sum(vals) / len(vals))
    assert len(vals) == ROLL_WINDOW and abs(hand - raw["Investment"][k20, j]) < 1e-9, "Investment hand check"
    facts["check_600519_investment"] = {"month": "2020-06", "window_values": len(vals), "fy2019": rr[2019],
                                        "signal": float(raw["Investment"][k20, j]), "hand": hand}

    k24 = month_i["2024-06"]
    q = st["income"][st["income"].symbol == "600519"].copy()
    cum_d: dict[int, float] = {}
    own_d: dict[int, int] = {}
    for r in q.itertuples():
        dec = r.rd.month == 12
        if not dec and (r.nd - r.rd).days > 120:
            continue
        cum_d[int(r.p)] = float(r.net_profit)
        own_d[int(r.p)] = int(cal[fy_i[int(r.rd.year)]]) if dec else int(month_index(r.nd, mend))
    sq_d: dict[int, float] = {}
    for p, v in cum_d.items():
        if p % 4 == 0:
            sq_d[p] = v
        elif p - 1 in cum_d:
            sq_d[p] = v - cum_d[p - 1]
    ch_d = {p: sq_d[p] - sq_d[p - 4] for p in sq_d if p - 4 in sq_d}
    pstar = max(p for p, a in own_d.items() if a <= k24)
    run, pp = 0, pstar
    while pp in ch_d and ch_d[pp] > 0 and run < STREAK_MAX:
        run += 1
        pp -= 1
    assert abs(run - raw["NumEarnIncrease"][k24, j]) < 1e-12, "NumEarnIncrease hand check"
    facts["check_600519_streak"] = {"month": "2024-06", "quarter": f"{pstar // 4}Q{pstar % 4 + 1}", "streak": run,
                                    "signal": float(raw["NumEarnIncrease"][k24, j]),
                                    "last_growth": {f"{p // 4}Q{p % 4 + 1}": ch_d[p] for p in range(pstar - 5, pstar + 1)
                                                    if p in ch_d}}

    def z0(x) -> float:
        return 0.0 if pd.isna(x) else float(x)

    xs = {int(r.fy): z0(r.sale_expense) + z0(r.manage_expense) + z0(r.research_expense)
          for r in inc_a[inc_a.symbol == "600519"].itertuples()}
    oc, prev = {}, None
    for y in sorted(xs):
        x = xs[y] / (float(defl.loc[y]) / 100.0)
        oc[y] = 4.0 * x if prev is None else ORG_ALPHA * prev + x
        prev = oc[y]
    f24 = 2023
    assert abs(oc[f24] - (orgcap_recursion(X / dl, np.zeros(N, bool))[fy_i[f24], j])) < 1e-6 * max(1.0, abs(oc[f24])), \
        "OrgCap recursion hand check"
    v24 = carry_dense(np.where((at != 0), orgcap_recursion(X / dl, np.zeros(N, bool)) / np.where(at != 0, at, 1.0), np.nan),
                      cal_dense, M)[k24].copy()
    v24[fin_mask] = np.nan
    okv = np.isfinite(v24) & (l1_static >= 0)
    lo, hi = np.percentile(v24[okv], 1, method="lower"), np.percentile(v24[okv], 99, method="higher")
    wv = pd.Series(np.clip(v24, lo, hi)[okv]).groupby(l1_static[okv])
    z24 = (np.clip(v24[j], lo, hi) - wv.mean()[l1_static[j]]) / wv.std()[l1_static[j]]
    assert abs(z24 - raw["OrgCap"][k24, j]) < 1e-9, "OrgCap standardization hand check"
    facts["check_600519_orgcap"] = {"month": "2024-06", "fy": f24, "oc_over_at": float(oc[f24] / at[fy_i[f24], j]),
                                    "l1_code": int(l1_code_static[j]), "signal": float(raw["OrgCap"][k24, j]),
                                    "hand": float(z24), "firms_in_month": int(okv.sum())}

    k25 = month_i["2025-10"]
    ev = [str(d.date()) for d in sc[sc.symbol == "600519"][["cd", "nd"]].max(axis=1)
          if k25 - EVENT_WINDOW + 1 <= month_index(d, mend) <= k25]
    assert raw["ShareRepurchase"][k25, j] == (1.0 if ev else 0.0), "ShareRepurchase hand check"
    facts["check_600519_buyback"] = {"month": "2025-10", "events": ev, "signal": float(raw["ShareRepurchase"][k25, j])}

    fin_j = np.isfinite(H[:, j])
    slow = corwin_schultz_slow(H[fin_j, j], L[fin_j, j], C[fin_j, j], ym[fin_j])
    assert abs(slow["2024-06"] - raw["BidAskSpread"][k24, j]) < 1e-5, "BidAskSpread hand check"
    facts["check_600519_spread"] = {"month": "2024-06", "signal": float(raw["BidAskSpread"][k24, j]),
                                    "hand": float(slow["2024-06"]), "bars": int(fin_j.sum())}
    del H, L, C
    lap("hand checks passed")

    # -- save, coverage, tie structure -------------------------------------------------------------------------
    sig = {k: (v * SIGN[k]).astype(np.float32) for k, v in raw.items()}
    np.savez_compressed(data / "exp30_signals.npz", months=months, **{f"{k}_raw": raw[k].astype(np.float32) for k in raw})
    order = FAMILY + CHECKS
    cov, stats = {}, {}
    for name in order:
        f = np.isfinite(sig[name]) & universe
        per = f.sum(axis=1)
        cov[name] = ("0 / 0 / -" if per.max() == 0 else f"{int(f.sum())} / {int(np.median(per[per > 0]))} / "
                     f"{months[int(np.argmax(per > 0))]}")
        v = sig[name][universe].astype(np.float64)
        v = v[np.isfinite(v)]
        stats[name] = {"months_200": int((per >= MIN_POOL).sum()), "first_200": (str(months[int(np.argmax(per >= MIN_POOL))])
                                                                                if (per >= MIN_POOL).any() else None),
                       "zero_share": float((v == 0).mean()) if len(v) else NAN,
                       "p10": float(np.percentile(v, 10)) if len(v) else NAN,
                       "median": float(np.median(v)) if len(v) else NAN,
                       "p90": float(np.percentile(v, 90)) if len(v) else NAN,
                       "distinct_median": float(np.median([len(np.unique(sig[name][k][universe[k]][
                           np.isfinite(sig[name][k][universe[k]])])) for k in range(M) if per[k] >= MIN_POOL]))
                       if (per >= MIN_POOL).any() else NAN}
    facts["coverage"], facts["signal_stats"] = cov, stats
    ties = {}
    for name in order:
        big = []
        for k in range(M):
            v = sig[name][k][universe[k]].astype(np.float64)
            v = v[np.isfinite(v)]
            if len(v) >= MIN_POOL:
                big.append(float(np.unique(v, return_counts=True)[1].max() / len(v)))
        ties[name] = {"months": len(big), "mean_largest_tie_share": float(np.mean(big)) if big else 0.0,
                      "max_largest_tie_share": float(np.max(big)) if big else 0.0}
    facts["tie_structure"] = ties
    share_rep = {}
    for y in sorted({m[:4] for m in months}):
        ks = [k for k in range(M) if months[k].startswith(y) and np.isfinite(raw["ShareRepurchase"][k]).sum() >= MIN_POOL]
        if ks:
            share_rep[y] = {"months": len(ks), "ones_median": float(np.median([np.nansum(raw["ShareRepurchase"][k][universe[k]]) for k in ks])),
                            "pool_median": float(np.median([universe[k].sum() for k in ks]))}
    facts["share_repurchase_by_year"] = share_rep
    lap("signals saved")

    # -- evaluation ---------------------------------------------------------------------------------------------
    D, GRP, DEG = evaluate(sig, {"pool": universe}, ret, cap, months, order)
    D.to_csv(data / "exp30_monthly.csv", index=False)
    GRP.to_csv(data / "exp30_groups.csv", index=False)
    DEG.to_csv(data / "exp30_degenerate.csv", index=False)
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
    S.to_csv(data / "exp30_summary.csv", index=False)
    pd.set_option("display.width", 250)
    short = ["months", "first", "last", "n_med", "n_top_med", "n_bot_med", "ls_mean", "ls_t", "ls_t_nw6",
             "ls_pos", "long_mean", "short_mean", "ex_mean", "ex_t", "ex_pos"]
    for pname, _, _ in PERIODS:
        part = S[(S.split == S.primary) & (S.period == pname) & (S.variant == "all_ew")].set_index("signal") \
            .reindex(order).dropna(how="all")
        if len(part):
            print(f"\n=== pool / {pname} — all_ew, primary split: top - bottom %/mo, NW t (3 and 6 lags); "
                  f"long-only excess ===")
            print(part[short].round(2).to_string())
    for variant in VARIANTS[1:]:
        part = S[(S.split == S.primary) & (S.period == "full") & (S.variant == variant)].set_index("signal") \
            .reindex(order).dropna(how="all")
        if len(part):
            print(f"\n=== pool / full — {variant}: LS (%, t) / long excess (%, t) ===")
            print(part[["months", "n_med", "ls_mean", "ls_t", "ex_mean", "ex_t"]].round(2).to_string())
    alt = S[(S.split != S.primary) & (S.period == "full") & (S.variant == "all_ew")].set_index("signal")
    if len(alt):
        print("\n=== check: the other split (full, all_ew) ===")
        print(alt[["months", "n_top_med", "n_bot_med", "ls_mean", "ls_t", "ex_mean", "ex_t"]].round(2).to_string())
    lap("evaluation done")

    # -- batch BH over the counted family (pool) ----------------------------------------------------------------
    full = S[(S.split == S.primary) & (S.period == "full") & (S.variant == "all_ew")].set_index("signal")
    keep, dropped = [], {}
    for s in FAMILY:
        if s not in full.index:
            dropped[s] = "no evaluated month in the pool"
            continue
        pre = int(S[(S.signal == s) & (S.variant == "all_ew") & (S.split == S.primary)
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
    bh.to_csv(data / "exp30_bh_ls.csv")
    print(f"\n=== pool / full all_ew LS BH q ({len(keep)} counted OSAP signals) ===")
    print(bh.round(4).to_string() if len(bh) else "(none: no signal satisfies the sample rule)")
    print("not counted in the BH family: " + "; ".join(f"{k} ({v})" for k, v in dropped.items()))
    for s in keep:
        print(f"  {s}: LS t {full.loc[s].ls_t:.3f} (two-sided p = {2 * norm.sf(abs(full.loc[s].ls_t)):.4f})")

    print("\n=== group average next-month return (%), all_ew, full period ===")
    for name in order:
        h2 = GRP[GRP.signal == name]
        if not len(h2):
            continue
        g = h2.groupby("group")["ret"].mean() * 100
        cells = " ".join(f"{g.loc[d]:6.2f}" for d in g.index)
        print(f"{name:<26} months {h2.month.nunique():3d}  {cells}   "
              f"top-bottom {g.loc[g.index.max()] - g.loc[g.index.min()]:6.2f}")

    facts["counted_bh"] = keep
    facts["dropped_bh"] = dropped
    (data / "exp30_facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=1, default=str),
                                           encoding="utf-8")
    print("\nwrote data/exp30_{signals.npz,monthly,groups,summary,bh_ls,degenerate}.csv, data/exp30_facts.json")
    lap("done")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
