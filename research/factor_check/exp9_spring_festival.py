"""Experiment 9 (2026-12-26): Spring Festival effect (Bilibili BV1j9VjztEN9).

Paper (Shenzhen A/B shares, 1993-2015): buy at the close of the 3rd-to-last trading day before the
Spring Festival, sell at the close of the first trading day after the holiday (3 daily returns:
T-1, T, T+1 where T = last pre-holiday session). Shenzhen A cumulative ~4%, average ~1.35%/day;
still profitable after deregulation but weaker. Video suggests testing other holidays the same way.

Tests on index closes (data2/index_bars.csv):
  primary  buy close(pos-2), sell close(pos+1)   [3 returns]
  alt_buy2 sell2  buy close(pos-1), sell close(pos+2)  [3 returns, shifted]
  alt_lastday  buy close(pos-1), sell close(pos)  [last pre-holiday day only]
  other holidays: 元旦 (Jan 1), 五一 (May 1), 国庆 (Oct 1) with the same primary rule.
Baseline: unconditional mean of every 3-day close-to-close return in the same sample.

Usage: python exp9_spring_festival.py [data_dir] [data2_dir]
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

CNY = {  # Spring Festival day (正月初一)
    1993: "1993-01-23", 1994: "1994-02-10", 1995: "1995-01-31", 1996: "1996-02-19",
    1997: "1997-02-07", 1998: "1998-01-28", 1999: "1999-02-16", 2000: "2000-02-05",
    2001: "2001-01-24", 2002: "2002-02-12", 2003: "2003-02-01", 2004: "2004-01-22",
    2005: "2005-02-09", 2006: "2006-01-29", 2007: "2007-02-18", 2008: "2008-02-07",
    2009: "2009-01-26", 2010: "2010-02-14", 2011: "2011-02-03", 2012: "2012-01-23",
    2013: "2013-02-10", 2014: "2014-01-31", 2015: "2015-02-19", 2016: "2016-02-08",
    2017: "2017-01-28", 2018: "2018-02-16", 2019: "2019-02-05", 2020: "2020-01-25",
    2021: "2021-02-12", 2022: "2022-02-01", 2023: "2023-01-22", 2024: "2024-02-10",
    2025: "2025-01-29", 2026: "2026-02-17", 2027: "2027-02-06",
}


def tstat(x: np.ndarray) -> float:
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if len(x) < 3 or x.std() == 0:
        return float("nan")
    return float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x))))


def holiday_returns(dates: np.ndarray, close: np.ndarray, holiday_dates):
    """dates: np.array of 'YYYY-MM-DD' strings (sorted); holiday_dates: list of 'YYYY-MM-DD'."""
    out = []
    for hd in holiday_dates:
        pos = int(np.searchsorted(dates, hd, side="left")) - 1  # last session strictly before hd
        if pos - 2 < 0 or pos + 2 >= len(dates):
            continue
        out.append({
            "holiday": hd, "year": int(hd[:4]),
            "T": dates[pos], "T_m2": dates[pos - 2], "T_m1": dates[pos - 1],
            "T_p1": dates[pos + 1], "T_p2": dates[pos + 2],
            "primary": close[pos + 1] / close[pos - 2] - 1,
            "alt_buy2_sell2": close[pos + 2] / close[pos - 1] - 1,
            "alt_lastday": close[pos] / close[pos - 1] - 1,
            "pre_only": close[pos] / close[pos - 2] - 1,
            "post_only": close[pos + 1] / close[pos] - 1,
        })
    return pd.DataFrame(out)


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "data"
    data2_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent / "data2"
    ib = pd.read_csv(data2_dir / "index_bars.csv", usecols=["symbol", "name", "trade_date", "close"])
    ib["trade_date"] = ib["trade_date"].astype(str).str[:10]
    syms = ["sz399001", "sh000001", "sh000300", "sh000905", "sz399006"]
    names = ib.drop_duplicates("symbol").set_index("symbol")["name"].to_dict()
    print("index names:", {s: names.get(s) for s in syms})

    cny = [CNY[y] for y in sorted(CNY)]
    other = {
        "元旦": [f"{y}-01-01" for y in range(2005, 2027)],
        "五一": [f"{y}-05-01" for y in range(2005, 2027)],
        "国庆": [f"{y}-10-01" for y in range(2005, 2027)],
    }

    all_out = []
    for s in syms:
        d = ib[ib.symbol == s].sort_values("trade_date")
        if len(d) < 500:
            continue
        dates = d.trade_date.to_numpy()
        close = d.close.astype(float).to_numpy()
        base = close[3:] / close[:-3] - 1
        r = holiday_returns(dates, close, cny)
        r["symbol"] = s
        all_out.append(r)
        print(f"\n=== {s} {names.get(s)}  Spring Festival, primary (buy T-2 close, sell T+1 close) ===")
        print(f"  sample {r.year.min()}-{r.year.max()}, n={len(r)}, mean {r.primary.mean()*100:+.2f}%, "
              f"median {r.primary.median()*100:+.2f}%, win {(r.primary>0).mean()*100:.0f}%, t={tstat(r.primary):+.2f}, "
              f"cum {(np.prod(1+r.primary)-1)*100:+.1f}%")
        print(f"  unconditional 3-day return mean {base.mean()*100:+.2f}% (median {np.median(base)*100:+.2f}%)")
        for label, a, b in (("1993-2004", 1993, 2004), ("2005-2015", 2005, 2015), ("2016-2026", 2016, 2026),
                            ("2005-2026", 2005, 2026), ("all", 1990, 2030)):
            w = r[(r.year >= a) & (r.year <= b)]
            if len(w) < 3:
                continue
            print(f"  {label}: n={len(w)} mean {w.primary.mean()*100:+.2f}% median {w.primary.median()*100:+.2f}% "
                  f"win {(w.primary>0).mean()*100:.0f}% t={tstat(w.primary):+.2f} cum {(np.prod(1+w.primary)-1)*100:+.1f}%")
        for col in ("alt_buy2_sell2", "alt_lastday", "pre_only", "post_only"):
            w = r[r.year >= 2005]
            print(f"  [2005-2026] {col}: mean {w[col].mean()*100:+.2f}% win {(w[col]>0).mean()*100:.0f}% "
                  f"t={tstat(w[col]):+.2f}")

    R = pd.concat(all_out, ignore_index=True)
    R.to_csv(data_dir / "exp9_spring_festival.csv", index=False)

    print("\n=== per-year primary return (%) ===")
    piv = R.pivot(index="year", columns="symbol", values="primary") * 100
    print(piv.round(2).to_string())

    print("\n=== other holidays, same primary rule (buy T-2, sell T+1), 2005-2026 ===")
    for s in ["sz399001", "sh000001", "sh000300"]:
        d = ib[ib.symbol == s].sort_values("trade_date")
        if len(d) < 500:
            continue
        dates = d.trade_date.to_numpy()
        close = d.close.astype(float).to_numpy()
        base = close[3:] / close[:-3] - 1
        for hname, hd in other.items():
            r = holiday_returns(dates, close, hd)
            r = r[(r.year >= 2005) & (r.year <= 2026)]
            print(f"  {s} {hname}: n={len(r)} mean {r.primary.mean()*100:+.2f}% win {(r.primary>0).mean()*100:.0f}% "
                  f"t={tstat(r.primary):+.2f}  (unconditional 3-day {base[dates[3:]>='2005'] .mean()*100 if False else base.mean()*100:+.2f}%)")


if __name__ == "__main__":
    main()
