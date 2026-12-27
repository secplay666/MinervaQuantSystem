"""Second group (2026-12-26): daily-derived inputs for the emeifeng second group.

Run on the server (read-only):

    cd ~/L1/MinervaQuantSystem && PYTHONPATH=src .venv/bin/python \
        ~/L1/research/factor_check/export_group2.py data/market.duckdb ~/L1/research/factor_check/data2

Outputs in out_dir:
  daily_monthly.npz   [251, 5901] arrays aligned to panel.npz rows / symbols
     ret5, ret21          close(t)/close(t-5 | t-21 sessions) - 1, hfq close, forward filled
     turn20, turn250      mean turnover_rate_pct over the last 20 / 250 sessions (>=80% bars)
     abn_turn_raw         turn20 / turn250
     turnvol20            std of turnover_rate_pct over the last 20 sessions
     ind_id               int16 index into ind_codes (SW L1 at the row date, -1 = unclassified)
     n_ann                number of financial-report notices whose reaction session r (first session
                          after notice_date) is in (rows[k-1], rows[k]]
     ann_ret1             sum of reaction-day returns close(r)/close(r-1)-1 over those notices
     ann_ret2             sum of close(r+1)/close(r-1)-1 over those notices
  announce_events.csv   one row per (symbol, notice_date): report_date, report_type, reaction_date,
                        gap = open(r)/close(r-1)-1, day_ret = close(r)/close(r-1)-1,
                        intraday = close(r)/open(r)-1
  index_bars.csv        every index_bars row
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa


def main() -> None:
    database, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    panel_path = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(__file__).resolve().parent / "data" / "panel.npz"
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

    # -- daily matrices ------------------------------------------------------------------------------------
    q = """SELECT symbol, CAST(trade_date AS DATE) AS d, hfq_open, hfq_close, turnover_rate_pct
           FROM daily_bars_adjusted"""
    tbl = con.execute(q).to_arrow_table()
    sym_dict = tbl.column("symbol").combine_chunks().dictionary_encode()
    si = sym_dict.indices.to_numpy().astype(np.int64)
    names = sym_dict.dictionary.to_pylist()
    di = (tbl.column("d").combine_chunks().cast(pa.int32()).to_numpy().astype(np.int64))
    op = tbl.column("hfq_open").combine_chunks().to_numpy(zero_copy_only=False).astype(np.float32)
    cl = tbl.column("hfq_close").combine_chunks().to_numpy(zero_copy_only=False).astype(np.float32)
    tv = tbl.column("turnover_rate_pct").combine_chunks().to_numpy(zero_copy_only=False).astype(np.float32)
    print(f"daily bars loaded: {len(si)} rows, {len(names)} symbols, {time.time() - started:.0f}s", flush=True)

    col = np.full(len(names), -1, dtype=np.int64)
    pidx = {s: j for j, s in enumerate(symbols)}
    for j, nm in enumerate(names):
        col[j] = pidx.get(nm, -1)
    keep = col[si] >= 0
    si, di, op, cl, tv = col[si[keep]], di[keep], op[keep], cl[keep], tv[keep]
    ok = np.array([d in day_to_i for d in np.unique(di)])
    ud = np.unique(di)
    dmap = np.full(int(di.max()) + 2, -1, dtype=np.int64)
    for d in ud:
        dmap[d] = day_to_i.get(int(d), -1)
    ti = dmap[di]
    good = ti >= 0
    si, ti, op, cl, tv = si[good], ti[good], op[good], cl[good], tv[good]

    OPEN = np.full((T, N), np.nan, dtype=np.float32)
    CLOSE = np.full((T, N), np.nan, dtype=np.float32)
    TURN = np.full((T, N), np.nan, dtype=np.float32)
    OPEN[ti, si] = op
    CLOSE[ti, si] = cl
    TURN[ti, si] = tv
    del op, cl, tv
    print(f"matrices filled, {time.time() - started:.0f}s", flush=True)

    # forward fill of the last close (suspended names keep their last close)
    idx = np.where(np.isfinite(CLOSE), np.arange(T)[:, None], 0)
    np.maximum.accumulate(idx, axis=0, out=idx)
    CFF = CLOSE[idx, np.arange(N)[None, :]]
    del idx
    print(f"close forward-filled, {time.time() - started:.0f}s", flush=True)

    # -- month-end arrays -----------------------------------------------------------------------------------
    m = len(rows)
    ret5 = np.full((m, N), np.nan, dtype=np.float32)
    ret21 = np.full((m, N), np.nan, dtype=np.float32)
    turn20 = np.full((m, N), np.nan, dtype=np.float32)
    turn250 = np.full((m, N), np.nan, dtype=np.float32)
    turnvol20 = np.full((m, N), np.nan, dtype=np.float32)
    for k, r in enumerate(rows):
        with np.errstate(invalid="ignore", divide="ignore"):
            ret5[k] = CFF[r] / CFF[r - 5] - 1.0
            ret21[k] = CFF[r] / CFF[r - 21] - 1.0
        for W, out in ((20, (turn20, turnvol20)), (250, (turn250, None))):
            win = TURN[r - W + 1: r + 1]
            cnt = np.isfinite(win).sum(axis=0)
            with np.errstate(invalid="ignore", divide="ignore"):
                mean = np.where(cnt >= 0.8 * W, np.nansum(win, axis=0) / np.maximum(cnt, 1), np.nan)
            out[0][k] = mean
            if out[1] is not None:
                with np.errstate(invalid="ignore", divide="ignore"):
                    var = np.where(cnt >= 0.8 * W, np.nansum((win - mean) ** 2, axis=0) / np.maximum(cnt, 1), np.nan)
                out[1][k] = np.sqrt(var)
    with np.errstate(invalid="ignore", divide="ignore"):
        abn_turn_raw = np.where(turn250 > 0, turn20 / turn250, np.nan).astype(np.float32)
    print(f"month-end arrays done, {time.time() - started:.0f}s", flush=True)

    # -- industry (SW L1, point in time) --------------------------------------------------------------------
    ind = con.execute("SELECT symbol, start_date, end_date, l1_code, l1_name FROM industry_sw").fetchdf()
    ind["start_date"] = pd.to_datetime(ind["start_date"])
    ind["end_date"] = pd.to_datetime(ind["end_date"])
    codes = sorted(ind["l1_code"].dropna().unique())
    code_i = {c: j for j, c in enumerate(codes)}
    ind_id = np.full((m, N), -1, dtype=np.int16)
    sess_dates = sessions.values.astype("datetime64[D]")
    for k, r in enumerate(rows):
        d = sess_dates[r]
        w = ind[(ind["start_date"].values <= d) & (ind["end_date"].isna() | (ind["end_date"].values > d))]
        if w.empty:
            continue
        w = w.drop_duplicates("symbol", keep="last")
        for sym, c in zip(w["symbol"], w["l1_code"]):
            j = pidx.get(str(sym))
            if j is not None and c in code_i:
                ind_id[k, j] = code_i[c]
    print(f"industry done, {time.time() - started:.0f}s", flush=True)

    # -- financial report announcements ----------------------------------------------------------------------
    ann = con.execute("""SELECT symbol, notice_date, report_date, report_type FROM fin_income
                         ORDER BY symbol, notice_date, report_date""").fetchdf()
    ann["notice_date"] = pd.to_datetime(ann["notice_date"])
    ann = ann.drop_duplicates(["symbol", "notice_date"], keep="first").reset_index(drop=True)
    nd = ann["notice_date"].values.astype("datetime64[D]")
    r_sess = np.searchsorted(sess_dates, nd, side="right")       # first session strictly after notice_date
    ann["r"] = r_sess
    ann["si"] = [pidx.get(str(s), -1) for s in ann["symbol"]]
    ann = ann[(ann["r"] < T) & (ann["si"] >= 0)].reset_index(drop=True)
    rr = ann["r"].to_numpy()
    ss = ann["si"].to_numpy()
    with np.errstate(invalid="ignore", divide="ignore"):
        prev_close = CFF[rr - 1, ss]
        gap = OPEN[rr, ss] / prev_close - 1.0
        day_ret = CLOSE[rr, ss] / prev_close - 1.0
        intraday = CLOSE[rr, ss] / OPEN[rr, ss] - 1.0
        nxt = np.where(rr + 1 < T, CFF[np.minimum(rr + 1, T - 1), ss] / prev_close - 1.0, np.nan)
    ann["reaction_date"] = [str(sess_dates[r])[:10] for r in rr]
    ann["gap"] = gap
    ann["day_ret"] = day_ret
    ann["intraday"] = intraday
    ann["ret2"] = nxt
    ann["report_date"] = pd.to_datetime(ann["report_date"]).dt.strftime("%Y-%m-%d")
    ann["notice_date"] = ann["notice_date"].dt.strftime("%Y-%m-%d")
    ann = ann[["symbol", "notice_date", "report_date", "report_type", "reaction_date", "gap", "day_ret", "intraday", "ret2"]]
    ann.to_csv(out_dir / "announce_events.csv", index=False)

    n_ann = np.zeros((m, N), dtype=np.float32)
    ann_ret1 = np.zeros((m, N), dtype=np.float32)
    ann_ret2 = np.zeros((m, N), dtype=np.float32)
    kk = np.searchsorted(rows, rr, side="left")
    inrange = (kk < m) & (rr > rows[np.maximum(kk - 1, 0)]) & (kk > 0)
    for k_, s_, d1, d2 in zip(kk[inrange], ss[inrange], day_ret[inrange], nxt[inrange]):
        n_ann[k_, s_] += 1
        if np.isfinite(d1):
            ann_ret1[k_, s_] += d1
        if np.isfinite(d2):
            ann_ret2[k_, s_] += d2
    print(f"announcements: {len(ann)} events, {inrange.sum()} assigned to months, {time.time() - started:.0f}s", flush=True)

    np.savez_compressed(
        out_dir / "daily_monthly.npz",
        rows=rows, ind_codes=np.array(codes), ind_names=np.array(sorted(set(ind["l1_name"].dropna()))),
        ret5=ret5, ret21=ret21, turn20=turn20, turn250=turn250, abn_turn_raw=abn_turn_raw, turnvol20=turnvol20,
        ind_id=ind_id, n_ann=n_ann, ann_ret1=ann_ret1, ann_ret2=ann_ret2,
    )
    ib = con.execute("SELECT * FROM index_bars ORDER BY symbol, trade_date").fetchdf()
    ib.to_csv(out_dir / "index_bars.csv", index=False)
    print(f"saved {out_dir}: {time.time() - started:.0f}s", flush=True)


if __name__ == "__main__":
    main()
