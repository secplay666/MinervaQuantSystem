"""Experiment 14 (2026-12-27): OSAP first batch — 7 price signals from Chen & Zimmermann's Open Source
Asset Pricing library (SignalDoc 2026.10, github.com/OpenSourceAP/CrossSection).

Signals (the OSAP predictor code ported to our data):
  IntMom            Novy-Marx (2012): compound monthly returns of months t-12..t-7
  LRreversal        De Bondt & Thaler (1985): compound monthly returns of months t-36..t-13 (sign -1)
  IndMom            Grinblatt & Moskowitz (1999): cap-weighted mean of 6-month momentum within the industry
  IndRetBig         Hou (2007): mean same-month return of the largest 30% (rank) in the industry, given to
                    the other 70% (NaN for the big firms themselves)
  ResidualMomentum  Blitz, Huij & Martens (2011): mean/sd of the last 11 residuals of a 36-month rolling
                    regression on FF3 (proxy: MKT = CSI 300 total return, SMB/HML = 2x3 sort on float cap
                    and raw bp); ResidualMomentum_MKT = the market-only variant (longer sample)
  PriceDelayRsq     Hou & Moskowitz (2005): 1 - R2(restricted)/R2(unrestricted), daily returns on the
                    market return and its 4 lags over July..June windows, forward filled
  TrendFactor       Han, Zhou & Zhu (2016): smoothed cross-sectional regression coefficients on 11 moving
                    averages of the daily price
  IndMom_L2 / IndRetBig_L2: the industry signals with Shenwan L2 instead of L1 (robustness)

Differences from OSAP forced by our data:
  - monthly returns: hfq close, month-end close to close (forward filled through suspensions); ret NaN -> 0
  - industry: Shenwan L1 (point in time) instead of 2-digit SIC / FF48
  - market: H00300 CSI 300 total return index; rf = 0 (the database has no risk-free series)
  - FF3: SMB/HML from a 2x3 sort on float cap and raw bp (bp exists from 2016-04, so the FF3
    ResidualMomentum starts 2020-03; the market-only variant starts 2009-11)
  - TrendFactor filters: unadjusted close >= 5 yuan, float cap >= 10th percentile of SSE main board
    stocks (the NYSE 10th percentile analog), common stocks of the three exchanges (no BSE)

Evaluation: 1,800-name liquidity universe, next-month ret_1m_oo, decile long-short (top - bottom 10%,
equal weight), long-only excess vs the universe equal weight, Newey-West (3 lags) t; periods full,
2006-2020, 2021-2023, 2024-2026; variants all_ew (main), all_vw, ex20_ew, large_ew.

Usage: python exp14_osap_price.py [data_dir] [data2_dir] [data3_dir]
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

MIN_POOL = 200
VARIANTS = ("all_ew", "all_vw", "ex20_ew", "large_ew")
PERIODS = (("full", "2006-01", "2026-12"), ("2006-2020", "2006-01", "2020-12"),
           ("2021-2023", "2021-01", "2023-12"), ("2024-2026", "2024-01", "2026-12"))
DECILES = 10
LAGS_TF = [3, 5, 10, 20, 50, 100, 200, 400, 600, 800, 1000]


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


def nanmean0(a, axis=0):
    a = np.asarray(a, float)
    ok = np.isfinite(a)
    cnt = ok.sum(axis=axis)
    with np.errstate(invalid="ignore", divide="ignore"):
        out = np.where(cnt > 0, np.where(ok, a, 0).sum(axis=axis) / np.maximum(cnt, 1), np.nan)
    return out


# ---------------------------------------------------------------------------------------------------------
# monthly-grid helpers
# ---------------------------------------------------------------------------------------------------------

def compound_lags(Rf: np.ndarray, listed: np.ndarray, lags, at_rows: np.ndarray | None = None) -> np.ndarray:
    """Product of (1 + R) over the given lags; NaN unless the stock is listed at every lag month.

    at_rows: indices into the monthly grid (panel rows). None -> the whole grid."""
    Mm, N = Rf.shape
    if at_rows is None:
        idx = np.arange(Mm)
        out_shape = (Mm, N)
    else:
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


def industry_signals(R: np.ndarray, pk: np.ndarray, ind: np.ndarray, cap: np.ndarray, mom6m: np.ndarray,
                     listed_p: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """IndMom and IndRetBig for every panel row; R is the monthly grid [Mm, N], ind/cap/mom6m/listed_p are
    panel-row arrays [M, N] (int, -1 = unclassified); pk maps panel row -> grid row."""
    M, N = ind.shape
    indmom = np.full((M, N), np.nan)
    indretbig = np.full((M, N), np.nan)
    for k in range(M):
        ik = ind[k]
        c = cap[k]
        rk_ = R[pk[k]]
        lst = listed_p[k] & (ik >= 0)
        if lst.sum() < 100:
            continue
        # -- IndMom: cap-weighted mean of Mom6m within industry, given to every listed stock in it
        ok = lst & np.isfinite(mom6m[k]) & np.isfinite(c) & (c > 0)
        if ok.sum() >= 50:
            codes, inv = np.unique(ik[ok], return_inverse=True)
            num = np.bincount(inv, weights=mom6m[k][ok] * c[ok])
            den = np.bincount(inv, weights=c[ok])
            lut = np.full(int(ik.max()) + 1, np.nan)
            lut[codes] = np.where(den > 0, num / den, np.nan)
            indmom[k, lst] = lut[ik[lst]]
        # -- IndRetBig: mean return of the big 30% (relrank > 0.7) in the industry, NaN for the big firms
        ok = lst & np.isfinite(c)
        if ok.sum() >= 50:
            df = pd.DataFrame({"ind": ik[ok], "cap": c[ok], "r": rk_[ok]})
            df["rk"] = df.groupby("ind")["cap"].rank(method="average", pct=True)
            bigmean = df[df["rk"] > 0.7].groupby("ind")["r"].mean()
            out = np.full(N, np.nan)
            out[lst] = pd.Series(ik[lst]).map(bigmean).to_numpy()
            out[ok] = np.where(df["rk"].to_numpy() >= 0.7, np.nan, out[ok])
            indretbig[k] = out
    return indmom, indretbig


def residual_momentum(R: np.ndarray, X: np.ndarray) -> np.ndarray:
    """Rolling 36-month OLS residuals of R on X (with intercept in X), then mean/sd of the last 11
    shifted residuals (t-11..t-1), ddof=1."""
    M, N = R.shape
    E = np.full((M, N), np.nan)
    good = np.isfinite(X).all(axis=1)
    for k in range(35, M):
        sl = slice(k - 35, k + 1)
        if not good[sl].all():
            continue
        Xw = X[sl]
        Yw = R[sl]
        ok = np.isfinite(Yw).all(axis=0)
        if not ok.any():
            continue
        B = np.linalg.solve(Xw.T @ Xw, Xw.T @ Yw[:, ok])
        E[k, ok] = Yw[-1, ok] - Xw[-1] @ B
    out = np.full((M, N), np.nan)
    for k in range(11, M):
        w = E[k - 11:k]
        ok = np.isfinite(w).all(axis=0)
        if not ok.any():
            continue
        m_ = w[:, ok].mean(axis=0)
        s_ = w[:, ok].std(axis=0, ddof=1)
        out[k, ok] = np.where(s_ > 0, m_ / s_, np.nan)
    return out


def price_delay(dret: np.ndarray, mkt: np.ndarray, ym: np.ndarray, windows) -> dict:
    """Hou & Moskowitz D1 for each June window. dret [T, N] daily stock returns (NaN = no bar),
    mkt [T] daily market return, ym [T] session month labels."""
    T, N = dret.shape
    lag = np.full((T, 4), np.nan)
    for n in range(1, 5):
        lag[n:, n - 1] = mkt[:-n]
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
        d1 = np.full(N, np.nan)
        idx = np.flatnonzero(ok)
        if len(idx):
            ridge = 1e-12
            XXo = XX[idx] + ridge * np.eye(6)
            Xyo = Xy[idx]
            b = np.linalg.solve(XXo, Xyo[..., None])[..., 0]
            r2u = 1.0 - (yy[idx] - (b * Xyo).sum(axis=1)) / tss[idx]
            XXr = XXo[:, :2, :2]
            Xyr = Xyo[:, :2]
            br = np.linalg.solve(XXr, Xyr[..., None])[..., 0]
            r2r = 1.0 - (yy[idx] - (br * Xyr).sum(axis=1)) / tss[idx]
            with np.errstate(invalid="ignore", divide="ignore"):
                d1[idx] = np.where(r2u > 0, 1.0 - r2r / r2u, np.nan)
        out[Y] = d1
        print(f"  PriceDelay window {Y-1}-07..{Y}-06: {len(sel)} sessions, {int(ok.sum())} stocks", flush=True)
    return out


def trend_factor(close: np.ndarray, mon_of_sess: np.ndarray, Mm: int, pk: np.ndarray, listed_p: np.ndarray,
                 cap: np.ndarray, uclose_m: np.ndarray, R: np.ndarray, sse_main: np.ndarray,
                 main_board: np.ndarray) -> np.ndarray:
    """Han, Zhou & Zhu (2016) TrendFactor on the panel rows."""
    T, N = close.shape
    M = len(pk)
    A = np.full((len(LAGS_TF), Mm, N), np.nan, np.float32)
    for j in range(N):
        p = close[:, j]
        idx = np.flatnonzero(np.isfinite(p))
        if len(idx) == 0:
            continue
        v = p[idx].astype(np.float64)
        mm = mon_of_sess[idx]
        sel = mm >= 0
        if not sel.any():
            continue
        mm_s, pos_s = mm[sel], np.flatnonzero(sel)
        last = np.r_[mm_s[1:] != mm_s[:-1], True]
        mon_last, pos_last = mm_s[last], pos_s[last]
        cs = np.concatenate([[0.0], np.cumsum(v)])
        cnt = pos_last + 1
        pl = v[pos_last]
        for li, L in enumerate(LAGS_TF):
            lo = np.maximum(0, cnt - L)
            A[li, mon_last, j] = (cs[cnt] - cs[lo]) / (cnt - lo) / pl
    A_p = A[:, pk, :].astype(np.float64)          # (11, M, N)

    def base_mask(k):
        c = cap[k]
        pr = uclose_m[k]
        c_sse = c[sse_main & np.isfinite(c)]
        if len(c_sse) < 50:
            return None
        qu10 = np.quantile(c_sse, 0.10)
        return (listed_p[k] & np.isfinite(c) & (c >= qu10) & np.isfinite(pr) & (np.abs(pr) >= 5)
                & main_board)

    bases = [base_mask(k) for k in range(M)]
    betas = np.full((M, len(LAGS_TF)), np.nan)
    for k in range(M - 1):
        base = bases[k]
        bn = bases[k + 1]
        if base is None or bn is None:
            continue
        # OSAP: fRet comes from the next month's row in the filtered regression sample
        fr = np.where(bn, R[pk[k] + 1], np.nan)
        samp = base & np.isfinite(fr) & np.isfinite(A_p[:, k, :]).all(axis=0)
        if samp.sum() < 100:
            continue
        y = fr[samp]
        Xa = A_p[:, k, samp].T
        keep: list[int] = []
        for j in range(Xa.shape[1]):
            col = Xa[:, j]
            if keep:
                P = Xa[:, keep]
                coef, *_ = np.linalg.lstsq(P, col, rcond=None)
                resid = col - P @ coef
            else:
                resid = col
            if np.linalg.norm(resid) > 1e-10 * max(1.0, np.linalg.norm(col)):
                keep.append(j)
        Xk = np.column_stack([np.ones(len(y)), Xa[:, keep]])
        b, *_ = np.linalg.lstsq(Xk, y, rcond=None)
        betas[k, keep] = b[1:]
        # dropped columns stay 0.0 (asreg_collinear sets omitted coefficients to 0)
        dropped = [j for j in range(Xa.shape[1]) if j not in keep]
        if dropped:
            betas[k, dropped] = 0.0
    # EBeta[k] = mean of betas[k-12..k-1] (min 1)
    EB = np.full((M, len(LAGS_TF)), np.nan)
    for k in range(1, M):
        w = betas[max(0, k - 12):k]
        cnt = np.isfinite(w).sum(axis=0)
        with np.errstate(invalid="ignore", divide="ignore"):
            EB[k] = np.where(cnt > 0, np.nansum(w, axis=0) / np.maximum(cnt, 1), np.nan)
    tf = np.full((M, N), np.nan)
    for k in range(M):
        base = bases[k]
        if base is None:
            continue
        ok = base & np.isfinite(A_p[:, k, :]).all(axis=0) & np.isfinite(EB[k]).all()
        if ok.any():
            tf[k, ok] = (EB[k][:, None] * A_p[:, k, ok]).sum(axis=0)
    return tf


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "data"
    data2_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent / "data2"
    data3_dir = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(__file__).resolve().parent / "data3"
    panel = np.load(data_dir / "panel.npz", allow_pickle=True)
    dm = np.load(data2_dir / "daily_monthly.npz", allow_pickle=True)
    dc = np.load(data3_dir / "daily_close.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    symbols = np.array([str(s) for s in panel["symbols"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    T, N = len(sessions), len(symbols)
    M = len(rows)
    months = np.array([s[:7] for s in sessions[rows]])
    assert np.array_equal(dm["rows"], rows), "data2 rows differ"
    assert np.array_equal(dc["rows"], rows), "data3 rows differ"
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    ind1 = dm["ind_id"].astype(np.int32)
    ind2 = dc["ind2_id"].astype(np.int32)
    bp_raw = dc["bp_raw"].astype(np.float64)
    uclose_m = dc["uclose_m"].astype(np.float64)
    close = dc["close"].astype(np.float32)

    # -- monthly grid -------------------------------------------------------------------------------------
    ym = np.array([s[:7] for s in sessions])
    me = np.flatnonzero(ym[:-1] != ym[1:])
    mlabels = ym[me]
    Mm = len(me)
    pk = np.searchsorted(me, rows)
    assert np.array_equal(me[pk], rows), "panel rows are not month ends"
    assert np.array_equal(pk, pk[0] + np.arange(M)), "panel months are not consecutive"
    print(f"monthly grid {Mm} months {mlabels[0]}..{mlabels[-1]}; panel rows {months[0]}..{months[-1]} "
          f"start at grid {pk[0]}", flush=True)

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
    print(f"monthly returns: {np.isfinite(R).sum() / Mm / N * 100:.1f}% finite", flush=True)

    # -- IntMom / LRreversal -----------------------------------------------------------------------------
    intmom = compound_lags(Rf, listed, range(7, 13), pk)
    lrrev = compound_lags(Rf, listed, range(13, 37), pk)
    print("IntMom / LRreversal done", flush=True)

    # -- IndMom / IndRetBig (SW L1, and SW L2 robustness) --------------------------------------------------
    mom6m = compound_lags(Rf, listed, range(1, 6), pk)
    indmom, indretbig = industry_signals(R, pk, ind1, cap, mom6m, listed_p)
    indmom2, indretbig2 = industry_signals(R, pk, ind2, cap, mom6m, listed_p)
    print("industry signals done", flush=True)

    # -- FF3 proxy (monthly) -------------------------------------------------------------------------------
    ib = pd.read_csv(data2_dir / "index_bars.csv")
    h = ib[ib["symbol"] == "H00300"].sort_values("trade_date")
    hs = pd.Series(h["close"].to_numpy(float), index=h["trade_date"].astype(str).str[:10].to_numpy())
    sess_close = hs.reindex(sessions).to_numpy(float)
    prev0 = float(hs.loc["2004-12-31"]) if "2004-12-31" in hs.index else np.nan
    idx_m = sess_close[me]
    idx_prev = np.concatenate([[prev0], idx_m[:-1]])
    mkt_m = idx_m / idx_prev - 1.0
    print(f"H00300: sessions missing {int(np.isnan(sess_close).sum())}, monthly NaN {int(np.isnan(mkt_m).sum())}",
          flush=True)
    mkt_p = mkt_m[pk]

    smb = np.full(M, np.nan)
    hml = np.full(M, np.nan)
    for k in range(1, M):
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
        r = R[pk[k]]

        def pmean(sel):
            sel = sel & np.isfinite(r)
            return float(r[sel].mean()) if sel.sum() > 0 else np.nan

        S = ok_b & (c <= med)
        B = ok_b & (c > med)
        SL, SN, SH = S & (b <= b30), S & (b > b30) & (b <= b70), S & (b > b70)
        BL, BN, BH = B & (b <= b30), B & (b > b30) & (b <= b70), B & (b > b70)
        smb[k] = nanmean0([pmean(SL), pmean(SN), pmean(SH)]) - nanmean0([pmean(BL), pmean(BN), pmean(BH)])
        hml[k] = nanmean0([pmean(SH), pmean(BH)]) - nanmean0([pmean(SL), pmean(BL)])
    first_ff3 = int(np.flatnonzero(np.isfinite(smb) & np.isfinite(hml) & np.isfinite(mkt_p))[0])
    print(f"FF3 proxy: SMB from {months[int(np.flatnonzero(np.isfinite(smb))[0])]}, HML from "
          f"{months[int(np.flatnonzero(np.isfinite(hml))[0])]}, all three from {months[first_ff3]}", flush=True)

    resmom = residual_momentum(R[pk], np.column_stack([np.ones(M), mkt_p, smb, hml]))
    resmom_mkt = residual_momentum(R[pk], np.column_stack([np.ones(M), mkt_p]))
    for nm, arr in (("ResidualMomentum", resmom), ("ResidualMomentum_MKT", resmom_mkt)):
        ok_m = np.isfinite(arr).sum(axis=1) >= 200
        print(f"{nm}: first month with >=200 names {months[int(np.flatnonzero(ok_m)[0])]}", flush=True)

    # -- PriceDelayRsq -------------------------------------------------------------------------------------
    prev_close = np.vstack([np.full((1, N), np.nan, np.float32), CFF[:-1]])
    with np.errstate(invalid="ignore", divide="ignore"):
        dret = close / prev_close - 1.0
    del prev_close, CFF
    idx_full = np.concatenate([[prev0], sess_close])
    mkt_d = idx_full[1:] / idx_full[:-1] - 1.0
    assert np.isfinite(mkt_d).all(), "daily market return has NaN"
    windows = []
    for Y in range(2006, 2027):
        sel = np.flatnonzero((ym >= f"{Y-1}-07") & (ym <= f"{Y}-06"))
        if len(sel) >= 100:
            windows.append((Y, sel))
    pd_win = price_delay(dret, mkt_d, ym, windows)
    del dret
    pdrsq = np.full((M, N), np.nan)
    for k in range(M):
        y_, m_ = int(months[k][:4]), int(months[k][5:7])
        Y = y_ if m_ >= 7 else y_ - 1
        if Y in pd_win:
            pdrsq[k] = pd_win[Y]
    print(f"PriceDelayRsq: first month with >=200 names "
          f"{months[int(np.flatnonzero((np.isfinite(pdrsq).sum(axis=1) >= 200))[0])]}", flush=True)

    # -- TrendFactor ---------------------------------------------------------------------------------------
    lab_to_m = {lab: i for i, lab in enumerate(mlabels)}
    mon_of_sess = np.array([lab_to_m.get(l, -1) for l in ym], dtype=np.int32)
    sse_main = np.array([s.startswith("60") for s in symbols])
    main_board = np.array([s.startswith(("60", "00", "30", "68")) for s in symbols])   # all but BSE
    tf = trend_factor(close, mon_of_sess, Mm, pk, listed_p, cap, uclose_m, R, sse_main, main_board)
    print(f"TrendFactor: first month with >=200 names "
          f"{months[int(np.flatnonzero((np.isfinite(tf).sum(axis=1) >= 200))[0])]}", flush=True)

    # -- signals (direction applied: higher = better) ------------------------------------------------------
    signals = {
        "IntMom": intmom,
        "LRreversal": -lrrev,
        "IndMom": indmom,
        "IndRetBig": indretbig,
        "IndMom_L2": indmom2,
        "IndRetBig_L2": indretbig2,
        "ResidualMomentum": resmom,
        "ResidualMomentum_MKT": resmom_mkt,
        "PriceDelayRsq": pdrsq,
        "TrendFactor": tf,
    }
    np.savez_compressed(data_dir / "exp14_signals.npz", **{k: v.astype(np.float32) for k, v in signals.items()},
                        months=months)
    print("\nsignal coverage (first month with >= 200 names in the universe):", flush=True)
    for name, s in signals.items():
        cov = (np.isfinite(s) & universe & np.isfinite(ret)).sum(axis=1)
        ok_m = cov >= 200
        print(f"  {name:<22} {months[int(np.flatnonzero(ok_m)[0])]}  months with >=200: {int(ok_m.sum())}", flush=True)

    # -- evaluation ----------------------------------------------------------------------------------------
    recs = []
    dec_rows = []
    for k in range(M):
        base = universe[k] & np.isfinite(ret[k])
        if base.sum() < MIN_POOL:
            continue
        capk = cap[k]
        for name, s in signals.items():
            ok = base & np.isfinite(s[k]) & np.isfinite(capk) & (capk > 0)
            if ok.sum() < MIN_POOL:
                continue
            idx = np.flatnonzero(ok)
            v = s[k, idx]
            r = ret[k, idx]
            c = capk[idx]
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
                order = sel[np.argsort(v[sel], kind="stable")]
                chunks = np.array_split(order, DECILES)

                def wmean(ix):
                    return float(np.average(r[ix], weights=w[ix])) if w is not None else float(r[ix].mean())

                top, bot = chunks[-1], chunks[0]
                recs.append({"month": months[k], "signal": name, "variant": variant, "n": len(sel),
                             "long": wmean(top), "short": wmean(bot), "ls": wmean(top) - wmean(bot),
                             "bench": wmean(sel), "long_excess": wmean(top) - wmean(sel)})
                if variant == "all_ew":
                    for d, ch in enumerate(chunks):
                        dec_rows.append({"month": months[k], "signal": name, "decile": d + 1,
                                         "ret": float(r[ch].mean())})
    D = pd.DataFrame(recs)
    D.to_csv(data_dir / "exp14_monthly.csv", index=False)
    DEC = pd.DataFrame(dec_rows)
    DEC.to_csv(data_dir / "exp14_deciles.csv", index=False)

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
    S.to_csv(data_dir / "exp14_summary.csv", index=False)

    pd.set_option("display.width", 250)
    order = list(signals)
    for pname, _, _ in PERIODS:
        part = S[(S.period == pname) & (S.variant == "all_ew")].set_index("signal").reindex(order).dropna(how="all")
        print(f"\n=== {pname} — all_ew: decile LS (top - bottom, %/mo, NW t) and long-only excess (%, t) ===")
        print(part[["months", "ls_mean", "ls_t", "ls_pos", "long_mean", "ex_mean", "ex_t", "ex_pos"]].round(2).to_string())
    for variant in VARIANTS[1:]:
        part = S[(S.period == "full") & (S.variant == variant)].set_index("signal").reindex(order).dropna(how="all")
        print(f"\n=== full — {variant}: LS (%, t) / long excess (%, t) ===")
        print(part[["months", "ls_mean", "ls_t", "ex_mean", "ex_t"]].round(2).to_string())
    print("\n=== decile average next-month return (%), all_ew, full period ===")
    for name in order:
        g = DEC[DEC.signal == name].groupby("decile")["ret"].mean() * 100
        if len(g) == 10:
            print(f"{name:<22} " + " ".join(f"{g[d]:6.2f}" for d in range(1, 11)) + f"   D10-D1 {g[10]-g[1]:6.2f}")
    print("\nwrote exp14_monthly.csv, exp14_summary.csv, exp14_deciles.csv, exp14_signals.npz")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
