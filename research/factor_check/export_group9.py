"""Ninth export (2026-12-30): the adjustment factor behind daily_bars_adjusted, for the raw-price robustness
check of the OSAP BidAskSpread signal (the Corwin-Schultz prep script of the library compares the previous
close with today's high / low, which only makes sense in unadjusted prices).

Run on the server (read-only), one output per call; the CSV goes to stdout:

    cd ~/L1/MinervaQuantSystem && nice -n 10 ionice -c 3 .venv/bin/python - \
        <mode> data/market.duckdb < export_group9.py > out.csv

modes:
  schema   column names and types of daily_bars and daily_bars_adjusted (probe)
  factors  symbol, trade_date, factor for the first row of every symbol and for every (symbol, trade_date) at
           which the factor differs from the previous row of the same symbol; the factor is constant in
           between, so the reader rebuilds the full path by carrying the last value forward.
           (empty cell = NULL)
"""
from __future__ import annotations

import sys

import duckdb

FACTOR_COLUMNS = ("adj_factor", "hfq_factor", "adjust_factor", "factor", "adj_factor_hfq", "cum_factor")


def main() -> None:
    mode = sys.argv[1]
    database = sys.argv[2] if len(sys.argv) > 2 else "data/market.duckdb"
    con = duckdb.connect(database, read_only=True)
    if mode == "schema":
        for table in ("daily_bars", "daily_bars_adjusted"):
            print(f"-- {table}")
            for row in con.execute(f"DESCRIBE {table}").fetchall():
                print("  ", row[0], row[1])
        return
    if mode != "factors":
        raise SystemExit(f"unknown mode {mode!r}")
    cols = {r[0] for r in con.execute("DESCRIBE daily_bars_adjusted").fetchall()}
    fac = next((c for c in FACTOR_COLUMNS if c in cols), None)
    if fac is None:
        raise SystemExit("no adjustment-factor column in daily_bars_adjusted: " + ", ".join(sorted(cols)))
    query = f"""
        WITH f AS (
            SELECT symbol, trade_date, {fac} AS factor,
                   lag({fac}) OVER (PARTITION BY symbol ORDER BY trade_date) AS prev
            FROM daily_bars_adjusted
        )
        SELECT symbol, CAST(trade_date AS DATE) AS trade_date, factor
        FROM f
        WHERE prev IS NULL OR factor IS NULL OR prev IS NULL
           OR abs(factor - prev) > 1e-12 * greatest(abs(factor), abs(prev))
        ORDER BY symbol, trade_date
    """
    rel = con.execute(query)
    names = [d[0] for d in rel.description]
    rows = rel.fetchall()
    print(",".join(names))
    for row in rows:
        print(",".join("" if v is None else str(v) for v in row))
    print(f"factor column: {fac}; {len(rows)} rows exported", file=sys.stderr)
    print(con.execute(f"SELECT count(*), count(DISTINCT symbol), min({fac}), max({fac}), "
                      f"count(*) FILTER (WHERE {fac} IS NULL) FROM daily_bars_adjusted").fetchone(), file=sys.stderr)


if __name__ == "__main__":
    main()
