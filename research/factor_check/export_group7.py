"""Seventh export (2026-12-30): daily open / high / low / close (hfq-adjusted) for the OSAP BidAskSpread
signal (Corwin-Schulz effective spread, Amihud & Mendelson 1986).

Run on the server (read-only); the npz goes to stdout:

    cd ~/L1/MinervaQuantSystem && nice -n 10 ionice -c 3 .venv/bin/python - data/market.duckdb \
        < export_group7.py > daily_ohlc.npz

The script writes nothing on the server. Output (numpy npz, compressed):
  dates    [T]     U10      every trade_date in daily_bars_adjusted, ascending
  symbols  [N]     U6       every symbol, ascending
  open     [T, N]  float32  hfq_open (NaN where the stock has no bar)
  high     [T, N]  float32  hfq_high
  low      [T, N]  float32  hfq_low
  close    [T, N]  float32  hfq_close
The matrices carry their own dates / symbols, so the reader aligns them by key, not by position.
"""

from __future__ import annotations

import sys
import time

import duckdb
import numpy as np
import pyarrow as pa

COLUMNS = ("open", "high", "low", "close")


def main() -> None:
    database = sys.argv[1] if len(sys.argv) > 1 else "data/market.duckdb"
    started = time.time()
    con = duckdb.connect(database, read_only=True)
    n_rows, n_pairs = con.execute(
        "SELECT count(*), count(DISTINCT (symbol, trade_date)) FROM daily_bars_adjusted").fetchone()
    if n_rows != n_pairs:
        raise SystemExit(f"duplicate (symbol, trade_date) rows: {n_rows} rows, {n_pairs} pairs")
    select = ", ".join(f"hfq_{c}" for c in COLUMNS)
    tbl = con.execute(
        f"SELECT symbol, CAST(trade_date AS DATE) AS d, {select} FROM daily_bars_adjusted").fetch_arrow_table()
    print(f"rows loaded: {tbl.num_rows} ({time.time() - started:.0f}s)", file=sys.stderr, flush=True)

    sym_col = tbl.column("symbol").combine_chunks().dictionary_encode()
    sym_idx = sym_col.indices.to_numpy().astype(np.int64)
    symbols = np.array(sym_col.dictionary.to_pylist(), dtype="<U6")
    order_s = np.argsort(symbols)
    rank_s = np.empty(len(symbols), dtype=np.int64)
    rank_s[order_s] = np.arange(len(symbols))
    sym_idx = rank_s[sym_idx]
    symbols = symbols[order_s]

    days = tbl.column("d").combine_chunks().cast(pa.int32()).to_numpy().astype(np.int64)
    uniq_days = np.unique(days)
    day_idx = np.searchsorted(uniq_days, days)
    dates = np.array(np.datetime64("1970-01-01") + uniq_days.astype("timedelta64[D]"),
                     dtype="datetime64[D]").astype("<U10")

    T, N = len(dates), len(symbols)
    out = {}
    for c in COLUMNS:
        v = tbl.column(f"hfq_{c}").combine_chunks().to_numpy(zero_copy_only=False).astype(np.float32)
        mat = np.full((T, N), np.nan, dtype=np.float32)
        mat[day_idx, sym_idx] = v
        out[c] = mat
        print(f"  {c} filled ({time.time() - started:.0f}s)", file=sys.stderr, flush=True)
    del tbl, day_idx, sym_idx

    fin = np.isfinite(out["high"])
    n_bad = int((out["high"][fin] < out["low"][fin]).sum())
    same = np.ones((T, N), dtype=bool)
    for c in COLUMNS:
        same &= np.isfinite(out[c]) == fin
    if int(fin.sum()) != n_rows or n_bad or not bool(same.all()):
        raise SystemExit(f"inconsistent cells: {int(fin.sum())} finite of {n_rows} rows, {n_bad} with high < low, "
                         f"{int((~same).sum())} with a different missing pattern")
    print(f"check: {int(fin.sum())} finite cells in all four columns, none with high < low; "
          f"dates {dates[0]}..{dates[-1]}", file=sys.stderr, flush=True)

    np.savez_compressed(sys.stdout.buffer, dates=dates, symbols=symbols, **out)
    sys.stdout.buffer.flush()
    print(f"done ({time.time() - started:.0f}s)", file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
