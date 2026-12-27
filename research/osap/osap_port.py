"""Python port of OpenSourceAP/CrossSection Portfolios/Code/01_PortfolioFunction.R (monthly) and the
t-stat in 00_SettingsAndTools.R::sumportmonth (tstat = mean/sd*sqrt(n), rounded to 2).

Faithful to:
  - breakpoints: quantile(signal, probs) over all stocks in the month (R default type 7 == numpy linear)
  - port 1: signal <= b1; middle: b_{i-1} < signal < b_i (R: signal < b_i after lower ports assigned);
    top: signal >= b_last  ("benefit of the doubt" to the extremes)
  - signal of month t earns the return of month t+1 (the R code shifts yyyymm by +1 before joining)
  - EW portfolio return = mean(ret) within port; VW = weighted mean by market cap
  - LS = top port return - bottom port return (R: retL + retS where retS = -mean(short))
  - Nstocksmin = 20 on min(Nlong, Nshort) for the LS series
"""
from __future__ import annotations
import numpy as np


def assign_ports(signal: np.ndarray, q_cut: float) -> np.ndarray:
    """Return integer port labels 1..K for a 1-D signal (NaN already removed)."""
    if q_cut <= 1 / 3:
        plist = list(np.arange(q_cut, 1 - 2 * q_cut + 1e-12, q_cut)) + [1 - q_cut]
    else:
        plist = sorted(set([q_cut, 1 - q_cut]))
    breaks = np.quantile(signal, plist)
    port = np.full(len(signal), 0, dtype=int)
    port[signal <= breaks[0]] = 1
    for i in range(1, len(breaks)):
        m = (port == 0) & (signal < breaks[i])
        port[m] = i + 1
    port[(port == 0) & (signal >= breaks[-1])] = len(breaks) + 1
    return port


def month_ports(signal: np.ndarray, ret: np.ndarray, q_cut: float = 0.1, vw: bool = False,
                cap: np.ndarray | None = None):
    """One month: returns (K array of port returns, K array of counts, long, short)."""
    ok = np.isfinite(signal) & np.isfinite(ret)
    if vw:
        ok &= np.isfinite(cap) & (cap > 0)
    s, r = signal[ok], ret[ok]
    w = cap[ok] if vw else None
    if len(s) < 50:
        return None
    port = assign_ports(s, q_cut)
    k = port.max()
    if k < 2:
        return None
    rets = np.full(k, np.nan); cnt = np.zeros(k, dtype=int)
    for j in range(1, k + 1):
        m = port == j
        cnt[j - 1] = m.sum()
        if m.any():
            rets[j - 1] = np.average(r[m], weights=w[m]) if vw else r[m].mean()
    return rets, cnt


def ls_series(values: np.ndarray, ret: np.ndarray, universe: np.ndarray, cap: np.ndarray | None = None,
              q_cut: float = 0.1, vw: bool = False, min_n: int = 20):
    """values/ret/universe: [M, N] (month x stock). Returns dict with LS, top, bottom arrays and N."""
    m = values.shape[0]
    ls = np.full(m, np.nan); top = np.full(m, np.nan); bot = np.full(m, np.nan)
    nlong = np.zeros(m); nshort = np.zeros(m)
    for k in range(m):
        sig = np.where(universe[k], values[k], np.nan)
        out = month_ports(sig, ret[k], q_cut=q_cut, vw=vw, cap=None if cap is None else cap[k])
        if out is None:
            continue
        rets, cnt = out
        top[k], bot[k] = rets[-1], rets[0]
        nlong[k], nshort[k] = cnt[-1], cnt[0]
        if min(cnt[-1], cnt[0]) >= min_n:
            ls[k] = rets[-1] - rets[0]
    return {"ls": ls, "top": top, "bottom": bot, "nlong": nlong, "nshort": nshort}


def tstat(x: np.ndarray) -> float:
    x = x[np.isfinite(x)]
    n = len(x)
    if n < 12:
        return float("nan")
    return float(x.mean() / x.std(ddof=1) * np.sqrt(n))
