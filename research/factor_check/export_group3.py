"""Third group (2026-12-27): daily inputs for the OSAP first-batch price factors.

Run on the server (read-only):

    cd ~/L1/MinervaQuantSystem && PYTHONPATH=src .venv/bin/python \
        ~/L1/research/factor_check/export_group3.py data/market.duckdb ~/L1/research/factor_check/data3

Outputs in out_dir:
  daily_close.npz   aligned to panel.npz sessions / symbols / rows
     close       [T, N] float32  hfq close of every session (NaN where the stock has no bar)
     uclose_m    [M, N] float32  unadjusted close of the stock's last bar inside the month that ends at the
                                  row (NaN if the stock has no bar in that month) -- the `prc` of the
                                  month-end observation in OSAP's TrendFactor
     ind2_id     [M, N] int16    index into ind2_names: Shenwan L2 (point in time, -1 = unclassified)
     bp_raw      [M, N] float32  raw book-to-price of the production bp factor (raw.npy of the factor cache)
                                  for the FF3 proxy (HML)
  ind2_names    [K]        Shenwan L2 names
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa


def last_non_nan(window: np.ndarray) -> np.ndarray:
    """[L, N] -> [N]: last finite value along axis 0 (NaN when the column has none)."""
    finite = np.isfinite(window)
    rev = finite[::-1]
    any_ = rev.any(axis=0)
    first = np.argmax(rev, axis=0)
    out = window[::-1][first, np.arange(window.shape[1])]
    return np.where(any_, out, np.nan)


def main() -> None:
    database, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    panel_path = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(__file__).resolve().parent / "data" / "panel.npz"
    cache_dir = Path(sys.argv[4]) if len(sys.argv) > 4 else Path(__file__).resolve().parent / "data" / "cache"
    started = time.time()
    panel = np.load(panel_path, allow_pickle=True)
    sessions = pd.to_datetime(pd.Series(panel["sessions"]))
    symbols = [str(s) for s in panel["symbols"]]
    rows = np.asarray(panel["rows"], dtype=np.int64)
    T, N = len(sessions), len(symbols)
    print(f"panel: {T} sessions x {N} symbols, {len(rows)} month-end rows", flush=True)

    con = duckdb.connect(str(database), read_only=True)
    day = (sessions.values.astype("datetime64[D]") - np.datetime64("1970-01-01")).astype(np.int64)
    day_to_i = {int(d): i for i, d in enumerate(day)}

    # -- daily close matrices ------------------------------------------------------------------------------
    q = """SELECT symbol, CAST(trade_date AS DATE) AS d, close, hfq_close FROM daily_bars_adjusted"""
    tbl = con.execute(q).to_arrow_table()
    sym_dict = tbl.column("symbol").combine_chunks().dictionary_encode()
    si = sym_dict.indices.to_numpy().astype(np.int64)
    names = sym_dict.dictionary.to_pylist()
    di = tbl.column("d").combine_chunks().cast(pa.int32()).to_numpy().astype(np.int64)
    raw_close = tbl.column("close").combine_chunks().to_numpy(zero_copy_only=False).astype(np.float32)
    hfq_close = tbl.column("hfq_close").combine_chunks().to_numpy(zero_copy_only=False).astype(np.float32)
    print(f"daily bars loaded: {len(si)} rows, {len(names)} symbols, {time.time() - started:.0f}s", flush=True)

    col = np.full(len(names), -1, dtype=np.int64)
    pidx = {s: j for j, s in enumerate(symbols)}
    for j, nm in enumerate(names):
        col[j] = pidx.get(nm, -1)
    keep = col[si] >= 0
    si, di, raw_close, hfq_close = col[si[keep]], di[keep], raw_close[keep], hfq_close[keep]
    ud = np.unique(di)
    dmap = np.full(int(di.max()) + 2, -1, dtype=np.int64)
    for d in ud:
        dmap[d] = day_to_i.get(int(d), -1)
    ti = dmap[di]
    good = ti >= 0
    si, ti, raw_close, hfq_close = si[good], ti[good], raw_close[good], hfq_close[good]

    CLOSE = np.full((T, N), np.nan, dtype=np.float32)
    UCLOSE = np.full((T, N), np.nan, dtype=np.float32)
    CLOSE[ti, si] = hfq_close
    UCLOSE[ti, si] = raw_close
    del raw_close, hfq_close, si, ti
    print(f"matrices filled, {time.time() - started:.0f}s", flush=True)

    # -- month-end unadjusted close: last bar inside the calendar month -------------------------------------
    m = len(rows)
    uclose_m = np.full((m, N), np.nan, dtype=np.float32)
    sess_dates = sessions.values.astype("datetime64[D]")
    ym = sess_dates.astype("datetime64[M]")
    for k, r in enumerate(rows):
        start = r
        while start > 0 and ym[start - 1] == ym[r]:
            start -= 1
        uclose_m[k] = last_non_nan(UCLOSE[start:r + 1])
    del UCLOSE
    print(f"month-end unadjusted close done, {time.time() - started:.0f}s", flush=True)

    # -- Shenwan L2 (point in time) -------------------------------------------------------------------------
    ind = con.execute("SELECT symbol, start_date, end_date, l1_code, l2_name FROM industry_sw").fetchdf()
    ind["start_date"] = pd.to_datetime(ind["start_date"])
    ind["end_date"] = pd.to_datetime(ind["end_date"])
    ind["l2_key"] = ind["l1_code"].astype(str) + "|" + ind["l2_name"].astype(str)
    codes2 = sorted(ind["l2_key"].dropna().unique())
    code2_i = {c: j for j, c in enumerate(codes2)}
    ind2_id = np.full((m, N), -1, dtype=np.int16)
    for k, r in enumerate(rows):
        d = sess_dates[r]
        w = ind[(ind["start_date"].values <= d) & (ind["end_date"].isna() | (ind["end_date"].values > d))]
        if w.empty:
            continue
        w = w.drop_duplicates("symbol", keep="last")
        for sym, c in zip(w["symbol"], w["l2_key"]):
            j = pidx.get(str(sym))
            if j is not None and c in code2_i:
                ind2_id[k, j] = code2_i[c]
    print(f"industry L2 done: {len(codes2)} groups, {time.time() - started:.0f}s", flush=True)

    # -- raw bp from the factor cache ----------------------------------------------------------------------
    bp_raw = None
    for man in sorted(cache_dir.glob("*/manifest.json")):
        meta = json.loads(man.read_text())
        if meta.get("factor") == "bp" and list(meta.get("shape", [])) == [m, N]:
            bp_raw = np.load(man.parent / "raw.npy").astype(np.float32)
            print(f"raw bp: {man.parent.name}, {time.time() - started:.0f}s", flush=True)
            break
    if bp_raw is None:
        print("WARNING: raw bp not found in cache", flush=True)

    arrays = dict(rows=rows, close=CLOSE, uclose_m=uclose_m, ind2_id=ind2_id,
                  ind2_names=np.array(codes2), bp_raw=bp_raw if bp_raw is not None else np.full((m, N), np.nan, np.float32))
    np.savez_compressed(out_dir / "daily_close.npz", **arrays)
    print(f"saved {out_dir / 'daily_close.npz'}, {time.time() - started:.0f}s", flush=True)


if __name__ == "__main__":
    main()
