"""Fourth group (2026-12-27): annual financial-statement rows for the OSAP second batch
(accounting cluster 1: investment / expansion / accruals).

Run on the server (read-only):

    cd ~/L1/MinervaQuantSystem && PYTHONPATH=src nice -n 10 ionice -c 3 .venv/bin/python \
        ~/L1/research/factor_check/export_group4.py data/market.duckdb ~/L1/research/factor_check/data4

Outputs in out_dir (one row per symbol x report_date x company_type x version; annual reports only):
  fin_balance_fy.csv   symbol, report_date, company_type, notice_date, update_date, version, at ... (all
                       canonical balance fields)
  fin_income_fy.csv    revenue, operate_cost, net_profit, parent_net_profit (+ meta)
  fin_cashflow_fy.csv  operating_cash_flow, investing_cash_flow, financing_cash_flow, capex, depreciation,
                       amortization (+ meta)
"""

from __future__ import annotations

import sys
from pathlib import Path

import duckdb

META = "symbol, CAST(report_date AS DATE) AS report_date, company_type, notice_date, update_date, version"
BALANCE = ["total_assets", "total_liabilities", "total_equity", "parent_equity", "minority_equity",
           "other_equity_instruments", "preferred_shares", "perpetual_bonds", "share_capital", "cash",
           "accounts_receivable", "inventory", "goodwill", "current_assets", "current_liabilities",
           "short_loans", "long_loans", "bonds_payable"]
INCOME = ["revenue", "operate_cost", "net_profit", "parent_net_profit"]
CASHFLOW = ["operating_cash_flow", "investing_cash_flow", "financing_cash_flow", "capex", "depreciation",
            "amortization"]


def main() -> None:
    database, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(database), read_only=True)
    where = "WHERE month(report_date) = 12 AND report_type = '年报'"
    for statement, cols in (("balance", BALANCE), ("income", INCOME), ("cashflow", CASHFLOW)):
        q = (f"SELECT {META}, {', '.join(cols)} FROM fin_{statement} {where} "
             f"ORDER BY symbol, report_date, company_type, version")
        df = con.execute(q).fetchdf()
        path = out_dir / f"fin_{statement}_fy.csv"
        df.to_csv(path, index=False)
        print(f"{statement}: {len(df)} rows, {df.symbol.nunique()} symbols, "
              f"report_date {df.report_date.min()}..{df.report_date.max()}, versions "
              f"{df.version.value_counts().sort_index().to_dict()} -> {path}", flush=True)


if __name__ == "__main__":
    main()
