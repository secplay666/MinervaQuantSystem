"""Run the OSAP portfolio method (ported in osap_port.py) once on our A-share factor panel.

    python research/osap/run_osap_on_ashare.py research/factor_check/data/panel.npz research/osap/data

Uses the 27 processed factors of the strategy panel (direction applied, higher = better), the 1,800-name
universe and ret_1m_oo (open after the month end to the open after the next month end).  Decile sort
(q_cut = 0.1), equal weight, signal of month t earns the return of month t+1, LS = top decile - bottom
decile, t-stat = mean/sd*sqrt(n) (OSAP's sumportmonth formula, not our Newey-West t).

Writes osap_method_ashare_monthly.csv (month x factor: ls, top, bottom, N) and
osap_method_ashare_summary.csv (factor x period).
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from osap_port import ls_series, tstat


def main() -> None:
    panel_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("research/factor_check/data/panel.npz")
    out_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("research/osap/data")
    out_dir.mkdir(parents=True, exist_ok=True)
    panel = np.load(panel_path, allow_pickle=True)
    sessions, rows = panel["sessions"], panel["rows"]
    values, universe = panel["values"].astype(np.float64), panel["universe"]
    ret = panel["ret_1m_oo"].astype(np.float64)
    factors = [str(x) for x in panel["factors"]]
    months = np.array([str(sessions[r])[:7] for r in rows])

    out_rows = []
    for fi, f in enumerate(factors):
        res = ls_series(values[:, :, fi], ret, universe, q_cut=0.1, vw=False)
        df = pd.DataFrame({"month": months, **res})
        df["factor"] = f
        out_rows.append(df)
    allm = pd.concat(out_rows)
    allm.to_csv(out_dir / "osap_method_ashare_monthly.csv", index=False)

    def summ(df, start, end):
        x = df[(df.month >= start) & (df.month <= end)]
        ls = x["ls"].to_numpy()
        return dict(months=int(np.isfinite(ls).sum()),
                    ls_mean=float(np.nanmean(ls)) * 100 if np.isfinite(ls).any() else np.nan,
                    tstat=tstat(ls), top=float(np.nanmean(x["top"])) * 100, bottom=float(np.nanmean(x["bottom"])) * 100,
                    nlong=float(x["nlong"].mean()), nshort=float(x["nshort"].mean()))

    summ_rows = []
    for f in factors:
        d = allm[allm.factor == f]
        for label, s, e in (("full", "2005-01", "2026-12"), ("2021-2023", "2021-01", "2023-12"),
                            ("2024-2026", "2024-01", "2026-12")):
            r = summ(d, s, e)
            r.update(factor=f, period=label)
            summ_rows.append(r)
    s = pd.DataFrame(summ_rows)
    s.to_csv(out_dir / "osap_method_ashare_summary.csv", index=False)
    pd.set_option("display.width", 250)
    print(s[s.period == "full"].round(3).to_string(index=False))


if __name__ == "__main__":
    main()
