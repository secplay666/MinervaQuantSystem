"""exp23 report tables (2026-12-28): turn the exp23 CSV outputs into the markdown tables of
docs/research/factor-check12-2026-12.md.

Usage: python exp23_tables.py [out.md]     (default: data/exp23_tables.md)
Each table is preceded by a marker line `<!--NAME-->` so the report can be assembled by replacing the
markers with the tables.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
SEASON = ["MomSeasonShort", "MomSeason", "MomSeason06YrPlus", "MomSeason11YrPlus", "MomSeason16YrPlus",
          "Mom12mOffSeason", "MomOffSeason", "MomOffSeason06YrPlus", "MomOffSeason11YrPlus",
          "MomOffSeason16YrPlus"]
REST = ["Mom12m", "Mom6m", "MRreversal", "MomVol", "MomRev", "FirmAgeMom", "STreversal", "High52",
        "MaxRet", "RealizedVol", "IdioVol3F", "BetaFP", "PriceDelaySlope", "PriceDelayTstat", "Price",
        "Size", "AnnouncementReturn"]
FAMILY = SEASON + REST
CHECKS = [n + "_A" for n in SEASON] + ["FirmAgeMom_pool", "MomRev_noov", "AnnouncementReturn_shift",
                                      "AnnouncementReturn_zero"]
NOT_COUNTED = {"MomSeason16YrPlus", "MomOffSeason16YrPlus", "MomRev"}
PERIODS = ["2006-2012", "2013-2020", "2021-2023", "2024-2026"]


def f(x, nd: int = 2) -> str:
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "—"
    return f"{x:.{nd}f}"


def cell(a, b) -> str:
    """'a (b)' with an em dash when the value is missing."""
    if a is None or not np.isfinite(a):
        return "—"
    return f"{a:.2f}（{b:.2f}）" if np.isfinite(b) else f"{a:.2f}"


def table(header: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join(["---"] * len(header)) + "|"]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(out)


def main() -> None:
    out_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DATA / "exp23_tables.md"
    S = pd.read_csv(DATA / "exp23_summary.csv")
    IC = pd.read_csv(DATA / "exp23_ic_summary.csv")
    BH = pd.read_csv(DATA / "exp23_bh_ls.csv").set_index("signal")
    BHI = pd.read_csv(DATA / "exp23_bh_ic.csv").set_index("signal")
    DEC = pd.read_csv(DATA / "exp23_deciles.csv")
    CORR = pd.read_csv(DATA / "exp23_corr_existing.csv", index_col=0)
    INCR = pd.read_csv(DATA / "exp23_incr.csv")
    EX = pd.read_csv(DATA / "exp23_existing.csv")
    full = S[(S.period == "full") & (S.variant == "all_ew")].set_index("signal")
    icf = IC[IC.period == "full"].set_index("signal")

    parts: list[str] = []

    # -- T_full: family, full sample ----------------------------------------------------------------------
    rows = []
    for s in FAMILY:
        r, i = full.loc[s], icf.loc[s]
        q_ls = "—" if s in NOT_COUNTED else f"{BH.loc[s, 'bh_q_ls']:.4f}"
        q_ic = "—" if s in NOT_COUNTED else f"{BHI.loc[s, 'bh_q_ic']:.4f}"
        rows.append([s, str(int(r.months)), r["first"], str(int(r.n_med)), f(r.ls_mean), f(r.ls_t),
                     f(r.ls_pos, 1), f(r.ex_mean), f(r.ex_t), f(r.long_mean), f(r.short_mean),
                     f(i.ic_mean), f(i.ic_t), f(i.turnover, 1), q_ls, q_ic])
    parts.append("<!--T_FULL-->\n" + table(
        ["信号", "月数", "起始", "池中位", "多空", "t", "多空>0 %", "只做多超额", "t", "多头", "空头",
         "IC×100", "t", "换手 %", "批内 q 多空", "批内 q IC"], rows))

    # -- T_CHECKS -------------------------------------------------------------------------------------------
    rows = []
    for s in CHECKS:
        r, i = full.loc[s], icf.loc[s]
        rows.append([s, str(int(r.months)), r["first"], str(int(r.n_med)), f(r.ls_mean), f(r.ls_t),
                     f(r.ex_mean), f(r.ex_t), f(i.ic_mean), f(i.ic_t), f(i.turnover, 1)])
    parts.append("<!--T_CHECKS-->\n" + table(
        ["对照", "月数", "起始", "池中位", "多空", "t", "只做多超额", "t", "IC×100", "t", "换手 %"], rows))

    # -- T_VAR: three other weightings, full sample ----------------------------------------------------------
    rows = []
    for s in FAMILY:
        cells = []
        for v in ("all_vw", "ex20_ew", "large_ew"):
            r = S[(S.signal == s) & (S.period == "full") & (S.variant == v)]
            cells.append(cell(r.ls_mean.iloc[0], r.ls_t.iloc[0]) if len(r) else "—")
        rows.append([s] + cells)
    parts.append("<!--T_VAR-->\n" + table(["信号", "all_vw", "ex20_ew", "large_ew"], rows))

    # -- T_PER: LS and long-only excess by period -----------------------------------------------------------
    for key, cols in (("ls_mean", "ls_t"), ("ex_mean", "ex_t")):
        rows = []
        for s in FAMILY:
            cells = []
            for p in PERIODS:
                r = S[(S.signal == s) & (S.period == p) & (S.variant == "all_ew")]
                cells.append(cell(r[key].iloc[0], r[cols].iloc[0]) if len(r) else "—")
            rows.append([s] + cells)
        parts.append(f"<!--T_PER_{key}-->\n" + table(["信号"] + PERIODS, rows))

    # -- T_IC: rank IC by period -----------------------------------------------------------------------------
    rows = []
    for s in FAMILY:
        cells = []
        for p in PERIODS:
            r = IC[(IC.signal == s) & (IC.period == p)]
            cells.append(cell(r.ic_mean.iloc[0], r.ic_t.iloc[0]) if len(r) else "—")
        rows.append([s] + cells)
    parts.append("<!--T_IC-->\n" + table(["信号"] + PERIODS, rows))

    # -- T_DEC ----------------------------------------------------------------------------------------------
    rows = []
    for s in FAMILY:
        g = DEC[DEC.signal == s].groupby("decile")["ret"].mean() * 100
        if len(g) == 10:
            rows.append([s] + [f(g[d]) for d in range(1, 11)] + [f(g[10] - g[1])])
    parts.append("<!--T_DEC-->\n" + table(["信号"] + [f"D{d}" for d in range(1, 11)] + ["D10−D1"], rows))

    # -- T_CORR: five closest existing factors ---------------------------------------------------------------
    rows = []
    for s in FAMILY:
        row = CORR.loc[s].dropna()
        top = row.reindex(row.abs().sort_values(ascending=False).index).head(5)
        rows.append([s] + [f"{k} {v:+.1f}" for k, v in top.items()])
    # the header has 2 cells, so the five factors are joined inside one cell (a "|" would break the table)
    parts.append("<!--T_CORR-->\n" + table(
        ["信号", "最相关的 5 个现有因子（秩相关 ×100）"],
        [[r[0], " / ".join(r[1:])] for r in rows]))

    # -- T_INCR: residuals -----------------------------------------------------------------------------------
    rows = []
    for s in FAMILY + CHECKS:
        g = INCR[(INCR.signal == s) & (INCR.period == "full")].set_index("spec")
        cells = []
        for spec in ("~raw", "~close", "~raw27", "~all27"):
            if spec in g.index:
                r = g.loc[spec]
                cells.append(f"{r.ls_mean:.2f}（{r.ls_t:.2f}）/ {r.ic_mean:.2f}（{r.ic_t:.2f}）")
            else:
                cells.append("—")
        rows.append([s] + cells)
    parts.append("<!--T_INCR-->\n" + table(
        ["信号", "~raw", "~close", "~raw27", "~all27"], rows))

    # -- T_EXIST: the 27 existing factors on the same pool ---------------------------------------------------
    rows = []
    e = EX[EX.period == "full"].set_index("factor")
    for name in e.index:
        r = e.loc[name]
        rows.append([name, str(int(r.months)), cell(r.ls_mean, r.ls_t), cell(r.ex_mean, r.ex_t),
                     cell(r.ic_mean, r.ic_t)])
    parts.append("<!--T_EXIST-->\n" + table(
        ["现有因子", "月数", "多空（t）", "只做多超额（t）", "IC×100（t）"], rows))

    # -- T_COST: gross vs net after the project's fee schedule -----------------------------------------------
    COST = pd.read_csv(DATA / "exp23_cost.csv")
    cf = COST[COST.period == "full"].set_index("signal")
    rows = []
    for s in FAMILY:
        if s not in cf.index:
            rows.append([s] + ["—"] * 8)
            continue
        r = cf.loc[s]
        rows.append([s, str(int(r.months)), f(r.turn_long, 1), f(r.turn_short, 1), f(r.gross_ls),
                     cell(r.net_ls, r.net_ls_t), f(r.gross_ex), cell(r.net_ex, r.net_ex_t)])
    parts.append("<!--T_COST-->\n" + table(
        ["信号", "月数", "多头换手 %", "空头换手 %", "多空（毛）", "多空（净，t）", "只做多超额（毛）",
         "只做多超额（净，t）"], rows))
    focus = ["MomSeason06YrPlus", "MomSeason", "MomOffSeason", "MomOffSeason06YrPlus", "MomSeason11YrPlus",
             "STreversal", "RealizedVol", "IdioVol3F", "MaxRet"]
    rows = []
    for s in focus:
        for per in ("2013-2020", "2021-2023", "2024-2026"):
            r = COST[(COST.signal == s) & (COST.period == per)]
            if not len(r):
                continue
            r = r.iloc[0]
            rows.append([s, per, str(int(r.months)), f(r.turn_long, 1), f(r.gross_ls), cell(r.net_ls, r.net_ls_t),
                         f(r.gross_ex), cell(r.net_ex, r.net_ex_t)])
    parts.append("<!--T_COST_PER-->\n" + table(
        ["信号", "期间", "月数", "多头换手 %", "多空（毛）", "多空（净，t）", "只做多超额（毛）",
         "只做多超额（净，t）"], rows))

    # -- season tables ---------------------------------------------------------------------------------------
    txt = (DATA / "exp23_season_log.txt").read_text(encoding="utf-8")

    def between(a: str, b: str) -> str:
        i, j = txt.find(a), txt.find(b)
        return txt[i:j].strip() if i >= 0 and j > i else ""

    for marker, a, b in (("T_CAL", "=== 1.", "=== 2."), ("T_STRICT", "=== 2. strict", "--- 2b."),
                         ("T_PAIRED", "--- 2b.", "=== 3."), ("T_ALIGN", "=== 4.", "=== 5."),
                         ("T_POOLVSU", "=== 5.", "--- MomSeason06YrPlus")):
        parts.append(f"<!--{marker}-->\n```\n{between(a, b)}\n```")

    out_path.write_text("\n\n".join(parts) + "\n", encoding="utf-8")
    print(f"wrote {out_path} ({out_path.stat().st_size // 1024} KB, {len(parts)} tables)")


if __name__ == "__main__":
    main()
