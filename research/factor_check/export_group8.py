"""Eighth export (2026-12-30): the buyback plan table (buybacks) for the OSAP ShareRepurchase check, since
the cash-flow statement we have carries no repurchase-cash field (prstkc).

Run on the server (read-only), one output per call; the CSV goes to stdout:

    cd ~/L1/MinervaQuantSystem && nice -n 10 ionice -c 3 .venv/bin/python - \
        <mode> data/market.duckdb < export_group8.py > out.csv

modes:
  buybacks  plan_id, symbol, notice_date, latest_notice_date, update_date, progress, kind,
            amount_lower, amount_upper, done_amount, done_shares, start_date, end_date, finish_date
            (6,118 rows, one row per plan in its latest state; empty cell = NULL)
"""

from __future__ import annotations

import sys

import duckdb

QUERIES = {
    "buybacks": """
        SELECT plan_id, symbol, CAST(notice_date AS DATE) AS notice_date,
               CAST(latest_notice_date AS DATE) AS latest_notice_date, CAST(update_date AS DATE) AS update_date,
               progress, kind, amount_lower, amount_upper, done_amount, done_shares,
               CAST(start_date AS DATE) AS start_date, CAST(end_date AS DATE) AS end_date,
               CAST(finish_date AS DATE) AS finish_date
        FROM buybacks
        ORDER BY symbol, notice_date, plan_id
    """,
}


def main() -> None:
    mode = sys.argv[1]
    database = sys.argv[2] if len(sys.argv) > 2 else "data/market.duckdb"
    con = duckdb.connect(database, read_only=True)
    rel = con.execute(QUERIES[mode])
    cols = [d[0] for d in rel.description]
    print(",".join(cols))
    n = 0
    for row in rel.fetchall():
        print(",".join("" if v is None else str(v) for v in row))
        n += 1
    print(f"{n} rows", file=sys.stderr)


if __name__ == "__main__":
    main()
