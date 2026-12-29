"""Experiment 26d (2026-12-29): is the ExchSwitch proxy only a small-cap effect?

ExchSwitch is identically zero inside the production pool (no name there is younger than 12 months), so the
family signal has no evaluated month on the pool. On the wider "listed" universe the check ExchSwitch_main
(NEEQ-quoted companies that listed on a main board within the last 12 months, Beijing Stock Exchange
excluded) shows the event group underperforming by about 1%/month. The event names are tiny (median float
cap around 10 亿 against 68 亿 for the rest of the market), so this script repeats the comparison on
next-month returns residualised each month against ln(float cap), and against ln(float cap) + board dummies.

Writes data/exp26_exch_size.csv.

Usage: python exp26_exch_check.py
"""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from exp26_osap_event import MIN_GROUP, MIN_POOL, listed_universe, nw_tstat

HERE = Path(__file__).resolve().parent
SPECS = ("raw", "~lncap", "~lncap+board")


def main() -> None:
    data = HERE / "data"
    panel = np.load(data / "panel.npz", allow_pickle=True)
    sig = np.load(data / "exp26_signals.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    symbols = np.array([str(s) for s in panel["symbols"]])
    cap = panel["float_cap"].astype(np.float64)
    ret = panel["ret_1m_oo"].astype(np.float64)
    me = pd.to_datetime([str(s) for s in sessions[rows]])
    listed_u, inst = listed_universe(me, symbols, cap, ret)
    board = pd.get_dummies(inst.board, dtype=float).to_numpy()

    out = []
    for name in ("ExchSwitch", "ExchSwitch_main"):
        s = sig[name].astype(np.float64)
        series = {spec: [] for spec in SPECS}
        caps = []
        for k in range(len(months)):
            base = listed_u[k] & np.isfinite(s[k])
            if base.sum() < MIN_POOL:
                continue
            idx = np.flatnonzero(base)
            ev = s[k, idx] == -1.0                 # the event; the OSAP sign is -1
            if ev.sum() < MIN_GROUP or (~ev).sum() < MIN_GROUP:
                continue
            y = ret[k, idx]
            caps.append((float(np.median(cap[k, idx][ev])), float(np.median(cap[k, idx][~ev]))))
            for spec in SPECS:
                if spec == "raw":
                    e = y
                else:
                    cols = [np.ones(len(idx)), np.log(cap[k, idx])]
                    if spec.endswith("board"):
                        b = board[idx]
                        b = b[:, b.sum(axis=0) > 0][:, 1:]
                        if b.shape[1]:
                            cols.append(b)
                    X = np.column_stack(cols)
                    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
                    e = y - X @ beta
                series[spec].append((months[k], float(e[~ev].mean() - e[ev].mean())))
        c = np.array(caps)
        for spec in SPECS:
            ser = sorted(series[spec])
            v = np.array([x[1] for x in ser]) * 100
            out.append({"signal": name, "spec": spec, "months": len(v),
                        "first": ser[0][0] if ser else None, "last": ser[-1][0] if ser else None,
                        "diff_mean": float(v.mean()) if len(v) else np.nan, "diff_t": nw_tstat(v),
                        "event_cap_med_yi": float(np.median(c[:, 0]) / 1e8) if len(c) else np.nan,
                        "rest_cap_med_yi": float(np.median(c[:, 1]) / 1e8) if len(c) else np.nan})
    O = pd.DataFrame(out)
    O.to_csv(data / "exp26_exch_size.csv", index=False)
    pd.set_option("display.width", 200)
    print(O.round(3).to_string(index=False))
    print("\nwrote data/exp26_exch_size.csv")


if __name__ == "__main__":
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    main()
