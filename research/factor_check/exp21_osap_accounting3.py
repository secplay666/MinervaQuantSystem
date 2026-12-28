"""Experiment 21 (2026-12-28): OSAP accounting cluster 3 — accruals / investment / profitability /
enterprise value, 20 signals from Chen & Zimmermann's Open Source Asset Pricing library
(SignalDoc 2026.10, predictors under github.com/OpenSourceAP/CrossSection), on the extended
2005-2026 statements fetched 2026-12-28 (data4/fin_{balance,income,cashflow}_ext_q.csv).

Signals (direction applied so higher = better, per SignalDoc Sign):
  Accruals      Sloan (1996): (dact - dche - dlct - ddlc - dtxp) / avg at; sign -1; prc >= 5
  PctAcc        Hafzalla, Lundholm & Van Winkle (2011): (ib - oancf) / |ib|; sign -1; prc >= 5
  PctTotAcc     Hafzalla et al. (2011): (ni - (prstkcc - sstk + dvt + oancf + fincf + ivncf)) / |ni|;
                sign -1 (prstkcc = 0: no repurchase-cash field)
  ChInv         Thomas & Zhang (2002): dinvt / avg at; sign -1
  ChNWC         Soliman (2008): change in ((act - che) - (lct - dlc)) / at; sign -1
  ChNNCOA       Soliman (2008): change in ((at - act - ivao) - (lt - dlc - dltt)) / at; sign -1
  DelLTI        Richardson et al. (2005): divao / avg at; sign -1
  DelNetFin     Richardson et al. (2005): d(ivst + ivao - dltt - dlc - pstk) / avg at; sign +1
  InvestPPEInv  Lyandres, Sun & Zhang (2008): (dppegt + dinvt) / lag at; sign -1
  GrLTNOA       Fairfield, Whisenant & Yohn (2003): d NOA - accruals; sign +1
  DelDRC        Prakash & Sinha (2013): ddrc / avg at; sign +1; ceq > 0, not both zero, revenue >= 5m USD,
                non-financial
  grcapx        Anderson & Garcia-Feijoo (2006): capx_t / capx_{t-2} - 1 (ppent change if capx missing);
                sign -1
  OperProf      Fama & French (2006): (revt - cogs - xsga - xint) / ceq; sign +1; exclude smallest size tercile
  OperProfRD    Ball et al. (2016): (revt - cogs - (xsga - xrd)) / at; sign +1; non-financial, BM present
  CashProd      Chandrashekar & Rao (2009): (mve - at) / che; sign -1
  Tax           Lev & Nissim (2004): (txt - txdi) / (0.35 ib); sign +1; prc >= 5
  NetDebtPrice  Penman, Richardson & Tuna (2007): (dltt + dlc + pstk + dvpa - tstkp - che) / mve; sign -1;
                non-financial, middle BM quintile
  EBM           Penman, Richardson & Tuna (2007): (ceq + che - dltt - dlc) / (mve + che - dltt - dlc);
                sign +1; prc >= 5
  BPEBM         Penman, Richardson & Tuna (2007): BP - EBM; sign -1; prc >= 5
  tang          Hahn & Lee (2009): (che + .715 rect + .547 invt + .535 ppent) / at; sign +1;
                manufacturing only (SW L1 proxy), exclude smallest at tercile

Data: annual reports (report_type 年报) of general-industry companies (company_type G) from the
extended files, 2005-2025 fiscal years, symbols in the panel. The extended files hold only the
vendor's latest (possibly restated) version per period; UPDATE_DATE is a refresh date (median
~1 year after NOTICE_DATE even for server version-1 rows), so availability = NOTICE_DATE
(the ADR-004 version-1 rule; server data show only 0.4% of 2016+ rows ever get a v2).
share_capital.csv / dividends.csv not needed here (mve = uclose_m * total_shares as of month-end).

Field mapping (Compustat -> ours; NULL balances treated as 0 where noted):
  at total_assets | lt total_liabilities | act current_assets | lct current_liabilities |
  cash cash | ivst trade_finasset + trade_finasset_notfvtpl + fvtpl_finasset |
  che cash + ivst | dltt long_loans + bonds_payable | dlc short_loans |
  ceq parent_equity - other_equity_instruments (if missing: - preferred_shares - perpetual_bonds) |
  rect accounts_receivable | invt inventory | ppent fixed_asset | cip cip | intan intangible_asset |
  aco other_current_asset | lco other_current_liab | lo other_noncurrent_liab | ao other_noncurrent_asset |
  ap accounts_payable (else note_accounts_payable - notes_payable) | txp tax_payable |
  txditc defer_tax_liab | pstk preferred_shares | drc advance_receivables + contract_liab |
  ivao long_equity_invest + available_sale_finasset + hold_maturity_invest + other_equity_invest +
       other_noncurrent_finasset |
  sale revenue | cogs operate_cost | xsga sale_expense + manage_expense | xrd research_expense |
  xint max(finance_expense, 0) (fe_interest_expense exists only from 2017; not used so the
       definition does not break in 2017) | ni net_profit | tax income_tax | txdi defer_tax (cashflow
       supplement) | oancf operating_cash_flow | fincf financing_cash_flow | ivncf investing_cash_flow |
  capx capex | dp depreciation + amortization | sstk accept_invest_cash | dvt assign_dividend_profit |
  prstkcc = dvpa = tstkp = dc = 0 (no fields) | ppegt proxy fixed_asset + cip (InvestPPEInv only) |
  mve uclose_m * total_shares | shrout share_capital.total_shares | prc uclose_m | sic SW L1 (proxy).

Evaluation: same as exp14/exp15/exp16/exp20 (universe pool, ret_1m_oo, decile LS all_ew + 3
variants, NW t 3 lags); periods full 2006-01..2026-12, 2006-2012, 2013-2020, 2021-2023 (IS),
2024-2026 (OOS). Signals are raw (no winsorize / neutralize / standardize).

Usage: python exp21_osap_accounting3.py [data_dir] [data4_dir] [data3_dir]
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
PERIODS = (("full", "2006-01", "2026-12"), ("2006-2012", "2006-01", "2012-12"),
           ("2013-2020", "2013-01", "2020-12"), ("2021-2023", "2021-01", "2023-12"),
           ("2024-2026", "2024-01", "2026-12"))
DECILES = 10
SIGNS = {"Accruals": -1, "PctAcc": -1, "PctTotAcc": -1, "ChInv": -1, "ChNWC": -1, "ChNNCOA": -1,
         "DelLTI": -1, "DelNetFin": 1, "InvestPPEInv": -1, "GrLTNOA": 1, "DelDRC": 1, "grcapx": -1,
         "OperProf": 1, "OperProfRD": 1, "CashProd": -1, "Tax": 1, "NetDebtPrice": -1, "EBM": 1,
         "BPEBM": -1, "tang": 1}
RAW = tuple(SIGNS)
# SW level-1 proxies: financials = banks + non-bank financials (OSAP SIC 6000-6999);
# manufacturing = SW L1 industries that are mostly SIC 2000-3999 (OSAP tang filter)
FIN_L1 = {"480000", "490000"}
MFG_L1 = {"220000", "230000", "240000", "270000", "280000", "330000", "340000", "350000", "360000",
          "370000", "610000", "630000", "640000", "650000", "770000"}
REV_MIN = 3.5e7          # OSAP "revenue < 5m USD" -> 5m * 7 CNY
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


def fin(*xs) -> bool:
    return all(math.isfinite(x) for x in xs)


def derive_balance(r: dict) -> dict:
    """Compustat-style annual balance-sheet quantities from one statement row."""
    at, lt, pe, cash = r["total_assets"], r["total_liabilities"], r["parent_equity"], r["cash"]
    ivst = f0(r["trade_finasset"]) + f0(r["trade_finasset_notfvtpl"]) + f0(r["fvtpl_finasset"])
    che = cash + ivst if math.isfinite(cash) else NAN
    dlc = f0(r["short_loans"])
    dltt = f0(r["long_loans"]) + f0(r["bonds_payable"])
    oei = r["other_equity_instruments"]
    other = oei if math.isfinite(oei) else f0(r["preferred_shares"]) + f0(r["perpetual_bonds"])
    ceq = pe - other if math.isfinite(pe) else NAN
    ivao = (f0(r["long_equity_invest"]) + f0(r["available_sale_finasset"]) + f0(r["hold_maturity_invest"])
            + f0(r["other_equity_invest"]) + f0(r["other_noncurrent_finasset"]))
    drc = f0(r["advance_receivables"]) + f0(r["contract_liab"])
    ap = r.get("accounts_payable", NAN)
    if not math.isfinite(ap):
        nac = r.get("note_accounts_payable", NAN)
        if math.isfinite(nac):
            ap = nac - f0(r.get("notes_payable", NAN))
    return dict(at=at, lt=lt, ceq=ceq, cash=cash, che=che, ivst=ivst,
                act=r["current_assets"], lct=r["current_liabilities"], dltt=dltt, dlc=dlc,
                ar=f0(r["accounts_receivable"]), inv=f0(r["inventory"]),
                ppent=f0(r["fixed_asset"]), cip=f0(r["cip"]), intan=f0(r["intangible_asset"]),
                aco=f0(r["other_current_asset"]), lco=f0(r["other_current_liab"]),
                lo=f0(r["other_noncurrent_liab"]), ao=f0(r["other_noncurrent_asset"]),
                ap=f0(ap), txp=f0(r["tax_payable"]), txditc=f0(r["defer_tax_liab"]),
                pstk=f0(r["preferred_shares"]), ivao=ivao, drc=drc)


def raw_signals(D: dict, cur: str, mve: float, prc: float, l1: str) -> dict:
    """Raw (unsigned) signals at one month-end from the statement states D[fy]."""
    out = {k: NAN for k in RAW}
    out.update({"BM": NAN, "SIZE": NAN, "AT": NAN})
    c = D[cur]
    l = D.get(prev_year(cur))
    l2 = D.get(prev_year(prev_year(cur)))
    l3 = D.get(prev_year(prev_year(prev_year(cur))))

    at, lt, ceq = c["at"], c["lt"], c["ceq"]
    act, lct, dlc, dltt = c["act"], c["lct"], c["dlc"], c["dltt"]
    che, ivst, ivao = c["che"], c["ivst"], c["ivao"]
    inv, ar, ppent, cip = c["inv"], c["ar"], c["ppent"], c["cip"]
    intan, aco, lco, lo, ao = c["intan"], c["aco"], c["lco"], c["lo"], c["ao"]
    ap, txp, pstk, drc = c["ap"], c["txp"], c["pstk"], c["drc"]
    sale, cogs, ni, ocf = c["sale"], c["cogs"], c["ni"], c["ocf"]
    xsga = f0(c["sale_exp"]) + f0(c["mgmt"])
    xrd = f0(c["rd"])
    xint = max(f0(c["fin"]), 0.0)
    tax, txdi = c["tax"], f0(c["txdi"])
    finc, icf, capx = c["fcf"], c["icf"], c["capex"]
    dp = f0(c["dep"]) + f0(c["amort"])
    sstk, dvt = f0(c["sstk"]), f0(c["dvt"])
    price_ok = math.isfinite(prc) and prc >= 5

    if fin(ceq, mve) and mve > 0:
        out["BM"] = ceq / mve
    if math.isfinite(mve) and mve > 0:
        out["SIZE"] = mve
    if math.isfinite(at):
        out["AT"] = at

    # --- signals that need the previous fiscal year -----------------------------------------------
    if l is not None:
        lat, l_act, l_lct, l_dlc, l_che, l_txp = l["at"], l["act"], l["lct"], l["dlc"], l["che"], l["txp"]
        avg_at = 0.5 * (at + lat) if fin(at, lat) else NAN

        # Accruals (Sloan 1996, balance sheet)
        if price_ok and avg_at > 0 and fin(act, l_act, lct, l_lct, che, l_che, txp, l_txp):
            out["Accruals"] = ((act - l_act) - (che - l_che) - (lct - l_lct)
                               - (dlc - l_dlc) - (txp - l_txp)) / avg_at

        # ChInv
        if avg_at > 0 and fin(inv, l["inv"]):
            out["ChInv"] = (inv - l["inv"]) / avg_at

        # ChNWC
        if fin(at, lat, act, che, lct, l_act, l_che, l_lct) and at != 0 and lat != 0:
            nwc_t = ((act - che) - (lct - dlc)) / at
            nwc_l = ((l_act - l_che) - (l_lct - l_dlc)) / lat
            out["ChNWC"] = nwc_t - nwc_l

        # ChNNCOA
        if fin(at, lat, act, lct, lt, l["lt"]) and at != 0 and lat != 0:
            ncoa_t = ((at - act - ivao) - (lt - dlc - dltt)) / at
            ncoa_l = ((lat - l_act - l["ivao"]) - (l["lt"] - l_dlc - l["dltt"])) / lat
            out["ChNNCOA"] = ncoa_t - ncoa_l

        # DelLTI
        if avg_at > 0:
            out["DelLTI"] = (ivao - l["ivao"]) / avg_at

        # DelNetFin
        if avg_at > 0:
            x_t = ivst + ivao - dltt - dlc - pstk
            x_l = l["ivst"] + l["ivao"] - l["dltt"] - l_dlc - l["pstk"]
            out["DelNetFin"] = (x_t - x_l) / avg_at

        # InvestPPEInv (ppegt proxy = fixed_asset + cip)
        if fin(lat) and lat > 0 and fin(inv, l["inv"]):
            out["InvestPPEInv"] = ((ppent + cip) - (l["ppent"] + l["cip"]) + (inv - l["inv"])) / lat

        # GrLTNOA
        if avg_at > 0 and fin(at, lat) and at != 0 and lat != 0:
            noa_t = (ar + inv + ppent + aco + intan + ao - ap - lco - lo) / at
            noa_l = (l["ar"] + l["inv"] + l["ppent"] + l["aco"] + l["intan"] + l["ao"]
                     - l["ap"] - l["lco"] - l["lo"]) / lat
            acc = ((ar - l["ar"]) + (inv - l["inv"]) + (aco - l["aco"])
                   - ((ap - l["ap"]) + (lco - l["lco"])) - dp) / avg_at
            out["GrLTNOA"] = (noa_t - noa_l) - acc

        # DelDRC (drc = advance_receivables + contract_liab)
        if (avg_at > 0 and l1 not in FIN_L1 and math.isfinite(ceq) and ceq > 0
                and math.isfinite(sale) and sale >= REV_MIN and not (drc == 0 and l["drc"] == 0)):
            out["DelDRC"] = (drc - l["drc"]) / avg_at

        # grcapx: capx_t / capx_{t-2} - 1; missing capx -> annual change in ppent
        if l2 is not None:
            capx_t = capx if math.isfinite(capx) else (ppent - l["ppent"] if fin(ppent, l["ppent"]) else NAN)
            if math.isfinite(l2["capex"]):
                capx_l2 = l2["capex"]
            elif l3 is not None and fin(l2["ppent"], l3["ppent"]):
                capx_l2 = l2["ppent"] - l3["ppent"]
            else:
                capx_l2 = NAN
            if math.isfinite(capx_t) and math.isfinite(capx_l2) and capx_l2 > 0:
                out["grcapx"] = capx_t / capx_l2 - 1.0

    # --- signals that only need the current fiscal year -------------------------------------------
    # PctAcc
    if price_ok and fin(ni, ocf):
        out["PctAcc"] = (ni - ocf) / (abs(ni) if ni != 0 else 0.01)

    # PctTotAcc (prstkcc = 0)
    if fin(ni, ocf, finc, icf):
        out["PctTotAcc"] = (ni - (-sstk + dvt + ocf + finc + icf)) / (abs(ni) if ni != 0 else 0.01)

    # OperProf
    if fin(ceq, sale, cogs) and ceq > 0:
        out["OperProf"] = (sale - cogs - xsga - xint) / ceq

    # OperProfRD (missing numerator items -> 0)
    if fin(at, mve, ceq) and at != 0 and mve > 0 and ceq > 0 and l1 not in FIN_L1:
        out["OperProfRD"] = (f0(sale) - f0(cogs) - (xsga - xrd)) / at

    # CashProd
    if fin(che, at, mve) and che > 0 and mve > 0:
        out["CashProd"] = (mve - at) / che

    # Tax
    if price_ok and fin(tax, ni) and ni != 0:
        num = tax - txdi
        out["Tax"] = 1.0 if (ni < 0 and num > 0) else num / (0.35 * ni)

    # NetDebtPrice (dvpa = tstkp = 0)
    if l1 not in FIN_L1 and fin(at, ni, ceq, mve, che) and mve > 0:
        out["NetDebtPrice"] = (dltt + dlc + pstk - che) / mve

    # EBM / BPEBM
    if price_ok and fin(ceq, che, mve) and mve > 0:
        adj = che - dltt - dlc
        den = mve + adj
        if den > 0:
            ebm = (ceq + adj) / den
            out["EBM"] = ebm
            out["BPEBM"] = ceq / mve - ebm

    # tang (manufacturing only; the at-tercile filter is applied cross-sectionally later)
    if l1 in MFG_L1 and fin(at, che) and at > 0:
        out["tang"] = (che + 0.715 * ar + 0.547 * inv + 0.535 * ppent) / at

    return out


BAL_COLS = ["total_assets", "total_liabilities", "parent_equity", "other_equity_instruments",
            "preferred_shares", "perpetual_bonds", "cash", "accounts_receivable", "inventory",
            "current_assets", "current_liabilities", "short_loans", "long_loans", "bonds_payable",
            "fixed_asset", "cip", "intangible_asset", "long_equity_invest", "trade_finasset",
            "trade_finasset_notfvtpl", "fvtpl_finasset", "available_sale_finasset",
            "hold_maturity_invest", "other_equity_invest", "other_noncurrent_finasset",
            "other_current_asset", "other_current_liab", "other_noncurrent_liab",
            "other_noncurrent_asset", "tax_payable", "defer_tax_liab", "advance_receivables",
            "contract_liab", "accounts_payable", "notes_payable", "note_accounts_payable"]
INC_COLS = ["revenue", "operate_cost", "net_profit", "sale_expense", "manage_expense",
            "research_expense", "finance_expense", "income_tax"]
CF_COLS = ["operating_cash_flow", "investing_cash_flow", "financing_cash_flow", "capex",
           "depreciation", "amortization", "accept_invest_cash", "assign_dividend_profit", "defer_tax"]


def load_events(data4_dir: Path, keep: set[str]) -> dict[str, list[tuple]]:
    """Per-symbol availability-ordered events: (avail, statement, fiscal_year, payload)."""
    events: dict[str, list[tuple]] = {}
    meta = ["symbol", "report_date", "report_type", "company_type", "notice_date"]

    def add(df: pd.DataFrame, stmt: str, payload):
        for rec in df.to_dict("records"):
            events.setdefault(rec["symbol"], []).append(
                (rec["avail"], stmt, rec["report_date"][:4], payload(rec)))

    b = pd.read_csv(data4_dir / "fin_balance_ext_q.csv", dtype={"symbol": str},
                    usecols=meta + BAL_COLS, low_memory=False)
    i = pd.read_csv(data4_dir / "fin_income_ext_q.csv", dtype={"symbol": str},
                    usecols=meta + INC_COLS, low_memory=False)
    c = pd.read_csv(data4_dir / "fin_cashflow_ext_q.csv", dtype={"symbol": str},
                    usecols=meta + CF_COLS, low_memory=False)
    for df in (b, i, c):
        df.drop(df[~((df.report_type == "年报") & (df.company_type == "G")
                     & df.symbol.isin(keep))].index, inplace=True)
        df["avail"] = pd.to_datetime(df["notice_date"], errors="coerce").dt.strftime("%Y-%m-%d")
        df.dropna(subset=["avail"], inplace=True)
    add(b, "balance", derive_balance)
    add(i, "income", lambda r: {"sale": float(r["revenue"]), "cogs": float(r["operate_cost"]),
                                "ni": float(r["net_profit"]), "sale_exp": float(r["sale_expense"]),
                                "mgmt": float(r["manage_expense"]), "rd": float(r["research_expense"]),
                                "fin": float(r["finance_expense"]), "tax": float(r["income_tax"])})
    add(c, "cashflow", lambda r: {"ocf": float(r["operating_cash_flow"]),
                                  "icf": float(r["investing_cash_flow"]),
                                  "fcf": float(r["financing_cash_flow"]), "capex": float(r["capex"]),
                                  "dep": float(r["depreciation"]), "amort": float(r["amortization"]),
                                  "sstk": float(r["accept_invest_cash"]),
                                  "dvt": float(r["assign_dividend_profit"]),
                                  "txdi": float(r["defer_tax"])})
    for ev in events.values():
        ev.sort(key=lambda e: e[0])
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


def build_signals(events: dict[str, list[tuple]], symbols: np.ndarray, month_dates: list[str],
                  mve: np.ndarray, uclose: np.ndarray, l1: np.ndarray) -> dict[str, np.ndarray]:
    M, N = len(month_dates), len(symbols)
    keys = RAW + ("BM", "SIZE", "AT")
    out = {k: np.full((M, N), np.nan, dtype=np.float32) for k in keys}
    for j, sym in enumerate(symbols):
        ev = events.get(str(sym))
        if not ev:
            continue
        st = {"balance": {}, "income": {}, "cashflow": {}}
        D: dict[str, dict] = {}
        ptr = 0
        for k in range(M):
            changed = False
            while ptr < len(ev) and ev[ptr][0] <= month_dates[k]:
                _, stmt, fy, payload = ev[ptr]
                st[stmt][fy] = payload
                D.pop(fy, None)
                ptr += 1
                changed = True
            if not st["balance"]:
                continue
            if changed or not D:
                for fy in st["balance"]:
                    if fy not in D:
                        d = dict(st["balance"][fy])
                        d.update(st["income"].get(fy, {}))
                        d.update(st["cashflow"].get(fy, {}))
                        for kk in ("sale", "cogs", "ni", "sale_exp", "mgmt", "rd", "fin", "ocf", "icf",
                                   "fcf", "capex", "dep", "amort", "sstk", "dvt", "txdi", "tax"):
                            d.setdefault(kk, NAN)
                        D[fy] = d
                if not D:
                    continue
            cur = max(st["balance"])
            if cur not in D:
                continue
            r = raw_signals(D, cur, mve[k, j], uclose[k, j], l1[k, j])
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

    events = load_events(data4_dir, set(symbols.tolist()))
    print(f"events: {sum(len(v) for v in events.values())} rows, {len(events)} symbols", flush=True)
    sc = pd.read_csv(data4_dir / "share_capital.csv", dtype={"symbol": str})
    shares = build_shares(sc, symbols, month_dates)
    mve = uclose * shares
    print(f"mve finite in universe: {np.isfinite(mve[universe]).mean():.4f}", flush=True)

    raw = build_signals(events, symbols, month_dates, mve, uclose, l1)
    np.savez_compressed(data_dir / "exp21_raw.npz", **raw, months=months)

    # --- cross-sectional filters --------------------------------------------------------------------
    signals = {k: raw[k].astype(np.float64) for k in RAW}
    for k in range(M):
        # OperProf: exclude smallest size tercile
        v = signals["OperProf"][k]
        ok = np.isfinite(v) & np.isfinite(raw["SIZE"][k])
        if ok.sum() >= 50:
            q = pd.qcut(raw["SIZE"][k][ok], 3, labels=False, duplicates="drop")
            signals["OperProf"][k, np.flatnonzero(ok)[q == 0]] = np.nan
        # NetDebtPrice: keep only the middle (3rd) BM quintile
        v = signals["NetDebtPrice"][k]
        ok = np.isfinite(v) & np.isfinite(raw["BM"][k])
        if ok.sum() >= 50:
            q = pd.qcut(raw["BM"][k][ok], 5, labels=False, duplicates="drop")
            idx = np.flatnonzero(ok)
            keep = np.zeros(N, dtype=bool)
            keep[idx[q == 2]] = True
            signals["NetDebtPrice"][k, ~keep] = np.nan
        # tang: exclude smallest total-assets tercile (manufacturing only)
        v = signals["tang"][k]
        ok = np.isfinite(v) & np.isfinite(raw["AT"][k])
        if ok.sum() >= 50:
            q = pd.qcut(raw["AT"][k][ok], 3, labels=False, duplicates="drop")
            signals["tang"][k, np.flatnonzero(ok)[q == 0]] = np.nan

    for name in RAW:
        signals[name] = signals[name] * SIGNS[name]
    np.savez_compressed(data_dir / "exp21_signals.npz", **{k: v.astype(np.float32) for k, v in signals.items()},
                        months=months)

    print("\nsignal coverage (first month with >= 200 names in the universe):", flush=True)
    for name in RAW:
        s = signals[name]
        cov = (np.isfinite(s) & universe & np.isfinite(ret)).sum(axis=1)
        ok_m = cov >= 200
        print(f"  {name:<16} {months[int(np.flatnonzero(ok_m)[0])]}  months with >=200: {int(ok_m.sum())}",
              flush=True)

    # -- evaluation (same as exp14/exp15/exp16/exp20) --------------------------------------------------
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
    D.to_csv(data_dir / "exp21_monthly.csv", index=False)
    DEC = pd.DataFrame(dec_rows)
    DEC.to_csv(data_dir / "exp21_deciles.csv", index=False)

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
    S.to_csv(data_dir / "exp21_summary.csv", index=False)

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
    bh.to_csv(data_dir / "exp21_bh_ls.csv")
    print("\n=== full all_ew LS BH q ===")
    print(bh.round(3).to_string())

    print("\n=== decile average next-month return (%), all_ew, full period ===")
    for name in order:
        g = DEC[DEC.signal == name].groupby("decile")["ret"].mean() * 100
        if len(g) == 10:
            print(f"{name:<16} " + " ".join(f"{g[d]:6.2f}" for d in range(1, 11)) + f"   D10-D1 {g[10]-g[1]:6.2f}")
    print("\nwrote exp21_monthly.csv, exp21_summary.csv, exp21_deciles.csv, exp21_signals.npz, exp21_raw.npz")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
