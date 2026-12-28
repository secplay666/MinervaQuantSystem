"""Fetch extended financial-statement fields from Eastmoney datacenter (local, 2005-2026).

Same source the server ingests (RPT_F10_FINANCE_{G,B,S,I}{BALANCE,INCOME,CASHFLOW},
columns=ALL, A-share type filter), but keeps the priority-1 fields the server
mapping drops (ppent/CIP/intangibles/investments/aco/lco/lo/txp/txditc/drc/
xint/tstkp/sstk/dvt) and reaches back to 2005.

Output: data4/fin_{balance,income,cashflow}_ext_q.csv
Columns: symbol, report_date, report_type, company_type, notice_date, update_date
         + server canonical names (where they exist) + lowercase vendor names.
Vendor keeps only the latest (possibly restated) version per period; UPDATE_DATE
is the last revision date.
"""
from __future__ import annotations

import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests

URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
           "Referer": "https://data.eastmoney.com/"}
A_SHARE_TYPES = '(SECURITY_TYPE_CODE in ("058001001","058001008"))'
PAGE_SIZE = 500
PAGE_WORKERS = 4
WINDOW_WORKERS = 2
META = [("SECURITY_CODE", "symbol"), ("REPORT_DATE", "report_date"), ("REPORT_TYPE", "report_type"),
        ("NOTICE_DATE", "notice_date"), ("UPDATE_DATE", "update_date")]

# vendor column -> output column
FIELDS = {
    "balance": {
        # server canonical
        "TOTAL_ASSETS": "total_assets", "TOTAL_LIABILITIES": "total_liabilities",
        "TOTAL_EQUITY": "total_equity", "TOTAL_PARENT_EQUITY": "parent_equity",
        "MINORITY_EQUITY": "minority_equity", "OTHER_EQUITY_TOOL": "other_equity_instruments",
        "PREFERRED_SHARES": "preferred_shares", "PERPETUAL_BOND": "perpetual_bonds",
        "SHARE_CAPITAL": "share_capital", "MONETARYFUNDS": "cash",
        "ACCOUNTS_RECE": "accounts_receivable", "INVENTORY": "inventory", "GOODWILL": "goodwill",
        "TOTAL_CURRENT_ASSETS": "current_assets", "TOTAL_CURRENT_LIAB": "current_liabilities",
        "SHORT_LOAN": "short_loans", "LONG_LOAN": "long_loans", "BOND_PAYABLE": "bonds_payable",
        # priority-1 additions
        "FIXED_ASSET": "fixed_asset", "CIP": "cip", "INTANGIBLE_ASSET": "intangible_asset",
        "LONG_EQUITY_INVEST": "long_equity_invest", "TRADE_FINASSET": "trade_finasset",
        "TRADE_FINASSET_NOTFVTPL": "trade_finasset_notfvtpl", "DERIVE_FINASSET": "derive_finasset",
        "OTHER_NONCURRENT_FINASSET": "other_noncurrent_finasset",
        "FVTPL_FINASSET": "fvtpl_finasset", "AVAILABLE_SALE_FINASSET": "available_sale_finasset",
        "HOLD_MATURITY_INVEST": "hold_maturity_invest", "OTHER_EQUITY_INVEST": "other_equity_invest",
        "OTHER_CURRENT_ASSET": "other_current_asset", "OTHER_CURRENT_LIAB": "other_current_liab",
        "OTHER_NONCURRENT_LIAB": "other_noncurrent_liab", "OTHER_NONCURRENT_ASSET": "other_noncurrent_asset",
        "TAX_PAYABLE": "tax_payable", "DEFER_TAX_ASSET": "defer_tax_asset", "DEFER_TAX_LIAB": "defer_tax_liab",
        "CONTRACT_LIAB": "contract_liab", "ADVANCE_RECEIVABLES": "advance_receivables",
        "DEFER_INCOME": "defer_income", "TREASURY_SHARES": "treasury_shares",
        # priority-1b additions (exp21: GrLTNOA / lease / other operating items)
        "ACCOUNTS_PAYABLE": "accounts_payable", "NOTE_PAYABLE": "notes_payable",
        "NOTE_ACCOUNTS_PAYABLE": "note_accounts_payable", "CONTRACT_ASSET": "contract_asset",
        "NONCURRENT_LIAB_1YEAR": "noncurrent_liab_1year", "LEASE_LIAB": "lease_liab",
        "LONG_PREPAID_EXPENSE": "long_prepaid_expense", "INVEST_REALESTATE": "invest_realestate",
        "DEVELOP_EXPENSE": "develop_expense", "PREDICT_LIAB": "predict_liab",
        "LONG_PAYABLE": "long_payable", "SHORT_BOND_PAYABLE": "short_bond_payable",
        "USERIGHT_ASSET": "useright_asset", "NONCURRENT_ASSET_1YEAR": "noncurrent_asset_1year",
    },
    "income": {
        "TOTAL_OPERATE_INCOME": "revenue", "OPERATE_INCOME": "operate_income",
        "OPERATE_COST": "operate_cost", "OPERATE_PROFIT": "operate_profit", "TOTAL_PROFIT": "total_profit",
        "INCOME_TAX": "income_tax", "NETPROFIT": "net_profit", "PARENT_NETPROFIT": "parent_net_profit",
        "DEDUCT_PARENT_NETPROFIT": "deducted_parent_net_profit", "SALE_EXPENSE": "sale_expense",
        "MANAGE_EXPENSE": "manage_expense", "RESEARCH_EXPENSE": "research_expense",
        "FINANCE_EXPENSE": "finance_expense", "BASIC_EPS": "basic_eps",
        # priority-1 additions
        "FE_INTEREST_EXPENSE": "fe_interest_expense",
    },
    "cashflow": {
        "NETCASH_OPERATE": "operating_cash_flow", "NETCASH_INVEST": "investing_cash_flow",
        "NETCASH_FINANCE": "financing_cash_flow", "CONSTRUCT_LONG_ASSET": "capex",
        "FA_IR_DEPR": "depreciation", "IA_AMORTIZE": "amortization",
        # priority-1 additions
        "ACCEPT_INVEST_CASH": "accept_invest_cash", "ASSIGN_DIVIDEND_PORFIT": "assign_dividend_profit",
        # priority-1b additions (exp21: deferred tax expense for Tax)
        "DEFER_TAX": "defer_tax", "DT_ASSET_REDUCE": "dt_asset_reduce", "DT_LIAB_ADD": "dt_liab_add",
    },
}
REPORT_SUFFIX = {"balance": "BALANCE", "income": "INCOME", "cashflow": "CASHFLOW"}
COMPANY_TYPES = ("G", "B", "S", "I")
YEARS = range(2005, 2027)
SORT = ("SECUCODE", "REPORT_DATE")


def _request(report: str, columns: str, flt: str, page: int) -> tuple[list[dict], int, int]:
    params = {"reportName": report, "columns": columns, "filter": flt, "pageNumber": str(page),
              "pageSize": str(PAGE_SIZE), "sortColumns": ",".join(SORT), "sortTypes": "1,1",
              "source": "WEB", "client": "WEB"}
    last: Exception | None = None
    for attempt in range(5):
        try:
            r = requests.get(URL, params=params, headers=HEADERS, timeout=60)
            r.raise_for_status()
            j = r.json()
            if not j.get("success"):
                msg = str(j.get("message") or "")
                if "返回数据为空" in msg:
                    return [], 0, 0
                raise ValueError(f"{report} rejected: {msg}")
            res = j.get("result") or {}
            return list(res.get("data") or []), int(res.get("pages") or 0), int(res.get("count") or 0)
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"{report} {flt} page {page}: {last}")


def schema_columns(report: str) -> list[str]:
    rows, _, _ = _request(report, "ALL", f"(REPORT_DATE>='2025-12-01')(REPORT_DATE<'2026-01-01'){A_SHARE_TYPES}", 1)
    if not rows:
        rows, _, _ = _request(report, "ALL", f"(REPORT_DATE>='2010-01-01')(REPORT_DATE<'2011-01-01'){A_SHARE_TYPES}", 1)
    return list(rows[0].keys()) if rows else []


def collect_window(report: str, columns: str, flt: str) -> pd.DataFrame:
    for attempt in range(3):
        rows, pages, count = _request(report, columns, flt, 1)
        if pages > 1:
            with ThreadPoolExecutor(max_workers=PAGE_WORKERS) as pool:
                parts = list(pool.map(lambda p: _request(report, columns, flt, p), range(2, pages + 1)))
            for data, _, _ in parts:
                rows.extend(data)
        frame = pd.DataFrame(rows)
        if frame.empty:
            return frame
        frame = frame.drop_duplicates(ignore_index=True)
        if not count or len(frame) >= count:
            return frame
        print(f"  short {report} {flt}: {len(frame)}/{count}, retry {attempt + 1}", flush=True)
        time.sleep(2)
    raise RuntimeError(f"{report} {flt}: collected {len(frame)} of {count}")


def main() -> None:
    out_dir = Path(__file__).resolve().parent / "data4"
    only = sys.argv[1] if len(sys.argv) > 1 else None
    for statement, mapping in FIELDS.items():
        if only and only != statement:
            continue
        all_parts = []
        for ctype in COMPANY_TYPES:
            report = f"RPT_F10_FINANCE_{ctype}{REPORT_SUFFIX[statement]}"
            schema = schema_columns(report)
            vendor_cols = [v for v in mapping if v in schema]
            missing = [v for v in mapping if v not in schema]
            cols = ["SECURITY_CODE", "REPORT_DATE", "REPORT_TYPE", "NOTICE_DATE", "UPDATE_DATE"] + vendor_cols
            print(f"{report}: {len(vendor_cols)} fields, missing {missing}", flush=True)

            def one_year(year: int) -> pd.DataFrame:
                flt = f"(REPORT_DATE>='{year}-01-01')(REPORT_DATE<'{year + 1}-01-01'){A_SHARE_TYPES}"
                df = collect_window(report, ",".join(cols), flt)
                if not df.empty:
                    df["company_type"] = ctype
                return df

            with ThreadPoolExecutor(max_workers=WINDOW_WORKERS) as pool:
                parts = list(pool.map(one_year, YEARS))
            parts = [p for p in parts if not p.empty]
            frame = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
            print(f"  {report}: {len(frame)} rows", flush=True)
            all_parts.append(frame)

        full = pd.concat(all_parts, ignore_index=True)
        full = full.rename(columns=dict(META)).rename(columns=mapping)
        for c in ("report_date", "notice_date", "update_date"):
            full[c] = pd.to_datetime(full[c], errors="coerce").dt.strftime("%Y-%m-%d")
        dup = full.duplicated(["symbol", "report_date", "company_type"]).sum()
        full = full.drop_duplicates(["symbol", "report_date", "company_type"], keep="first")
        cols_out = ["symbol", "report_date", "report_type", "company_type", "notice_date", "update_date"] + \
            list(mapping.values())
        full = full.reindex(columns=cols_out).sort_values(["symbol", "report_date", "company_type"])
        path = out_dir / f"fin_{statement}_ext_q.csv"
        full.to_csv(path, index=False, encoding="utf-8")
        print(f"saved {path}: {len(full)} rows, dup dropped {dup}, "
              f"{full['report_date'].min()} .. {full['report_date'].max()}, {full['symbol'].nunique()} symbols",
              flush=True)


if __name__ == "__main__":
    main()
