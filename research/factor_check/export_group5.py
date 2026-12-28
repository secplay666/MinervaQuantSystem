"""Fifth group (2026-12-28): data supplements for the remaining OSAP signals.

Run on the server (read-only), one output per call; the CSV goes to stdout:

    cd ~/L1/MinervaQuantSystem && nice -n 10 ionice -c 3 .venv/bin/python - \
        <mode> data/market.duckdb < export_group5.py > out.csv

modes:
  monthly_trading   symbol x month aggregates from daily_bars
                      month, symbol, n_bars, n_zero_vol, vol_sum (shares), amt_sum (CNY),
                      tr_sum, tr_mean (turnover_rate_pct), illiq_daily_mean
                      (avg |pct_change|/100 / turnover_cny), amp_mean (amplitude_pct)
  instruments       security_master listing dates
                      symbol, name, exchange, board, security_type, list_date, delist_date, status
  fin_balance_q     quarterly balance sheet, all report types (2016-03-31..2026-09-30)
  fin_cashflow_q    quarterly cash flow, all report types (2016-03-31..2026-09-30)
"""

from __future__ import annotations

import sys

import duckdb

META = "symbol, CAST(report_date AS DATE) AS report_date, report_type, company_type, notice_date, update_date, version"
BALANCE = ["total_assets", "total_liabilities", "total_equity", "parent_equity", "minority_equity",
           "other_equity_instruments", "preferred_shares", "perpetual_bonds", "share_capital", "cash",
           "accounts_receivable", "inventory", "goodwill", "current_assets", "current_liabilities",
           "short_loans", "long_loans", "bonds_payable"]
CASHFLOW = ["operating_cash_flow", "investing_cash_flow", "financing_cash_flow", "capex", "depreciation",
            "amortization"]

QUERIES = {
    "monthly_trading": """
        SELECT CAST(date_trunc('month', trade_date) AS DATE) AS month,
               symbol,
               count(*) AS n_bars,
               sum(CASE WHEN volume_shares = 0 THEN 1 ELSE 0 END) AS n_zero_vol,
               sum(volume_shares) AS vol_sum,
               sum(turnover_cny) AS amt_sum,
               sum(turnover_rate_pct) AS tr_sum,
               avg(turnover_rate_pct) AS tr_mean,
               avg(CASE WHEN turnover_cny > 0 THEN abs(pct_change) / 100.0 / turnover_cny END) AS illiq_daily_mean,
               avg(amplitude_pct) AS amp_mean
        FROM daily_bars
        GROUP BY 1, 2
        ORDER BY 1, 2
    """,
    "instruments": """
        SELECT symbol, name, exchange, board, security_type,
               CAST(list_date AS DATE) AS list_date, CAST(delist_date AS DATE) AS delist_date, status
        FROM security_master
        ORDER BY symbol
    """,
    "fin_balance_q": (f"SELECT {META}, {', '.join(BALANCE)} FROM fin_balance "
                      "ORDER BY symbol, report_date, report_type, company_type, version"),
    "fin_cashflow_q": (f"SELECT {META}, {', '.join(CASHFLOW)} FROM fin_cashflow "
                       "ORDER BY symbol, report_date, report_type, company_type, version"),
}


def main() -> None:
    mode = sys.argv[1]
    database = sys.argv[2] if len(sys.argv) > 2 else "data/market.duckdb"
    con = duckdb.connect(database, read_only=True)
    rel = con.execute(QUERIES[mode])
    rel.write_csv(sys.stdout, header=True)


if __name__ == "__main__":
    main()
