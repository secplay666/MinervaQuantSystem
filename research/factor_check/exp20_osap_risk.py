"""Experiment 20 (2026-12-27): OSAP fifth batch — risk / skewness cluster (price signals, 7).

Signals (OSAP predictor code ported to our data; direction applied so higher = better):
  Beta            Fama & MacBeth (1973): 60-month rolling OLS slope of the monthly stock return on the
                  market return, require >= 20 months in the window; sign +1
  Coskewness      Harvey & Siddique (2000): past 60 months of monthly data,
                  E[(r_i - mean_i)(r_m - mean_m)^2] / (SD_i * SD_m^2), require >= 24 months; sign -1
  CoskewACX       Ang, Chen & Xing (2006): same on daily log returns over the past year (trailing 250
                  sessions), require >= 100 days; sign -1
  ReturnSkew      Bali, Engle & Murray (2015): skewness of daily returns over the previous month
                  (the month ending at the signal date), require >= 15 days; sign -1
  ReturnSkew3F    Bali, Engle & Murray (2015): skewness of the residuals of a daily regression of
                  excess returns on FF3 (mktrf, smb, hml) over the previous month, >= 15 days; sign -1.
                  Daily FF3 proxy: SMB/HML from a 2x3 sort on float cap and raw bp at the previous
                  month end, held over the month (bp exists from 2016-04, so the signal starts 2016-05)
  IdioVolAHT      Ali, Hwang & Trombley (2003): SD of residuals from a CAPM regression on the past
                  year of daily data (trailing 250 sessions), require >= 100 days; sign -1
  BetaTailRisk    Kelly & Jiang (2014): 120-month rolling slope of the monthly stock return on tailEX,
                  tailEX = monthly average of log(ret / 5th pct) over the daily returns below the pooled
                  cross-sectional 5th percentile; require >= 60 months; price >= 5; sign +1

Differences from OSAP forced by our data:
  - monthly returns: hfq close, month-end close to close (forward filled through suspensions)
  - daily returns: hfq close / previous session close - 1 (NaN on the first bar after a suspension)
  - market: H00300 CSI 300 total return index; rf = 0 (the database has no risk-free series)
  - FF3 daily: SMB/HML proxy as above (no daily size/value factor series in our data)

Evaluation: same as exp14 (price batch): universe pool, ret_1m_oo, decile LS (top - bottom 10%, EW),
variants all_ew / all_vw / ex20_ew / large_ew, NW t (3 lags); periods full 2006-01..2026-12,
2006-2020, 2021-2023 (IS), 2024-2026 (OOS).

Usage: python exp20_osap_risk.py [data_dir] [data2_dir] [data3_dir]
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import false_discovery_control, norm

MIN_POOL = 200
VARIANTS = ("all_ew", "all_vw", "ex20_ew", "large_ew")
PERIODS = (("full", "2006-01", "2026-12"), ("2006-2020", "2006-01", "2020-12"),
           ("2021-2023", "2021-01", "2023-12"), ("2024-2026", "2024-01", "2026-12"))
DECILES = 10
SIGNS = {"Beta": 1, "Coskewness": -1, "CoskewACX": -1, "ReturnSkew": -1, "ReturnSkew3F": -1,
         "IdioVolAHT": -1, "BetaTailRisk": 1}
RAW = tuple(SIGNS)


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


def month_blocks(ym: np.ndarray, mlabels: np.ndarray) -> list[np.ndarray]:
    """Session indices of each monthly-grid month."""
    out = []
    for lab in mlabels:
        out.append(np.flatnonzero(ym == lab))
    return out


# ---------------------------------------------------------------------------------------------------------
# monthly-window signals (Beta, Coskewness, BetaTailRisk)
# ---------------------------------------------------------------------------------------------------------

def rolling_beta(R: np.ndarray, x: np.ndarray, window: int, minobs: int) -> np.ndarray:
    """OLS slope of R[g, j] on x over the trailing window months (intercept included)."""
    Mm, N = R.shape
    out = np.full((Mm, N), np.nan)
    for g in range(Mm):
        lo = max(0, g - window + 1)
        Rw = R[lo:g + 1].astype(np.float64)
        xw = x[lo:g + 1].astype(np.float64)
        ok = np.isfinite(Rw) & np.isfinite(xw)[:, None]
        n = ok.sum(0)
        nn = np.maximum(n, 1)
        xz = np.where(ok, xw[:, None], 0.0)
        yz = np.where(ok, Rw, 0.0)
        xm = xz.sum(0) / nn
        ym = yz.sum(0) / nn
        dx = np.where(ok, xw[:, None] - xm, 0.0)
        dy = np.where(ok, Rw - ym, 0.0)
        cov = (dx * dy).sum(0)
        var = (dx * dx).sum(0)
        with np.errstate(invalid="ignore", divide="ignore"):
            out[g] = np.where((n >= minobs) & (var > 0), cov / var, np.nan)
    return out


def rolling_coskew(R: np.ndarray, x: np.ndarray, window: int, minobs: int) -> np.ndarray:
    """E[(r_i - mean_i)(r_m - mean_m)^2] / (SD_i * SD_m^2) over the trailing window months."""
    Mm, N = R.shape
    out = np.full((Mm, N), np.nan)
    for g in range(Mm):
        lo = max(0, g - window + 1)
        Rw = R[lo:g + 1].astype(np.float64)
        xw = x[lo:g + 1].astype(np.float64)
        ok = np.isfinite(Rw) & np.isfinite(xw)[:, None]
        n = ok.sum(0)
        nn = np.maximum(n, 1)
        xm = np.where(ok, xw[:, None], 0.0).sum(0) / nn
        ym = np.where(ok, Rw, 0.0).sum(0) / nn
        dx = np.where(ok, xw[:, None] - xm, 0.0)
        dy = np.where(ok, Rw - ym, 0.0)
        m2x = (dx * dx).sum(0) / nn
        m2y = (dy * dy).sum(0) / nn
        m3 = (dx * dx * dy).sum(0) / nn
        with np.errstate(invalid="ignore", divide="ignore"):
            out[g] = np.where((n >= minobs) & (m2x > 0) & (m2y > 0), m3 / (np.sqrt(m2y) * m2x), np.nan)
    return out


def tail_ex(dret: np.ndarray, blocks: list[np.ndarray]) -> np.ndarray:
    """Kelly & Jiang tailEX per monthly-grid month: pooled daily returns, 5th percentile q, mean log(r/q)
    over r < q."""
    Mm = len(blocks)
    out = np.full(Mm, np.nan)
    for g, sel in enumerate(blocks):
        if len(sel) == 0:
            continue
        Y = dret[sel]
        v = Y[np.isfinite(Y)].astype(np.float64)
        if len(v) < 1000:
            continue
        q = float(np.quantile(v, 0.05))
        if not (q < 0):
            continue
        tail = v[v < q]
        if len(tail) == 0:
            continue
        out[g] = float(np.mean(np.log(tail / q)))
    return out


# ---------------------------------------------------------------------------------------------------------
# daily-window signals (CoskewACX, ReturnSkew, ReturnSkew3F, IdioVolAHT)
# ---------------------------------------------------------------------------------------------------------

def daily_coskew(dret: np.ndarray, mkt_d: np.ndarray, me: np.ndarray, window: int = 250,
                 minobs: int = 100) -> np.ndarray:
    """Coskewness on daily log returns over the trailing `window` sessions ending at each month end."""
    T, N = dret.shape
    Mm = len(me)
    out = np.full((Mm, N), np.nan)
    lm = np.log1p(mkt_d)
    for g in range(Mm):
        lo = max(0, me[g] - window + 1)
        sel = slice(lo, me[g] + 1)
        with np.errstate(invalid="ignore", divide="ignore"):
            Y = np.log1p(dret[sel].astype(np.float64))
        xw = lm[sel]
        ok = np.isfinite(Y) & np.isfinite(xw)[:, None]
        n = ok.sum(0)
        nn = np.maximum(n, 1)
        xm = np.where(ok, xw[:, None], 0.0).sum(0) / nn
        ym = np.where(ok, Y, 0.0).sum(0) / nn
        dx = np.where(ok, xw[:, None] - xm, 0.0)
        dy = np.where(ok, Y - ym, 0.0)
        m2x = (dx * dx).sum(0) / nn
        m2y = (dy * dy).sum(0) / nn
        m3 = (dx * dx * dy).sum(0) / nn
        with np.errstate(invalid="ignore", divide="ignore"):
            out[g] = np.where((n >= minobs) & (m2x > 0) & (m2y > 0), m3 / (np.sqrt(m2y) * m2x), np.nan)
    return out


def daily_idio_vol_capm(dret: np.ndarray, mkt_d: np.ndarray, me: np.ndarray, window: int = 250,
                        minobs: int = 100) -> np.ndarray:
    """SD of residuals of a CAPM regression on the trailing `window` sessions (ddof = 2)."""
    T, N = dret.shape
    Mm = len(me)
    out = np.full((Mm, N), np.nan)
    for g in range(Mm):
        lo = max(0, me[g] - window + 1)
        sel = slice(lo, me[g] + 1)
        Y = dret[sel].astype(np.float64)
        xw = mkt_d[sel]
        ok = np.isfinite(Y) & np.isfinite(xw)[:, None]
        n = ok.sum(0)
        nn = np.maximum(n, 1)
        V = ok.astype(np.float64)
        yz = np.where(ok, Y, 0.0)
        sx = V.T @ xw
        sy = yz.sum(0)
        sxx = V.T @ (xw * xw)
        sxy = yz.T @ xw
        syy = (yz * yz).sum(0)
        den = n * sxx - sx * sx
        with np.errstate(invalid="ignore", divide="ignore"):
            b = np.where(den > 0, (n * sxy - sx * sy) / den, np.nan)
            a = (sy - b * sx) / nn
            sse = syy - a * sy - b * sxy
            out[g] = np.where((n >= minobs) & (den > 0) & (sse > 0), np.sqrt(np.maximum(sse, 0) / (n - 2)),
                              np.nan)
    return out


def daily_skew(Y: np.ndarray, minobs: int = 15) -> np.ndarray:
    """pandas-style (unbiased) skewness per column over the finite values of Y [S, N]."""
    ok = np.isfinite(Y)
    n = ok.sum(0)
    nn = np.maximum(n, 1)
    yz = np.where(ok, Y, 0.0)
    m = yz.sum(0) / nn
    d = np.where(ok, Y - m, 0.0)
    m2 = (d * d).sum(0)
    m3 = (d * d * d).sum(0)
    with np.errstate(invalid="ignore", divide="ignore"):
        s = np.sqrt(m2 / (nn - 1))
        out = np.where((n >= minobs) & (m2 > 0), n * m3 / ((nn - 1) * (nn - 2) * s ** 3), np.nan)
    return out


def daily_skew3f(dret: np.ndarray, mkt_d: np.ndarray, smb_d: np.ndarray, hml_d: np.ndarray,
                 blocks: list[np.ndarray], minobs: int = 15) -> np.ndarray:
    """Skewness of residuals from a daily regression of excess returns on [1, mktrf, smb, hml]."""
    T, N = dret.shape
    Mm = len(blocks)
    out = np.full((Mm, N), np.nan)
    for g, sel in enumerate(blocks):
        if len(sel) < minobs or not np.isfinite(smb_d[sel]).all() or not np.isfinite(hml_d[sel]).all():
            continue
        X = np.column_stack([np.ones(len(sel)), mkt_d[sel], smb_d[sel], hml_d[sel]])   # (S, 4)
        Y = dret[sel].astype(np.float64)
        ok = np.isfinite(Y) & np.isfinite(X).all(axis=1)[:, None]
        n = ok.sum(0)
        idx = np.flatnonzero(n >= minobs)
        if len(idx) == 0:
            continue
        V = ok[:, idx].astype(np.float64)
        XX = (X[:, :, None] * X[:, None, :]).reshape(len(sel), 16)
        XtX = (V.T @ XX).reshape(len(idx), 4, 4)
        Xty = np.where(ok[:, idx], Y[:, idx], 0.0).T @ X
        scale = np.maximum(np.abs(np.diagonal(XtX, axis1=1, axis2=2)).mean(axis=1), 1.0)
        ridge = 1e-12 * scale[:, None, None] * np.eye(4)[None]
        try:
            b = np.linalg.solve(XtX + ridge, Xty[..., None])[..., 0]
        except np.linalg.LinAlgError:
            b = np.array([np.linalg.lstsq(XtX[i], Xty[i], rcond=None)[0] for i in range(len(idx))])
        e = np.where(ok[:, idx], Y[:, idx] - X @ b.T, 0.0)
        nn = n[idx].astype(np.float64)
        m = e.sum(0) / nn
        d = np.where(ok[:, idx], e - m, 0.0)
        m2 = (d * d).sum(0)
        m3 = (d * d * d).sum(0)
        with np.errstate(invalid="ignore", divide="ignore"):
            s = np.sqrt(m2 / (nn - 1))
            out[g, idx] = np.where(m2 > 0, nn * m3 / ((nn - 1) * (nn - 2) * s ** 3), np.nan)
    return out


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "data"
    data2_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent / "data2"
    data3_dir = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(__file__).resolve().parent / "data3"
    panel = np.load(data_dir / "panel.npz", allow_pickle=True)
    dc = np.load(data3_dir / "daily_close.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    T = len(sessions)
    N = len(panel["symbols"])
    M = len(rows)
    months = np.array([s[:7] for s in sessions[rows]])
    assert np.array_equal(dc["rows"], rows), "data3 rows differ"
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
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
    print(f"monthly returns: {np.isfinite(R).sum() / Mm / N * 100:.1f}% finite", flush=True)

    # -- daily returns and market --------------------------------------------------------------------------
    prev_close = np.vstack([np.full((1, N), np.nan, np.float32), CFF[:-1]])
    with np.errstate(invalid="ignore", divide="ignore"):
        dret = (close / prev_close - 1.0).astype(np.float32)
    del prev_close, CFF
    ib = pd.read_csv(data2_dir / "index_bars.csv")
    h = ib[ib["symbol"] == "H00300"].sort_values("trade_date")
    hs = pd.Series(h["close"].to_numpy(float), index=h["trade_date"].astype(str).str[:10].to_numpy())
    sess_close = hs.reindex(sessions).to_numpy(float)
    prev0 = float(hs.loc["2004-12-31"]) if "2004-12-31" in hs.index else np.nan
    idx_full = np.concatenate([[prev0], sess_close])
    mkt_d = idx_full[1:] / idx_full[:-1] - 1.0
    assert np.isfinite(mkt_d).all(), "daily market return has NaN"
    idx_m = sess_close[me]
    idx_prev = np.concatenate([[prev0], idx_m[:-1]])
    mkt_m = idx_m / idx_prev - 1.0
    print(f"H00300: sessions missing {int(np.isnan(sess_close).sum())}, monthly NaN {int(np.isnan(mkt_m).sum())}",
          flush=True)

    blocks = month_blocks(ym, mlabels)

    # -- Beta / Coskewness (monthly) -----------------------------------------------------------------------
    beta_g = rolling_beta(R, mkt_m, window=60, minobs=20)
    print("Beta done", flush=True)
    cosk_g = rolling_coskew(R, mkt_m, window=60, minobs=24)
    print("Coskewness done", flush=True)

    # -- CoskewACX / IdioVolAHT (daily) --------------------------------------------------------------------
    cosk_d = daily_coskew(dret, mkt_d, me, window=250, minobs=100)
    print("CoskewACX done", flush=True)
    idio = daily_idio_vol_capm(dret, mkt_d, me, window=250, minobs=100)
    print("IdioVolAHT done", flush=True)

    # -- ReturnSkew (daily, previous month) ----------------------------------------------------------------
    rskew = np.full((Mm, N), np.nan)
    for g, sel in enumerate(blocks):
        if len(sel) >= 15:
            rskew[g] = daily_skew(dret[sel].astype(np.float64), minobs=15)
    print("ReturnSkew done", flush=True)

    # -- daily FF3 proxy and ReturnSkew3F ------------------------------------------------------------------
    smb_d = np.full(T, np.nan)
    hml_d = np.full(T, np.nan)
    for g in range(1, Mm):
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
        S = ok_b & (c <= med)
        B = ok_b & (c > med)
        groups = [S & (b <= b30), S & (b > b30) & (b <= b70), S & (b > b70),
                  B & (b <= b30), B & (b > b30) & (b <= b70), B & (b > b70)]
        sel = blocks[g]
        if len(sel) == 0:
            continue
        Dm = dret[sel].astype(np.float64)                    # (S, N)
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

        def nm(v):
            v = np.asarray(v, float)
            v = v[np.isfinite(v)]
            return float(v.mean()) if len(v) else np.nan

        for si, t in enumerate(sel):
            smb_d[t] = nm([gm[0, si], gm[1, si], gm[2, si]]) - nm([gm[3, si], gm[4, si], gm[5, si]])
            hml_d[t] = nm([gm[2, si], gm[5, si]]) - nm([gm[0, si], gm[3, si]])
    first_ff3 = int(np.flatnonzero(np.isfinite(smb_d) & np.isfinite(hml_d))[0])
    print(f"daily FF3 proxy: first session {sessions[first_ff3]} ({ym[first_ff3]})", flush=True)
    skew3f = daily_skew3f(dret, mkt_d, smb_d, hml_d, blocks, minobs=15)
    print("ReturnSkew3F done", flush=True)

    # -- BetaTailRisk --------------------------------------------------------------------------------------
    tex = tail_ex(dret, blocks)
    ok_tex = np.flatnonzero(np.isfinite(tex))
    print(f"tailEX: {len(ok_tex)} months, {mlabels[ok_tex[0]]}..{mlabels[ok_tex[-1]]}, "
          f"mean {np.nanmean(tex):.4f}", flush=True)
    betatail_g = rolling_beta(R, tex, window=120, minobs=60)
    print("BetaTailRisk done", flush=True)

    # -- signals on panel rows (direction applied) ---------------------------------------------------------
    signals = {
        "Beta": beta_g[pk],
        "Coskewness": cosk_g[pk],
        "CoskewACX": cosk_d[pk],
        "ReturnSkew": rskew[pk],
        "ReturnSkew3F": skew3f[pk],
        "IdioVolAHT": idio[pk],
        "BetaTailRisk": betatail_g[pk],
    }
    signals["BetaTailRisk"] = np.where(uclose_m >= 5, signals["BetaTailRisk"], np.nan)
    for name in RAW:
        signals[name] = signals[name] * SIGNS[name]
    np.savez_compressed(data_dir / "exp20_signals.npz", **{k: v.astype(np.float32) for k, v in signals.items()},
                        months=months)

    print("\nsignal coverage (first month with >= 200 names in the universe):", flush=True)
    for name in RAW:
        s = signals[name]
        cov = (np.isfinite(s) & universe & np.isfinite(ret)).sum(axis=1)
        ok_m = cov >= 200
        if ok_m.any():
            print(f"  {name:<20} {months[int(np.flatnonzero(ok_m)[0])]}  months with >=200: {int(ok_m.sum())}",
                  flush=True)
        else:
            print(f"  {name:<20} never >= 200", flush=True)

    # -- evaluation ----------------------------------------------------------------------------------------
    recs, dec_rows = [], []
    for k in range(M):
        base = universe[k] & np.isfinite(ret[k])
        if base.sum() < MIN_POOL:
            continue
        capk = cap[k]
        for name in RAW:
            s = signals[name]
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
    D.to_csv(data_dir / "exp20_monthly.csv", index=False)
    DEC = pd.DataFrame(dec_rows)
    DEC.to_csv(data_dir / "exp20_deciles.csv", index=False)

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
    S.to_csv(data_dir / "exp20_summary.csv", index=False)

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
    bh.to_csv(data_dir / "exp20_bh_ls.csv")
    print("\n=== full all_ew LS BH q (in batch) ===")
    print(bh.round(3).to_string())

    print("\n=== decile average next-month return (%), all_ew, full period ===")
    for name in RAW:
        g = DEC[DEC.signal == name].groupby("decile")["ret"].mean() * 100
        if len(g) == 10:
            print(f"{name:<20} " + " ".join(f"{g[d]:6.2f}" for d in range(1, 11)) + f"   D10-D1 {g[10]-g[1]:6.2f}")
    print("\nwrote exp20_monthly.csv, exp20_summary.csv, exp20_deciles.csv, exp20_signals.npz")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
