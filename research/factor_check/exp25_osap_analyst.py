"""Experiment 25 (2026-12-28): the OSAP analyst cluster (Cat.Data = Analyst, 18 predictors).

Data: the Eastmoney stock research-report list (个股研报, qType=0) downloaded by fetch_em_reports.py into
data5/em_reports/YYYY-MM.csv — 148,064 reports, 2017-01..2026-12, 4,862 stocks, 121 brokers. The server
database has no analyst data (earnings_forecast is the companies' own 业绩预告/快报).

What the reports carry:
  - a rating on 91% of reports (买入 74%, 增持 25%, 中性/持有 0.9%, 减持/卖出 0.02%)  -> from 2017-01
  - the forecast EPS for the publication year (predictThisYearEps)                    -> from 2024-03
  - the forecast EPS for the next year (predictNextYearEps)                           -> from 2025-03
The list has nothing before 2017-01 (queried back to 2005: 0 hits).

Rating scale: IBES ireccd, 1 (strong buy) .. 5 (sell): 买入 1, 增持 2, 中性 / 持有 3, 减持 4, 卖出 5.
Reports without a rating (emRatingValue -1 or missing) are dropped. A broker's rating stays current for
CARRY_RATING = 12 months (the IBES convention); the consensus at a month-end is the equal-weighted mean
over the brokers whose latest rating is current. Only reports published on or before the month-end are
used, so the signal at t earns the return of t+1 without look-ahead.

Signals (name -> OSAP Sign, kind):
  ChangeInRecommendation  +1 cont   opscore = 6 - mean ireccd; opscore(t) - opscore(t-1)
  ChNAnalyst              -1 bin    1 if the number of brokers with a current rating fell vs 3 months ago,
                                    0 if it rose (ties missing); price >= 5; bottom two size quintiles of
                                    the market. numest is proxied by the number of brokers (checks:
                                    ChNAnalyst_an counts analysts instead, ChNAnalyst_c3 uses a 3-month
                                    carry). With a 12-month carry the count almost never changes over three
                                    months, so the signal is almost always missing.
  AnalystRevision         +1 cont   mean estimate for the active fiscal-year target / last month's
  FEPS                    +1 cont   the mean estimate itself (price >= 5)
  ForecastDispersion      -1 cont   SD / mean of the brokers' estimates (>= 2 brokers)
  REV6                    +1 cont   sum over t-6..t of (change in the mean estimate) / price(t-1)
  DownRecomm              -1 bin    1 if the mean estimate rose vs last month, 0 otherwise
  UpRecomm                +1 bin    1 if the mean estimate fell vs last month, 0 otherwise
  ChForecastAccrual       +1 bin    within the upper half of Accruals: 1 if the mean estimate rose, 0 if
                                    it fell (ties missing)
  ConsRecomm              -1 bin    1 if mean ireccd > 3, 0 if <= 1.5 -- degenerate in A-shares (counted
                                    here, not evaluated: the "1" group is empty)
Checks (not OSAP family members, not counted in any BH):
  ChNAnalyst_c3 (3-month instead of 12-month carry), ChNAnalyst_an (counts analysts instead of brokers),
  ChangeInRecommendation_new (no carry: only brokers who published in the month),
  ChangeInRecommendation_nz (the same, restricted to stocks whose consensus actually changed),
  AnalystRevision_pos / ForecastDispersion_pos (both means > 0), MeanRecomm (the rating level)

The EPS signals are thin: the forecast fields exist only from 2024-03 (this year) and 2025-03 (next year),
so they have about 30 months and none before 2021. They are in THIN: reported, never counted in a BH family.
The "active target" at a month-end is the fiscal year (calendar year of publication for the this-year
field, +1 for the next-year field) with the most brokers carrying a current estimate; a revision is only
formed when the active target is the same in both months.

Not built (data we do not have): CredRatDG (credit ratings), Recomm_ShortInterest (short interest),
fgr5yrLag and EarningsForecastDisparity (5-year growth forecast), ExclExp (IBES unadjusted actual EPS),
sfe (March / December convention, next-year estimate: 2 observations), AnalystValue and AOP ("see code").

Evaluation: universe pool, ret_1m_oo, long-short top minus bottom (all_ew, all_vw, ex20_ew, large_ew),
long-only excess vs the pool, Newey-West t (3 lags), periods full / 2006-2012 / 2013-2020 / 2021-2023 /
2024-2026, batch BH over the counted family.

Split rule. Two rules are computed for every continuous signal:
  count  equal-count split into ten groups, top minus bottom (the rule used in exp14-exp23)
  break  the OSAP breakpoint rule (as in the R portfolio function we ported): bottom = signal <= 10th
         percentile, top = signal >= 90th percentile; a month in which the two percentiles are the same
         value is dropped (counted in data/exp25_degenerate.csv), because with an overlapping split the
         "long" leg would be "everything not below the mass" and the spread would not be top minus bottom
Primary per signal: "break" when more than 20% of the finite values are exactly zero, otherwise "count".
ChangeInRecommendation (87% zeros) and AnalystRevision (53%) have a large point mass at zero, and an
equal-count split cuts that mass by code order (old Shenzhen names low, STAR names high), so the
breakpoint split is the one to read for them. Binary signals are compared group against group.

Usage: python exp25_osap_analyst.py
"""
from __future__ import annotations

import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import false_discovery_control, norm

HERE = Path(__file__).resolve().parent
MIN_POOL = 200
MIN_POOL_LOOSE = 40
MIN_GROUP = 15
DECILES = 10
MIN_MONTHS_BH = 50
MIN_MONTHS_PRE2021 = 12
CARRY_RATING = 12
CARRY_EPS = 3
PRICE_FLOOR = 5.0
VARIANTS = ("all_ew", "all_vw", "ex20_ew", "large_ew")
PERIODS = (("full", "2006-01", "2026-12"), ("2006-2012", "2006-01", "2012-12"),
           ("2013-2020", "2013-01", "2020-12"), ("2021-2023", "2021-01", "2023-12"),
           ("2024-2026", "2024-01", "2026-12"))
FAMILY = ["ChangeInRecommendation", "ChNAnalyst", "AnalystRevision", "FEPS", "ForecastDispersion", "REV6",
          "DownRecomm", "UpRecomm", "ChForecastAccrual"]
THIN = {"AnalystRevision": "EPS forecasts exist only from 2024-03", "FEPS": "same",
        "ForecastDispersion": "same", "REV6": "same, and needs 7 consecutive revision months",
        "DownRecomm": "same", "UpRecomm": "same", "ChForecastAccrual": "same"}
CHECKS = ["ChangeInRecommendation_new", "ChangeInRecommendation_nz", "ChNAnalyst_c3", "ChNAnalyst_an",
          "AnalystRevision_pos", "ForecastDispersion_pos", "MeanRecomm"]
ZERO_SHARE_FOR_BREAK = 0.20   # signals with more zeros than this use the breakpoint split as primary
SIGN = {"ChangeInRecommendation": 1, "ChNAnalyst": -1, "AnalystRevision": 1, "FEPS": 1,
        "ForecastDispersion": -1, "REV6": 1, "DownRecomm": -1, "UpRecomm": 1, "ChForecastAccrual": 1,
        "ChangeInRecommendation_new": 1, "ChangeInRecommendation_nz": 1, "ChNAnalyst_c3": -1,
        "ChNAnalyst_an": -1, "AnalystRevision_pos": 1, "ForecastDispersion_pos": -1, "MeanRecomm": 1}
BINARY = {"ChNAnalyst", "DownRecomm", "UpRecomm", "ChForecastAccrual", "ChNAnalyst_an", "ChNAnalyst_c3"}
IREC = {3.0: 1.0, 2.0: 2.0, 0.0: 3.0, 1.0: 3.0, -2.0: 4.0, -3.0: 5.0}
TARGETS = [2024, 2025, 2026, 2027]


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


def carry_state(mi: np.ndarray, j: np.ndarray, code: np.ndarray, val: np.ndarray, G: int, N: int,
                carry: int, stat: str) -> tuple[np.ndarray, np.ndarray]:
    """State of each (group) at every month-end. mi = month index (ascending within a group), code = group id,
    val = value of the report. A report is current from its month until the group's next report or `carry`
    months, whichever comes first. Returns (sum, count) over the current reports of each group."""
    out = np.zeros((G, N))
    cnt = np.zeros((G, N))
    bounds = np.flatnonzero(np.diff(code)) + 1
    starts = np.concatenate([[0], bounds])
    ends = np.concatenate([bounds, [len(code)]])
    for a, b in zip(starts, ends):
        col = int(j[a])
        for i in range(a, b):
            last = mi[i + 1] - 1 if i + 1 < b else mi[i] + carry - 1
            last = min(int(last), int(mi[i]) + carry - 1, G - 1)
            if last < mi[i]:
                continue
            sl = slice(int(mi[i]), last + 1)
            if stat == "mean":
                out[sl, col] += val[i]
            else:
                out[sl, col] += val[i] ** 2
            cnt[sl, col] += 1.0
    return out, cnt


def evaluate(sig: dict[str, np.ndarray], universe: np.ndarray, ret: np.ndarray, cap: np.ndarray,
             months: np.ndarray, order: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    recs, dec_rows, deg_rows = [], [], []
    M = len(months)
    for k in range(M):
        base = universe[k] & np.isfinite(ret[k])
        if base.sum() < MIN_POOL:
            continue
        capk = cap[k]
        for name in order:
            s = sig[name][k]
            ok = base & np.isfinite(s) & np.isfinite(capk) & (capk > 0)
            if ok.sum() < (MIN_POOL_LOOSE if name in BINARY else MIN_POOL):
                continue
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
                if len(sel) < 30:
                    continue
                vs = v[sel]

                def wmean(ix):
                    return float(np.average(r[ix], weights=w[ix])) if w is not None else float(r[ix].mean())

                uniq = np.unique(vs)
                if name in BINARY or len(uniq) <= 2:
                    if len(uniq) < 2:
                        continue
                    top, bot = sel[vs == uniq[-1]], sel[vs == uniq[0]]
                    if len(top) < MIN_GROUP or len(bot) < MIN_GROUP:
                        continue
                    recs.append({"month": months[k], "signal": name, "variant": variant, "split": "group",
                                 "n": len(sel), "n_top": len(top), "n_bot": len(bot),
                                 "long": wmean(top), "short": wmean(bot), "ls": wmean(top) - wmean(bot),
                                 "bench": wmean(sel), "long_excess": wmean(top) - wmean(sel)})
                    continue
                o = sel[np.argsort(vs, kind="stable")]
                chunks = np.array_split(o, DECILES)
                if variant == "all_ew":
                    for d, ch in enumerate(chunks):
                        dec_rows.append({"month": months[k], "signal": name, "decile": d + 1,
                                         "ret": float(r[ch].mean())})
                lo, hi = np.quantile(vs, [0.10, 0.90])
                if lo == hi:
                    deg_rows.append({"month": months[k], "signal": name, "variant": variant, "n": len(sel),
                                     "breakpoint": float(lo),
                                     "share_at_breakpoint": float(np.mean(vs == lo))})
                for split, top, bot in (("break", sel[vs >= hi], sel[vs <= lo]),
                                        ("count", chunks[-1], chunks[0])):
                    if split == "break" and lo == hi:
                        continue
                    if len(top) < MIN_GROUP or len(bot) < MIN_GROUP:
                        continue
                    recs.append({"month": months[k], "signal": name, "variant": variant, "split": split,
                                 "n": len(sel), "n_top": len(top), "n_bot": len(bot),
                                 "long": wmean(top), "short": wmean(bot), "ls": wmean(top) - wmean(bot),
                                 "bench": wmean(sel), "long_excess": wmean(top) - wmean(sel)})
    D = pd.DataFrame(recs)
    D.attrs["degenerate"] = pd.DataFrame(deg_rows)
    return D, pd.DataFrame(dec_rows)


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
    uclose = dc["uclose_m"].astype(np.float64)
    M, N = universe.shape
    spos = {s: j for j, s in enumerate(symbols)}

    # -- reports -------------------------------------------------------------------------------------------
    files = sorted((HERE / "data5" / "em_reports").glob("*.csv"))
    if not files:
        raise SystemExit("data5/em_reports is empty: run fetch_em_reports.py first")
    rep = pd.concat([pd.read_csv(f, dtype={"stockCode": str}, low_memory=False) for f in files],
                    ignore_index=True)
    rep["pub"] = rep.publishDate.str[:10]
    rep["m"] = rep.pub.str[:7]
    rep["j"] = rep.stockCode.map(spos)
    rep = rep[rep.j.notna()].copy()
    rep["j"] = rep.j.astype(int)
    grid = [str(p) for p in pd.period_range("2005-12", "2026-12", freq="M")]   # one month before the panel
    G = len(grid)
    gpos = {m: i for i, m in enumerate(grid)}
    rep["mi"] = rep.m.map(gpos)
    rep = rep[rep.mi.notna()].copy()
    rep["mi"] = rep.mi.astype(int)
    off = gpos[months[0]]                 # grid index of the first panel month
    assert 0 < off and np.array_equal(np.array(grid[off:off + M]), months), "grid and panel months differ"
    lap(f"reports {len(rep)} rows on panel symbols, {rep.stockCode.nunique()} stocks, "
        f"{rep.orgSName.nunique()} brokers, {rep.m.min()}..{rep.m.max()}")

    # -- ratings -------------------------------------------------------------------------------------------
    R = rep[rep.emRatingValue.isin(IREC)].copy()
    R["irec"] = R.emRatingValue.map(IREC)
    R = R.sort_values(["j", "orgSName", "pub"]).drop_duplicates(["j", "orgSName", "mi"], keep="last")
    code = pd.factorize(R.j.astype(str) + "|" + R.orgSName)[0]
    order = np.argsort(code, kind="stable")
    s_irec, n_brok = carry_state(R.mi.to_numpy()[order], R.j.to_numpy()[order], code[order],
                                 R.irec.to_numpy(float)[order], G, N, CARRY_RATING, "mean")
    with np.errstate(invalid="ignore", divide="ignore"):
        mean_irec_g = np.where(n_brok > 0, s_irec / np.maximum(n_brok, 1), np.nan)

    # analysts (check for ChNAnalyst): the latest report of each (stock, broker, analyst)
    A = rep[rep.researcher.notna() & rep.emRatingValue.isin(IREC)].copy()
    A = A.assign(analyst=A.researcher.str.split(",")).explode("analyst")
    A["analyst"] = A.analyst.str.strip()
    A = A[(A.analyst != "") & A.analyst.notna()]
    A = A.sort_values(["j", "orgSName", "analyst", "pub"]).drop_duplicates(
        ["j", "orgSName", "analyst", "mi"], keep="last")
    acode = pd.factorize(A.j.astype(str) + "|" + A.orgSName + "|" + A.analyst)[0]
    aorder = np.argsort(acode, kind="stable")
    _, n_analyst = carry_state(A.mi.to_numpy()[aorder], A.j.to_numpy()[aorder], acode[aorder],
                               np.ones(len(A))[aorder], G, N, CARRY_RATING, "mean")
    lap(f"rating state: {len(R)} broker-stock-months, {len(A)} analyst-stock-months; "
        f"{int((n_brok > 0).sum())} stock-months with a current rating, "
        f"{int((n_analyst > 0).sum())} with a current analyst")

    def to_panel(a: np.ndarray) -> np.ndarray:
        """Grid months [off, off + M) -> panel rows. The grid ends with the panel's last month."""
        return a[off:off + M].copy()

    s_new, n_new = carry_state(R.mi.to_numpy()[order], R.j.to_numpy()[order], code[order],
                               R.irec.to_numpy(float)[order], G, N, 1, "mean")
    with np.errstate(invalid="ignore", divide="ignore"):
        mean_irec_new_g = np.where(n_new > 0, s_new / np.maximum(n_new, 1), np.nan)
    _, n_brok_c3 = carry_state(R.mi.to_numpy()[order], R.j.to_numpy()[order], code[order],
                               R.irec.to_numpy(float)[order], G, N, 3, "mean")
    mean_irec, n_brok_p, n_analyst_p = to_panel(mean_irec_g), to_panel(n_brok), to_panel(n_analyst)
    mean_irec_new = to_panel(mean_irec_new_g)
    n_brok_c3_p = to_panel(n_brok_c3)

    # -- EPS estimates -------------------------------------------------------------------------------------
    est = []
    for col, add in (("predictThisYearEps", 0), ("predictNextYearEps", 1)):
        e = rep[["j", "orgSName", "mi", "pub", col]].copy()
        e["eps"] = pd.to_numeric(e[col], errors="coerce")
        e = e[e.eps.notna()].copy()
        e["target"] = e.pub.str[:4].astype(int) + add
        est.append(e[["j", "orgSName", "mi", "target", "eps"]])
    E = pd.concat(est, ignore_index=True)
    E = E[E.target.isin(TARGETS)]
    E = E.sort_values(["j", "orgSName", "target", "mi"]).drop_duplicates(["j", "orgSName", "target", "mi"],
                                                                        keep="last")
    emean_l, esd_l, en_l = [], [], []
    for y in TARGETS:
        Ey = E[E.target == y]
        if not len(Ey):
            emean_l.append(np.full((G, N), np.nan))
            esd_l.append(np.full((G, N), np.nan))
            en_l.append(np.zeros((G, N)))
            continue
        ycode = pd.factorize(Ey.j.astype(str) + "|" + Ey.orgSName)[0]
        yo = np.argsort(ycode, kind="stable")
        ysum, yn = carry_state(Ey.mi.to_numpy()[yo], Ey.j.to_numpy()[yo], ycode[yo],
                               Ey.eps.to_numpy(float)[yo], G, N, CARRY_EPS, "mean")
        ysq, _ = carry_state(Ey.mi.to_numpy()[yo], Ey.j.to_numpy()[yo], ycode[yo],
                             Ey.eps.to_numpy(float)[yo], G, N, CARRY_EPS, "sq")
        with np.errstate(invalid="ignore", divide="ignore"):
            ymean = np.where(yn > 0, ysum / np.maximum(yn, 1), np.nan)
            yvar = np.where(yn > 1, (ysq - yn * ymean ** 2) / np.maximum(yn - 1, 1), np.nan)
            ysd = np.sqrt(np.where(yvar > 0, yvar, np.nan))
        emean_l.append(ymean)
        esd_l.append(ysd)
        en_l.append(yn)
    T = len(TARGETS)
    emean = np.stack([to_panel(a) for a in emean_l])                # [T, M, N], one layer per target year
    esd = np.stack([to_panel(a) for a in esd_l])
    en_p = np.stack([to_panel(a) for a in en_l])
    assert not np.array_equal(emean[0], emean[-1], equal_nan=True), "target layers are identical"
    lap(f"EPS estimates: {len(E)} broker-target-months; targets "
        + ", ".join(f"{y}: {int(np.isfinite(emean[i]).sum())} stock-months" for i, y in enumerate(TARGETS)))

    # active target = the fiscal year with the most brokers carrying a current estimate (ties -> nearer year)
    nfill = np.nan_to_num(en_p, nan=-1.0)
    act = np.argmax(nfill, axis=0)                                  # [M, N], 0 where nothing
    has = nfill.max(axis=0) > 0
    take = lambda a: np.take_along_axis(a, act[None], axis=0)[0]
    m_act, sd_act, n_act = take(emean), take(esd), take(en_p)
    m_act = np.where(has, m_act, np.nan)
    sd_act = np.where(has, sd_act, np.nan)
    n_act = np.where(has, n_act, np.nan)
    tgt = np.where(has, np.array(TARGETS, dtype=float)[act], np.nan)      # [M, N]
    print("active target: " + ", ".join(f"{y}: {int((tgt == y).sum())} stock-months" for y in TARGETS),
          flush=True)
    assert tgt.shape == (M, N) and m_act.shape == (M, N) and n_act.shape == (M, N)
    same = np.zeros((M, N), dtype=bool)
    same[1:] = (tgt[1:] == tgt[:-1]) & np.isfinite(m_act[1:]) & np.isfinite(m_act[:-1])
    with np.errstate(invalid="ignore", divide="ignore"):
        prev = np.full((M, N), np.nan)
        prev[1:] = m_act[:-1]
        dmean = np.where(same, m_act - prev, np.nan)
        ratio = np.where(same & (prev != 0), m_act / prev - 1.0, np.nan)
        disp = np.where(n_act >= 2, sd_act / m_act, np.nan)
    price_ok = np.isfinite(uclose) & (uclose >= PRICE_FLOOR)
    lag_close = np.full((M, N), np.nan)
    lag_close[1:] = uclose[:-1]
    with np.errstate(invalid="ignore", divide="ignore"):
        scaled = np.where(lag_close > 0, dmean / lag_close, np.nan)
    rev6 = np.full((M, N), np.nan)
    for j in range(7):
        shifted = np.full((M, N), np.nan)
        shifted[j:] = scaled[:M - j]
        rev6 = np.where(np.isfinite(rev6) & np.isfinite(shifted), rev6 + np.nan_to_num(shifted), np.nan)
        if j == 0:
            rev6 = np.where(np.isfinite(shifted), shifted, np.nan)

    # Accruals: upper half by the panel's accruals factor, oriented with exp21's Accruals if it is on disk
    accr = panel["values"][:, :, [str(f) for f in panel["factors"]].index("accruals")].astype(np.float64)
    upper = np.zeros((M, N), dtype=bool)
    accr_corr = np.nan
    p21 = data / "exp21_signals.npz"
    sign_accr = -1.0                                              # panel factors are oriented higher = better
    if p21.exists() and "Accruals" in np.load(p21, allow_pickle=True).files:
        ref = np.load(p21, allow_pickle=True)["Accruals"].astype(np.float64)
        cc = []
        for k in range(M):
            o = universe[k] & np.isfinite(accr[k]) & np.isfinite(ref[k])
            if o.sum() >= MIN_POOL:
                cc.append(rank_corr(accr[k, o], ref[k, o]))
        accr_corr = float(np.median(cc))
        sign_accr = 1.0 if accr_corr >= 0 else -1.0
    for k in range(M):
        o = universe[k] & np.isfinite(accr[k])
        if o.sum() >= MIN_POOL:
            med = np.median(sign_accr * accr[k, o])
            upper[k] = o & (sign_accr * accr[k] > med)
    lap(f"accruals orientation: panel accruals vs exp21 Accruals median rank corr {accr_corr:+.3f} "
        f"-> upper half of accruals = {'highest' if sign_accr > 0 else 'lowest'} panel accruals")

    # -- signals -------------------------------------------------------------------------------------------
    opscore = 6.0 - mean_irec
    d_opscore = np.full((M, N), np.nan)
    d_opscore[1:] = opscore[1:] - opscore[:-1]
    opscore_new = 6.0 - mean_irec_new
    d_opscore_new = np.full((M, N), np.nan)
    d_opscore_new[1:] = opscore_new[1:] - opscore_new[:-1]

    def change3(n: np.ndarray) -> np.ndarray:
        d = np.full((M, N), np.nan)
        d[3:] = n[3:] - n[:-3]
        return np.where(d < 0, 1.0, np.where(d > 0, 0.0, np.nan))

    size_ok = np.zeros((M, N), dtype=bool)
    for k in range(M):
        o = np.isfinite(cap[k]) & (cap[k] > 0)
        if o.sum() >= 200:
            size_ok[k] = o & (cap[k] <= np.quantile(cap[k, o], 0.40))   # bottom two quintiles of the market
    chn = np.where(price_ok & size_ok, change3(n_brok_p), np.nan)
    chn_an = np.where(price_ok & size_ok, change3(n_analyst_p), np.nan)
    chn_c3 = np.where(price_ok & size_ok, change3(n_brok_c3_p), np.nan)
    small = price_ok & size_ok & np.isfinite(n_brok_p) & np.isfinite(n_brok_c3_p)
    tie12 = float(np.mean(n_brok_p[small] == np.roll(n_brok_p, 3, axis=0)[small]))
    tie3 = float(np.mean(n_brok_c3_p[small] == np.roll(n_brok_c3_p, 3, axis=0)[small]))
    print(f"ChNAnalyst: small-cap price>=5 stock-months {int(small.sum())}; broker count unchanged over 3 "
          f"months: {tie12 * 100:.1f}% (12-month carry), {tie3 * 100:.1f}% (3-month carry); "
          f"non-tie stock-months: {int(np.isfinite(chn).sum())} / {int(np.isfinite(chn_c3).sum())}", flush=True)
    cons1 = int(((mean_irec > 3.0)).sum())
    cons0 = int(((mean_irec <= 1.5)).sum())
    print(f"ConsRecomm literal: {cons1} stock-months with mean ireccd > 3 and {cons0} with <= 1.5 "
          f"(covered stock-months {int(np.isfinite(mean_irec).sum())})", flush=True)

    raw = {
        "ChangeInRecommendation": d_opscore,
        "ChNAnalyst": chn,
        "AnalystRevision": ratio,
        "FEPS": np.where(price_ok, m_act, np.nan),
        "ForecastDispersion": disp,
        "REV6": rev6,
        "DownRecomm": np.where(np.isfinite(dmean), (dmean > 0).astype(float), np.nan),
        "UpRecomm": np.where(np.isfinite(dmean), (dmean < 0).astype(float), np.nan),
        "ChForecastAccrual": np.where(upper & np.isfinite(dmean) & (dmean != 0),
                                      (dmean > 0).astype(float), np.nan),
        "ChangeInRecommendation_new": d_opscore_new,
        "ChangeInRecommendation_nz": np.where(d_opscore != 0, d_opscore, np.nan),
        "ChNAnalyst_c3": chn_c3,
        "ChNAnalyst_an": chn_an,
        "AnalystRevision_pos": np.where((m_act > 0) & (prev > 0), ratio, np.nan),
        "ForecastDispersion_pos": np.where(m_act > 0, disp, np.nan),
        "MeanRecomm": -mean_irec,
    }
    sig = {k: (v * SIGN[k]).astype(np.float32) for k, v in raw.items()}
    np.savez_compressed(data / "exp25_signals.npz", months=months, mean_irec=mean_irec.astype(np.float32),
                        n_brokers=n_brok_p.astype(np.float32), n_analysts=n_analyst_p.astype(np.float32),
                        eps_mean=m_act.astype(np.float32), eps_sd=sd_act.astype(np.float32),
                        eps_n=n_act.astype(np.float32), eps_target=tgt.astype(np.float32), **sig)
    cov = {}
    for name in list(raw) :
        fin = np.isfinite(sig[name]) & universe
        cov[name] = (int(fin.sum()), int(np.median(fin.sum(axis=1)[fin.sum(axis=1) > 0]))
                     if fin.sum(axis=1).max() > 0 else 0)
        first = next((months[k] for k in range(M) if fin[k].sum() > 0), None)
        cov[name] += (first,)
    print("coverage (name-months in the pool, median names per month, first month): "
          + "; ".join(f"{k} {v[0]} / {v[1]} / {v[2]}" for k, v in cov.items()), flush=True)

    # -- evaluation ----------------------------------------------------------------------------------------
    order_names = FAMILY + CHECKS
    D, DEC = evaluate(sig, universe, ret, cap, months, order_names)
    D.to_csv(data / "exp25_monthly.csv", index=False)
    DEC.to_csv(data / "exp25_deciles.csv", index=False)
    DEG = D.attrs["degenerate"]
    DEG.to_csv(data / "exp25_degenerate.csv", index=False)
    deg = DEG[DEG.variant == "all_ew"].groupby("signal").agg(months=("month", "size"),
                                                            share=("share_at_breakpoint", "median"))
    print("months dropped from the breakpoint split (10th == 90th percentile), all_ew: "
          + "; ".join(f"{k} {int(r.months)} (median mass {r.share * 100:.0f}%)" for k, r in deg.iterrows())
          + f" | {int((deg.months == 0).sum()) if len(deg) else 0} signals with none", flush=True)
    out = []
    for (name, variant, split), g in D.groupby(["signal", "variant", "split"], sort=False):
        g = g.sort_values("month")
        for pname, a, b in PERIODS:
            w = g[(g.month >= a) & (g.month <= b)]
            if len(w) < 12:
                continue
            out.append({"signal": name, "variant": variant, "split": split, "period": pname, "months": len(w),
                        "first": w.month.iloc[0], "last": w.month.iloc[-1],
                        "n_med": float(w.n.median()), "n_top_med": float(w.n_top.median()),
                        "n_bot_med": float(w.n_bot.median()),
                        "ls_mean": w.ls.mean() * 100, "ls_t": nw_tstat(w.ls.to_numpy()),
                        "ls_pos": (w.ls > 0).mean() * 100,
                        "long_mean": w.long.mean() * 100, "short_mean": w.short.mean() * 100,
                        "bench_mean": w.bench.mean() * 100,
                        "ex_mean": w.long_excess.mean() * 100, "ex_t": nw_tstat(w.long_excess.to_numpy()),
                        "ex_pos": (w.long_excess > 0).mean() * 100})
    S = pd.DataFrame(out)
    S.to_csv(data / "exp25_summary.csv", index=False)
    pd.set_option("display.width", 250)
    cols = ["months", "first", "last", "n_med", "n_top_med", "n_bot_med", "ls_mean", "ls_t", "ls_pos",
            "long_mean", "short_mean", "ex_mean", "ex_t", "ex_pos"]

    zshare = {}
    for name in order_names:
        v = sig[name][np.isfinite(sig[name])]
        zshare[name] = float(np.mean(v == 0)) if len(v) else 0.0
    primary_of = {n: ("group" if n in BINARY else "break" if zshare[n] > ZERO_SHARE_FOR_BREAK else "count")
                  for n in order_names}
    S["primary"] = S.signal.map(primary_of)
    SP = S[S.split == S.primary]
    short = ["months", "n_med", "n_top_med", "n_bot_med", "ls_mean", "ls_t", "ls_pos", "long_mean",
             "short_mean", "ex_mean", "ex_t", "ex_pos"]
    for pname, _, _ in PERIODS:
        part = SP[(SP.period == pname) & (SP.variant == "all_ew")].set_index("signal").reindex(order_names).dropna(how="all")
        if not len(part):
            continue
        print(f"\n=== {pname} — all_ew, primary split: top - bottom %/mo, NW t; long-only excess ===")
        print(part[short].round(2).to_string())
    for variant in VARIANTS[1:]:
        part = SP[(SP.period == "full") & (SP.variant == variant)].set_index("signal").reindex(order_names).dropna(how="all")
        print(f"\n=== full — {variant}, primary split: LS (%, t) / long excess (%, t) ===")
        print(part[["months", "n_med", "ls_mean", "ls_t", "ex_mean", "ex_t"]].round(2).to_string())
    alt = S[(S.split != S.primary) & (S.split != "group") & (S.period == "full")
            & (S.variant == "all_ew")].set_index("signal")
    if len(alt):
        print("\n=== check: the other split (full, all_ew) ===")
        print(alt.reindex(order_names).dropna(how="all")[
            ["months", "n_top_med", "n_bot_med", "ls_mean", "ls_t", "ex_mean", "ex_t"]].round(2).to_string())
    print("\nprimary split per signal: "
          + ", ".join(f"{k} {v} (zeros {zshare[k] * 100:.0f}%)" for k, v in primary_of.items()))

    # -- batch BH over the counted family ------------------------------------------------------------------
    full = SP[(SP.period == "full") & (SP.variant == "all_ew")].set_index("signal")
    keep, dropped = [], {}
    for s in FAMILY:
        if s not in full.index:
            dropped[s] = "no evaluated month"
        elif s in THIN:
            dropped[s] = f"{THIN[s]}; {int(full.loc[s].months)} months, first {full.loc[s]['first']}"
        else:
            pre = int(SP[(SP.signal == s) & (SP.variant == "all_ew")
                         & (SP.period.isin(["2006-2012", "2013-2020"]))].months.sum())
            if full.loc[s].months < MIN_MONTHS_BH:
                dropped[s] = f"only {int(full.loc[s].months)} months"
            elif pre < MIN_MONTHS_PRE2021:
                dropped[s] = f"{int(full.loc[s].months)} months but only {pre} before 2021"
            else:
                keep.append(s)
    if keep:
        sub = full.reindex(keep)
        q = false_discovery_control(2 * norm.sf(np.abs(sub.ls_t.to_numpy())))
        bh = pd.DataFrame({"months": sub.months, "n_med": sub.n_med, "ls": sub.ls_mean, "ls_t": sub.ls_t,
                           "bh_q_ls": q})
    else:
        bh = pd.DataFrame(columns=["months", "n_med", "ls", "ls_t", "bh_q_ls"])
    bh.index.name = "signal"
    bh.to_csv(data / "exp25_bh_ls.csv")
    print(f"\n=== full all_ew LS BH q ({len(keep)} counted OSAP signals) ===")
    print(bh.round(4).to_string() if len(bh) else "(none: no signal satisfies the sample rule)")
    print("not counted in the BH family: " + "; ".join(f"{k} ({v})" for k, v in dropped.items()))
    for s in keep:
        print(f"  {s}: LS t {full.loc[s].ls_t:.3f} (two-sided p = {2 * norm.sf(abs(full.loc[s].ls_t)):.4f})")

    print("\n=== decile average next-month return (%), all_ew, full period ===")
    for name in order_names:
        g = DEC[DEC.signal == name].groupby("decile")["ret"].mean() * 100
        if len(g) == 10:
            print(f"{name:<24} " + " ".join(f"{g[d]:6.2f}" for d in range(1, 11)) + f"   D10-D1 {g[10]-g[1]:6.2f}")
    print("\nwrote data/exp25_{signals.npz,monthly,deciles,summary,bh_ls}.csv")
    lap("done")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
