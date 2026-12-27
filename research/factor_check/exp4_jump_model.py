"""Experiment 4: sparse jump model bull/bear labelling on the CSI 300.

Follows Shu & Mulvey (arXiv 2410.14841) in the parts that need no external data:
  * features from the index's own daily bars only (EWMA returns, RSI, %K, MACD,
    log downside deviation; the paper's VIX / yield-curve features are not
    available here, turnover relative to its 1-year mean stands in for market
    activity),
  * jump model (JM) objective: min sum_t 1/2||x_t - theta_{s_t}||^2 + lam * #jumps,
    K = 2 states, solved by alternating state-mean updates and exact DP,
  * sparse JM: feature weights w >= 0, sum(w) <= kappa, proportional to each
    feature's clustering effect (variance reduction), zero for poor features;
    outer loop alternates JM fit and weight update,
  * online inference: centroids fixed, DP over the last LOOKBACK days, take the
    last state; signal at close of T is applied with a one-day delay
    (position for ret[t] = state[t - 2]),
  * hyper-parameters (lam, kappa) chosen on a rolling validation window by the
    Sharpe of a long-when-bull / cash-when-bear timing rule, refit monthly,
    re-selected every 6 months.

Compared with the production "沪深300 在右侧" gate (classify, steady preset,
stage == ADVANCE) and with simple filters (200-day MA, buy & hold).

Usage: python exp4_jump_model.py [data_dir]
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from quant_system.position.stages import ADVANCE, PRESETS, classify  # noqa: E402

DATA = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "data"

LOOKBACK = 20            # online-inference window (sessions)
DELAY = 2                # position for ret[t] = signal at t - DELAY
COST = 0.0005            # per unit of turnover, each side
MIN_TRAIN_YEARS = 8
MAX_TRAIN_YEARS = 12
VAL_YEARS = 3
RESELECT_MONTHS = 6
LAM_GRID = (5.0, 10.0, 25.0, 50.0, 100.0, 200.0)
KAPPA_GRID = (0.5, 1.5, 3.0, 5.0, 9.5, 16.0)
JM_LAM_GRID = (5.0, 10.0, 25.0, 50.0, 100.0, 200.0)


# ----------------------------------------------------------------------------- data
def load_bars() -> pd.DataFrame:
    raw = pd.read_csv(DATA / "index_bars.csv")
    a = raw[raw.symbol == "sh000300"].set_index("trade_date").sort_index()
    h = raw[raw.symbol == "H00300"].set_index("trade_date").sort_index()["close"]
    df = a[["open", "high", "low", "close", "turnover_cny"]].copy()
    df["close_tr"] = h.reindex(df.index)
    df.index = pd.to_datetime(df.index)
    return df


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    close, high, low, turn = df.close, df.high, df.low, df.turnover_cny
    ret = df.close_tr.pct_change()
    f = {}
    for n in (8, 21, 63):
        f[f"ewma_ret_{n}"] = ret.ewm(span=n, adjust=False).mean()
    delta = close.diff()
    for n in (8, 21, 63):
        up = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
        dn = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
        rs = up / dn.replace(0, np.nan)
        f[f"rsi_{n}"] = (100 - 100 / (1 + rs)) / 100 - 0.5
    for n in (8, 21, 63):
        lo = low.rolling(n, min_periods=n).min()
        hi = high.rolling(n, min_periods=n).max()
        f[f"k_{n}"] = (close - lo) / (hi - lo).replace(0, np.nan) - 0.5
    for a, b in ((8, 21), (21, 63)):
        f[f"macd_{a}_{b}"] = close.ewm(span=a, adjust=False).mean() / close.ewm(span=b, adjust=False).mean() - 1
    f["ldsd_21"] = np.log(np.sqrt(ret.clip(upper=0).pow(2).rolling(21, min_periods=21).mean()))
    t21 = turn.ewm(span=21, adjust=False).mean()
    t250 = turn.ewm(span=250, adjust=False).mean()
    f["turn_rel"] = np.log(t21 / t250)
    out = pd.DataFrame(f, index=df.index)
    return out


# ----------------------------------------------------------------------------- jump model
def dp2(cost: np.ndarray, lam: float) -> tuple[np.ndarray, float]:
    """Exact DP for K = 2: min sum_t cost[t, s_t] + lam * #jumps."""
    T = cost.shape[0]
    c0 = cost[:, 0].tolist()
    c1 = cost[:, 1].tolist()
    v0, v1 = c0[0], c1[0]
    p0 = [0] * T
    p1 = [0] * T
    for t in range(1, T):
        a = c0[t]
        b = c1[t]
        if v0 <= v1 + lam:
            nv0, p0[t] = a + v0, 0
        else:
            nv0, p0[t] = a + v1 + lam, 1
        if v1 <= v0 + lam:
            nv1, p1[t] = b + v1, 1
        else:
            nv1, p1[t] = b + v0 + lam, 0
        v0, v1 = nv0, nv1
    s = np.empty(T, dtype=np.int8)
    s[T - 1] = 0 if v0 <= v1 else 1
    for t in range(T - 1, 0, -1):
        s[t - 1] = p0[t] if s[t] == 0 else p1[t]
    return s, min(v0, v1)


def _costs(Xw: np.ndarray, theta_w: np.ndarray) -> np.ndarray:
    d0 = Xw - theta_w[0]
    d1 = Xw - theta_w[1]
    return 0.5 * np.column_stack([(d0 * d0).sum(1), (d1 * d1).sum(1)])


def _kmeans2(Xw: np.ndarray, n_iter: int = 20) -> np.ndarray:
    Z = Xw - Xw.mean(0)
    _, _, vt = np.linalg.svd(Z, full_matrices=False)
    pc = Z @ vt[0]
    s = (pc > np.median(pc)).astype(np.int8)
    if s.min() == s.max():
        s = (pc > 0).astype(np.int8)
    for _ in range(n_iter):
        c = np.vstack([Xw[s == 0].mean(0) if (s == 0).any() else Xw.mean(0),
                       Xw[s == 1].mean(0) if (s == 1).any() else Xw.mean(0)])
        cost = _costs(Xw, c)
        new = cost.argmin(1).astype(np.int8)
        if new.min() == new.max() or np.array_equal(new, s):
            break
        s = new
    return s


def fit_jm(X: np.ndarray, w: np.ndarray, lam: float, n_iter: int = 40) -> tuple[np.ndarray, np.ndarray, float]:
    """Alternate state-mean updates and exact DP; distance = sum_j w_j (x_j - theta_j)^2."""
    sw = np.sqrt(w)
    Xw = X * sw
    s = _kmeans2(Xw)
    theta = np.vstack([X[s == 0].mean(0) if (s == 0).any() else X.mean(0),
                       X[s == 1].mean(0) if (s == 1).any() else X.mean(0)])
    obj = np.inf
    for _ in range(n_iter):
        cost = _costs(Xw, theta * sw)
        s, obj = dp2(cost, lam)
        if s.min() == s.max():
            theta = np.vstack([X.mean(0), X.mean(0)])
            break
        new_theta = np.vstack([X[s == 0].mean(0), X[s == 1].mean(0)])
        if np.allclose(new_theta, theta):
            break
        theta = new_theta
    cost = _costs(Xw, theta * sw)
    s, obj = dp2(cost, lam)
    return s, theta, obj


def _project_l1(eff: np.ndarray, kappa: float) -> np.ndarray:
    """max(w, 0), sum(w) <= kappa, w = soft-threshold(eff, delta)."""
    eff = np.maximum(eff, 0.0)
    if eff.sum() <= kappa:
        return eff.copy()
    lo, hi = 0.0, eff.max()
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if np.maximum(eff - mid, 0).sum() > kappa:
            lo = mid
        else:
            hi = mid
    return np.maximum(eff - hi, 0.0)


def clustering_effect(X: np.ndarray, s: np.ndarray, theta: np.ndarray) -> np.ndarray:
    tot = ((X - X.mean(0)) ** 2).sum(0)
    within = np.zeros(X.shape[1])
    for k in (0, 1):
        if (s == k).any():
            within += ((X[s == k] - theta[k]) ** 2).sum(0)
    return np.clip(1.0 - within / np.maximum(tot, 1e-12), 0.0, 1.0)


def fit_sjm(X: np.ndarray, lam: float, kappa: float, n_outer: int = 8):
    """Sparse jump model: alternate JM fit and clustering-effect weights."""
    d = X.shape[1]
    w = np.full(d, kappa / d)
    for _ in range(n_outer):
        s, theta, obj = fit_jm(X, w, lam)
        eff = clustering_effect(X, s, theta)
        w_new = _project_l1(eff, kappa)
        if np.allclose(w_new, w, atol=1e-6):
            w = w_new
            break
        w = w_new
    s, theta, obj = fit_jm(X, w, lam)
    return {"s": s, "theta": theta, "w": w, "obj": obj}


# ----------------------------------------------------------------------------- online inference
def online_states(Xs: np.ndarray, theta: np.ndarray, w: np.ndarray, lam: float, lookback: int = LOOKBACK) -> np.ndarray:
    """For every day t, DP over [t-lookback+1, t] with fixed centroids, take last state."""
    T = Xs.shape[0]
    sw = np.sqrt(w)
    cost = _costs(Xs * sw, theta * sw)
    out = np.empty(T, dtype=np.int8)
    for t in range(T):
        a = max(0, t - lookback + 1)
        s, _ = dp2(cost[a:t + 1], lam)
        out[t] = s[-1]
    return out


# ----------------------------------------------------------------------------- backtest helpers
def timing_returns(sig: np.ndarray, ret: np.ndarray, delay: int = DELAY, cost: float = COST) -> tuple[np.ndarray, np.ndarray]:
    """sig[t] in {0,1} observed at close t; position for ret[t] is sig[t-delay]."""
    pos = np.zeros(len(ret))
    pos[delay:] = sig[:-delay]
    turn = np.abs(np.diff(pos, prepend=0.0))
    return pos * ret - cost * turn, pos


def stats(daily: np.ndarray, pos: np.ndarray | None = None, turn: np.ndarray | None = None) -> dict:
    daily = np.asarray(daily, dtype=float)
    n = len(daily)
    eq = np.cumprod(1 + daily)
    ann = eq[-1] ** (252 / n) - 1 if n else np.nan
    vol = daily.std(ddof=1) * np.sqrt(252)
    sharpe = daily.mean() / daily.std(ddof=1) * np.sqrt(252) if daily.std(ddof=1) > 0 else np.nan
    mdd = (eq / np.maximum.accumulate(eq) - 1).min()
    out = {"ann_ret": ann, "ann_vol": vol, "sharpe": sharpe, "max_dd": mdd, "n_days": n}
    if pos is not None:
        out["time_in_market"] = float(np.mean(pos))
        t = np.abs(np.diff(pos, prepend=0.0))
        out["switches_per_year"] = float(t.sum() / (n / 252))
    return out


def ann_stats(x: pd.Series) -> dict:
    return stats(x.to_numpy())


# ----------------------------------------------------------------------------- main
def main() -> None:
    t0 = time.time()
    bars = load_bars()
    feats = build_features(bars)
    warm = feats.dropna().index[0]
    feats = feats.loc[warm:]
    dates = feats.index
    X_all = feats.to_numpy(float)
    close = bars.close.reindex(dates)
    close_tr = bars.close_tr.reindex(dates)
    ret = close_tr.pct_change().fillna(0.0).to_numpy(float)
    print(f"days {len(dates)} {dates[0].date()}..{dates[-1].date()}  features {list(feats.columns)}")

    # production gate: stage of the steady preset on the full price history
    stage_full = classify(bars.close.to_numpy(float), PRESETS["steady"][1].for_index())
    stage = pd.Series(stage_full, index=bars.index).reindex(dates).to_numpy()
    sig_gate = (stage == ADVANCE).astype(float)
    ma200 = close.rolling(200, min_periods=200).mean()
    sig_ma200 = (close > ma200).astype(float).to_numpy()
    sig_ma200_rise = ((close > ma200) & (ma200 > ma200.shift(20))).astype(float).to_numpy()

    # monthly refit dates: last trading day of each month
    ym = dates.to_period("M")
    last_of_month = pd.Series(dates, index=dates).groupby(ym).max()
    refit_idx = [int(np.where(dates == d)[0][0]) for d in last_of_month]

    # selection schedule: first eligible refit, then every RESELECT_MONTHS months
    first = dates[0]
    eligible = [i for i in refit_idx if dates[i] >= first + pd.DateOffset(years=MIN_TRAIN_YEARS)]
    print(f"first refit {dates[eligible[0]].date()}, {len(eligible)} monthly refits, selection every {RESELECT_MONTHS} months")

    state_sjm = np.full(len(dates), -1, dtype=np.int8)   # -1: no signal yet
    state_jm = np.full(len(dates), -1, dtype=np.int8)
    sel_rows = []
    chosen: dict[str, tuple | None] = {"sjm": None, "jm": None}
    since_select = 999

    def train_slice(r: int) -> tuple[int, int]:
        a = dates[r] - pd.DateOffset(years=MAX_TRAIN_YEARS)
        i0 = int(np.searchsorted(dates.values, np.datetime64(a)))
        return i0, r

    def fit_and_label(Xtr, ret_tr, w_fixed=None, lam=50.0, kappa=None):
        mu = Xtr.mean(0)
        sd = Xtr.std(0)
        sd = np.where(sd > 0, sd, 1.0)
        Xs = (Xtr - mu) / sd
        if w_fixed is not None:
            w = w_fixed
            s, theta, obj = fit_jm(Xs, w, lam)
        else:
            res = fit_sjm(Xs, lam, kappa)
            s, theta, w = res["s"], res["theta"], res["w"]
        mean_ret = np.array([ret_tr[s == 0].mean() if (s == 0).any() else -np.inf,
                             ret_tr[s == 1].mean() if (s == 1).any() else -np.inf])
        return {"mu": mu, "sd": sd, "theta": theta, "w": w, "s": s, "mean_ret": mean_ret, "lam": lam}

    for j, r in enumerate(eligible):
        i0, i1 = train_slice(r)
        Xtr = X_all[i0:i1 + 1]
        ret_tr = ret[i0:i1 + 1]
        if since_select >= RESELECT_MONTHS or chosen["sjm"] is None:
            since_select = 0
            va0 = max(i0, int(np.searchsorted(dates.values, np.datetime64(dates[r] - pd.DateOffset(years=VAL_YEARS)))))
            Xva = X_all[va0:r + 1]
            ret_va = ret[va0:r + 1]
            mu, sd = Xtr.mean(0), Xtr.std(0)
            sd = np.where(sd > 0, sd, 1.0)
            Xs_tr = (Xtr - mu) / sd
            best_sjm, best_jm = None, None
            for lam in LAM_GRID:
                for kappa in KAPPA_GRID:
                    res = fit_sjm(Xs_tr, lam, kappa)
                    mean_ret = np.array([ret_tr[res["s"] == 0].mean() if (res["s"] == 0).any() else -np.inf,
                                         ret_tr[res["s"] == 1].mean() if (res["s"] == 1).any() else -np.inf])
                    bull = int(np.argmax(mean_ret))
                    st = online_states((Xva - mu) / sd, res["theta"], res["w"], lam)
                    dr, _ = timing_returns((st == bull).astype(float), ret_va)
                    dr = dr[DELAY:]
                    sh = dr.mean() / dr.std() * np.sqrt(252) if len(dr) >= 60 and dr.std() > 0 else -np.inf
                    if best_sjm is None or sh > best_sjm[0]:
                        best_sjm = (sh, lam, kappa)
            d = Xs_tr.shape[1]
            for lam in JM_LAM_GRID:
                s, theta, _ = fit_jm(Xs_tr, np.ones(d), lam)
                mean_ret = np.array([ret_tr[s == 0].mean() if (s == 0).any() else -np.inf,
                                     ret_tr[s == 1].mean() if (s == 1).any() else -np.inf])
                bull = int(np.argmax(mean_ret))
                st = online_states((Xva - mu) / sd, theta, np.ones(d), lam)
                dr, _ = timing_returns((st == bull).astype(float), ret_va)
                dr = dr[DELAY:]
                sh = dr.mean() / dr.std() * np.sqrt(252) if len(dr) >= 60 and dr.std() > 0 else -np.inf
                if best_jm is None or sh > best_jm[0]:
                    best_jm = (sh, lam)
            chosen["sjm"] = (best_sjm[1], best_sjm[2])
            chosen["jm"] = (best_jm[1],)
            sel_rows.append({"date": dates[r].date(), "val_sharpe_sjm": best_sjm[0], "lam_sjm": best_sjm[1],
                             "kappa_sjm": best_sjm[2], "val_sharpe_jm": best_jm[0], "lam_jm": best_jm[1]})
            print(f"  select {dates[r].date()}: SJM lam={best_sjm[1]} kappa={best_sjm[2]} val_sharpe={best_sjm[0]:.2f} | JM lam={best_jm[1]} val_sharpe={best_jm[0]:.2f}")
        since_select += 1

        # monthly refit with the chosen hyper-parameters; infer states for the next month
        nxt = eligible[j + 1] if j + 1 < len(eligible) else len(dates) - 1
        block = np.arange(r + 1, nxt + 1)
        if len(block) == 0:
            continue
        lam_s, kap_s = chosen["sjm"]
        f_s = fit_and_label(Xtr, ret_tr, lam=lam_s, kappa=kap_s)
        lam_j = chosen["jm"][0]
        f_j = fit_and_label(Xtr, ret_tr, w_fixed=np.ones(Xtr.shape[1]), lam=lam_j)
        for name, f, store in (("sjm", f_s, state_sjm), ("jm", f_j, state_jm)):
            bull = int(np.argmax(f["mean_ret"]))
            a = max(0, block[0] - LOOKBACK + 1)
            Xs_blk = (X_all[a:block[-1] + 1] - f["mu"]) / f["sd"]
            st = online_states(Xs_blk, f["theta"], f["w"], f["lam"])
            st = st[block[0] - a:]
            store[block] = (st == bull).astype(np.int8)

    test0 = int(np.searchsorted(dates.values, np.datetime64(dates[eligible[0]] + pd.offsets.MonthEnd(0))))
    has = state_sjm >= 0
    print(f"states available from {dates[has][0].date()} to {dates[has][-1].date()} ({has.sum()} days)  [{time.time() - t0:.0f}s]")

    # ---------------------------------------------------------------- signals to evaluate
    sig = {
        "buy_hold": np.ones(len(dates)),
        "sjm": state_sjm.astype(float),
        "jm_equal": state_jm.astype(float),
        "gate_stage_right": sig_gate,
        "ma200": sig_ma200,
        "ma200_rising": sig_ma200_rise,
    }
    start = int(np.where(has)[0][0])
    idx = np.arange(start, len(dates))
    ev_dates = dates[idx]
    ret_ev = ret[idx]
    out_rows = []
    daily_store = {}
    for name, s in sig.items():
        dr, pos = timing_returns(s[idx], ret_ev)
        st = stats(dr, pos)
        st.update(strategy=name, start=str(ev_dates[0].date()), end=str(ev_dates[-1].date()))
        out_rows.append(st)
        daily_store[name] = pd.Series(dr, index=ev_dates)
    metrics = pd.DataFrame(out_rows).set_index("strategy")
    pd.set_option("display.width", 250)
    print("\n=== test period, all strategies, one-day delay, 5bp per switch ===")
    print(metrics[["ann_ret", "ann_vol", "sharpe", "max_dd", "time_in_market", "switches_per_year"]].round(3).to_string())

    # sub-periods
    periods = [("2013-2014", "2013-01-01", "2014-12-31"), ("2015-2016", "2015-01-01", "2016-12-31"),
               ("2017-2018", "2017-01-01", "2018-12-31"), ("2019-2021", "2019-01-01", "2021-12-31"),
               ("2022-2024", "2022-01-01", "2024-12-31"), ("2025-2026", "2025-01-01", "2026-12-31")]
    print("\n=== sub-period annualised return / max drawdown ===")
    rows = []
    for pname, a, b in periods:
        row = {"period": pname}
        for name in sig:
            x = daily_store[name].loc[a:b]
            if len(x) == 0:
                continue
            row[f"{name}_ann"] = stats(x.to_numpy())["ann_ret"]
            row[f"{name}_mdd"] = stats(x.to_numpy())["max_dd"]
        rows.append(row)
    per = pd.DataFrame(rows).set_index("period")
    print(per[[c for c in per.columns if c.endswith("_ann")]].round(3).to_string())
    print(per[[c for c in per.columns if c.endswith("_mdd")]].round(3).to_string())

    # forward index returns by state (sjm, jm, gate), test period only
    fwd_rows = []
    for name in ("sjm", "jm_equal", "gate_stage_right", "ma200"):
        s = sig[name][idx]
        for h in (1, 5, 20, 60):
            f = pd.Series(close_tr.reindex(dates).to_numpy()[idx])
            fwd = f.shift(-h) / f - 1
            for v, lab in ((1.0, "on"), (0.0, "off")):
                m = (s == v) & fwd.notna().to_numpy()
                x = fwd.to_numpy()[m]
                fwd_rows.append({"signal": name, "state": lab, "h": h, "n": int(m.sum()),
                                 "mean": x.mean() if len(x) else np.nan, "pct_pos": (x > 0).mean() if len(x) else np.nan,
                                 "ann": (1 + x.mean()) ** (252 / h) - 1 if len(x) else np.nan})
    fwd_df = pd.DataFrame(fwd_rows)
    print("\n=== forward total-return of the index by state (mean per h days; ann = annualised mean) ===")
    print(fwd_df.round(4).to_string(index=False))

    # ZigZag legs (15%): peak -> trough bear legs and the following trough -> peak rebound
    px = pd.Series(close.reindex(dates).to_numpy()[idx], index=ev_dates)
    v = px.to_numpy()
    TH = 0.15
    legs = []
    mode, ext_i = "up", 0
    pend_peak = 0
    for i in range(1, len(v)):
        if mode == "up":
            if v[i] > v[ext_i]:
                ext_i = i
            elif v[i] <= v[ext_i] * (1 - TH):
                pend_peak = ext_i
                mode, ext_i = "down", i
        else:
            if v[i] < v[ext_i]:
                ext_i = i
            elif v[i] >= v[ext_i] * (1 + TH):
                legs.append((pend_peak, ext_i))
                mode, ext_i = "up", i
    if mode == "down":
        legs.append((pend_peak, ext_i))
    sig_series = {name: pd.Series(sig[name][idx], index=ev_dates) for name in ("sjm", "jm_equal", "gate_stage_right", "ma200")}
    ep_rows = []
    for pi, ti in legs:
        pk, tr = ev_dates[pi], ev_dates[ti]
        row = {"peak": pk.date(), "trough": tr.date(), "mdd": float(v[ti] / v[pi] - 1)}
        for name, s in sig_series.items():
            after = s.loc[pk:]
            off = after[after == 0]
            if len(off) == 0:
                row[f"{name}_off_date"] = None
                row[f"{name}_off_days"] = None
                row[f"{name}_off_dd"] = None
            else:
                d0 = off.index[0]
                row[f"{name}_off_date"] = d0.date()
                row[f"{name}_off_days"] = int(np.busday_count(pk.date(), d0.date()))
                row[f"{name}_off_dd"] = float(px.loc[d0] / v[pi] - 1)
        ep_rows.append(row)
    ep_df = pd.DataFrame(ep_rows)
    print("\n=== ZigZag 15% bear legs: days from peak to the signal turning off, and index drawdown at that moment ===")
    print(ep_df.to_string(index=False))

    # rebound: days from trough to signal on
    print("\n=== after each trough: days until the signal turns on, and rebound at that moment ===")
    reb_rows = []
    for pi, ti in legs:
        tr = ev_dates[ti]
        row = {"trough": tr.date()}
        for name, s in sig_series.items():
            after = s.loc[tr:]
            on = after[after == 1]
            if len(on) == 0:
                row[name] = None
            else:
                d0 = on.index[0]
                row[name] = f"{int(np.busday_count(tr.date(), d0.date()))}d {px.loc[d0] / v[ti] - 1:+.1%}"
        reb_rows.append(row)
        print(row)
    pd.DataFrame(reb_rows).to_csv(DATA / "exp4_rebounds.csv", index=False)

    sel_df = pd.DataFrame(sel_rows)
    print("\n=== hyper-parameter selections ===")
    print(sel_df.to_string(index=False))
    print("SJM lam counts:", sel_df.lam_sjm.value_counts().to_dict(), " kappa counts:", sel_df.kappa_sjm.value_counts().to_dict())
    print("JM lam counts:", sel_df.lam_jm.value_counts().to_dict())

    # descriptive: fixed-hyperparameter sensitivity on the test period (NOT used for selection)
    print("\n=== descriptive: test-period Sharpe for fixed hyper-parameters (selected on full test data, not tradable) ===")
    sens = []
    for lam in (10.0, 25.0, 50.0, 100.0):
        for kappa in (2.0, 5.0, 9.5, 16.0):
            i0 = 0
            f = fit_and_label(X_all[:start], ret[:start], lam=lam, kappa=kappa)
            bull = int(np.argmax(f["mean_ret"]))
            a = max(0, start - LOOKBACK + 1)
            st = online_states((X_all[a:] - f["mu"]) / f["sd"], f["theta"], f["w"], lam)
            s_full = np.zeros(len(dates))
            s_full[start:] = (st[start - a:] == bull).astype(float)
            dr, pos = timing_returns(s_full[start:], ret[start:])
            mt = stats(dr, pos)
            sens.append({"lam": lam, "kappa": kappa, "sharpe": mt["sharpe"], "ann_ret": mt["ann_ret"],
                         "max_dd": mt["max_dd"], "switches_per_year": mt["switches_per_year"], "time_in_market": mt["time_in_market"]})
    sens_df = pd.DataFrame(sens)
    print(sens_df.round(3).to_string(index=False))

    # save
    pd.DataFrame({"date": dates, "close": close.values, "sjm": state_sjm, "jm_equal": state_jm,
                  "gate_stage_right": sig_gate.astype(int), "ma200": sig_ma200.astype(int),
                  "stage": stage}).to_csv(DATA / "exp4_states.csv", index=False)
    metrics.to_csv(DATA / "exp4_metrics.csv")
    per.to_csv(DATA / "exp4_periods.csv")
    fwd_df.to_csv(DATA / "exp4_forward.csv", index=False)
    ep_df.to_csv(DATA / "exp4_episodes.csv", index=False)
    sel_df.to_csv(DATA / "exp4_selections.csv", index=False)
    sens_df.to_csv(DATA / "exp4_sensitivity.csv", index=False)
    print(f"\ndone in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
