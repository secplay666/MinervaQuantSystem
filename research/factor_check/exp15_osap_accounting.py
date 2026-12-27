"""Experiment 15 (2026-12-27): OSAP second batch — accounting cluster 1 (investment / expansion / accruals),
8 signals from Chen & Zimmermann's Open Source Asset Pricing library (SignalDoc 2026.10, predictors under
github.com/OpenSourceAP/CrossSection).

Signals (direction applied so higher = better, per SignalDoc Sign):
  AssetGrowth       Cooper, Gulen & Schill (2008): (at - at_lag) / at_lag; sign -1
  NOA               Hirshleifer et al. (2004): (OA - OL) / at_lag, OA = at - che, OL = at - dltt - mib - ceq;
                    sign -1
  dNoa              Hirshleifer et al. (2004): (NOA_unscaled - lag) / at_lag, NOA_unscaled = ceq + mib + dltt +
                    dlc + pstk - che; sign -1
  ChAssetTurnover   Soliman (2008): ATO = sale / avg(NOA_unscaled); negative ATO -> NaN; ATO - ATO_lag; sign +1
  DelCOA            Richardson et al. (2005): [(act - che) - lag] / (0.5 * (at + at_lag)); sign -1
  DelFINL           Richardson et al. (2005): [(dltt + dlc + pstk) - lag] / (0.5 * (at + at_lag)); sign -1
  DelEqu            Richardson et al. (2005): (ceq - ceq_lag) / (0.5 * (at + at_lag)); sign -1
  TotalAccruals     Richardson et al. (2005): [dWC + dNCO + dFIN] / at_lag with WC = (act - che) - (lct - dlc),
                    NCO = (at - act) - (lt - dlc - dltt), FIN = -(dltt + dlc + pstk); sign -1
Robustness variants (not OSAP signals):
  ChAssetTurnover_TA  ATO = sale / avg(at) instead of avg(NOA)
  TotalAccruals_CF    [ni - (oancf + ivncf + fincf)] / at_lag (OSAP's post-1989 branch minus the equity
                      financing term sstk - prstkc - dv, which we have no fields for)

Data: annual reports (report_type 年报) of general-industry companies (company_type G; banks / securities /
insurers have no G rows) from data4/fin_{balance,income,cashflow}_fy.csv (server read-only export).
Point-in-time (ADR-004 / fundamentals/pit.py): version 1 usable from notice_date, version k >= 2 from
max(notice_date, update_date); at each month-end the latest FY report whose availability date <= the
session date is used, and its lag is the report of the same month one year earlier.

Field mapping (Compustat -> our canonical fields; zero balances are NULL in our data and treated as 0 for
dltt, dlc, mib, pstk, as OSAP does):
  at total_assets | che cash | dltt long_loans + bonds_payable | dlc short_loans | mib minority_equity |
  ceq parent_equity - other equity instruments (pit._book) | pstk preferred_shares | act current_assets |
  lct current_liabilities | lt total_liabilities | sale revenue | ni net_profit | oancf/ivncf/fincf
  operating/investing/financing_cash_flow | dc, ivao, ivst = 0 (no fields) | sstk, prstkc, dv = missing.

Evaluation: same as exp14 (universe pool, ret_1m_oo, decile LS all_ew + 3 variants, NW t 3 lags, periods
full 2018-01..2026-12, 2018-2020, 2021-2023 (IS), 2024-2026 (OOS)).

Usage: python exp15_osap_accounting.py [data_dir] [data4_dir]
"""
from __future__ import annotations

import math
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

MIN_POOL = 200
VARIANTS = ("all_ew", "all_vw", "ex20_ew", "large_ew")
PERIODS = (("full", "2018-01", "2026-12"), ("2018-2020", "2018-01", "2020-12"),
           ("2021-2023", "2021-01", "2023-12"), ("2024-2026", "2024-01", "2026-12"))
DECILES = 10
SIGNS = {"AssetGrowth": -1, "NOA": -1, "dNoa": -1, "ChAssetTurnover": 1, "DelCOA": -1, "DelFINL": -1,
         "DelEqu": -1, "TotalAccruals": -1, "ChAssetTurnover_TA": 1, "TotalAccruals_CF": -1}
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


def f0(x) -> float:
    return 0.0 if x is None or not math.isfinite(x) else float(x)


def prev_year(d: str) -> str:
    return f"{int(d[:4]) - 1}{d[4:]}"


def derive_balance(r: dict) -> dict:
    """Compustat-style annual balance-sheet quantities from one statement row."""
    at, lt, pe = r["total_assets"], r["total_liabilities"], r["parent_equity"]
    cash, act, lct = r["cash"], r["current_assets"], r["current_liabilities"]
    mib, dlc, pstk = f0(r["minority_equity"]), f0(r["short_loans"]), f0(r["preferred_shares"])
    dltt = f0(r["long_loans"]) + f0(r["bonds_payable"])
    oei = r["other_equity_instruments"]
    other = oei if math.isfinite(oei) else f0(r["preferred_shares"]) + f0(r["perpetual_bonds"])
    ceq = pe - other
    finl = dltt + dlc + pstk
    return dict(
        at=at, lt=lt, ceq=ceq, cash=cash, act=act, lct=lct,
        noa_h=dltt + mib + ceq - cash,                 # Hirshleifer NOA numerator (no dlc / pstk)
        noau=ceq + mib + pstk + dlc + dltt - cash,     # Soliman unscaled NOA (dNoa's tempNOA)
        finl=finl, coa=act - cash,
        wc=(act - cash) - (lct - dlc),
        nc=(at - act) - (lt - dlc - dltt),
        fi=-finl,
    )


def signals_at(st: dict) -> dict:
    """Signals from the state {balance: {date: derived}, income: {date: {sale, ni}}, cashflow: {date: {...}}}
    at one month-end. Direction applied."""
    sb, si, sc = st["balance"], st["income"], st["cashflow"]
    out = {k: NAN for k in SIGNS}
    if not sb:
        return out
    cur = max(sb)
    lag = prev_year(cur)
    lag2 = prev_year(lag)
    c = sb[cur]
    l = sb.get(lag)
    l2 = sb.get(lag2)
    sale_c = si.get(cur, {}).get("sale", NAN)
    ni_c = si.get(cur, {}).get("ni", NAN)
    sale_l = si.get(lag, {}).get("sale", NAN)

    def ratio(num, den):
        return num / den if math.isfinite(num) and math.isfinite(den) and den != 0 else NAN

    if l is not None and math.isfinite(c["at"]) and math.isfinite(l["at"]) and l["at"] != 0:
        out["AssetGrowth"] = (c["at"] - l["at"]) / l["at"]
        out["NOA"] = ratio(c["noa_h"], l["at"])
        out["dNoa"] = ratio(c["noau"] - l["noau"], l["at"])
        av = 0.5 * (c["at"] + l["at"])
        out["DelCOA"] = ratio(c["coa"] - l["coa"], av)
        out["DelFINL"] = ratio(c["finl"] - l["finl"], av)
        out["DelEqu"] = ratio(c["ceq"] - l["ceq"], av)
        out["TotalAccruals"] = ratio((c["wc"] - l["wc"]) + (c["nc"] - l["nc"]) + (c["fi"] - l["fi"]), l["at"])
        cf = sc.get(cur, {})
        if all(math.isfinite(v) for v in (ni_c, cf.get("ocf", NAN), cf.get("icf", NAN), cf.get("fcf", NAN))):
            out["TotalAccruals_CF"] = (ni_c - (cf["ocf"] + cf["icf"] + cf["fcf"])) / l["at"]
    if l is not None and l2 is not None and math.isfinite(sale_c) and math.isfinite(sale_l):
        d_now = 0.5 * (c["noau"] + l["noau"])
        d_lag = 0.5 * (l["noau"] + l2["noau"])
        ato, ato_l = ratio(sale_c, d_now), ratio(sale_l, d_lag)
        if math.isfinite(ato) and ato < 0:
            ato = NAN
        if math.isfinite(ato_l) and ato_l < 0:
            ato_l = NAN
        out["ChAssetTurnover"] = ato - ato_l if math.isfinite(ato) and math.isfinite(ato_l) else NAN
        d_now = 0.5 * (c["at"] + l["at"])
        d_lag = 0.5 * (l["at"] + l2["at"])
        ato, ato_l = ratio(sale_c, d_now), ratio(sale_l, d_lag)
        if math.isfinite(ato) and ato < 0:
            ato = NAN
        if math.isfinite(ato_l) and ato_l < 0:
            ato_l = NAN
        out["ChAssetTurnover_TA"] = ato - ato_l if math.isfinite(ato) and math.isfinite(ato_l) else NAN
    return {k: v * SIGNS[k] for k, v in out.items()}


def load_events(data4_dir: Path) -> dict[str, list[tuple]]:
    """Per-symbol availability-ordered events: (avail, version, statement, report_date, payload)."""
    events: dict[str, list[tuple]] = {}

    def add(df: pd.DataFrame, stmt: str, payload):
        for rec in df.to_dict("records"):
            events.setdefault(rec["symbol"], []).append(
                (rec["avail"], int(rec["version"]), stmt, rec["report_date"], payload(rec)))

    b = pd.read_csv(data4_dir / "fin_balance_fy.csv", dtype={"symbol": str})
    i = pd.read_csv(data4_dir / "fin_income_fy.csv", dtype={"symbol": str})
    c = pd.read_csv(data4_dir / "fin_cashflow_fy.csv", dtype={"symbol": str})
    for df in (b, i, c):
        df.drop(df[df.company_type != "G"].index, inplace=True)
        notice = pd.to_datetime(df["notice_date"])
        update = pd.to_datetime(df["update_date"])
        later = df["version"] >= 2
        df["avail"] = notice.where(~later, np.maximum(notice, update.fillna(notice))).dt.strftime("%Y-%m-%d")
    add(b, "balance", derive_balance)
    add(i, "income", lambda r: {"sale": float(r["revenue"]), "ni": float(r["net_profit"])})
    add(c, "cashflow", lambda r: {"ocf": float(r["operating_cash_flow"]), "icf": float(r["investing_cash_flow"]),
                                  "fcf": float(r["financing_cash_flow"])})
    for ev in events.values():
        ev.sort(key=lambda e: (e[0], e[1]))
    return events


def build_signals(events: dict[str, list[tuple]], symbols: np.ndarray, month_dates: list[str]) -> dict[str, np.ndarray]:
    M, N = len(month_dates), len(symbols)
    out = {k: np.full((M, N), np.nan, dtype=np.float32) for k in SIGNS}
    for j, sym in enumerate(symbols):
        ev = events.get(str(sym))
        if not ev:
            continue
        st = {"balance": {}, "income": {}, "cashflow": {}}
        ptr, last = 0, None
        for k in range(M):
            changed = False
            while ptr < len(ev) and ev[ptr][0] <= month_dates[k]:
                _, _, stmt, rdate, payload = ev[ptr]
                st[stmt][rdate] = payload
                ptr += 1
                changed = True
            if changed:
                last = signals_at(st)
            if last is not None:
                for name, v in last.items():
                    out[name][k, j] = v
    return out


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "data"
    data4_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent / "data4"
    panel = np.load(data_dir / "panel.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    symbols = np.array([str(s) for s in panel["symbols"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    month_dates = [s[:10] for s in sessions[rows]]
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    M, N = len(rows), len(symbols)

    events = load_events(data4_dir)
    print(f"events: {sum(len(v) for v in events.values())} rows, {len(events)} symbols", flush=True)
    signals = build_signals(events, symbols, month_dates)
    np.savez_compressed(data_dir / "exp15_signals.npz", **{k: v for k, v in signals.items()}, months=months)

    print("\nsignal coverage (first month with >= 200 names in the universe):", flush=True)
    for name, s in signals.items():
        cov = (np.isfinite(s) & universe & np.isfinite(ret)).sum(axis=1)
        ok_m = cov >= 200
        print(f"  {name:<22} {months[int(np.flatnonzero(ok_m)[0])]}  months with >=200: {int(ok_m.sum())}", flush=True)

    # -- evaluation (same as exp14) --------------------------------------------------------------------------
    recs, dec_rows = [], []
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
            v, r, c = s[k, idx].astype(np.float64), ret[k, idx], capk[idx]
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
    D.to_csv(data_dir / "exp15_monthly.csv", index=False)
    DEC = pd.DataFrame(dec_rows)
    DEC.to_csv(data_dir / "exp15_deciles.csv", index=False)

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
    S.to_csv(data_dir / "exp15_summary.csv", index=False)

    pd.set_option("display.width", 250)
    order = list(SIGNS)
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
    print("\nwrote exp15_monthly.csv, exp15_summary.csv, exp15_deciles.csv, exp15_signals.npz")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
