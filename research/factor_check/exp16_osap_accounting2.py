"""Experiment 16 (2026-12-27): OSAP third batch — accounting cluster 2 (external financing / quality /
valuation / distress), 10 signals from Chen & Zimmermann's Open Source Asset Pricing library
(SignalDoc 2026.10, predictors under github.com/OpenSourceAP/CrossSection).

Signals (direction applied so higher = better, per SignalDoc Sign):
  PS                    Piotroski (2000) F-score; sign +1; only highest BM quintile (market-wide), ceq > 0
  OScore                Ohlson O-score, Dichev (1998) binary: 1 if top decile of O-score, 0 if deciles
                        1-7, NaN if 8-9; sign -1; exclude price < 5 and utilities / transport / real
                        estate / services / computer / media / telecom (SW L1 proxy for OSAP's
                        SIC 4000-4999 and >5999 filter)
  EntMult               Loughran & Wellman (2011): (mve + dltt + dlc + dc - che) / oibdp; sign -1;
                        NaN if ceq < 0 or oibdp < 0
  CBOperProf            Ball et al. (2016): cash-based operating profitability / at; sign +1
  OPLeverage            Novy-Marx (2011): (xsga + cogs) / at; sign +1
  NetDebtFinance        Bradshaw, Richardson & Sloan (2006): net debt financing / avg at; sign -1;
                        NaN if |ratio| > 1
  ShareIss1Y            Pontiff & Woodgate (2008): growth in split-adjusted shares t-18 -> t-6; sign -1
  CompositeDebtIssuance Lyandres, Sun & Zhang (2008): log(dltt + dlc) - log(dltt + dlc 5 years earlier);
                        sign -1
  XFIN                  Bradshaw, Richardson & Sloan (2006): net external financing / at; sign -1
  RD                    Chan, Lakonishok & Sougiannis (2001): R&D / market cap; sign +1

Data: annual reports (report_type 年报) of general-industry companies (company_type G) from
data4/fin_{balance,income,cashflow}_fy.csv, data4/fin_income_fy2.csv (income statement extras),
data4/share_capital.csv, data4/dividends.csv (server read-only exports, streamed over ssh).
Point-in-time (ADR-004 / fundamentals/pit.py): version 1 usable from notice_date, version k >= 2 from
max(notice_date, update_date); share_capital rows as of their change_date; dividends as of ex_date.
Market value: mve = uclose_m (data3/daily_close.npz) * total_shares (share_capital as of month-end).

Field mapping (Compustat -> ours; zero balances are NULL in our data and treated as 0):
  at total_assets | lt total_liabilities | act current_assets | lct current_liabilities | che cash |
  dltt long_loans + bonds_payable | dlc short_loans | ceq parent_equity - other equity instruments |
  rect accounts_receivable | invt inventory | sale revenue | cogs operate_cost |
  xsga sale_expense + manage_expense | xrd research_expense | ib net_profit | oancf operating_cash_flow |
  fincf financing_cash_flow | dep depreciation | amort amortization |
  oibdp operate_profit + finance_expense + dep + amort | tempebit total_profit + finance_expense |
  xpp, drc, drlt, ap, xacc, dc = 0 (no fields) | shrout share_capital.total_shares |
  mve_permco uclose_m * total_shares | sic SW L1 (proxy) | prc uclose_m.

Evaluation: same as exp14/exp15 (universe pool, ret_1m_oo, decile LS all_ew + 3 variants, NW t 3 lags,
periods full 2018-01..2026-12, 2018-2020, 2021-2023 (IS), 2024-2026 (OOS)). OScore is binary
(0 / -1): evaluated as the good group minus the bad group (no decile split — the generic decile
split would cut the good group by symbol order).

Usage: python exp16_osap_accounting2.py [data_dir] [data4_dir] [data3_dir]
"""
from __future__ import annotations

import math
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import false_discovery_control, norm

MIN_POOL = 200
VARIANTS = ("all_ew", "all_vw", "ex20_ew", "large_ew")
PERIODS = (("full", "2018-01", "2026-12"), ("2018-2020", "2018-01", "2020-12"),
           ("2021-2023", "2021-01", "2023-12"), ("2024-2026", "2024-01", "2026-12"))
DECILES = 10
SIGNS = {"PS": 1, "OScore": -1, "EntMult": -1, "CBOperProf": 1, "OPLeverage": 1, "NetDebtFinance": -1,
         "ShareIss1Y": -1, "CompositeDebtIssuance": -1, "XFIN": -1, "RD": 1}
RAW = ("PS", "OScore", "EntMult", "CBOperProf", "OPLeverage", "NetDebtFinance", "ShareIss1Y",
       "CompositeDebtIssuance", "XFIN", "RD")
# SW level-1 industries approximating OSAP's SIC filter (SIC 4000-4999 and >5999):
# utilities, transport, real estate, social services, conglomerates, computers, media, telecom, environment
OSCORE_EXCL_L1 = {"410000", "420000", "430000", "460000", "510000", "710000", "720000", "730000", "760000"}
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


def div(a, b) -> float:
    return a / b if math.isfinite(a) and math.isfinite(b) and b != 0 else NAN


def derive_balance(r: dict) -> dict:
    """Compustat-style annual balance-sheet quantities from one statement row."""
    at, lt, pe = r["total_assets"], r["total_liabilities"], r["parent_equity"]
    cash, act, lct = r["cash"], r["current_assets"], r["current_liabilities"]
    dlc = f0(r["short_loans"])
    dltt = f0(r["long_loans"]) + f0(r["bonds_payable"])
    oei = r["other_equity_instruments"]
    other = oei if math.isfinite(oei) else f0(r["preferred_shares"]) + f0(r["perpetual_bonds"])
    ceq = pe - other
    return dict(at=at, lt=lt, ceq=ceq, cash=cash, act=act, lct=lct, dltt=dltt, dlc=dlc,
                ar=f0(r["accounts_receivable"]), inv=f0(r["inventory"]))


def raw_signals(st: dict, mve: float, shr_cur: float, shr_l12: float, shr_l6: float, shr_l18: float,
                cfac_ratio: float) -> dict:
    """Raw (unsigned) signals at one month-end from the statement state + market data."""
    out = {k: NAN for k in RAW}
    out["BM"] = NAN
    sb, si, sc = st["balance"], st["income"], st["cashflow"]

    # ShareIss1Y: split-adjusted share growth between t-18 and t-6 months (no statements needed)
    if (math.isfinite(shr_l6) and math.isfinite(shr_l18) and shr_l18 > 0
            and math.isfinite(cfac_ratio) and cfac_ratio > 0):
        out["ShareIss1Y"] = shr_l6 / (shr_l18 * cfac_ratio) - 1.0
    if not sb:
        return out

    cur = max(sb)
    lag = prev_year(cur)
    lag5 = prev_year(prev_year(prev_year(prev_year(prev_year(cur)))))
    c = sb[cur]
    l = sb.get(lag)
    l5 = sb.get(lag5)
    ic = si.get(cur, {})
    il = si.get(lag, {}) if l is not None else {}
    fc = sc.get(cur, {})

    at_c, lt_c, ceq_c, cash_c = c["at"], c["lt"], c["ceq"], c["cash"]
    act_c, lct_c, dltt_c, dlc_c = c["act"], c["lct"], c["dltt"], c["dlc"]
    sale_c, ni_c, cogs_c = ic.get("sale", NAN), ic.get("ni", NAN), ic.get("cogs", NAN)
    op_c, tp_c = ic.get("op", NAN), ic.get("tp", NAN)
    xsga_c = f0(ic.get("sale_exp", NAN)) + f0(ic.get("mgmt", NAN))
    xrd_c = ic.get("rd", NAN)
    fin_c = f0(ic.get("fin", NAN))
    tempebit_c = tp_c + fin_c if math.isfinite(tp_c) else NAN
    ocf_c = fc.get("ocf", NAN)
    dep_c, amort_c = f0(fc.get("dep", NAN)), f0(fc.get("amort", NAN))
    fcf_c = fc.get("fcf", NAN)

    # --- PS (Piotroski F-score) — needs the previous fiscal year's report and 12-month-old shares
    if l is not None and il and all(math.isfinite(v) for v in (
            ocf_c, ni_c, at_c, sale_c, act_c, lct_c, tempebit_c, shr_cur, shr_l12)) and at_c != 0:
        ni_l, at_l, sale_l = il.get("ni", NAN), l["at"], il.get("sale", NAN)
        p = 0
        p += ni_c > 0                                   # p1
        p += ocf_c > 0                                  # p2
        d = div(ni_c, at_c) - div(ni_l, at_l)           # p3 ROA change
        p += math.isfinite(d) and d > 0
        p += (ocf_c - ni_c) > 0                         # p4 accruals
        d = div(dltt_c, at_c) - div(l["dltt"], at_l)    # p5 leverage change
        p += math.isfinite(d) and d < 0
        d = div(act_c, lct_c) - div(l["act"], l["lct"])  # p6 current ratio change
        p += math.isfinite(d) and d > 0
        d = div(tempebit_c, sale_c) - div(tempebit_c, sale_l)  # p7 margin change (OSAP/Stata form)
        p += math.isfinite(d) and d > 0
        d = div(sale_c, at_c) - div(sale_l, at_l)       # p8 asset turnover change
        p += math.isfinite(d) and d > 0
        p += shr_l12 - shr_cur >= 0                     # p9 no share issuance (raw shares)
        out["PS"] = float(p)

    # --- OScore (Ohlson O-score, continuous; the top-decile binary is formed cross-sectionally later)
    ib_l = il.get("ni", NAN)
    if (math.isfinite(at_c) and at_c > 0 and math.isfinite(lt_c) and lt_c != 0
            and math.isfinite(act_c) and act_c != 0 and math.isfinite(lct_c)
            and math.isfinite(ni_c) and math.isfinite(ocf_c) and math.isfinite(ib_l)
            and (abs(ni_c) + abs(ib_l)) > 0):
        out["OScore"] = (-1.32 - 0.407 * math.log(at_c) + 6.03 * lt_c / at_c
                         - 1.43 * (act_c - lct_c) / at_c + 0.076 * lct_c / act_c
                         - 1.72 * (1.0 if lt_c > at_c else 0.0) - 2.37 * ni_c / at_c
                         - 1.83 * ocf_c / lt_c + 0.285 * (1.0 if (ni_c + ib_l) < 0 else 0.0)
                         - 0.521 * (ni_c - ib_l) / (abs(ni_c) + abs(ib_l)))

    # --- EntMult
    oibdp = (op_c + fin_c + dep_c + amort_c) if math.isfinite(op_c) else NAN
    if (math.isfinite(oibdp) and oibdp > 0 and math.isfinite(ceq_c) and ceq_c >= 0
            and math.isfinite(mve) and mve > 0 and math.isfinite(cash_c)):
        out["EntMult"] = (mve + dltt_c + dlc_c - cash_c) / oibdp

    # --- BM (for the PS filter)
    if math.isfinite(ceq_c) and ceq_c > 0 and math.isfinite(mve) and mve > 0:
        out["BM"] = math.log(ceq_c / mve)

    # --- CBOperProf (needs the previous fiscal year's report)
    if (l is not None and math.isfinite(at_c) and at_c != 0 and math.isfinite(mve) and mve > 0
            and math.isfinite(ceq_c) and ceq_c > 0):
        revt, cogs, xrd = f0(sale_c), f0(cogs_c), f0(xrd_c)
        num = ((revt - cogs - (xsga_c - xrd)) - (c["ar"] - l["ar"]) - (c["inv"] - l["inv"]))
        out["CBOperProf"] = num / at_c

    # --- OPLeverage
    if math.isfinite(cogs_c) and math.isfinite(at_c) and at_c != 0:
        out["OPLeverage"] = (xsga_c + cogs_c) / at_c

    # --- NetDebtFinance (balance-sheet debt change proxy for dltis - dltr + dlcch)
    if l is not None and math.isfinite(at_c) and math.isfinite(l["at"]) and (at_c + l["at"]) > 0:
        r = ((dltt_c + dlc_c) - (l["dltt"] + l["dlc"])) / (0.5 * (at_c + l["at"]))
        if abs(r) <= 1:
            out["NetDebtFinance"] = r

    # --- CompositeDebtIssuance (5-year log debt growth)
    if l5 is not None:
        t_c, t_l = dltt_c + dlc_c, l5["dltt"] + l5["dlc"]
        if t_c > 0 and t_l > 0:
            out["CompositeDebtIssuance"] = math.log(t_c / t_l)

    # --- XFIN (financing cash flow proxy for sstk - dv - prstkc + dltis - dltr + dlcch)
    if math.isfinite(fcf_c) and math.isfinite(at_c) and at_c != 0:
        out["XFIN"] = fcf_c / at_c

    # --- RD (only firms with a non-missing research expense)
    if math.isfinite(xrd_c) and math.isfinite(mve) and mve > 0:
        out["RD"] = xrd_c / mve

    return out


def load_events(data4_dir: Path) -> dict[str, list[tuple]]:
    """Per-symbol availability-ordered events: (avail, version, statement, report_date, payload)."""
    events: dict[str, list[tuple]] = {}

    def add(df: pd.DataFrame, stmt: str, payload):
        for rec in df.to_dict("records"):
            events.setdefault(rec["symbol"], []).append(
                (rec["avail"], int(rec["version"]), stmt, rec["report_date"], payload(rec)))

    b = pd.read_csv(data4_dir / "fin_balance_fy.csv", dtype={"symbol": str})
    i = pd.read_csv(data4_dir / "fin_income_fy.csv", dtype={"symbol": str})
    i2 = pd.read_csv(data4_dir / "fin_income_fy2.csv", dtype={"symbol": str})
    key = ["symbol", "report_date", "company_type", "notice_date", "update_date", "version"]
    i = i.merge(i2, on=key, how="inner")
    c = pd.read_csv(data4_dir / "fin_cashflow_fy.csv", dtype={"symbol": str})
    for df in (b, i, c):
        df.drop(df[df.company_type != "G"].index, inplace=True)
        notice = pd.to_datetime(df["notice_date"])
        update = pd.to_datetime(df["update_date"])
        later = df["version"] >= 2
        df["avail"] = notice.where(~later, np.maximum(notice, update.fillna(notice))).dt.strftime("%Y-%m-%d")
    add(b, "balance", derive_balance)
    add(i, "income", lambda r: {"sale": float(r["revenue"]), "cogs": float(r["operate_cost"]),
                                "ni": float(r["net_profit"]), "op": float(r["operate_profit"]),
                                "tp": float(r["total_profit"]), "tax": float(r["income_tax"]),
                                "sale_exp": float(r["sale_expense"]), "mgmt": float(r["manage_expense"]),
                                "rd": float(r["research_expense"]), "fin": float(r["finance_expense"])})
    add(c, "cashflow", lambda r: {"ocf": float(r["operating_cash_flow"]),
                                  "icf": float(r["investing_cash_flow"]),
                                  "fcf": float(r["financing_cash_flow"]), "capex": float(r["capex"]),
                                  "dep": float(r["depreciation"]), "amort": float(r["amortization"])})
    for ev in events.values():
        ev.sort(key=lambda e: (e[0], e[1]))
    return events


def build_shares(sc: pd.DataFrame, symbols: np.ndarray, month_dates: list[str]) -> np.ndarray:
    """Total shares outstanding as of each month-end (latest change_date <= month-end)."""
    M, N = len(month_dates), len(symbols)
    out = np.full((M, N), np.nan, dtype=np.float64)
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


def build_cfac(dv: pd.DataFrame, symbols: np.ndarray, month_dates: list[str]) -> np.ndarray:
    """Cumulative bonus/transfer (送转) share-count factor as of each month-end (ex_date <= month-end)."""
    M, N = len(month_dates), len(symbols)
    out = np.ones((M, N), dtype=np.float64)
    dv = dv.copy()
    dv["f"] = 1.0 + (dv["bonus_per_10"].fillna(0) + dv["transfer_per_10"].fillna(0)) / 10.0
    dv = dv[(dv["f"] > 1.0) & dv["ex_date"].notna()]
    dv = dv.drop_duplicates(["symbol", "ex_date", "f"]).sort_values(["symbol", "ex_date"])
    pos = {str(s): j for j, s in enumerate(symbols)}
    for s, g in dv.groupby("symbol", sort=False):
        j = pos.get(str(s))
        if j is None:
            continue
        d = g["ex_date"].to_numpy()
        cum = np.cumprod(g["f"].to_numpy(float))
        idx = np.searchsorted(d, month_dates, side="right") - 1
        ok = idx >= 0
        out[ok, j] = cum[idx[ok]]
    return out


def build_signals(events: dict[str, list[tuple]], symbols: np.ndarray, month_dates: list[str],
                  mve: np.ndarray, shares: np.ndarray, cfac: np.ndarray) -> dict[str, np.ndarray]:
    M, N = len(month_dates), len(symbols)
    out = {k: np.full((M, N), np.nan, dtype=np.float32) for k in RAW + ("BM",)}
    for j, sym in enumerate(symbols):
        ev = events.get(str(sym))
        if not ev:
            continue
        st = {"balance": {}, "income": {}, "cashflow": {}}
        ptr = 0
        for k in range(M):
            while ptr < len(ev) and ev[ptr][0] <= month_dates[k]:
                _, _, stmt, rdate, payload = ev[ptr]
                st[stmt][rdate] = payload
                ptr += 1
            if not st["balance"]:
                continue
            sh = shares[k, j]
            sh_l12 = shares[k - 12, j] if k >= 12 else NAN
            sh_l6 = shares[k - 6, j] if k >= 6 else NAN
            sh_l18 = shares[k - 18, j] if k >= 18 else NAN
            ratio = cfac[k - 6, j] / cfac[k - 18, j] if k >= 18 else NAN
            r = raw_signals(st, mve[k, j], sh, sh_l12, sh_l6, sh_l18, ratio)
            for name, v in r.items():
                out[name][k, j] = v
    return out


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "data"
    data4_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent / "data4"
    data3_dir = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(__file__).resolve().parent / "data3"
    panel = np.load(data_dir / "panel.npz", allow_pickle=True)
    dc = np.load(data3_dir / "daily_close.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    symbols = np.array([str(s) for s in panel["symbols"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    month_dates = [s[:10] for s in sessions[rows]]
    universe = panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    cap = panel["float_cap"].astype(np.float64)
    uclose = dc["uclose_m"].astype(np.float64)
    ind2_id = np.asarray(dc["ind2_id"])
    l1_of_id = np.array([str(n)[:6] for n in dc["ind2_names"]])
    l1 = l1_of_id[ind2_id]                       # [M, N] SW level-1 code per symbol-month
    M, N = len(rows), len(symbols)

    events = load_events(data4_dir)
    print(f"events: {sum(len(v) for v in events.values())} rows, {len(events)} symbols", flush=True)
    sc = pd.read_csv(data4_dir / "share_capital.csv", dtype={"symbol": str})
    dv = pd.read_csv(data4_dir / "dividends.csv", dtype={"symbol": str})
    shares = build_shares(sc, symbols, month_dates)
    cfac = build_cfac(dv, symbols, month_dates)
    mve = uclose * shares
    print(f"mve finite in universe: {np.isfinite(mve[universe]).mean():.4f}", flush=True)

    raw = build_signals(events, symbols, month_dates, mve, shares, cfac)
    np.savez_compressed(data_dir / "exp16_raw.npz", **raw, months=months)

    # --- cross-sectional post-processing --------------------------------------------------------------
    signals = {k: raw[k].astype(np.float64) for k in RAW}
    # PS: keep only the highest BM quintile (BM quintile over the whole cross-section with finite BM)
    bm = raw["BM"].astype(np.float64)
    ps = np.full((M, N), np.nan)
    for k in range(M):
        ok = np.isfinite(bm[k])
        if ok.sum() < 50:
            continue
        q = np.asarray(pd.qcut(bm[k, ok], 5, labels=False, duplicates="drop")) + 1
        idx = np.flatnonzero(ok)[q == 5]
        ps[k, idx] = signals["PS"][k, idx]
    signals["PS"] = ps

    # OScore: price >= 5, SW industry filter, decile rank -> 1 (top decile) / 0 (deciles 1-7) / NaN (8-9)
    os_raw = signals["OScore"]
    excl = np.isin(l1, list(OSCORE_EXCL_L1))
    os_bin = np.full((M, N), np.nan)
    for k in range(M):
        v = os_raw[k].copy()
        v[~(np.isfinite(uclose[k]) & (uclose[k] >= 5))] = np.nan
        v[excl[k]] = np.nan
        ok = np.isfinite(v)
        if ok.sum() < 50:
            continue
        q = np.asarray(pd.qcut(v[ok], 10, labels=False, duplicates="drop")) + 1
        idx = np.flatnonzero(ok)
        b = np.full(len(idx), np.nan)
        b[q == 10] = 1.0
        b[(q >= 1) & (q <= 7)] = 0.0
        os_bin[k, idx] = b
    signals["OScore"] = os_bin

    for name in RAW:
        signals[name] = signals[name] * SIGNS[name]
    np.savez_compressed(data_dir / "exp16_signals.npz", **{k: v.astype(np.float32) for k, v in signals.items()},
                        months=months)

    print("\nsignal coverage (first month with >= 200 names in the universe):", flush=True)
    for name in RAW:
        s = signals[name]
        cov = (np.isfinite(s) & universe & np.isfinite(ret)).sum(axis=1)
        ok_m = cov >= 200
        print(f"  {name:<22} {months[int(np.flatnonzero(ok_m)[0])]}  months with >=200: {int(ok_m.sum())}",
              flush=True)

    # -- evaluation (same as exp14/exp15; binary signals split into good / bad groups) ------------------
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

                uniq = np.unique(vs)
                if len(uniq) <= 2:
                    if len(uniq) < 2:
                        continue
                    top, bot = sel[vs == uniq[-1]], sel[vs == uniq[0]]
                    recs.append({"month": months[k], "signal": name, "variant": variant, "n": len(sel),
                                 "long": wmean(top), "short": wmean(bot), "ls": wmean(top) - wmean(bot),
                                 "bench": wmean(sel), "long_excess": wmean(top) - wmean(sel)})
                    continue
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
    D.to_csv(data_dir / "exp16_monthly.csv", index=False)
    DEC = pd.DataFrame(dec_rows)
    DEC.to_csv(data_dir / "exp16_deciles.csv", index=False)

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
    S.to_csv(data_dir / "exp16_summary.csv", index=False)

    pd.set_option("display.width", 250)
    order = list(RAW)
    for pname, _, _ in PERIODS:
        part = S[(S.period == pname) & (S.variant == "all_ew")].set_index("signal").reindex(order).dropna(how="all")
        print(f"\n=== {pname} — all_ew: decile LS (top - bottom, %/mo, NW t) and long-only excess (%, t) ===")
        print(part[["months", "ls_mean", "ls_t", "ls_pos", "long_mean", "ex_mean", "ex_t", "ex_pos"]].round(2).to_string())
    for variant in VARIANTS[1:]:
        part = S[(S.period == "full") & (S.variant == variant)].set_index("signal").reindex(order).dropna(how="all")
        print(f"\n=== full — {variant}: LS (%, t) / long excess (%, t) ===")
        print(part[["months", "ls_mean", "ls_t", "ex_mean", "ex_t"]].round(2).to_string())

    # BH q (full sample, all_ew) on LS t
    sub = S[(S.period == "full") & (S.variant == "all_ew")].set_index("signal").reindex(order).dropna(subset=["ls_t"])
    q = false_discovery_control(2 * norm.sf(np.abs(sub.ls_t.to_numpy())))
    bh = pd.DataFrame({"ls_t": sub.ls_t, "bh_q_ls": q})
    bh.to_csv(data_dir / "exp16_bh_ls.csv")
    print("\n=== full all_ew LS BH q ===")
    print(bh.round(3).to_string())

    print("\n=== decile average next-month return (%), all_ew, full period ===")
    for name in order:
        g = DEC[DEC.signal == name].groupby("decile")["ret"].mean() * 100
        if len(g) == 10:
            print(f"{name:<22} " + " ".join(f"{g[d]:6.2f}" for d in range(1, 11)) + f"   D10-D1 {g[10]-g[1]:6.2f}")
    print("\nwrote exp16_monthly.csv, exp16_summary.csv, exp16_deciles.csv, exp16_signals.npz, exp16_raw.npz")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
