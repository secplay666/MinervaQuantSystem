"""Experiment 22 (2026-12-28): OSAP trading cluster — 10 signals from Chen & Zimmermann's Open Source
Asset Pricing library (SignalDoc 2026.10, predictors under github.com/OpenSourceAP/CrossSection), on
data3/monthly_trading.csv (exported 2026-12-28 from the server's daily_bars: symbol x month volume /
turnover / Amihud daily mean / amplitude / bar counts, 2005-01..2026-12) plus data4/share_capital.csv,
data3/daily_close.npz (month-end unadjusted close) and data/panel.npz. No new data.

Signals (direction applied so higher = better, per SignalDoc Sign):
  DolVol        Brennan, Chordia & Subrahmanyam (1998): log of two-month lagged dollar volume; sign -1
  Illiquidity   Amihud (2002): 12-month average of daily |ret| / dollar volume; sign +1; price >= 5
  ShareVol      Datar, Naik & Radcliffe (1998): binary — 1 if 3-month share volume / (3 x shares) > 10%,
                0 if < 5%; sign -1
  std_turn      Chordia, Subrahmanyam & Anshuman (2001): SD of monthly turnover (vol / shares) over the
                past 36 months (>= 24 obs); sign -1
  VolSD         Chordia et al. (2001): SD of monthly share volume over the past 36 months (>= 24 obs);
                sign -1
  zerotrade1M   Liu (2006): (zero-trade days + monthly turnover / 4.8e6) x 21 / trading days; 1-month
  zerotrade6M   same, 6-month average;  zerotrade12M  same, 12-month average; sign +1
  VolMkt        Haugen & Baker (1996): 12-month average monthly dollar volume / market cap; sign -1;
                price >= 5
  VolumeTrend   Haugen & Baker (1996): slope of monthly share volume on a linear trend over 60 months
                (>= 30 obs), scaled by the 60-month average volume; sign -1

Not part of the OSAP family (robustness / adaptation, reported separately, not in the BH count):
  ShareVol_cont     continuous version of ShareVol (the 3-month turnover ratio itself)
  zerotrade6M_susp  A-share adaptation of zerotrade6M: zero-trade days := market trading days minus the
                    stock's own bar count (suspended days). The server data contain no zero-volume bars
                    at all, so the literal definition collapses to ~average daily turnover.

Conventions (our choices; SignalDoc does not spell them out):
  - "past N months" windows end at the signal month t (months t-N+1..t); the monthly aggregates are
    complete at the month-end session, so nothing is look-ahead. "Two-month lagged" (DolVol) = t-2.
  - monthly turnover = vol_sum / total_shares (share_capital, latest change_date <= month-end)
  - trading days per month = the stock's own bar count; market days = the month's maximum bar count
  - SD with ddof = 1; Illiquidity needs >= 6 of the 12 months; 6M/12M zerotrade need a full window
  - "exchcd == 1" (NYSE) filters have no A-share equivalent: all boards in the pool are used
  - "price >= 5" = month-end unadjusted close

Evaluation: same as exp14/exp15/exp16/exp20/exp21 (universe pool, ret_1m_oo, decile LS all_ew + 3
variants, NW t 3 lags, periods full / 2006-2012 / 2013-2020 / 2021-2023 / 2024-2026, batch BH q).

Usage: python exp22_osap_trading.py
"""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import false_discovery_control, norm

HERE = Path(__file__).resolve().parent
MIN_POOL = 200
DECILES = 10
VARIANTS = ("all_ew", "all_vw", "ex20_ew", "large_ew")
PERIODS = (("full", "2006-01", "2026-12"), ("2006-2012", "2006-01", "2012-12"),
           ("2013-2020", "2013-01", "2020-12"), ("2021-2023", "2021-01", "2023-12"),
           ("2024-2026", "2024-01", "2026-12"))
RAW = ["DolVol", "Illiquidity", "ShareVol", "std_turn", "VolSD", "zerotrade1M", "zerotrade6M",
       "zerotrade12M", "VolMkt", "VolumeTrend"]
EXTRA = ["ShareVol_cont", "zerotrade6M_susp"]
SIGNS = {"DolVol": -1, "Illiquidity": 1, "ShareVol": -1, "std_turn": -1, "VolSD": -1,
         "zerotrade1M": 1, "zerotrade6M": 1, "zerotrade12M": 1, "VolMkt": -1, "VolumeTrend": -1,
         "ShareVol_cont": -1, "zerotrade6M_susp": 1}
ZT_DIV = 48 * 10**5
MIN_MONTHS_12 = 6
MIN_OBS_36 = 24
MIN_OBS_60 = 30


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


def masked_sd(y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Sample SD (ddof=1) along axis 0 ignoring NaN, plus the count of finite observations."""
    ok = np.isfinite(y)
    n = ok.sum(0)
    mean = np.where(ok, y, 0.0).sum(0) / np.maximum(n, 1)
    ss = np.where(ok, (y - mean) ** 2, 0.0).sum(0)
    return np.sqrt(ss / np.maximum(n - 1, 1)), n


def masked_mean(y: np.ndarray) -> np.ndarray:
    ok = np.isfinite(y)
    return np.where(ok, y, 0.0).sum(0) / np.maximum(ok.sum(0), 1)


def main() -> None:
    data_dir, data3, data4 = HERE / "data", HERE / "data3", HERE / "data4"
    panel = np.load(data_dir / "panel.npz", allow_pickle=True)
    dc = np.load(data3 / "daily_close.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    symbols = np.array([str(s) for s in panel["symbols"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    uclose = dc["uclose_m"].astype(np.float64)
    M, N = universe.shape

    # -- monthly trading matrices [MT, N] --------------------------------------------------------------
    tr = pd.read_csv(data3 / "monthly_trading.csv", dtype={"symbol": str})
    tr["m"] = tr.month.str[:7]
    tmonths = np.array(sorted(tr.m.unique()))
    MT = len(tmonths)
    tpos = {m: i for i, m in enumerate(tmonths)}
    spos = {s: j for j, s in enumerate(symbols)}
    ti = tr.m.map(tpos).to_numpy()
    sj = tr.symbol.map(spos).to_numpy()
    if np.isnan(sj).any():
        raise SystemExit(f"{int(np.isnan(sj).sum())} trading rows have symbols outside the panel")

    def mat(col: str) -> np.ndarray:
        a = np.full((MT, N), np.nan)
        a[ti, sj] = tr[col].to_numpy(float)
        return a

    vol, amt, nbars, illiq = mat("vol_sum"), mat("amt_sum"), mat("n_bars"), mat("illiq_daily_mean")
    mdays = np.nanmax(nbars, axis=1)
    off = tpos[months[0]]
    if not np.array_equal(tmonths[off:off + M], months):
        raise SystemExit("monthly_trading months do not line up with the panel months")
    print(f"monthly_trading: {len(tr)} rows, {MT} months {tmonths[0]}..{tmonths[-1]}; panel months = "
          f"{tmonths[off]}..{tmonths[off + M - 1]}", flush=True)

    mend = [str(pd.Period(m, freq="M").end_time.date()) for m in tmonths]
    sc = pd.read_csv(data4 / "share_capital.csv", dtype={"symbol": str})
    shares = build_shares(sc, symbols, mend)
    to = vol / shares                                    # monthly turnover, fraction of total shares
    print(f"turnover finite: {np.isfinite(to).mean():.4f} of symbol-months", flush=True)

    # -- monthly zero-trade variable [MT, N] (must be a matrix: the 6M / 12M windows slice it by month) ---
    with np.errstate(invalid="ignore", divide="ignore"):
        zt = np.where((nbars > 0) & np.isfinite(to), to / ZT_DIV * 21.0 / np.maximum(nbars, 1), np.nan)
        mcol = mdays[:, None]
        zt_susp = np.where((mcol > 0) & np.isfinite(to) & np.isfinite(nbars),
                           ((mcol - nbars) + to / ZT_DIV) * 21.0 / np.maximum(mcol, 1), np.nan)
    # guard against the earlier bug: a window of zt must be [6, N] / [12, N], never 1-D
    assert zt[tpos[months[10]] - 5:tpos[months[10]] + 1].shape == (6, N)
    assert zt_susp[tpos[months[10]] - 5:tpos[months[10]] + 1].shape == (6, N)

    # -- signals ----------------------------------------------------------------------------------------
    raw = {k: np.full((M, N), np.nan) for k in RAW + EXTRA}
    alt_dol = np.full((M, N), np.nan)                    # log(vol_{t-2} x prc_{t-2}), check only
    x60 = np.arange(60, dtype=float)[:, None]
    with np.errstate(invalid="ignore", divide="ignore"):
        for k in range(M):
            t = k + off
            prc = uclose[k]
            price_ok = np.isfinite(prc) & (prc >= 5)
            mve = prc * shares[t]

            # DolVol: log of two-month lagged dollar volume
            a2 = amt[t - 2]
            raw["DolVol"][k] = np.where(np.isfinite(a2) & (a2 > 0), np.log(a2), np.nan)
            if k >= 2:
                v2, p2 = vol[t - 2], uclose[k - 2]
                alt_dol[k] = np.where(np.isfinite(v2) & np.isfinite(p2) & (v2 > 0) & (p2 > 0),
                                      np.log(v2 * p2), np.nan)

            # Illiquidity: day-weighted 12-month average of daily |ret| / dollar volume
            x, w = illiq[t - 11:t + 1], nbars[t - 11:t + 1]
            okm = np.isfinite(x)
            cnt = okm.sum(0)
            den = np.where(okm, w, 0.0).sum(0)
            v = np.where((cnt >= MIN_MONTHS_12) & (den > 0),
                         np.where(okm, x * w, 0.0).sum(0) / np.maximum(den, 1), np.nan)
            raw["Illiquidity"][k] = np.where(price_ok, v, np.nan)

            # ShareVol: 3-month share volume / (3 x shares); binary 1 if > 10%, 0 if < 5%
            v3, s3 = vol[t - 2:t + 1], shares[t]
            okv = np.isfinite(v3).all(0) & np.isfinite(s3) & (s3 > 0)
            temp = np.where(okv, v3.sum(0) / (3.0 * s3), np.nan)
            raw["ShareVol_cont"][k] = temp
            sv = np.full(N, np.nan)
            sv[temp > 0.10] = 1.0
            sv[temp < 0.05] = 0.0
            raw["ShareVol"][k] = sv

            # zerotrade (literal): zero-trade days = 0 (the data contain none); windows over zt [MT, N]
            raw["zerotrade1M"][k] = zt[t]
            z6 = zt[t - 5:t + 1]
            ok6 = np.isfinite(z6)
            raw["zerotrade6M"][k] = np.where(ok6.all(0), np.where(ok6, z6, 0.0).sum(0) / 6.0, np.nan)
            z12 = zt[t - 11:t + 1]
            ok12 = np.isfinite(z12)
            raw["zerotrade12M"][k] = np.where(ok12.all(0), np.where(ok12, z12, 0.0).sum(0) / 12.0, np.nan)

            # zerotrade adaptation: suspended days count as zero-trade days
            zs6 = zt_susp[t - 5:t + 1]
            oks = np.isfinite(zs6)
            raw["zerotrade6M_susp"][k] = np.where(oks.all(0), np.where(oks, zs6, 0.0).sum(0) / 6.0, np.nan)

            # VolMkt: 12-month average monthly dollar volume / market cap
            a12 = amt[t - 11:t + 1]
            oka = np.isfinite(a12).all(0)
            v = np.where(oka & np.isfinite(mve) & (mve > 0), masked_mean(a12) / mve, np.nan)
            raw["VolMkt"][k] = np.where(price_ok, v, np.nan)

            if t >= 35:
                # std_turn: SD of monthly turnover over 36 months
                sd, n36 = masked_sd(to[t - 35:t + 1])
                raw["std_turn"][k] = np.where(n36 >= MIN_OBS_36, sd, np.nan)
                # VolSD: SD of monthly share volume over 36 months
                sd, n36 = masked_sd(vol[t - 35:t + 1])
                raw["VolSD"][k] = np.where(n36 >= MIN_OBS_36, sd, np.nan)

            if t >= 59:
                # VolumeTrend: slope of monthly share volume on a linear trend / 60-month average volume
                y = vol[t - 59:t + 1]
                ok = np.isfinite(y)
                n60 = ok.sum(0)
                xm = np.where(ok, x60, 0.0).sum(0) / np.maximum(n60, 1)
                ym = np.where(ok, y, 0.0).sum(0) / np.maximum(n60, 1)
                sxx = np.where(ok, (x60 - xm) ** 2, 0.0).sum(0)
                sxy = np.where(ok, (x60 - xm) * (y - ym), 0.0).sum(0)
                slope = np.where(sxx > 0, sxy / np.maximum(sxx, 1e-300), np.nan)
                raw["VolumeTrend"][k] = np.where((n60 >= MIN_OBS_60) & (ym > 0), slope / ym, np.nan)

    np.savez_compressed(data_dir / "exp22_raw.npz", months=months, **raw)
    signals = {k: raw[k] * SIGNS[k] for k in RAW + EXTRA}
    np.savez_compressed(data_dir / "exp22_signals.npz", months=months,
                        **{k: v.astype(np.float32) for k, v in signals.items()})

    order = RAW + EXTRA
    print("\nsignal coverage (first month with >= 200 names in the universe):", flush=True)
    for name in order:
        s = signals[name]
        cov = (np.isfinite(s) & universe & np.isfinite(ret)).sum(axis=1)
        ok_m = cov >= MIN_POOL
        first = months[int(np.flatnonzero(ok_m)[0])] if ok_m.any() else "never"
        print(f"  {name:<18} {first}  months with >=200: {int(ok_m.sum())}  "
              f"median n: {int(np.median(cov[ok_m])) if ok_m.any() else 0}", flush=True)

    # checks: DolVol definition and the degenerate zerotrade
    c = []
    for k in range(M):
        ok = universe[k] & np.isfinite(raw["DolVol"][k]) & np.isfinite(alt_dol[k])
        if ok.sum() >= MIN_POOL:
            c.append(pd.Series(raw["DolVol"][k, ok]).corr(pd.Series(alt_dol[k, ok]), method="spearman"))
    print(f"\ncheck DolVol: mean monthly rank corr of log(amt_sum) vs log(vol x prc), both lagged 2 months: "
          f"{np.nanmean(c):.4f}", flush=True)
    zz = raw["zerotrade1M"][universe & np.isfinite(raw["zerotrade1M"])]
    print(f"check zerotrade1M: values are turnover x 21 / (n_bars x 4.8e6); median {np.nanmedian(zz):.3e}, "
          f"p1 {np.nanpercentile(zz, 1):.3e}, p99 {np.nanpercentile(zz, 99):.3e}", flush=True)

    # -- evaluation (same as exp14/exp15/exp16/exp20/exp21) ---------------------------------------------
    recs, dec_rows = [], []
    for k in range(M):
        base = universe[k] & np.isfinite(ret[k])
        if base.sum() < MIN_POOL:
            continue
        capk = cap[k]
        for name in order:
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

                uniq = np.unique(vs)
                if len(uniq) <= 2:
                    if len(uniq) < 2:
                        continue
                    top, bot = sel[vs == uniq[-1]], sel[vs == uniq[0]]
                    recs.append({"month": months[k], "signal": name, "variant": variant, "n": len(sel),
                                 "long": wmean(top), "short": wmean(bot), "ls": wmean(top) - wmean(bot),
                                 "bench": wmean(sel), "long_excess": wmean(top) - wmean(sel)})
                    continue
                o = sel[np.argsort(vs, kind="stable")]
                chunks = np.array_split(o, DECILES)
                top, bot = chunks[-1], chunks[0]
                recs.append({"month": months[k], "signal": name, "variant": variant, "n": len(sel),
                             "long": wmean(top), "short": wmean(bot), "ls": wmean(top) - wmean(bot),
                             "bench": wmean(sel), "long_excess": wmean(top) - wmean(sel)})
                if variant == "all_ew":
                    for d, ch in enumerate(chunks):
                        dec_rows.append({"month": months[k], "signal": name, "decile": d + 1,
                                         "ret": float(r[ch].mean())})
    D = pd.DataFrame(recs)
    D.to_csv(data_dir / "exp22_monthly.csv", index=False)
    DEC = pd.DataFrame(dec_rows)
    DEC.to_csv(data_dir / "exp22_deciles.csv", index=False)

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
    S.to_csv(data_dir / "exp22_summary.csv", index=False)

    pd.set_option("display.width", 250)
    for pname, _, _ in PERIODS:
        part = S[(S.period == pname) & (S.variant == "all_ew")].set_index("signal").reindex(order).dropna(how="all")
        print(f"\n=== {pname} — all_ew: decile LS (top - bottom, %/mo, NW t) and long-only excess (%, t) ===")
        print(part[["months", "ls_mean", "ls_t", "ls_pos", "long_mean", "ex_mean", "ex_t", "ex_pos"]].round(2).to_string())
    for variant in VARIANTS[1:]:
        part = S[(S.period == "full") & (S.variant == variant)].set_index("signal").reindex(order).dropna(how="all")
        print(f"\n=== full — {variant}: LS (%, t) / long excess (%, t) ===")
        print(part[["months", "ls_mean", "ls_t", "ex_mean", "ex_t"]].round(2).to_string())

    # BH q (full sample, all_ew) on LS t — the 10 OSAP signals only
    sub = S[(S.period == "full") & (S.variant == "all_ew")].set_index("signal").reindex(RAW).dropna(subset=["ls_t"])
    q = false_discovery_control(2 * norm.sf(np.abs(sub.ls_t.to_numpy())))
    bh = pd.DataFrame({"ls_t": sub.ls_t, "bh_q_ls": q})
    bh.to_csv(data_dir / "exp22_bh_ls.csv")
    print("\n=== full all_ew LS BH q (10 OSAP signals) ===")
    print(bh.round(3).to_string())

    print("\n=== decile average next-month return (%), all_ew, full period ===")
    for name in order:
        g = DEC[DEC.signal == name].groupby("decile")["ret"].mean() * 100
        if len(g) == 10:
            print(f"{name:<18} " + " ".join(f"{g[d]:6.2f}" for d in range(1, 11)) + f"   D10-D1 {g[10]-g[1]:6.2f}")
    print("\nwrote exp22_monthly.csv, exp22_summary.csv, exp22_deciles.csv, exp22_bh_ls.csv, "
          "exp22_signals.npz, exp22_raw.npz")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
