"""Experiment 23 (2026-12-28): OSAP price cluster — the 27 testable price predictors left in SignalDoc
2026.10 (Chen & Zimmermann, github.com/OpenSourceAP/CrossSection), on data/panel.npz,
data3/daily_close.npz (hfq daily close), data2/index_bars.csv (H00300), data2/announce_events.csv,
data3/monthly_trading.csv, data4/share_capital.csv and data4/instruments.csv. No new data.

This script only builds the signals (raw + signed) and writes data/exp23_raw.npz, data/exp23_signals.npz;
research/factor_check/exp23_eval.py does the backtest.

Seasonality (Heston & Sadka 2008), sign +1 for the same-month signals and -1 for the multi-year
off-season ones (Mom12mOffSeason is +1):
  MomSeasonShort          average return in the same month one year earlier
  MomSeason               same month, years 2-5      MomSeason06YrPlus   years 6-10
  MomSeason11YrPlus       years 11-15                MomSeason16YrPlus   years 16-20
  Mom12mOffSeason         average return in the other 11 months of the previous year
  MomOffSeason            other months, years 2-5    MomOffSeason06YrPlus   years 6-10
  MomOffSeason11YrPlus    years 11-15                MomOffSeason16YrPlus   years 16-20

Momentum and simple price signals:
  Mom12m          Jegadeesh & Titman (1993): return t-12..t-1            +1
  Mom6m           Jegadeesh & Titman (1993): return t-6..t-1             +1
  MRreversal      De Bondt & Thaler (1985): return t-18..t-13            -1
  MomVol          Lee & Swaminathan (2000): Mom6m decile of the top third of 6-month average turnover
                  (min 5 months), only stocks listed >= 2 years, price > 1   +1
  MomRev          Chan & Ko (2006): 1 if top Mom6m quintile and bottom Mom36m quintile, 0 if the
                  reverse, price >= 5                                        +1
  FirmAgeMom      Zhang (2006): Mom6m of the youngest quintile of firms (age >= 12 months, price >= 5) +1
  STreversal      Jegadeesh (1990): return over month t                    -1
  High52          George & Hwang (2004): price / max price over 12 months  +1
  MaxRet          Bali, Cakici & Whitelaw (2011): max daily return in month t   -1
  RealizedVol     Ang et al. (2006): SD of CAPM residuals, month t daily data   -1
  IdioVol3F       Ang et al. (2006): SD of FF3 residuals, month t daily data    -1
  BetaFP          Frazzini & Pedersen (2014): slope of 3-day stock returns on 3-day market returns over
                  5 years (min 3 years)                                     +1
  PriceDelaySlope Hou & Moskowitz (2005) D2: weighted lag betas / sum of betas, July-June windows  +1
  PriceDelayTstat Hou & Moskowitz (2005) D3: the same with t-stats, 1% trimming, monthly 10/90 winsor +1
  Price           Blume & Husic (1973): log of the unadjusted price           -1
  Size            Banz (1981): log of price x total shares                    -1
  AnnouncementReturn  Chan, Jegadeesh & Lakonishok (1996): market-adjusted return from one session
                  before to two sessions after a quarterly earnings announcement (notice date), summed
                  over the announcements whose window ends in month t        +1

Not in the OSAP family (definition / robustness checks, reported separately, not counted in BH):
  <seasonal>_A   the ten seasonal signals with the reference month read as the signal month t instead of
                  the holding month t+1, i.e. the whole window moved one month later (Heston & Sadka form
                  the portfolio in the month the signal refers to, so the family version uses the holding
                  month). A same-month signal then uses the return of the calendar month before the
                  holding month, which is not the paper's signal: the check shows how much of the result
                  depends on the calendar-month alignment.
  MomRev_noov     MomRev with the long-term return measured over t-36..t-7 (not overlapping Mom6m).
  FirmAgeMom_pool FirmAgeMom with the firm-age quintile cut inside the universe pool instead of over
                  every listed stock (the family version follows OSAP and cuts the whole market, which
                  leaves only a few dozen to a few hundred pool names in most months).
  AnnouncementReturn_shift  the announcement window moved one session later (r-1..r+2, r = the first
                  session after the notice date, i.e. the announcement session and three after it).
  AnnouncementReturn_zero   AnnouncementReturn with 0 for stocks without an announcement in the month,
                  so the sort covers the whole pool instead of the announcing stocks only.

Conventions (our choices; SignalDoc does not spell them out, and raw.githubusercontent.com is
unreachable from here, so the OSAP code could not be checked):
  - A signal at panel row k (month-end of month t) predicts the return of month t+1 (ret_1m_oo[k]).
    Seasonality is defined relative to the holding month h = t+1: year 1 = months h-12..h-1, years
    2-5 = h-60..h-13, and so on; "the same month" = the calendar month of h. Every input is <= t.
  - monthly returns: hfq close, month-end to month-end, forward filled through suspensions; a return is
    NaN unless the stock is listed at that month
  - same-month signals average the available years, needing 1 of 1, 2 of 4, 3 of 5; off-season signals
    average the available months, needing 11 of 11 (year 1) or half of the window (22 of 44, 28 of 55)
  - the monthly grid starts 2005-01 (first return 2005-02), so MomSeason needs 2008-01, 06YrPlus
    2013-01, 11YrPlus 2018-01, 16YrPlus 2023-01; the two 16-20 year signals have < 50 months
  - daily signals use the sessions of month t; MaxRet / RealizedVol / IdioVol3F need >= 15 returns
  - market = H00300 total return, rf = 0 (no risk-free series in the database)
  - FF3 daily proxy as in exp20: SMB/HML from a 2x3 sort on float cap and raw bp at the previous month
    end (bp exists from 2016-04, so IdioVol3F starts 2016-05)
  - BetaFP: simple sums of three daily returns, trailing 1260 sessions, >= 756 valid pairs; the
    Frazzini-Pedersen shrinkage (0.6 beta + 0.4) is not applied (SignalDoc's definition has none)
  - price filters use the unadjusted month-end close; firm age = months since list_date
  - Mom36m is not a SignalDoc signal: MomRev's "lowest Mom36m quintile" is read as the 36-month return
    t-36..t-1 (the no-overlap check MomRev_noov uses t-36..t-7 instead)
  - AnnouncementReturn: the announcement date is the notice date; a = the last session on or before it
    (82% of the notices are on a trading day, 17.5% on a Saturday) and the window is the daily returns of
    sessions a-1..a+2, i.e. close(a+2)/close(a-2) - 1 minus the same window of H00300. Most A-share
    reports are published after the close, so the reaction is in session a+1; the signal is dated by the
    month containing a+2, so nothing after the month-end is used. Stocks without an announcement in the
    month are NaN (the sort is conditional on an announcement, as in Chan, Jegadeesh & Lakonishok).
  - "exchcd %in% c(1,2)" filters have no A-share equivalent: all boards are used

Usage: python exp23_osap_price.py
"""
from __future__ import annotations

import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata

HERE = Path(__file__).resolve().parent
MIN_POOL = 200
MIN_DAILY = 15
PRICE_FLOOR = 5.0
BETA_FP_WINDOW = 1260
BETA_FP_MINOBS = 756
HIGH52_WINDOW = 244
HIGH52_MINOBS = 180

SEASON = {"MomSeasonShort": (1, 1), "MomSeason": (2, 5), "MomSeason06YrPlus": (6, 10),
          "MomSeason11YrPlus": (11, 15), "MomSeason16YrPlus": (16, 20),
          "Mom12mOffSeason": (1, 1), "MomOffSeason": (2, 5), "MomOffSeason06YrPlus": (6, 10),
          "MomOffSeason11YrPlus": (11, 15), "MomOffSeason16YrPlus": (16, 20)}
FAMILY = list(SEASON) + ["Mom12m", "Mom6m", "MRreversal", "MomVol", "MomRev", "FirmAgeMom", "STreversal",
                         "High52", "MaxRet", "RealizedVol", "IdioVol3F", "BetaFP", "PriceDelaySlope",
                         "PriceDelayTstat", "Price", "Size", "AnnouncementReturn"]
EXTRA = [n + "_A" for n in SEASON] + ["FirmAgeMom_pool", "MomRev_noov", "AnnouncementReturn_shift",
                                      "AnnouncementReturn_zero"]   # check signals, not family members
SIGNS = {"MomSeasonShort": 1, "MomSeason": 1, "MomSeason06YrPlus": 1, "MomSeason11YrPlus": 1,
         "MomSeason16YrPlus": 1, "Mom12mOffSeason": 1, "MomOffSeason": -1, "MomOffSeason06YrPlus": -1,
         "MomOffSeason11YrPlus": -1, "MomOffSeason16YrPlus": -1,
         "Mom12m": 1, "Mom6m": 1, "MRreversal": -1, "MomVol": 1, "MomRev": 1, "FirmAgeMom": 1,
         "STreversal": -1, "High52": 1, "MaxRet": -1, "RealizedVol": -1, "IdioVol3F": -1, "BetaFP": 1,
         "PriceDelaySlope": 1, "PriceDelayTstat": 1, "Price": -1, "Size": -1, "AnnouncementReturn": 1,
         "FirmAgeMom_pool": 1, "MomRev_noov": 1, "AnnouncementReturn_shift": 1,
         "AnnouncementReturn_zero": 1}
SIGNS.update({n + "_A": SIGNS[n] for n in SEASON})


# ---------------------------------------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------------------------------------

def compound_lags(Rf: np.ndarray, listed: np.ndarray, lags, at_rows: np.ndarray) -> np.ndarray:
    """Product of (1 + R) over the given lags at the given monthly-grid rows; NaN unless the stock is
    listed at every lag month."""
    Mm, N = Rf.shape
    idx = at_rows
    out_shape = (len(idx), N)
    prod = np.ones(out_shape)
    valid = np.ones(out_shape, bool)
    for l in lags:
        src = idx - l
        ok = src >= 0
        r = np.zeros(out_shape)
        lv = np.zeros(out_shape, bool)
        if ok.any():
            r[ok] = Rf[src[ok]]
            lv[ok] = listed[src[ok]]
        prod *= 1.0 + r
        valid &= lv
    return np.where(valid, prod - 1.0, np.nan)


def month_blocks(ym: np.ndarray, mlabels: np.ndarray) -> list[np.ndarray]:
    return [np.flatnonzero(ym == lab) for lab in mlabels]


def masked_mean(y: np.ndarray, need: int) -> np.ndarray:
    ok = np.isfinite(y)
    n = ok.sum(0)
    return np.where(n >= need, np.where(ok, y, 0.0).sum(0) / np.maximum(n, 1), np.nan)


def build_shares(sc: pd.DataFrame, symbols: np.ndarray, month_dates: list[str]) -> np.ndarray:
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


def ols_resid_sd(Y: np.ndarray, X: np.ndarray, minobs: int) -> np.ndarray:
    """SD (ddof = p) of the OLS residuals of each column of Y [S, N] on X [S, p] (intercept included)."""
    S, N = Y.shape
    p = X.shape[1]
    out = np.full(N, np.nan)
    ok = np.isfinite(Y) & np.isfinite(X).all(axis=1)[:, None]
    n = ok.sum(0)
    idx = np.flatnonzero(n >= minobs)
    if len(idx) == 0:
        return out
    V = ok[:, idx].astype(np.float64)
    XX = (X[:, :, None] * X[:, None, :]).reshape(S, p * p)
    XtX = (V.T @ XX).reshape(len(idx), p, p)
    Xty = np.where(ok[:, idx], Y[:, idx], 0.0).T @ X
    scale = np.maximum(np.abs(np.diagonal(XtX, axis1=1, axis2=2)).mean(axis=1), 1.0)
    ridge = 1e-10 * scale[:, None, None] * np.eye(p)[None]
    b = np.linalg.solve(XtX + ridge, Xty[..., None])[..., 0]
    e = np.where(ok[:, idx], Y[:, idx] - X @ b.T, 0.0)
    sse = (e * e).sum(0)
    out[idx] = np.where(sse > 0, np.sqrt(sse / (n[idx] - p)), np.nan)
    return out


def daily_ff3_proxy(dret: np.ndarray, cap: np.ndarray, bp_raw: np.ndarray, listed_p: np.ndarray,
                    blocks: list[np.ndarray], pk: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Daily SMB / HML from a 2x3 sort on float cap and raw bp at the previous month end (as in exp20)."""
    T, N = dret.shape
    smb_d = np.full(T, np.nan)
    hml_d = np.full(T, np.nan)

    def nm(v):
        v = np.asarray(v, float)
        v = v[np.isfinite(v)]
        return float(v.mean()) if len(v) else np.nan

    for g in range(1, len(blocks)):
        k = g - pk[0]
        if k < 1:
            continue
        c = cap[k - 1]
        b = bp_raw[k - 1]
        lst = listed_p[k - 1] & np.isfinite(c) & (c > 0)
        if lst.sum() < 100:
            continue
        ok_b = lst & np.isfinite(b) & (b > 0)
        if ok_b.sum() < 100:
            continue
        med = np.median(c[lst])
        b30, b70 = np.quantile(b[ok_b], [0.3, 0.7])
        Sm = ok_b & (c <= med)
        Bg = ok_b & (c > med)
        groups = [Sm & (b <= b30), Sm & (b > b30) & (b <= b70), Sm & (b > b70),
                  Bg & (b <= b30), Bg & (b > b30) & (b <= b70), Bg & (b > b70)]
        sel = blocks[g]
        if len(sel) == 0:
            continue
        Dm = dret[sel].astype(np.float64)
        gm = np.full((len(groups), len(sel)), np.nan)
        for j, msk in enumerate(groups):
            ix = np.flatnonzero(msk)
            if len(ix) == 0:
                continue
            sub = Dm[:, ix]
            fin = np.isfinite(sub)
            cnt = fin.sum(axis=1)
            with np.errstate(invalid="ignore", divide="ignore"):
                gm[j] = np.where(cnt > 0, np.where(fin, sub, 0).sum(axis=1) / np.maximum(cnt, 1), np.nan)
        for si, t in enumerate(sel):
            smb_d[t] = nm([gm[0, si], gm[1, si], gm[2, si]]) - nm([gm[3, si], gm[4, si], gm[5, si]])
            hml_d[t] = nm([gm[2, si], gm[5, si]]) - nm([gm[0, si], gm[3, si]])
    return smb_d, hml_d


def beta_fp(dret: np.ndarray, mkt_d: np.ndarray, rows: np.ndarray, window: int = BETA_FP_WINDOW,
            minobs: int = BETA_FP_MINOBS, chunk: int = 600) -> np.ndarray:
    """Slope of the 3-day stock return on the 3-day market return over the trailing `window` sessions
    ending at each panel row (>= minobs valid pairs)."""
    T, N = dret.shape
    x = np.full(T, np.nan)
    x[2:] = mkt_d[2:] + mkt_d[1:-1] + mkt_d[:-2]
    xok = np.isfinite(x)
    out = np.full((len(rows), N), np.nan)

    def cs(a: np.ndarray) -> np.ndarray:
        return np.vstack([np.zeros((1, a.shape[1])), np.cumsum(a, axis=0)])

    for j0 in range(0, N, chunk):
        j1 = min(N, j0 + chunk)
        Y = dret[:, j0:j1].astype(np.float64)
        y = np.full_like(Y, np.nan)
        y[2:] = Y[2:] + Y[1:-1] + Y[:-2]
        ok = np.isfinite(y) & xok[:, None]
        V = ok.astype(np.float64)
        yz = np.where(ok, y, 0.0)
        xz = np.where(ok, x[:, None], 0.0)
        cV, cY, cX, cYY, cXX, cXY = cs(V), cs(yz), cs(xz), cs(yz * yz), cs(xz * xz), cs(xz * yz)
        for k, r in enumerate(rows):
            lo = int(r) - window + 1
            if lo < 0:
                continue
            n = cV[r + 1] - cV[lo]
            sy, sx = cY[r + 1] - cY[lo], cX[r + 1] - cX[lo]
            syy, sxx, sxy = cYY[r + 1] - cYY[lo], cXX[r + 1] - cXX[lo], cXY[r + 1] - cXY[lo]
            nn = np.maximum(n, 1.0)
            cov = sxy - sx * sy / nn
            vy = syy - sy * sy / nn
            vx = sxx - sx * sx / nn
            with np.errstate(invalid="ignore", divide="ignore"):
                out[k, j0:j1] = np.where((n >= minobs) & (vx > 0) & (vy > 0), cov / vx, np.nan)
    return out


def price_delay_slope(dret: np.ndarray, mkt: np.ndarray, ym: np.ndarray, windows) -> dict:
    """Hou & Moskowitz D2 (slope ratio) and D3 (t-stat ratio) for each July..June window."""
    T, N = dret.shape
    lag = np.full((T, 4), np.nan)
    for n in range(1, 5):
        lag[n:, n - 1] = mkt[:-n]
    wgt = np.arange(5, dtype=np.float64)          # weights 1..4 on the four lags
    out = {}
    for Y, sel in windows:
        X = np.column_stack([np.ones(len(sel)), mkt[sel], lag[sel]])   # (n, 6)
        mkt_ok = np.isfinite(X).all(axis=1)
        Yw = dret[sel].astype(np.float64)
        valid = np.isfinite(Yw) & mkt_ok[:, None]
        n_obs = valid.sum(axis=0)
        V = valid.astype(np.float64)
        Yz = np.where(valid, Yw, 0.0)
        XXflat = (X[:, :, None] * X[:, None, :]).reshape(len(sel), 36)
        XX = (V.T @ XXflat).reshape(N, 6, 6)
        Xy = Yz.T @ X
        yy = (Yz * Yz).sum(axis=0)
        ysum = Yz.sum(axis=0)
        nn = np.maximum(n_obs, 1)
        tss = yy - ysum ** 2 / nn
        m1 = V.T @ X[:, 1]
        m2 = V.T @ (X[:, 1] ** 2)
        var_mkt = m2 / nn - (m1 / nn) ** 2
        last_pos = len(sel) - 1 - np.argmax(valid[::-1], axis=0)
        last_month = ym[sel[last_pos]]
        ok = (n_obs >= 26) & (tss > 0) & (var_mkt > 0) & (last_month == f"{Y}-06")
        d2 = np.full(N, np.nan)
        d3 = np.full(N, np.nan)
        idx = np.flatnonzero(ok)
        if len(idx):
            Ainv = np.linalg.inv(XX[idx] + 1e-12 * np.eye(6))
            b = (Ainv @ Xy[idx][..., None])[..., 0]
            sse = np.maximum(yy[idx] - (b * Xy[idx]).sum(axis=1), 0.0)
            s2 = sse / np.maximum(n_obs[idx] - 6, 1)
            se = np.sqrt(np.maximum(s2[:, None] * np.diagonal(Ainv, axis1=1, axis2=2), 1e-300))
            tstat = b / se
            num_b, den_b = (b[:, 1:] * wgt).sum(1), b[:, 1:].sum(1)
            num_t, den_t = (tstat[:, 1:] * wgt).sum(1), tstat[:, 1:].sum(1)
            with np.errstate(invalid="ignore", divide="ignore"):
                d2[idx] = np.where(np.abs(den_b) > 1e-12, num_b / den_b, np.nan)
                d3[idx] = np.where(np.abs(den_t) > 1e-12, num_t / den_t, np.nan)
            # D3 only: trim the extreme 1% of the coefficients, standard errors and t-stats
            trim = np.zeros(len(idx), bool)
            for arr in list(b[:, 1:].T) + list(se[:, 1:].T) + list(tstat[:, 1:].T):
                lo_, hi_ = np.nanquantile(arr, [0.01, 0.99])
                trim |= (arr < lo_) | (arr > hi_)
            d3[idx[trim]] = np.nan
        out[Y] = (d2, d3)
        print(f"  PriceDelay window {Y-1}-07..{Y}-06: {len(sel)} sessions, {len(idx)} stocks", flush=True)
    return out


def ports(v: np.ndarray, k: int) -> np.ndarray:
    """Port number 1..k by rank over the finite values (top = k), NaN elsewhere."""
    out = np.full(v.shape, np.nan)
    ok = np.isfinite(v)
    n = int(ok.sum())
    if n < k:
        return out
    out[ok] = np.clip(np.ceil(rankdata(v[ok], method="average") / n * k), 1, k)
    return out


def rank_corr(a: np.ndarray, b: np.ndarray) -> float:
    x = pd.Series(a).rank().to_numpy()
    y = pd.Series(b).rank().to_numpy()
    xc, yc = x - x.mean(), y - y.mean()
    den = np.sqrt((xc @ xc) * (yc @ yc))
    return float(xc @ yc / den) if den > 0 else np.nan


def seasonal(R: np.ndarray, pk: np.ndarray, y1: int, y2: int, same_month: bool, ref_shift: int) -> np.ndarray:
    """Heston-Sadka seasonal signal at the panel rows.

    ref_shift = 1: the reference month is the holding month h = t + 1 (the family version);
    ref_shift = 0: the reference month is the signal month t (the alignment check).
    Years y1..y2 before the reference month: months ref-12*y2 .. ref-12*y1+11."""
    M = len(pk)
    N = R.shape[1]
    Mm = R.shape[0]
    nyrs = y2 - y1 + 1
    out = np.full((M, N), np.nan)
    for k in range(M):
        ref = int(pk[k]) + ref_shift
        if same_month:
            lags = [ref - 12 * i for i in range(y1, y2 + 1)]
            lags = [l for l in lags if 1 <= l < Mm]
            need = 1 if nyrs == 1 else (nyrs + 1) // 2
            if len(lags) < need:
                continue
            out[k] = masked_mean(R[lags], need)
        else:
            lo = max(ref - 12 * y2, 1)
            hi = min(ref - 12 * y1 + 11, ref - 1)
            if lo > hi:
                continue
            idx = np.arange(lo, hi + 1)
            keep = (idx - ref) % 12 != 0
            need = 11 if nyrs == 1 else (11 * nyrs + 1) // 2
            out[k] = masked_mean(R[idx[keep]], need)
    return out


def main() -> None:
    t0 = time.time()

    def lap(msg: str) -> None:
        print(f"[{time.time() - t0:5.1f}s] {msg}", flush=True)

    data, data2, data3, data4 = HERE / "data", HERE / "data2", HERE / "data3", HERE / "data4"
    panel = np.load(data / "panel.npz", allow_pickle=True)
    dc = np.load(data3 / "daily_close.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    symbols = np.array([str(s) for s in panel["symbols"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    uclose = dc["uclose_m"].astype(np.float64)
    bp_raw = dc["bp_raw"].astype(np.float64)
    close = dc["close"]
    T, N, M = len(sessions), len(symbols), len(rows)
    assert np.array_equal(dc["rows"], rows), "data3 rows differ"
    del panel, dc

    # -- monthly grid -------------------------------------------------------------------------------------
    ym = np.array([s[:7] for s in sessions])
    me = np.flatnonzero(ym[:-1] != ym[1:])
    mlabels = ym[me]
    Mm = len(me)
    pk = np.searchsorted(me, rows)
    assert np.array_equal(me[pk], rows), "panel rows are not month ends"
    assert np.array_equal(pk, pk[0] + np.arange(M)), "panel months are not consecutive"
    lap(f"monthly grid {Mm} months {mlabels[0]}..{mlabels[-1]}; panel rows {months[0]}..{months[-1]} "
        f"start at grid {pk[0]}")

    # -- daily close -> forward filled, listed, monthly returns -------------------------------------------
    has_bar = np.isfinite(close)
    idx = np.where(has_bar, np.arange(T, dtype=np.int32)[:, None], 0)
    np.maximum.accumulate(idx, axis=0, out=idx)
    CFF = close[idx, np.arange(N)[None, :]]
    del idx
    first_bar = np.argmax(has_bar, axis=0)
    last_bar = T - 1 - np.argmax(has_bar[::-1], axis=0)
    never = ~has_bar.any(axis=0)
    listed = (me[:, None] >= first_bar[None, :]) & (me[:, None] <= last_bar[None, :]) & ~never[None, :]
    listed_p = listed[pk]
    P = CFF[me].astype(np.float64)
    R = np.full((Mm, N), np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        R[1:] = P[1:] / P[:-1] - 1.0
    R = np.where(listed & np.isfinite(R), R, np.nan)
    Rf = np.nan_to_num(R, nan=0.0)
    lap(f"monthly returns: {np.isfinite(R).sum() / Mm / N * 100:.1f}% finite")

    # -- daily returns and market --------------------------------------------------------------------------
    prev_close = np.vstack([np.full((1, N), np.nan, np.float32), CFF[:-1]])
    with np.errstate(invalid="ignore", divide="ignore"):
        dret = (close / prev_close - 1.0).astype(np.float32)
    del prev_close, CFF
    ib = pd.read_csv(data2 / "index_bars.csv")
    h = ib[ib["symbol"] == "H00300"].sort_values("trade_date")
    hs = pd.Series(h["close"].to_numpy(float), index=h["trade_date"].astype(str).str[:10].to_numpy())
    mkt_close = hs.reindex(sessions).to_numpy(float)
    prev0 = float(hs.loc["2004-12-31"])
    assert np.isfinite(mkt_close).all(), "index close has NaN on a session"
    idx_full = np.concatenate([[prev0], mkt_close])
    mkt_d = idx_full[1:] / idx_full[:-1] - 1.0
    blocks = month_blocks(ym, mlabels)
    lap("daily returns and H00300 ready")

    raw: dict[str, np.ndarray] = {}

    # -- seasonality ---------------------------------------------------------------------------------------
    for name, (y1, y2) in SEASON.items():
        same = name.startswith("MomSeason")
        raw[name] = seasonal(R, pk, y1, y2, same_month=same, ref_shift=1)
        raw[name + "_A"] = seasonal(R, pk, y1, y2, same_month=same, ref_shift=0)
    lap("seasonality done")

    # -- momentum on the monthly grid ----------------------------------------------------------------------
    raw["Mom12m"] = compound_lags(Rf, listed, range(1, 13), pk)
    raw["Mom6m"] = compound_lags(Rf, listed, range(1, 7), pk)
    raw["MRreversal"] = compound_lags(Rf, listed, range(13, 19), pk)
    mom36 = compound_lags(Rf, listed, range(1, 37), pk)
    raw["STreversal"] = R[pk]
    lap("momentum done")

    # -- firm age (months since list_date) -----------------------------------------------------------------
    ins = pd.read_csv(data4 / "instruments.csv", dtype={"symbol": str})
    spos = {str(s): j for j, s in enumerate(symbols)}
    list_date = np.full(N, np.datetime64("NaT"), dtype="datetime64[D]")
    for s, d in zip(ins["symbol"], ins["list_date"]):
        j = spos.get(str(s))
        if j is not None and isinstance(d, str):
            list_date[j] = np.datetime64(d[:10], "D")
    mend = np.array([str(pd.Period(m, freq="M").end_time.date()) for m in months], dtype="datetime64[D]")
    with np.errstate(invalid="ignore"):
        age = (mend[:, None] - list_date[None, :]).astype("timedelta64[D]").astype(np.float64) / 30.4375
    age = np.where(listed_p, age, np.nan)
    price_ok = np.isfinite(uclose) & (uclose >= PRICE_FLOOR)

    # -- FirmAgeMom: Mom6m of the youngest quintile (age >= 12 months, price >= 5) --------------------------
    # family version: the age quintile is cut over every listed stock (the whole market, as in OSAP), which
    # leaves only a few dozen to a few hundred pool names; FirmAgeMom_pool cuts it inside the universe pool
    fam = np.full((M, N), np.nan)
    fam_pool = np.full((M, N), np.nan)
    for k in range(M):
        ok = np.isfinite(age[k]) & (age[k] >= 12) & price_ok[k] & np.isfinite(raw["Mom6m"][k])
        if ok.sum() < 50:
            continue
        cut = np.quantile(age[k][ok], 0.20)
        fam[k] = np.where(ok & (age[k] <= cut), raw["Mom6m"][k], np.nan)
        okp = ok & universe[k]
        if okp.sum() >= 50:
            cutp = np.quantile(age[k][okp], 0.20)
            fam_pool[k] = np.where(okp & (age[k] <= cutp), raw["Mom6m"][k], np.nan)
    raw["FirmAgeMom"] = fam
    raw["FirmAgeMom_pool"] = fam_pool
    lap("FirmAgeMom done")

    # -- MomRev: Mom6m top quintile and Mom36m bottom quintile (1) / the reverse (0) -----------------------
    mom36_noov = compound_lags(Rf, listed, range(7, 37), pk)
    mrev = np.full((M, N), np.nan)
    mrev_noov = np.full((M, N), np.nan)
    for k in range(M):
        if not price_ok[k].any():
            continue
        q6 = ports(raw["Mom6m"][k], 5)
        for arr, long in ((mrev, mom36[k]), (mrev_noov, mom36_noov[k])):
            q36 = ports(long, 5)
            v = np.full(N, np.nan)
            v[(q6 == 5) & (q36 == 1)] = 1.0
            v[(q6 == 1) & (q36 == 5)] = 0.0
            arr[k] = np.where(price_ok[k], v, np.nan)
    raw["MomRev"] = mrev
    raw["MomRev_noov"] = mrev_noov
    lap("MomRev done")

    # -- monthly turnover and MomVol -----------------------------------------------------------------------
    tr = pd.read_csv(data3 / "monthly_trading.csv", dtype={"symbol": str})
    tr["m"] = tr.month.str[:7]
    tmonths = np.array(sorted(tr.m.unique()))
    MT = len(tmonths)
    tpos = {m: i for i, m in enumerate(tmonths)}
    ti = tr.m.map(tpos).to_numpy()
    sj = tr.symbol.map(spos).to_numpy()
    if np.isnan(sj).any():
        raise SystemExit(f"{int(np.isnan(sj).sum())} trading rows have symbols outside the panel")
    vol = np.full((MT, N), np.nan)
    vol[ti, sj] = tr["vol_sum"].to_numpy(float)
    del tr
    off = tpos[months[0]]
    if not np.array_equal(tmonths[off:off + M], months):
        raise SystemExit("monthly_trading months do not line up with the panel months")
    sc = pd.read_csv(data4 / "share_capital.csv", dtype={"symbol": str})
    shares_t = build_shares(sc, symbols, [str(pd.Period(m, freq="M").end_time.date()) for m in tmonths])
    shares_p = shares_t[off:off + M]
    with np.errstate(invalid="ignore", divide="ignore"):
        to = vol / shares_t                              # monthly turnover, fraction of total shares
    mvol = np.full((M, N), np.nan)
    for k in range(M):
        t = k + off
        w = to[t - 5:t + 1]
        v6 = masked_mean(w, 5)
        vport = ports(np.where(listed_p[k], v6, np.nan), 3)
        mport = ports(raw["Mom6m"][k], 10)
        keep = (vport == 3) & np.isfinite(mport) & (age[k] >= 24) & np.isfinite(uclose[k]) & (uclose[k] > 1)
        mvol[k] = np.where(keep, mport, np.nan)
    raw["MomVol"] = mvol
    lap("MomVol done")

    # -- Price and Size ------------------------------------------------------------------------------------
    with np.errstate(invalid="ignore", divide="ignore"):
        raw["Price"] = np.where(uclose > 0, np.log(uclose), np.nan)
        mve = uclose * shares_p
        raw["Size"] = np.where(np.isfinite(mve) & (mve > 0), np.log(mve), np.nan)
    del shares_t, to, vol

    # -- High52 --------------------------------------------------------------------------------------------
    high52 = np.full((M, N), np.nan)
    for k in range(M):
        r = int(rows[k])
        lo = r - HIGH52_WINDOW + 1
        if lo < 0:
            continue
        W = close[lo:r + 1]
        ok = np.isfinite(W)
        cnt = ok.sum(0)
        mx = np.where(ok, W, -np.inf).max(0)
        with np.errstate(invalid="ignore", divide="ignore"):
            high52[k] = np.where(cnt >= HIGH52_MINOBS, close[r] / mx, np.nan)
    raw["High52"] = high52
    lap("High52 done")

    # -- MaxRet / RealizedVol (month t daily data) ---------------------------------------------------------
    maxret = np.full((Mm, N), np.nan)
    rvol = np.full((Mm, N), np.nan)
    for g, sel in enumerate(blocks):
        if len(sel) < MIN_DAILY:
            continue
        Y = dret[sel].astype(np.float64)
        ok = np.isfinite(Y)
        cnt = ok.sum(0)
        maxret[g] = np.where(cnt >= MIN_DAILY, np.where(ok, Y, -np.inf).max(0), np.nan)
        rvol[g] = ols_resid_sd(Y, np.column_stack([np.ones(len(sel)), mkt_d[sel]]), MIN_DAILY)
    raw["MaxRet"] = maxret[pk]
    raw["RealizedVol"] = rvol[pk]
    lap("MaxRet / RealizedVol done")

    # -- IdioVol3F (daily FF3 proxy, as in exp20) ----------------------------------------------------------
    smb_d, hml_d = daily_ff3_proxy(dret, cap, bp_raw, listed_p, blocks, pk)
    first_ff3 = int(np.flatnonzero(np.isfinite(smb_d) & np.isfinite(hml_d))[0])
    lap(f"daily FF3 proxy: first session {sessions[first_ff3]} ({ym[first_ff3]})")
    iv3 = np.full((Mm, N), np.nan)
    for g, sel in enumerate(blocks):
        if len(sel) < MIN_DAILY or not (np.isfinite(smb_d[sel]).all() and np.isfinite(hml_d[sel]).all()):
            continue
        X = np.column_stack([np.ones(len(sel)), mkt_d[sel], smb_d[sel], hml_d[sel]])
        iv3[g] = ols_resid_sd(dret[sel].astype(np.float64), X, MIN_DAILY)
    raw["IdioVol3F"] = iv3[pk]
    del smb_d, hml_d
    lap("IdioVol3F done")

    # -- BetaFP --------------------------------------------------------------------------------------------
    raw["BetaFP"] = beta_fp(dret, mkt_d, rows)
    lap("BetaFP done")

    # -- PriceDelaySlope / PriceDelayTstat -----------------------------------------------------------------
    windows = []
    for Y in range(2006, 2027):
        sel = np.flatnonzero((ym >= f"{Y-1}-07") & (ym <= f"{Y}-06"))
        if len(sel) >= 100:
            windows.append((Y, sel))
    pd_win = price_delay_slope(dret, mkt_d, ym, windows)
    j = int(np.flatnonzero(symbols == "600519")[0])
    dret_600519 = dret[:, j].astype(np.float64).copy()      # kept for the hand check below
    del dret
    d2 = np.full((M, N), np.nan)
    d3 = np.full((M, N), np.nan)
    for k in range(M):
        y_, m_ = int(months[k][:4]), int(months[k][5:7])
        Y = y_ if m_ >= 7 else y_ - 1
        if Y in pd_win:
            d2[k], d3[k] = pd_win[Y]
    for k in range(M):                                   # D3: winsorize at the monthly 10 / 90 percentiles
        ok = np.isfinite(d3[k])
        if ok.sum() >= 50:
            lo_, hi_ = np.quantile(d3[k][ok], [0.10, 0.90])
            d3[k] = np.clip(d3[k], lo_, hi_)
    raw["PriceDelaySlope"] = d2
    raw["PriceDelayTstat"] = d3
    lap("PriceDelay done")

    # -- AnnouncementReturn --------------------------------------------------------------------------------
    ann = pd.read_csv(data2 / "announce_events.csv", dtype={"symbol": str})
    nd = ann.notice_date.to_numpy()
    si = ann.symbol.map(spos).to_numpy()
    a = np.searchsorted(sessions, nd, side="right") - 1        # last session on or before the notice date
    rr = np.searchsorted(sessions, nd, side="right")           # first session after the notice date
    ok = (si >= 0) & (a - 2 >= 0) & (a + 3 < T)
    a, rr, si = a[ok], rr[ok], si[ok].astype(np.int64)

    def window(a0: np.ndarray) -> np.ndarray:
        """Market-adjusted return over the sessions a0-1..a0+2 (close(a0+2)/close(a0-2) - 1, less H00300)."""
        with np.errstate(invalid="ignore", divide="ignore"):
            return (close[a0 + 2, si] / close[a0 - 2, si] - 1.0
                    - (mkt_close[a0 + 2] / mkt_close[a0 - 2] - 1.0))

    def to_months(a0: np.ndarray, car: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        kk = np.searchsorted(rows, a0 + 2, side="left")       # rows[k-1] < a0+2 <= rows[k]
        inr = (kk > 0) & (kk < M) & np.isfinite(car)
        total = np.zeros((M, N))
        np.add.at(total, (kk[inr], si[inr]), car[inr])
        flag = np.zeros((M, N), bool)
        flag[kk[inr], si[inr]] = True
        return total, flag

    tot, has = to_months(a, window(a))
    raw["AnnouncementReturn"] = np.where(has, tot, np.nan)
    tot_s, has_s = to_months(rr, window(rr))
    raw["AnnouncementReturn_shift"] = np.where(has_s, tot_s, np.nan)
    raw["AnnouncementReturn_zero"] = np.where(listed_p, np.where(has, tot, 0.0), np.nan)
    on_sess = float(np.isin(nd, sessions).mean())
    lap(f"AnnouncementReturn done: {int(has.sum())} announcement windows in {int(has.any(1).sum())} months "
        f"({on_sess:.1%} of the notice dates are trading days)")

    # -- save ----------------------------------------------------------------------------------------------
    order = FAMILY + EXTRA
    signals = {k: raw[k] * SIGNS[k] for k in order}
    np.savez_compressed(data / "exp23_raw.npz", months=months,
                        **{k: v.astype(np.float32) for k, v in raw.items()})
    np.savez_compressed(data / "exp23_signals.npz", months=months,
                        **{k: v.astype(np.float32) for k, v in signals.items()})

    print("\nsignal coverage (first month with >= 200 names in the universe):", flush=True)
    for name in order:
        s = signals[name]
        cov = (np.isfinite(s) & universe & np.isfinite(ret)).sum(axis=1)
        ok_m = cov >= MIN_POOL
        first = months[int(np.flatnonzero(ok_m)[0])] if ok_m.any() else "never"
        print(f"  {name:<20} {first}  months with >=200: {int(ok_m.sum())}  "
              f"median n: {int(np.median(cov[ok_m])) if ok_m.any() else 0}", flush=True)

    # -- checks --------------------------------------------------------------------------------------------
    values = np.load(data / "panel.npz", allow_pickle=True)["values"].astype(np.float64)
    fnames = [str(f) for f in np.load(data / "panel.npz", allow_pickle=True)["factors"]]
    print("\ncheck bridges to the existing panel factors (mean monthly rank correlation of the signed "
          "signal with the panel factor):", flush=True)
    for sig, fac in (("Mom12m", "mom_12_1"), ("Mom6m", "mom_6_1"), ("STreversal", "rev_1m"),
                     ("High52", "high_52w"), ("MaxRet", "max_20"), ("RealizedVol", "ivol_60"),
                     ("Size", "ln_float_mcap")):
        fi = fnames.index(fac)
        c = []
        for k in range(M):
            ok = universe[k] & np.isfinite(signals[sig][k]) & np.isfinite(values[k, :, fi]) & np.isfinite(ret[k])
            if ok.sum() >= MIN_POOL:
                c.append(rank_corr(signals[sig][k, ok], values[k, ok, fi]))
        print(f"  {sig:<14} vs {fac:<14} {np.nanmean(c):6.3f}  ({len(c)} months)", flush=True)

    k = int(np.flatnonzero(months == "2024-06")[0])
    g = int(pk[k])
    rk = int(rows[k])
    mom6_hand = P[g - 1, j] / P[g - 7, j] - 1.0          # months t-6..t-1 = P[t-1] / P[t-7] - 1
    mom12_hand = P[g - 1, j] / P[g - 13, j] - 1.0
    st_hand = P[g, j] / P[g - 1, j] - 1.0
    W = close[rk - HIGH52_WINDOW + 1:rk + 1, j]
    h52_hand = float(close[rk, j] / np.nanmax(W))
    sel = blocks[g]
    mx_hand = float(np.nanmax(dret_600519[sel]))
    print(f"\ncheck 600519 at {months[k]}: Mom6m {raw['Mom6m'][k, j]:.6f} (hand {mom6_hand:.6f}), "
          f"Mom12m {raw['Mom12m'][k, j]:.6f} (hand {mom12_hand:.6f}), "
          f"STreversal {raw['STreversal'][k, j]:.6f} (hand {st_hand:.6f}), "
          f"High52 {raw['High52'][k, j]:.6f} (hand {h52_hand:.6f}), MaxRet {raw['MaxRet'][k, j]:.6f} "
          f"(hand {mx_hand:.6f}), MomSeasonShort {raw['MomSeasonShort'][k, j]:.6f} "
          f"(R[{mlabels[g - 11]}] {R[g - 11, j]:.6f}), BetaFP {raw['BetaFP'][k, j]:.3f}, "
          f"Size {raw['Size'][k, j]:.3f}, Price {raw['Price'][k, j]:.3f}", flush=True)
    bfp = raw["BetaFP"][universe & np.isfinite(raw["BetaFP"])]
    print(f"check BetaFP: pool median {np.nanmedian(bfp):.3f}, p5 {np.nanpercentile(bfp, 5):.3f}, "
          f"p95 {np.nanpercentile(bfp, 95):.3f}", flush=True)
    e14 = data / "exp14_signals.npz"
    if e14.exists():
        z = np.load(e14, allow_pickle=True)
        rsq = z["PriceDelayRsq"].astype(np.float64)
        for sig, arr in (("PriceDelaySlope", d2), ("PriceDelayTstat", d3)):
            c = []
            for k in range(M):
                ok = universe[k] & np.isfinite(arr[k]) & np.isfinite(rsq[k]) & np.isfinite(ret[k])
                if ok.sum() >= MIN_POOL:
                    c.append(rank_corr(arr[k, ok], rsq[k, ok]))
            print(f"check {sig} vs exp14 PriceDelayRsq: mean rank corr {np.nanmean(c):.3f} "
                  f"({len(c)} months)", flush=True)
    lap("wrote exp23_raw.npz, exp23_signals.npz")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
