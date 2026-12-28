"""Experiment 24 (2026-12-28): the "hard exclusion" left open by exp22 — never buy the names with the
highest monthly turnover — tested inside the production long-only top-100 portfolio.

exp22 found that the zero-trade / turnover signals of the OSAP trading cluster were mirror images of the
turnover factor we already hold (turn_20: +2.27, t 9.28; turn_vol_20: +2.73, t 11.91), so the question
left open was operational rather than alpha: does a hard rule "never buy the top 10% of the market by
monthly turnover" help the top-100 portfolio, which already leans to low turnover?

Portfolio (the replication used by exp5 / exp12): family-equal composite of the 27 processed panel
factors, top 100 by composite, equal weight, monthly, return = mean ret_1m_oo of the holdings, benchmark =
equal-weight universe, cost = 0.10% per unit of turnover (share of names replaced).

Monthly turnover of month t = vol_sum / total shares outstanding (data3/monthly_trading.csv,
data4/share_capital.csv, latest change_date <= month-end), i.e. the same construction as exp22. The
signal is formed at the month-end of t and earns the return of month t+1.

Rules (threshold on the monthly turnover of month t):
  ex10_pool   top 10% of the universe pool (the main rule)
  ex05_pool / ex20_pool   same with 5% / 20%
  ex10_mkt    top 10% of every listed stock with a finite turnover (the OSAP-style whole-market cut)
  ex10_turn20 the same rule on the panel's own turn_20 instead (robustness: is the result about the
              measure or about the rule?); turn_20 in the panel is signed so that a higher value means
              LOWER turnover, so the sign is flipped back to "higher = more turnover" here
  low10_pool  diagnostic, not an OSAP rule: exclude the LOWEST-turnover 10% instead, to see whether the
              low-turnover tilt of the composite is load-bearing
Each rule is run two ways:
  refill   drop the flagged holdings and refill from the next-ranked unflagged names (always 100 names)
  drop     drop the flagged holdings, equal weight over the rest

Reported: months, average number of holdings flagged, the flagged names' own next-month excess, and for
each rule vs baseline the excess, the paired difference and its NW t, turnover, cost-adjusted difference,
MDD, average number of names. Periods: full, 2013-01+, 2017-04+ (all 27 factors finite), 2021-01+.

Usage: python exp24_exclusion.py [data_dir]
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
TOP_N = 100
COST_PER_TURNOVER = 0.0010
MIN_POOL = 200
MIN_SHARE = 30
PERIODS = (("full", "2006-01", "2026-12"), ("2013-01+", "2013-01", "2026-12"),
           ("2017-04+", "2017-04", "2026-12"), ("2021-01+", "2021-01", "2026-12"))
RULES = (("ex05_pool", "pool", 0.05, "monthly", "high"), ("ex10_pool", "pool", 0.10, "monthly", "high"),
         ("ex20_pool", "pool", 0.20, "monthly", "high"), ("ex10_mkt", "market", 0.10, "monthly", "high"),
         ("ex10_turn20", "pool", 0.10, "turn20", "high"),
         # diagnostic, not an OSAP rule: what if the lowest-turnover names are excluded instead?
         ("low10_pool", "pool", 0.10, "monthly", "low"))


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


def mdd(monthly: np.ndarray) -> float:
    eq = np.cumprod(1 + monthly)
    return float((eq / np.maximum.accumulate(eq) - 1).min())


def composite(values_row: np.ndarray, family_of: np.ndarray, factor_w: np.ndarray, fam_w: dict) -> np.ndarray:
    """Family-equal composite with per-factor and per-family weights; values_row [N, F] (exp5 / exp12)."""
    n = values_row.shape[0]
    families = np.unique(family_of)
    scores, weights = [], []
    for fam in families:
        cols = np.flatnonzero((family_of == fam) & (factor_w > 0))
        if len(cols) == 0:
            continue
        block = values_row[:, cols]
        w = factor_w[cols]
        fin = np.isfinite(block)
        den = (fin * w).sum(axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            s = np.where(den > 0, np.nansum(block * w, axis=1) / den, np.nan)
        scores.append(s)
        weights.append(fam_w.get(str(fam), 1.0))
    if not scores:
        return np.full(n, np.nan)
    stack = np.vstack(scores)
    weights = np.array(weights, float)
    present = np.isfinite(stack).sum(axis=0)
    wsum = (np.isfinite(stack) * weights[:, None]).sum(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        out = np.where(wsum > 0, np.nansum(stack * weights[:, None], axis=0) / wsum, np.nan)
    return np.where(present >= min(4, len(scores)), out, np.nan)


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


def share_flag(x: np.ndarray, ok: np.ndarray, share: float, side: str = "high") -> np.ndarray:
    """True for the names of `ok` that sit in the top (or bottom) `share` of the distribution of x."""
    flag = np.zeros(len(x), dtype=bool)
    idx = np.flatnonzero(ok & np.isfinite(x))
    if len(idx) < 50:
        return flag
    k = max(1, int(round(len(idx) * share)))
    order = idx[np.argsort(x[idx], kind="stable")]
    flag[order[-k:] if side == "high" else order[:k]] = True
    return flag


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "data"
    panel = np.load(data_dir / "panel.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    symbols = np.array([str(s) for s in panel["symbols"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    month_dates = [s[:10] for s in sessions[rows]]
    values, universe = panel["values"], panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    factors = [str(f) for f in panel["factors"]]
    families = np.array([str(f) for f in panel["families"]])
    ones = np.ones(len(factors))
    M, N = universe.shape

    # -- monthly turnover of the signal month ----------------------------------------------------------------
    tr = pd.read_csv(HERE / "data3" / "monthly_trading.csv", usecols=["month", "symbol", "vol_sum"],
                     dtype={"symbol": str})
    tr["m"] = tr.month.str[:7]
    tmonths = np.array(sorted(tr.m.unique()))
    tpos = {m: i for i, m in enumerate(tmonths)}
    spos = {s: j for j, s in enumerate(symbols)}
    ti = tr.m.map(tpos).to_numpy()
    sj = tr.symbol.map(spos).to_numpy()
    if np.isnan(sj).any():
        raise SystemExit(f"{int(np.isnan(sj).sum())} trading rows have symbols outside the panel")
    vol = np.full((len(tmonths), N), np.nan)
    vol[ti, sj] = tr.vol_sum.to_numpy(float)
    off = tpos[months[0]]
    if not np.array_equal(tmonths[off:off + M], months):
        raise SystemExit("monthly_trading months do not line up with the panel months")
    sc = pd.read_csv(HERE / "data4" / "share_capital.csv", dtype={"symbol": str})
    shares = build_shares(sc, symbols, [str(pd.Period(m, freq="M").end_time.date()) for m in tmonths])
    with np.errstate(invalid="ignore", divide="ignore"):
        to_all = np.where(shares > 0, vol / shares, np.nan)
    to = to_all[off:off + M]                                   # [M, N], month t turnover
    listed_mkt = np.isfinite(to)                               # whole-market cut needs only a finite turnover
    turn20 = values[:, :, factors.index("turn_20")].astype(np.float64)
    cc = []
    for h in range(M):
        o = universe[h] & np.isfinite(to[h]) & np.isfinite(turn20[h])
        if o.sum() >= MIN_POOL:
            cc.append(pd.Series(to[h, o]).rank().corr(pd.Series(turn20[h, o]).rank()))
    turn20_sign = 1.0 if float(np.median(cc)) >= 0 else -1.0
    print(f"panel turn_20 vs monthly turnover: median monthly rank corr {np.median(cc):+.3f} "
          f"-> highest turnover = {'highest' if turn20_sign > 0 else 'lowest'} processed turn_20", flush=True)
    print(f"monthly turnover: {np.isfinite(to[universe]).mean() * 100:.1f}% of universe name-months finite; "
          f"median {np.nanmedian(to[universe]) * 100:.2f}%/month, "
          f"p90 {np.nanquantile(to[universe], 0.90) * 100:.2f}%/month", flush=True)

    out: dict[str, list[dict]] = {"baseline": []}
    for name, *_ in RULES:
        out[(name, "refill")] = []
        out[(name, "drop")] = []
    prev_hold: dict[str, set] = {k: set() for k in out}
    hit_records = []

    for h in range(M):
        ok = universe[h] & np.isfinite(ret[h])
        if ok.sum() < MIN_POOL:
            continue
        comp = composite(values[h], families, ones, {})
        okc = ok & np.isfinite(comp)
        if okc.sum() < MIN_POOL:
            continue
        r = ret[h]
        bench = r[ok].mean()
        idx = np.flatnonzero(okc)
        order = idx[np.argsort(-comp[idx], kind="stable")]
        top = order[:TOP_N]

        def record(name, names):
            if len(names) < 20:
                return
            hold = set(int(x) for x in names)
            turnover = 1.0 if not prev_hold[name] else 1.0 - len(hold & prev_hold[name]) / len(hold)
            prev_hold[name] = hold
            rr = r[names].mean()
            out[name].append({"month": months[h], "ret": rr, "bench": bench, "excess": rr - bench,
                              "turnover": turnover, "n": len(names)})

        record("baseline", top)
        for name, cut, share, measure, side in RULES:
            if measure == "monthly":
                x = to[h]
            else:
                x = turn20[h] * turn20_sign
            if measure == "monthly" and cut == "market":
                flag = share_flag(x, listed_mkt[h], share, side) & okc
            else:
                flag = share_flag(x, okc, share, side) & okc
            flagged = top[flag[top]]
            kept = top[~flag[top]]
            if len(kept) < 20:
                continue
            need = TOP_N - len(kept)
            fill = list(int(v) for v in kept)
            if need > 0:
                pool = order[TOP_N:]
                pool = pool[~flag[pool]]
                fill += [int(v) for v in pool[:need]]
            record((name, "refill"), np.array(fill))
            record((name, "drop"), kept)
            hit_records.append({"month": months[h], "rule": name, "n_flag": int(len(flagged)), "n_top": len(top),
                                "flag_excess": r[flagged].mean() - bench if len(flagged) else np.nan,
                                "rest_excess": r[kept].mean() - bench,
                                "refill_excess": r[np.array(fill)].mean() - bench,
                                "flag_ret": r[flagged].mean() if len(flagged) else np.nan,
                                "flag_minus_rest": (r[flagged].mean() - r[kept].mean()
                                                    if len(flagged) else np.nan)})

    H = pd.DataFrame(hit_records)
    H.to_csv(data_dir / "exp24_exclusion_hits.csv", index=False)
    base = pd.DataFrame(out["baseline"]).set_index("month")
    print(f"\nbaseline: months={len(base)} ret {base.ret.mean() * 100:.2f}% bench {base.bench.mean() * 100:.2f}% "
          f"excess {base.excess.mean() * 100:.2f}% (t {nw_tstat(base.excess.to_numpy()):.2f}) "
          f"turnover {base.turnover.mean() * 100:.1f}% mdd {mdd(base.ret.to_numpy()) * 100:.1f}%")

    print("\n=== flagged holdings inside the top-100 ===")
    for name, *_ in RULES:
        d = H[H.rule == name]
        if not len(d):
            continue
        has = d[d.n_flag > 0]
        print(f"{name:<12} months={len(d)} avg flagged={d.n_flag.mean():.1f}/100, months with >=1 flag "
              f"{(d.n_flag > 0).mean() * 100:.0f}%, max {int(d.n_flag.max())}; flagged next-month excess "
              f"{d.flag_excess.mean() * 100:+.2f}% (t {nw_tstat(d.flag_excess.dropna().to_numpy()):+.2f}), "
              f"kept {d.rest_excess.mean() * 100:+.2f}%, refilled {d.refill_excess.mean() * 100:+.2f}%")
        print(f"{'':<12} in the {len(has)} months with a flag: flagged - kept = "
              f"{has.flag_minus_rest.mean() * 100:+.2f}%/mo (paired NW t "
              f"{nw_tstat(has.flag_minus_rest.to_numpy()):+.2f})")

    rows_out = []
    for name, *_ in RULES:
        for mode in ("refill", "drop"):
            d = pd.DataFrame(out[(name, mode)]).set_index("month")
            for pname, a, b in PERIODS:
                dd = d[(d.index >= a) & (d.index <= b)]
                if len(dd) < 12:
                    continue
                bb = base.loc[dd.index]
                df = dd.excess - bb.excess
                cost = (dd.turnover - bb.turnover).mean() * COST_PER_TURNOVER
                rows_out.append({"rule": name, "mode": mode, "period": pname, "months": len(dd),
                                 "ret": dd.ret.mean() * 100, "excess": dd.excess.mean() * 100,
                                 "excess_t": nw_tstat(dd.excess.to_numpy()),
                                 "diff_vs_base": df.mean() * 100, "diff_t": nw_tstat(df.to_numpy()),
                                 "diff_cost": (df.mean() - cost) * 100, "cost": cost * 100,
                                 "turnover": dd.turnover.mean() * 100, "mdd": mdd(dd.ret.to_numpy()) * 100,
                                 "n": dd.n.mean()})
    S = pd.DataFrame(rows_out)
    S.to_csv(data_dir / "exp24_exclusion_summary.csv", index=False)
    pd.set_option("display.width", 260)
    for pname, _, _ in PERIODS:
        w = S[S.period == pname].sort_values(["rule", "mode"])
        if not len(w):
            continue
        print(f"\n=== {pname}: rules vs baseline (excess %, diff %, paired NW t, diff after cost %) ===")
        print(w[["rule", "mode", "months", "ret", "excess", "excess_t", "diff_vs_base", "diff_t", "diff_cost",
                 "turnover", "mdd", "n"]].round(2).to_string(index=False))
    print("\nwrote data/exp24_exclusion_{hits,summary}.csv")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
