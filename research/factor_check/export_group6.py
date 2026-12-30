"""Sixth export (2026-12-29): the Shenwan industry table with all three levels (point in time), for the
Herf / HerfAsset / HerfBE signals of OSAP (proxy for the three-digit SIC of the original papers).

Run on the server (read-only), one output per call; the CSV goes to stdout:

    cd ~/L1/MinervaQuantSystem && nice -n 10 ionice -c 3 .venv/bin/python - \
        <mode> data/market.duckdb < export_group6.py > out.csv

modes:
  industry_sw  symbol, start_date, end_date, sw_version, l1_code, l1_name, l2_name, l3_name
               (12,950 rows; l2_name / l3_name are NULL for the rows that start before 2014)
"""

from __future__ import annotations

import sys

import duckdb

QUERIES = {
    "industry_sw": """
        SELECT symbol, CAST(start_date AS DATE) AS start_date, CAST(end_date AS DATE) AS end_date,
               sw_version, l1_code, l1_name, l2_name, l3_name
        FROM industry_sw
        ORDER BY symbol, start_date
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
