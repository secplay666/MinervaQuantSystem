"""Experiment 30f (2026-12-30): write docs/research/factor-check18-2026-12.md (the OSAP wrap-up batch:
Investment, NumEarnIncrease, OrgCap, ShareRepurchase, BidAskSpread) from the outputs of the exp30 scripts, so
that no number is typed by hand.

Usage: python exp30_report.py
"""
from __future__ import annotations

import glob
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import false_discovery_control, norm

from exp30_checks import COMMISSION, SLIPPAGE, round_trip_cost
from exp30_osap_final import (BINARY, CHECKS, FAMILY, MIN_GROUP, MIN_POOL, NQ, PERIODS, PRIMARY, REV_MIN,
                              SIGN, VARIANTS)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
D = HERE / "data"
DOC = ROOT / "docs" / "research" / "factor-check18-2026-12.md"
ORDER = ["NumEarnIncrease", "ShareRepurchase", "BidAskSpread", "Investment", "OrgCap"]


def f(v, n: int = 2) -> str:
    if pd.isna(v):
        return "-"
    s = f"{float(v):.{n}f}"
    if float(s) == 0:
        s = f"{0:.{n}f}"
    return s.replace("-", "−")


def table(header: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for r in rows:
        cells = [str(x) for x in r]
        assert len(cells) == len(header), f"row {cells} has {len(cells)} cells, header has {len(header)}"
        assert all("|" not in c for c in cells), f"pipe inside a cell: {cells}"
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def check(text: str, name: str) -> None:
    lines = text.splitlines()
    bad, in_table, width = 0, False, 0
    for ln in lines:
        if ln.startswith("|"):
            n = ln.count("|") - 1
            if not in_table:
                in_table, width = True, n
            elif n != width:
                bad += 1
        else:
            in_table = False
    assert bad == 0, f"{name}: {bad} malformed table rows"
    assert "%%" not in text, f"{name}: leftover placeholder"
    assert text.count("```") % 2 == 0, f"{name}: unbalanced code fence"
    print(f"{name}: {len(lines)} lines, {sum(1 for ln in lines if ln.startswith('|'))} table lines, 0 malformed")


def main() -> None:
    S = pd.read_csv(D / "exp30_summary.csv")
    I = pd.read_csv(D / "exp30_ic_summary.csv")
    C = pd.read_csv(D / "exp30_corr_existing.csv", index_col=0)
    BHL = pd.read_csv(D / "exp30_bh_ls.csv").set_index("signal")
    BHI = pd.read_csv(D / "exp30_bh_ic.csv").set_index("signal")
    CUMA = pd.read_csv(D / "exp30_bh_combined_add.csv")
    CUMR = pd.read_csv(D / "exp30_bh_combined_replace.csv")
    INC = pd.read_csv(D / "exp30_incr.csv")
    INCS = pd.read_csv(D / "exp30_incr_sample.csv")
    INCC = pd.read_csv(D / "exp30_incr_close.csv")
    INCB = pd.read_csv(D / "exp30_incr_binary.csv")
    COST = pd.read_csv(D / "exp30_cost.csv")
    HOLD = pd.read_csv(D / "exp30_hold.csv")
    GRP = pd.read_csv(D / "exp30_groups.csv")
    DEG = pd.read_csv(D / "exp30_degenerate.csv")
    RPS = pd.read_csv(D / "exp30_rawprice_summary.csv")
    RPI = pd.read_csv(D / "exp30_rawprice_ic.csv")
    facts = json.loads((D / "exp30_facts.json").read_text(encoding="utf-8"))
    rpf = json.loads((D / "exp30_rawprice_facts.json").read_text(encoding="utf-8"))
    sd = pd.read_csv(ROOT / "research" / "osap" / "SignalDoc.csv")
    rules = json.loads((ROOT / "configs" / "market_rules" / "cn_a_share.json").read_text(encoding="utf-8"))
    inv = json.loads((D / "exp29_inventory.json").read_text(encoding="utf-8"))

    # ---- consistency of the inputs ---------------------------------------------------------------------------
    keep = facts["counted_bh"]
    assert keep == FAMILY and facts["dropped_bh"] == {}
    assert set(FAMILY) | set(CHECKS) == set(S.signal)
    n_add, n_rep = len(CUMA), len(CUMR)
    n_add_osap = len(pd.read_csv(D / "exp30_bh_combined_add_osap.csv"))
    n_rep_osap = len(pd.read_csv(D / "exp30_bh_combined_replace_osap.csv"))
    assert (n_add, n_rep, n_add_osap, n_rep_osap) == (121, 118, 119, 116), (n_add, n_rep, n_add_osap, n_rep_osap)
    assert set(CUMA[CUMA.batch == "exp30"].signal) == set(FAMILY)
    assert set(CUMR[CUMR.batch == "exp30"].signal) == set(FAMILY)
    assert (facts["panel_months"], facts["panel_first"], facts["panel_last"], facts["panel_symbols"]) == \
        (251, "2006-01", "2026-11", 5901)
    assert facts["statement_fy"] == [2005, 2025] and facts["ohlc_rows"] == 16339952
    assert rpf["ohlc_rows"] == facts["ohlc_rows"] and rpf["reproduces_stored_hfq_series"] is True
    assert rpf["pool_cells_hfq"] == int(facts["coverage"]["BidAskSpread"].split(" / ")[0].replace(",", ""))
    assert rpf["symbols_factor_after_first_bar"] == 0 and rpf["bars_without_factor"] == 0
    assert rpf["rebuilt_close_max_abs_diff"] < 0.01
    for key in ("Investment", "NumEarnIncrease", "OrgCap", "ShareRepurchase", "BidAskSpread"):
        c = facts["check_600519_" + {"Investment": "investment", "NumEarnIncrease": "streak", "OrgCap": "orgcap",
                                     "ShareRepurchase": "buyback", "BidAskSpread": "spread"}[key]]
        assert abs(c["signal"] - c.get("hand", c["signal"])) < 1e-6, (key, c)

    # ---- the vendor files, re-read for the facts that exp30_facts.json does not store -----------------------
    panel_symbols = {str(x) for x in np.load(D / "panel.npz", allow_pickle=True)["symbols"]}

    def usable(d: pd.DataFrame) -> pd.DataFrame:
        """The rows exp30 uses: non-financial, in the panel, with a usable report and notice date."""
        rd, nd = pd.to_datetime(d.report_date, errors="coerce"), pd.to_datetime(d.notice_date, errors="coerce")
        return d[(d.company_type == "G") & d.symbol.isin(panel_symbols) & rd.notna() & nd.notna() & (nd.dt.year >= 1990)]

    meta = ["symbol", "report_date", "company_type", "notice_date"]
    inc = usable(pd.read_csv(HERE / "data4" / "fin_income_ext_q.csv", dtype={"symbol": str}, low_memory=False,
                             usecols=meta + ["report_type", "revenue", "sale_expense", "manage_expense",
                                             "research_expense", "net_profit"]))
    cfl = usable(pd.read_csv(HERE / "data4" / "fin_cashflow_ext_q.csv", dtype={"symbol": str}, low_memory=False,
                             usecols=meta + ["capex"]))
    bal = usable(pd.read_csv(HERE / "data4" / "fin_balance_ext_q.csv", dtype={"symbol": str}, low_memory=False,
                             usecols=meta + ["total_assets", "treasury_shares"]))
    assert (len(inc), len(cfl), len(bal)) == (facts["income_rows"], facts["cashflow_rows"], facts["balance_rows"])
    a = inc[(inc.report_type == "年报") & (inc.company_type == "G")].copy()
    a["fy"] = a.report_date.str[:4].astype(int)
    a["nd"] = pd.to_datetime(a.notice_date, errors="coerce")
    a["late"] = a.nd > pd.to_datetime((a.fy + 1).astype(str) + "-04-30")
    late_by_fy = a.groupby("fy").late.mean()
    late_early = float(late_by_fy.loc[2005:2009].mean())
    late_2010 = float(late_by_fy.loc[2010])
    late_late = float(late_by_fy.loc[2024:2025].mean())
    assert 0.94 < late_early < 0.99 and 0.20 < late_2010 < 0.28 and late_late < 0.03, (late_early, late_2010, late_late)
    nondec = 0
    late = 0
    for d in (inc, cfl):
        x = d[pd.to_datetime(d.report_date, errors="coerce").dt.month != 12]
        nondec += len(x)
        late += int(((pd.to_datetime(x.notice_date, errors="coerce")
                      - pd.to_datetime(x.report_date, errors="coerce")).dt.days > 120).sum())
    assert (nondec, late) == (facts["quarter_nondec_rows"], facts["quarter_late_rows_dropped"]), (nondec, late)

    # SG&A: research expense is split out of the administrative expense line from FY2017 on
    for c in ("revenue", "sale_expense", "manage_expense", "research_expense", "net_profit"):
        a[c] = pd.to_numeric(a[c], errors="coerce")
    a = a[(a.revenue > 0) & a.manage_expense.notna()].copy()
    a["rd0"] = a.research_expense.fillna(0.0)
    a["mg"] = a.manage_expense / a.revenue
    a["mgrd"] = (a.manage_expense + a.rd0) / a.revenue
    a["sale"] = a.sale_expense / a.revenue
    a["sga"] = (a.sale_expense.fillna(0.0) + a.manage_expense + a.rd0) / a.revenue
    rd_share = a.groupby("fy").research_expense.apply(lambda s: s.notna().mean())
    by_fy = a.groupby("fy")[["mg", "mgrd", "sale"]].median()
    p17 = a[a.fy.isin([2016, 2017])].pivot_table(index="symbol", columns="fy", values=["mg", "mgrd"]).dropna()
    p20 = a[a.fy.isin([2019, 2020])].pivot_table(index="symbol", columns="fy", values=["sale", "sga"]).dropna()
    n_firms_1617, n_firms_1920 = len(p17), len(p20)
    mg_1617 = (p17[("mg", 2016)].median(), p17[("mg", 2017)].median())
    mgrd_1617 = (p17[("mgrd", 2016)].median(), p17[("mgrd", 2017)].median())
    sale_1920 = (p20[("sale", 2019)].median(), p20[("sale", 2020)].median())
    sga_1920 = (p20[("sga", 2019)].median(), p20[("sga", 2020)].median())
    sale_drop_share = float(((p20[("sale", 2020)] - p20[("sale", 2019)]) < -0.01).mean())
    sale_step_pct = (sale_1920[0] - sale_1920[1]) / sga_1920[0] * 100
    early = a[(a.fy == 2016) & (a.research_expense > 0)]
    n_early = len(early)
    assert 0.10 < rd_share.loc[2016] < 0.18 and 0.80 < rd_share.loc[2017] < 0.92 and rd_share.loc[2025] > 0.90
    assert by_fy.loc[2016, "mg"] > by_fy.loc[2017, "mg"] * 1.3
    assert abs(mgrd_1617[0] - mgrd_1617[1]) < 0.01 and sale_1920[0] - sale_1920[1] > 0.01 \
        and 0.45 < sale_drop_share < 0.56, (mgrd_1617, sale_1920, sale_drop_share)
    rev_small = float((a.revenue < REV_MIN).mean())
    del inc, cfl, bal, a, p17, p20

    sc = pd.read_csv(HERE / "data4" / "share_capital.csv", dtype={"symbol": str})
    sc["cd"] = pd.to_datetime(sc.change_date, errors="coerce")
    sc = sc.sort_values(["symbol", "cd"])
    sc["prev"] = sc.groupby("symbol").total_shares.shift()
    rep_rows = sc[sc.change_reason.fillna("").str.contains("回购")]
    has_prev = rep_rows.prev.notna() & rep_rows.total_shares.notna()
    dec_share = float((rep_rows.total_shares[has_prev] < rep_rows.prev[has_prev]).mean())
    n_sc_rows, n_sc_syms = len(sc), int(sc.symbol.nunique())
    n_rep_rows, n_rep_syms = len(rep_rows), int(rep_rows.symbol.nunique())
    del sc, rep_rows

    bb = pd.read_csv(HERE / "data8" / "buybacks.csv", dtype={"symbol": str})
    n_bb_rows = len(bb)
    n_bb_done = int((pd.to_numeric(bb.done_amount, errors="coerce").fillna(0) > 0).sum())
    kinds = bb.kind.value_counts()
    del bb

    sw = pd.read_csv(HERE / "data6" / "industry_sw.csv", dtype={"symbol": str})
    n_sw_rows = len(sw)
    n_sw_syms = int(sw.symbol.nunique())
    l1_valid = sw.l1_code.notna() & (sw.l1_code.astype(str) != "0")
    n_sw_l1_valid = int(l1_valid.sum())
    n_sw_l1_groups = int(sw.loc[l1_valid, "l1_code"].nunique())
    del sw

    defl = pd.read_csv(HERE / "data9" / "cn_gdp_deflator.csv")
    n_defl_years, defl_first_year, defl_last_year = len(defl), int(defl.year.min()), int(defl.year.max())
    assert abs(defl.set_index("year").loc[2005, "gdp_deflator"] / 100 - facts["deflator_first"]) < 1e-9
    assert abs(defl.set_index("year").loc[2025, "gdp_deflator"] / 100 - facts["deflator_last"]) < 1e-9

    ohlc_log = (HERE / "data8" / "daily_ohlc.log").read_text(encoding="utf-8", errors="replace")
    m = re.search(r"check: (\d+) finite cells in all four columns, none with high < low; dates (\S+)\.\.(\S+)", ohlc_log)
    assert m and int(m.group(1)) == facts["ohlc_rows"] and [m.group(2), m.group(3)] == facts["ohlc_dates"]
    ohlc_seconds = int(re.search(r"done \((\d+)s\)", ohlc_log).group(1))
    fac_log = (HERE / "data8" / "hfq_factor_points.log").read_text(encoding="utf-8", errors="replace")
    m = re.search(r"factor column: (\w+); (\d+) rows exported", fac_log)
    assert m and int(m.group(2)) == rpf["factor_points"]
    fac_column = m.group(1)
    main_log = (HERE / "exp30_log.txt").read_text(encoding="utf-8", errors="replace")
    assert "hand checks passed" in main_log
    main_seconds = float(re.findall(r"\[ *([\d.]+)s\] done", main_log)[-1])

    o = sd[sd.Acronym.isin(FAMILY)].copy()
    o = o.rename(columns={"T-Stat": "t_stat", "Return": "ret_op", "LS Quantile": "ls_quantile",
                          "Portfolio Period": "hold_op", "Start Month": "start_month"})
    assert len(o) == 5 and (o["Cat.Signal"] == "Predictor").all()
    assert set(o.Acronym) == set(FAMILY)
    o = o.set_index("Acronym").loc[FAMILY].reset_index()
    n_pred = int((sd["Cat.Signal"] == "Predictor").sum())
    n_by_cat = sd[sd["Cat.Signal"] == "Predictor"]["Cat.Data"].value_counts()

    # ---- accessors ------------------------------------------------------------------------------------------
    def row(name, period="full", variant="all_ew", split=None):
        q = S[(S.signal == name) & (S.universe == "pool") & (S.period == period) & (S.variant == variant)
              & (S.split == (split or PRIMARY[name]))]
        assert len(q) <= 1, f"{name} {period} {variant}: {len(q)} rows"
        return q.iloc[0] if len(q) else None

    def g(name, col, period="full", variant="all_ew", split=None) -> float:
        r = row(name, period, variant, split)
        return float(r[col]) if r is not None else float("nan")

    def ls(name, period="full", variant="all_ew", split=None) -> str:
        return f"{f(g(name, 'ls_mean', period, variant, split))}（t {f(g(name, 'ls_t', period, variant, split))}）"

    def exs(name, period="full", variant="all_ew", split=None) -> str:
        return f"{f(g(name, 'ex_mean', period, variant, split))}（t {f(g(name, 'ex_t', period, variant, split))}）"

    def ic(name, period="full") -> tuple[float, float, int]:
        q = I[(I.signal == name) & (I.period == period)]
        assert len(q) <= 1, f"IC {name} {period}: {len(q)} rows"
        return (float(q.ic_mean.iloc[0]), float(q.ic_t.iloc[0]), int(q.months.iloc[0])) if len(q) else (
            float("nan"), float("nan"), 0)

    def ics(name, period="full") -> str:
        v = ic(name, period)
        return f"{f(v[0])}（t {f(v[1])}，{v[2]} 个月）"

    def one(df, **kw):
        q = df
        for k, v in kw.items():
            q = q[q[k] == v]
        assert len(q) == 1, f"{kw}: {len(q)} rows"
        return q.iloc[0]

    def spread(r, with_ic: bool = False) -> list:
        out = [int(r.months), int(r.n_med), int(r.n_top_med), int(r.n_bot_med), f(r.ls_mean), f(r.ls_t),
               f(r.ex_mean), f(r.ex_t)]
        if with_ic:
            out += [f(r.ic_mean), f(r.ic_t)]
        return out

    def rp(period="full", variant="all_ew", split="count"):
        q = RPS[(RPS.period == period) & (RPS.variant == variant) & (RPS.split == split)]
        assert len(q) == 1, f"rawprice {period} {variant} {split}: {len(q)} rows"
        return q.iloc[0]

    def rps(period="full", variant="all_ew", split="count") -> str:
        r = rp(period, variant, split)
        return f"{f(r.ls_mean)}（t {f(r.ls_t)}）"

    def rpi(period="full") -> str:
        r = one(RPI, period=period)
        return f"{f(r.ic_mean)}（t {f(r.ic_t)}）"

    tag = {n: ("家族" if n in FAMILY else "对照") for n in FAMILY + CHECKS}
    ca = CUMA.set_index("signal")
    cr = CUMR.set_index("signal")
    q_ic_batch = pd.Series(false_discovery_control(2 * norm.sf(np.abs(BHI.ic_t.to_numpy()))), index=BHI.index)
    gate = {}
    for n in keep:
        t = float(BHL.loc[n, "ls_t"])
        ql, qi = float(ca.loc[n, "bh_q_ls"]), float(ca.loc[n, "bh_q_ic"])
        gate[n] = {"ls_t": t, "q_ls": ql, "q_ic": qi, "pass_t": abs(t) > 3, "pass_q": ql < 0.05 or qi < 0.05,
                   "sign_ok": t > 0, "pass": (abs(t) > 3 or ql < 0.05 or qi < 0.05) and t > 0}
    assert gate["NumEarnIncrease"]["pass"] and gate["NumEarnIncrease"]["pass_t"]
    assert gate["ShareRepurchase"]["pass"] and not gate["ShareRepurchase"]["pass_t"] and gate["ShareRepurchase"]["pass_q"]
    assert gate["BidAskSpread"]["pass_t"] and not gate["BidAskSpread"]["sign_ok"] and not gate["BidAskSpread"]["pass"]
    assert not gate["Investment"]["pass"] and not gate["OrgCap"]["pass"]
    assert float(cr.loc["NumEarnIncrease", "bh_q_ls"]) < 0.05 and float(cr.loc["ShareRepurchase", "bh_q_ls"]) < 0.05

    costs = [round_trip_cost(str(p + 1), rules) for p in pd.period_range("2006-01", "2026-11", freq="M")]
    cost_lo, cost_hi = min(costs) * 100, max(costs) * 100
    assert 0.20 < cost_lo < 0.21 and 0.25 < cost_hi < 0.26, (cost_lo, cost_hi)

    # ---- tables ---------------------------------------------------------------------------------------------
    def sig_row(r) -> list:
        q = {"BidAskSpread": "1/7（七分位）", "ShareRepurchase": "缺（按两组）"}.get(r.Acronym, "0.2（五分位）")
        return [f"`{r['Acronym']}`", r["Cat.Data"], f"{r.Authors} {int(r.Year)} {r.Journal}",
                "−1" if r.Sign < 0 else "+1", f(r.t_stat), f(r.ret_op), q, f(r.hold_op, 0), f(r.start_month, 0),
                f"{int(r.SampleStartYear)}–{int(r.SampleEndYear)}"]

    T_SIG = table(["信号", "类别", "出处", "方向", "原文 t", "原文月收益 %", "分位", "持有期（月）", "起始月", "原文样本"],
                  [sig_row(r) for _, r in o.iterrows()])

    T_MAIN = table(["信号", "主切分", "月数", "起始", "末月", "池中位", "顶部只数", "底部只数", "多空", "t（3 阶）",
                    "t（6 阶）", "多空为正 %", "只做多超额", "t"], [
        [f"`{n}`", PRIMARY[n], int(r.months), r["first"], r["last"], int(r.n_med), int(r.n_top_med), int(r.n_bot_med),
         f(r.ls_mean), f(r.ls_t), f(r.ls_t_nw6), f(r.ls_pos, 1), f(r.ex_mean), f(r.ex_t)]
        for n in ORDER for r in [row(n)]])
    T_OTHER_SPLIT = table(["信号", "另一套切分", "月数", "池中位", "顶部只数", "底部只数", "多空", "t", "只做多超额", "t"], [
        [f"`{n}`", "count" if PRIMARY[n] == "break" else "break", int(r.months), int(r.n_med), int(r.n_top_med),
         int(r.n_bot_med), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)]
        for n in ORDER if n not in BINARY
        for r in [row(n, split="count" if PRIMARY[n] == "break" else "break")]])
    assert set(S[S.signal.isin(BINARY)].split) == {"group"} and set(S[~S.signal.isin(BINARY)].split) == {"break", "count"}

    T_COV = table(["信号", "股票-月数", "每月中位只数", "首个有值月"], [
        [f"`{n}`", f"{int(p[0]):,}", f"{int(p[1]):,}", p[2]]
        for n in FAMILY + CHECKS for p in [facts["coverage"][n].split(" / ")]])

    def grp_row(name: str) -> list:
        h = GRP[GRP.signal == name]
        gg = h.groupby("group")["ret"].mean() * 100
        return [f"`{name}`", int(h.month.nunique())] + [f(gg.loc[d]) for d in gg.index] + [
            f(gg.loc[gg.index.max()] - gg.loc[gg.index.min()])]

    T_GRP5 = table(["信号", "月数", "Q1", "Q2", "Q3", "Q4", "Q5", "Q5−Q1"],
                   [grp_row(n) for n in ORDER if NQ[n] == 5 and n not in BINARY])
    T_GRP7 = table(["信号", "月数", "G1", "G2", "G3", "G4", "G5", "G6", "G7", "G7−G1"], [grp_row("BidAskSpread")])
    T_GRP2 = table(["信号", "月数", "无回购", "有回购", "有 − 无"], [grp_row("ShareRepurchase")])
    assert all(NQ[n] == 5 for n in FAMILY if n not in ("BidAskSpread", "ShareRepurchase")) and NQ["BidAskSpread"] == 7
    assert all(len(GRP[GRP.signal == n].group.unique()) == NQ[n] for n in FAMILY if n not in BINARY)

    deg = DEG[(DEG.universe == "pool") & (DEG.variant == "all_ew")]
    deg_ne = deg[deg.signal == "NumEarnIncrease"]
    deg_osap = deg[deg.signal == "NumEarnIncrease_osap"]
    assert len(deg_ne) == 2 and len(deg_osap) == 75

    T_PER = table(["信号", "期间", "月数", "多空", "t", "只做多超额", "t"], [
        [f"`{n}`", p, int(r.months), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)]
        for n in ORDER for p, _, _ in PERIODS[1:] for r in [row(n, period=p)] if r is not None])
    T_VAR = table(["信号", "变体", "月数", "池中位", "多空", "t", "只做多超额", "t"], [
        [f"`{n}`", v, int(r.months), int(r.n_med), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)]
        for n in ORDER for v in VARIANTS[1:] for r in [row(n, variant=v)] if r is not None])

    T_IC = table(["信号", "月数", "IC×100", "t（简单）", "IC 为正 %"], [
        [f"`{n}`", v[2], f(v[0]), f(v[1]), f(one(I, signal=n, period="full").ic_pos, 1)]
        for n in ORDER for v in [ic(n)]])
    T_ICP = table(["信号", "期间", "月数", "IC×100", "t（简单）"], [
        [f"`{n}`", p, ic(n, p)[2], f(ic(n, p)[0]), f(ic(n, p)[1])]
        for n in ORDER for p, _, _ in PERIODS[1:] if ic(n, p)[2]])

    def corr_top(name: str, k: int = 5) -> str:
        c = C[name].dropna()
        c = c.reindex(c.abs().sort_values(ascending=False).index)
        return " / ".join(f"{i} {f(v * 100, 1)}" for i, v in c.head(k).items())

    T_CORR = table(["信号", "和现有 27 个因子的截面秩相关 ×100（信号已乘 Sign；绝对值前 5）"],
                   [[f"`{n}`", corr_top(n)] for n in ORDER])

    T_BH = table(["信号", "月数", "池中位", "多空", "t", "批内 q（多空）", "IC×100", "t", "批内 q（IC）",
                  f"累计 q（多空，{n_add}）", f"累计 q（IC，{n_add}）", "字面闸门"], [
        [f"`{n}`", int(BHL.loc[n, "months"]), int(BHL.loc[n, "n_med"]), f(BHL.loc[n, "ls"]), f(BHL.loc[n, "ls_t"]),
         f(BHL.loc[n, "bh_q_ls"], 4), f(BHI.loc[n, "ic"]), f(BHI.loc[n, "ic_t"]), f(q_ic_batch[n], 4),
         f(ca.loc[n, "bh_q_ls"], 4), f(ca.loc[n, "bh_q_ic"], 4),
         ("过（t 绝对值 > 3）" if gate[n]["pass_t"] and gate[n]["sign_ok"]
          else "t 绝对值 > 3，但方向相反，不算过" if gate[n]["pass_t"]
          else "过（累计 q < 0.05）" if gate[n]["pass_q"] else "不过")]
        for n in ORDER])
    top10 = CUMA.nsmallest(10, "bh_q_ls")
    T_BHTOP = table(["信号", "批次", "多空", "t", f"累计 q（多空，{n_add}）", f"累计 q（IC，{n_add}）"], [
        [f"`{r.signal}`", r.batch, f(r.ls), f(r.ls_t), f(r.bh_q_ls, 4), f(r.bh_q_ic, 4)] for r in top10.itertuples()])
    n_top10_new = len(set(top10.signal) & set(FAMILY))
    assert n_top10_new == 1 and "NumEarnIncrease" in set(top10.signal)

    check_label = {
        "Investment_notice": "Investment 用公告日决定已知财年",
        "Investment_ttm": "Investment 季度口径（滚动 12 个月 capex / 营收）",
        "NumEarnIncrease_osap": "NumEarnIncrease 用 OSAP 库规则（九季全正记 0、缺失当正）",
        "NumEarnIncrease_notice": "NumEarnIncrease 全部季报按公告日",
        "OrgCap_d10": "OrgCap 十分位",
        "OrgCap_nodefl": "OrgCap 不做平减",
        "OrgCap_steady": "OrgCap 截断公司改用稳态初值",
        "OrgCap_pit": "OrgCap 用月末当时有效的申万一级行业",
        "OrgCap_notice": "OrgCap 用公告日决定已知财年",
        "OrgCap_noadj": "OrgCap 不做行业标准化（库里的安慰剂口径）",
        "ShareRepurchase_plan": "ShareRepurchase 用回购计划（已实施，2018-01 起）",
        "ShareRepurchase_treasury": "ShareRepurchase 用资产负债表库存股",
        "BidAskSpread_d10": "BidAskSpread 十分位",
    }
    assert set(check_label) == set(CHECKS), sorted(set(check_label) ^ set(CHECKS))
    T_CHECK = table(["对照", "月数", "起始", "样本中位", "顶部只数", "底部只数", "多空", "t", "只做多超额", "t"], [
        [check_label[n], int(r.months), r["first"], int(r.n_med), int(r.n_top_med), int(r.n_bot_med), f(r.ls_mean),
         f(r.ls_t), f(r.ex_mean), f(r.ex_t)] for n in CHECKS for r in [row(n)] if r is not None])
    T_CHECKP = table(["对照", "期间", "月数", "多空", "t", "只做多超额", "t"], [
        [check_label[n], p, int(r.months), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)]
        for n in CHECKS for p, _, _ in PERIODS[1:] for r in [row(n, period=p)] if r is not None])

    T_INC = table(["信号", "口径", "月数", "样本中位", "顶部只数", "底部只数", "多空", "t", "只做多超额", "t", "IC×100",
                   "t"], [[f"`{r.signal}`", f"`{r.spec.split('~')[1]}`", *spread(r, True)]
                          for r in INC[INC.period == "full"].itertuples()])
    T_INCP = table(["信号", "口径", "期间", "月数", "样本中位", "顶部只数", "底部只数", "多空", "t", "只做多超额", "t",
                    "IC×100", "t"], [[f"`{r.signal}`", f"`{r.spec.split('~')[1]}`", r.period, *spread(r, True)]
                                     for r in INC[INC.period.isin(["2021-2023", "2024-2026"])].itertuples()])
    T_INCS = table(["信号", "月数", "起始", "样本中位"], [
        [f"`{n}`", int(len(gg)), gg.month.min(), f(gg.n.median(), 0)]
        for n in ORDER for gg in [INCS[INCS.signal == n]]])
    T_INCC = table(["信号", "相关最高的 5 个因子"], [[f"`{r.signal}`", r.close_factors] for r in INCC.itertuples()])
    T_INCB = table(["口径", "月数", "有回购占比", "组内秩相关（拟合 vs 残差）", "秩残差的 IC×100", "t", "未排序残差的 IC×100",
                    "t", "原始 IC×100", "t"], [[f"`{r.spec.split('~')[1]}`", int(r.months), f(r.share_ones * 100, 1),
                                                 f(r.corr_fit_resid_within, 4), f(r.ic_rank_resid * 100),
                                                 f(r.ic_rank_resid_t), f(r.ic_level_resid * 100), f(r.ic_level_resid_t),
                                                 f(r.ic_raw * 100), f(r.ic_raw_t)] for r in INCB.itertuples()])
    assert (INCB.corr_fit_resid_within < -0.999).all()

    T_COST = table(["信号", "期间", "月数", "多头月换手 %", "空头月换手 %", "毛多空", "净多空", "t", "毛只做多超额",
                    "净只做多超额", "t"], [
        [f"`{r.signal}`", r.period, int(r.months), f(r.turn_long, 1), f(r.turn_short, 1), f(r.gross_ls), f(r.net_ls),
         f(r.net_ls_t), f(r.gross_ex), f(r.net_ex), f(r.net_ex_t)] for r in COST.itertuples()])
    T_HOLD = table(["信号", "持有期（月）", "期间", "月数", "多空 %/期", "t", "只做多超额 %/期", "t"], [
        [f"`{r.signal}`", int(r.hold), r.period, int(r.months), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)]
        for r in HOLD[HOLD.period.isin(["full", "2021-2023", "2024-2026"])].itertuples()])

    st_h, st_r = rpf["stats_hfq"], rpf["stats_raw"]
    cs_keys = ["bars", "valid_ranges", "bad_ranges", "bad_without_history", "dropped_ratio_gt_8",
               "overnight_below_low", "overnight_above_high", "estimates", "zeroed_estimates"]
    cs_label = {"bars": "日线条数", "valid_ranges": "有效区间（高 > 低 > 0）", "bad_ranges": "坏区间（高低价相等或非正）",
                "bad_without_history": "坏区间且没有可沿用的历史区间", "dropped_ratio_gt_8": "高低价之比 > 8，丢弃",
                "overnight_below_low": "隔夜调整：前收低于当日最低价", "overnight_above_high": "隔夜调整：前收高于当日最高价",
                "estimates": "得到的日度估计", "zeroed_estimates": "其中为负、记 0 的"}
    d_above = st_r["overnight_above_high"] - st_h["overnight_above_high"]
    d_below = st_r["overnight_below_low"] - st_h["overnight_below_low"]
    only_share = (rpf["overnight_raw_only"] + rpf["overnight_hfq_only"]) / (2 * rpf["overnight_both"]) * 100
    T_CS = table(["步骤", "后复权（主口径）", "不复权（对照）"],
                 [[cs_label[k], f"{st_h[k]:,}", f"{st_r[k]:,}"] for k in cs_keys] +
                 [["隔夜调整只在后复权下触发", f"{rpf['overnight_hfq_only']:,}", "—"],
                  ["隔夜调整只在不复权下触发", "—", f"{rpf['overnight_raw_only']:,}"],
                  ["隔夜调整两者都触发", f"{rpf['overnight_both']:,}", f"{rpf['overnight_both']:,}"]])
    T_RP = table(["期间", "月数", "池中位", "多空", "t", "t（6 阶）", "多空为正 %", "只做多超额", "t"], [
        [p, int(r.months), int(r.n_med), f(r.ls_mean), f(r.ls_t), f(r.ls_t_nw6), f(r.ls_pos, 1), f(r.ex_mean),
         f(r.ex_t)] for p, _, _ in PERIODS for r in [rp(p)] if r is not None])
    T_RPV = table(["变体 / 切分", "月数", "池中位", "多空", "t", "只做多超额", "t"], [
        [v, int(r.months), int(r.n_med), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)]
        for v, kw in (("all_vw", dict(variant="all_vw")), ("ex20_ew", dict(variant="ex20_ew")),
                      ("large_ew", dict(variant="large_ew")), ("断点切分", dict(split="break")))
        for r in [rp(**kw)]])
    T_RPI = table(["期间", "月数", "IC×100", "t（简单）", "IC 为正 %"], [
        [r.period, int(r.months), f(r.ic_mean), f(r.ic_t), f(r.ic_pos, 1)] for r in RPI.itertuples()])
    T_RPCMP = table(["两个口径在池内的比较", "值"], [
        ["股票-月数（后复权 / 不复权）", f"{rpf['pool_cells_hfq']:,} / {rpf['pool_cells_raw']:,}"],
        ["只在一个口径下有值的股票-月", f"{rpf['pool_cells_only_hfq'] + rpf['pool_cells_only_raw']:,}"],
        ["逐月秩相关（中位 / 最小）", f"{rpf['rank_corr_median']:.4f} / {rpf['rank_corr_min']:.4f}"],
        ["月均值的绝对差（中位 / 99 分位）", f"{rpf['abs_diff_median']:.5f} / {rpf['abs_diff_p99']:.5f}"],
        ["月均值的相对差（中位 / 99 分位）", f"{rpf['rel_diff_median'] * 100:.2f}% / {rpf['rel_diff_p99'] * 100:.1f}%"],
        ["池内中位（后复权 / 不复权）", f"{facts['cs_pool_median']:.4f} / {rpf['pool_median_raw']:.4f}"],
        ["池内 10 / 90 分位（不复权）", f"{rpf['pool_p10_raw']:.4f} / {rpf['pool_p90_raw']:.4f}"],
        ["日估计为负被记 0 的比例（后复权 / 不复权）", f"{facts['cs_zero_share'] * 100:.1f}% / {rpf['zero_share_raw'] * 100:.1f}%"],
        ["日估计不足 12 个的池内股票-月（后复权 / 不复权）", f"{facts['cs_pool_months_below_12']:,} / {rpf['pool_months_below_12_raw']:,}"],
        ["复权因子变点数 / 涉及股票数", f"{rpf['factor_changes']:,} / {rpf['factor_symbols']:,}"],
        ["重建的不复权收盘价与 `data3` 月末收盘价的最大绝对差", f"{rpf['rebuilt_close_max_abs_diff']:.6f}"],
    ])

    srb = facts["share_repurchase_by_year"]
    T_SR = table(["年份", "池中位只数", "近 12 个月有回购注销的只数（中位）", "占比 %"], [
        [y, f(v["pool_median"], 0), f(v["ones_median"], 0), f(v["ones_median"] / v["pool_median"] * 100, 1)]
        for y, v in srb.items() if y in ("2006", "2008", "2010", "2012", "2014", "2016", "2018", "2020", "2022", "2024",
                                         "2026")])

    # ---- numbers quoted in the text -------------------------------------------------------------------------
    ci, cs_, co, cb, csp = (facts["check_600519_" + k] for k in ("investment", "streak", "orgcap", "buyback", "spread"))
    ne, sr, ba, iv, oc = (row(n) for n in ORDER)
    assert int(ne.months) == 185 and int(sr.months) == 185 and int(ba.months) == 250 and int(iv.months) == 222 \
        and int(oc.months) == 245
    ne_cnt = row("NumEarnIncrease", split="count")
    inc_full = INC[INC.period == "full"].set_index(["signal", "spec"])

    def incs(name: str, spec: str, period: str = "full"):
        return one(INC, signal=name, spec=f"{name}~{spec}", period=period)

    for n in FAMILY:
        for sp in ("raw", "count", "close", "all27"):
            assert (n, f"{n}~{sp}") in inc_full.index, (n, sp)
    ne_raw, ne_close, ne_all = incs("NumEarnIncrease", "raw"), incs("NumEarnIncrease", "close"), incs("NumEarnIncrease", "all27")
    ne_cnt = incs("NumEarnIncrease", "count")
    sr_raw, sr_close, sr_all = incs("ShareRepurchase", "raw"), incs("ShareRepurchase", "close"), incs("ShareRepurchase", "all27")
    ba_raw, ba_close, ba_all = incs("BidAskSpread", "raw"), incs("BidAskSpread", "close"), incs("BidAskSpread", "all27")
    assert incs("ShareRepurchase", "raw").ls_mean == incs("ShareRepurchase", "count").ls_mean
    cost_ne = one(COST, signal="NumEarnIncrease", period="full")
    cost_sr = one(COST, signal="ShareRepurchase", period="full")
    cost_ba = one(COST, signal="BidAskSpread", period="full")
    cost_iv = one(COST, signal="Investment", period="full")
    cost_oc = one(COST, signal="OrgCap", period="full")
    assert 60 < cost_ba.turn_long < 80 and cost_ne.turn_long < 25 and cost_sr.turn_long < 20
    h3_ne = one(HOLD, signal="NumEarnIncrease", hold=3, period="full")
    h3_ba = one(HOLD, signal="BidAskSpread", hold=3, period="full")
    h12_sr = one(HOLD, signal="ShareRepurchase", hold=12, period="full")
    c_ne_niyoy = float(C.loc["ni_yoy", "NumEarnIncrease"]) * 100
    c_ne_dni = float(C.loc["dni_yoy", "NumEarnIncrease"]) * 100
    c_ne_rev = float(C.loc["rev_yoy", "NumEarnIncrease"]) * 100
    c_ba_amp = float(C.loc["amplitude_20", "BidAskSpread"]) * 100
    c_ba_ivol = float(C.loc["ivol_60", "BidAskSpread"]) * 100
    c_ba_vol = float(C.loc["vol_60", "BidAskSpread"]) * 100
    c_ba_mcap = float(C.loc["ln_float_mcap", "BidAskSpread"]) * 100
    c_iv_max = float(C["Investment"].dropna().abs().max()) * 100
    c_oc_bp = float(C.loc["bp", "OrgCap"]) * 100
    c_oc_gm = float(C.loc["gross_margin_ttm", "OrgCap"]) * 100
    c_sr_max = float(C["ShareRepurchase"].dropna().abs().max()) * 100
    assert 55 < c_ne_niyoy < 65 and c_ba_amp < -55 and c_iv_max < 8 and c_sr_max < 8
    ne_zero = facts["signal_stats"]["NumEarnIncrease"]["zero_share"] * 100
    sr_zero = facts["signal_stats"]["ShareRepurchase"]["zero_share"] * 100
    ne_tie = facts["tie_structure"]["NumEarnIncrease"]["mean_largest_tie_share"] * 100
    sr_tie = facts["tie_structure"]["ShareRepurchase"]["mean_largest_tie_share"] * 100
    pit = facts["l1_pit_pool_coverage"]
    osap_check = row("NumEarnIncrease_osap")
    osap_check_cnt = row("NumEarnIncrease_osap", split="count")
    plan_check = row("ShareRepurchase_plan")
    treas_check = row("ShareRepurchase_treasury")
    assert int(osap_check.months) == 175 and int(plan_check.months) == 98 and int(treas_check.months) == 161

    tested = set()
    for fn in glob.glob(str(D / "exp*_summary.csv")):
        d = pd.read_csv(fn)
        if "signal" in d.columns:
            tested |= set(d.signal.astype(str))
    pred = sd[sd["Cat.Signal"] == "Predictor"]
    untested_by_cat = pred[~pred.Acronym.isin(tested)].groupby("Cat.Data").size().to_dict()
    n_tested = int(pred.Acronym.isin(tested).sum())
    assert n_tested == 126 and untested_by_cat == {"Accounting": 51, "Analyst": 11, "Options": 9, "Other": 8,
                                                   "Price": 3, "13F": 2, "Trading": 1, "Event": 1}, untested_by_cat
    untested_names = sorted(pred[~pred.Acronym.isin(tested)].Acronym)
    big_cats = set(pred[pred["Cat.Data"].isin(["Accounting", "Analyst", "Options"])].Acronym)
    left_small = [n for n in untested_names if n not in big_cats]
    assert left_small == ["Activism1", "Activism2", "BetaLiquidityPS", "CitationsRD", "CustomerMomentum", "Governance",
                          "Mom6mJunk", "PatentsRD", "ProbInformedTrading", "Spinoff", "hire", "iomom_cust",
                          "iomom_supp", "retConglomerate", "sinAlgo"], left_small
    acc = inv["accounting"]
    assert (len(acc["own_factor"]), len(acc["variant_of"]), len(acc["impossible"]), len(acc["new_definition"])) == \
        (11, 24, 15, 5)
    assert untested_by_cat["Accounting"] == len(acc["own_factor"]) + len(acc["variant_of"]) + len(acc["impossible"]) + 1

    text = f"""# 因子体检第十八组：OSAP 收尾批（2026-12-30）

来源：你 12-30 说"这批把剩下 5 个因子验证完。BidAskSpread 那份日高低价，拉下来验证。"——12-29 盘库存时留下的最后一批：会计类里定义新的 4 个（Investment、NumEarnIncrease、OrgCap、ShareRepurchase）加交易类的 BidAskSpread。按你 12-30 的决定，只验证数据能拿到、又不是已测信号变体的；缺数据的 15 个会计信号、11 个分析师信号和 24 个已测变体不再验证。

这批和前十七批最大的不同是 **OSAP 的源码第一次拿到了**（GitHub API 的 tarball，commit `9f05339`），五个信号的定义直接照着 `Signals/pyCode/Predictors/*.py` 和 `PrepScripts/corwin_schultz_edit.sas` 写，不再只靠 SignalDoc 的文字描述。源码纠正了库存阶段的三处假设：Investment 用的是年度数据铺在月度网格上（不是季度）、NumEarnIncrease 的"连续增长次数"在原文里"九个季度全为正"记 0、BidAskSpread 的分位是七分位（SignalDoc 的 `LS Quantile` = 1/7）。

脚本（`research/factor_check/`）：`export_group7.py`（服务器只读导出后复权日线开高低收）、`export_group8.py`（回购计划表）、`export_group9.py`（复权因子变点）、`convert_wb_deflator.py`（世界银行 GDP 平减指数）、`exp30_osap_final.py`（构造 + 回测）、`exp30_diag.py`（rank IC + 与现有因子的相关）、`exp30_incr.py`（对现有因子的残差）、`exp30_checks.py`（成本、持有期）、`exp30_bh_combined.py`（累计 BH）、`exp30_rawprice.py`（BidAskSpread 的不复权价格对照）、`exp30_report.py`（生成本文）。输出在 `data/`：`exp30_*`；新数据在 `data8/`、`data9/`（不入 git）。

## 结论先说

1. **字面闸门 2 个过线，我按前几批的先例都只记录，候选名单不变。** {len(FAMILY)} 个全部计入 BH 家族，累计 {n_add} 个（加进去）/ {n_rep} 个（替换）。按 ADR-009 的字面闸门（多空 |t| > 3 或累计 BH q < 0.05，方向必须和事前假设一致、不翻符号）：**NumEarnIncrease 过线**（|t| = {f(abs(gate['NumEarnIncrease']['ls_t']))} > 3，累计多空 q {f(gate['NumEarnIncrease']['q_ls'], 4)}）；**ShareRepurchase 过线**（靠累计多空 q {f(gate['ShareRepurchase']['q_ls'], 4)}，t 只有 {f(gate['ShareRepurchase']['ls_t'])}）；**BidAskSpread |t| = {f(abs(gate['BidAskSpread']['ls_t']))} 也过 3，但方向和 OSAP 相反**（OSAP 假设价差越大收益越高，A 股是价差越大收益越低），按规则不翻符号，所以不算过；Investment、OrgCap 不过。但两个过线的都有硬伤（下面第 3、4 条），和 DelDRC、MomSeason06YrPlus、RIO_MB 一样**只记录、不进候选名单**。ADR-009 候选名单不变（RD #3、RevenueSurprise #4）。要不要动名单由你定。
2. **生产池结果**（等权、主切分、全样本，%/月，NW t）：NumEarnIncrease {ls('NumEarnIncrease')}、ShareRepurchase {ls('ShareRepurchase')}、Investment {ls('Investment')}、OrgCap {ls('OrgCap')}、BidAskSpread {ls('BidAskSpread')}。
3. **NumEarnIncrease 是"利润连增"信号，字面最漂亮，但基本上是现有增长因子的换皮。** rank IC {ics('NumEarnIncrease')}、累计 IC q {f(gate['NumEarnIncrease']['q_ic'], 4)}、扣成本后净多空 {f(cost_ne.net_ls)}（t {f(cost_ne.net_ls_t)}）。保留四条：(a) 和 `ni_yoy` 的截面秩相关 {f(c_ne_niyoy, 1)}、`dni_yoy` {f(c_ne_dni, 1)}、`rev_yoy` {f(c_ne_rev, 1)}；(b) 在 27 个因子齐全的样本（2017-04 起）里，对 5 个最相关因子取秩残差后多空从 {f(ne_cnt.ls_mean)}（t {f(ne_cnt.ls_t)}）降到 {f(ne_close.ls_mean)}（t {f(ne_close.ls_t)}），对全部 27 个取残差后只剩 {f(ne_all.ls_mean)}（t {f(ne_all.ls_t)}）、IC {f(ne_all.ic_mean)}（t {f(ne_all.ic_t)}）；(c) 样本内（2021-2023）是 {ls('NumEarnIncrease', period='2021-2023')}，2024-2026 {ls('NumEarnIncrease', period='2024-2026')}；(d) 只做多超额只有 {exs('NumEarnIncrease')}，扣成本后 {f(cost_ne.net_ex)}（t {f(cost_ne.net_ex_t)}）——多空的两条腿里，空头（零连增的股票）那一条贡献了大半。
4. **ShareRepurchase 是代理口径，三个代理互相不一致。** 主口径（近 12 个月股本变动原因含"回购"，即回购注销）{ls('ShareRepurchase')}，只做多超额 {exs('ShareRepurchase')}；换成回购计划（已实施，2018-01 起）是 {ls('ShareRepurchase_plan')}，换成资产负债表库存股是 {ls('ShareRepurchase_treasury')}。收益集中在 2013-2020（{ls('ShareRepurchase', period='2013-2020')}），2021 年后是 {ls('ShareRepurchase', period='2021-2023')} / {ls('ShareRepurchase', period='2024-2026')}；2017-04 起的样本里扣掉因子效应后多空 {f(sr_all.ls_mean)}（t {f(sr_all.ls_t)}）。2006-2012 那段"有回购"的组只有十几到二十只股票（§4），不构成一个组合。
5. **BidAskSpread 方向和 OSAP 相反，而且是振幅 / 波动率的换皮。** 多空 {ls('BidAskSpread')}、IC {ics('BidAskSpread')}、只做多超额 {exs('BidAskSpread')}——高流动性的股票跑赢。和 `amplitude_20` 的秩相关 {f(c_ba_amp, 1)}、`ivol_60` {f(c_ba_ivol, 1)}、`vol_60` {f(c_ba_vol, 1)}；在 2017-04 起的样本里，对这几个因子取秩残差后多空从 {f(ba_raw.ls_mean)}（t {f(ba_raw.ls_t)}）变成 {f(ba_close.ls_mean)}（t {f(ba_close.ls_t)}），对 27 个取残差后 {f(ba_all.ls_mean)}（t {f(ba_all.ls_t)}）。2006-2012 {ls('BidAskSpread', period='2006-2012')}、2021-2023 {ls('BidAskSpread', period='2021-2023')}，但 2024-2026 是 {ls('BidAskSpread', period='2024-2026')}。月换手 {f(cost_ba.turn_long, 0)}%，扣成本后净多空 {f(cost_ba.net_ls)}（t {f(cost_ba.net_ls_t)}）。换成不复权价格重算（§11），结论完全一样：{rps()}、IC {rpi()}。
6. **Investment 和 OrgCap 不成立。** Investment {ls('Investment')}、IC {ics('Investment')}；OrgCap {ls('OrgCap')}、IC {ics('OrgCap')}，五个对照口径（十分位、不平减、稳态初值、时点行业、公告日）没有一个过 t = 2。

## 1. {len(FAMILY)} 个信号各自要什么

%%T_SIG%%

SignalDoc 的 2026.10 版一共 {n_pred} 个 predictor，按数据类别分：{"、".join(f"{k} {int(v)}" for k, v in n_by_cat.items())}。四个会计信号的 Sign 是 −1（Investment）或 +1，BidAskSpread 是 +1。分位：Investment / NumEarnIncrease / OrgCap 五分位，BidAskSpread 七分位，ShareRepurchase 的 `LS Quantile` 缺失（本身是 0/1 变量，按两组比较）。原文 t 最高的是 Investment（{f(o.loc[o.Acronym == 'Investment', 't_stat'].iloc[0])}）和 OrgCap（{f(o.loc[o.Acronym == 'OrgCap', 't_stat'].iloc[0])}），NumEarnIncrease 和 BidAskSpread 原文没有给 t。

## 2. 数据

| 文件（不入 git） | 来源 | 行数 | 覆盖 | 用途 |
|---|---|---|---|---|
| `data8/daily_ohlc.npz` | 服务器 `daily_bars_adjusted`（只读导出，`export_group7.py`） | {facts['ohlc_rows']:,} | {facts['ohlc_dates'][0]} .. {facts['ohlc_dates'][1]}，{facts['panel_symbols']:,} 只，开 / 高 / 低 / 收四列 | BidAskSpread |
| `data8/hfq_factor_points.csv` | 服务器 `daily_bars_adjusted.hfq_factor`（只读导出，`export_group9.py`） | {rpf['factor_points']:,} | {rpf['factor_symbols']:,} 只股票的因子变点（首行 + 每次变动） | 不复权价格对照 |
| `data8/buybacks.csv` | 服务器 `buybacks`（只读导出，`export_group8.py`） | {n_bb_rows:,} | 每个回购计划一行（最新状态），{int(kinds.get('cancel', 0)):,} 个注销式 / {int(kinds.get('incentive', 0)):,} 个激励式 | ShareRepurchase 的对照 |
| `data9/cn_gdp_deflator.csv` | 世界银行 `NY.GDP.DEFL.ZS`（中国），`convert_wb_deflator.py` | {n_defl_years} | {defl_first_year}–{defl_last_year}，2020 = 100 | OrgCap 的平减 |
| `data6/industry_sw.csv` | 12-29 已导出 | {n_sw_rows:,} | {n_sw_syms:,} 只股票，{n_sw_l1_valid:,} 行有一级行业码（{n_sw_l1_groups} 个） | OrgCap 的行业标准化 |
| `data4/fin_{{income,cashflow,balance}}_ext_q.csv` | 12-28 已拉 | {facts['income_rows']:,} / {facts['cashflow_rows']:,} / {facts['balance_rows']:,} | 非金融（G）、面板内股票，FY{facts['statement_fy'][0]}–FY{facts['statement_fy'][1]}；年报 {facts['annual_rows']['income']:,} / {facts['annual_rows']['cashflow']:,} / {facts['annual_rows']['balance']:,} 行 | Investment / NumEarnIncrease / OrgCap / 库存股 |
| `data4/share_capital.csv` | 12-28 已拉 | {n_sc_rows:,} | {n_sc_syms:,} 只股票；变动原因含"回购"的 {n_rep_rows:,} 行（{n_rep_syms:,} 只） | ShareRepurchase 主口径 |

### 2.1 日线高低价

- 服务器 `daily_bars_adjusted` 的后复权开 / 高 / 低 / 收，{facts['ohlc_rows']:,} 行、没有重复的（股票, 日期）、四列都没有缺失、没有高低价倒挂、没有开收盘价落在高低价之外（导出脚本里查过）。导出用 `nice -n 10 ionice -c 3` 低优先级只读跑，耗时 {ohlc_seconds} 秒，服务器上不写任何东西。
- 读回来又核了一遍：面板的 {facts['panel_months']} 个月末在日期表里全部存在，股票顺序和面板一致，后复权收盘价和 `data3/daily_close.npz` 的 `close` 逐格相同；高低价相等的"一字板"日 {facts['ohlc_flat_days']:,} 个。
- 原始版本只导了高低价，后来发现 SAS 脚本的"坏区间替换"和"隔夜调整"两步都要用到收盘价，所以重导成四列（第一版文件是我自己生成的，已删）。

### 2.2 复权因子

- `hfq_factor`（列名 `{fac_column}`）只在除权除息日变动，所以只导出每只股票的首行和每次变动的行，共 {rpf['factor_points']:,} 行（{rpf['factor_changes']:,} 次变动，{rpf['factor_symbols']:,} 只股票全覆盖，值域 {rpf['factor_min']:.0f}–{rpf['factor_max']:,.0f}），读的时候按日期向前填充。
- 用它把后复权价除回去得到不复权价，月末收盘价和 `data3/daily_close.npz` 的 `uclose_m` 相比，{rpf['rebuilt_close_cells']:,} 个格子里最大绝对差 {rpf['rebuilt_close_max_abs_diff']:.6f} 元（99 分位 {rpf['rebuilt_close_p99_abs_diff']:.6f} 元），可以认为就是同一个价格。

### 2.3 报表可用性

- **年报公告日**（和第十、十七组一样的问题）：扩展报表里公告日晚于法定披露截止日（财年 + 1 年 4 月 30 日）的比例，FY2005–FY2009 平均 {late_early * 100:.1f}%，FY2010 {late_2010 * 100:.1f}%，FY2024–FY2025 平均 {late_late * 100:.1f}%。主口径按日历定"最新可用财年"（FY y 从 y+1 年 6 月末开始用），`*_notice` 对照改用公告日。
- **季报**：非 12 月的 {nondec:,} 行里有 {late:,} 行公告日晚于报告期末 120 天（2005–2009 年的行大多如此，是数据商的录入问题），主口径把这些行丢掉；12 月的行（年报）按日历规则。`NumEarnIncrease_notice` 对照全部按公告日。
- **SG&A 口径在 FY2017 变了**：研发费用从管理费用里拆出来单独披露，有研发费用数值的年报占比从 FY2016 的 {rd_share.loc[2016] * 100:.1f}% 跳到 FY2017 的 {rd_share.loc[2017] * 100:.1f}%（FY2025 {rd_share.loc[2025] * 100:.1f}%）；管理费用 / 营收的中位数因此从 FY2016 的 {by_fy.loc[2016, 'mg']:.3f} 掉到 FY2017 的 {by_fy.loc[2017, 'mg']:.3f}。把研发费用加回去后，全样本（管理 + 研发）/ 营收的中位数是 FY2016 {by_fy.loc[2016, 'mgrd']:.4f} → FY2017 {by_fy.loc[2017, 'mgrd']:.4f} → FY2018 {by_fy.loc[2018, 'mgrd']:.4f} → FY2019 {by_fy.loc[2019, 'mgrd']:.4f} → FY2020 {by_fy.loc[2020, 'mgrd']:.4f}；同一批公司（{n_firms_1617:,} 家）FY2016→FY2017 是 {mgrd_1617[0]:.4f} → {mgrd_1617[1]:.4f}，而管理费用单独看是 {mg_1617[0]:.4f} → {mg_1617[1]:.4f}。口径就连续了，所以 OrgCap 的 xsga = 销售费用 + 管理费用 + 研发费用。（FY2016 已经有 {n_early} 家单独披露研发费用，它们的管理费用率当年就是 {early.mg.median():.3f}，加回研发后 {early.mgrd.median():.3f}，同样连续。）
- **销售费用率在 FY2020 有一次台阶**：同一批公司（{n_firms_1920:,} 家）FY2019→FY2020 的销售费用 / 营收中位数从 {sale_1920[0]:.4f} 掉到 {sale_1920[1]:.4f}，{sale_drop_share * 100:.0f}% 的公司降幅超过 1 个百分点——和新收入准则（2020-01-01 起实施）把运输费从销售费用改计入营业成本一致。OrgCap 的 xsga 含销售费用，所以 FY2020 起递归的水平低一些（相当于中位公司 SG&A 的 {sale_step_pct:.0f}%），但信号按月做行业内标准化，公共的水平位移基本被减掉；2021 年后的两期结果本来也是零（§5）。
- 年报里营业收入低于 {REV_MIN / 1e8:.1f} 亿元（OSAP 的 `revt < 10` 百万美元按 7 元 / 美元折算）的行占 {rev_small * 100:.1f}%，Investment 按定义剔除。

### 2.4 股本变动和回购计划

- `share_capital.csv` 里变动原因含"回购"的 {n_rep_rows:,} 行，其中 {dec_share * 100:.1f}% 的总股本比上一条记录减少（回购注销）。面板内、日期齐全的回购事件 {facts['buyback_events']:,} 个、涉及 {facts['buyback_event_symbols']:,} 只股票。
- 服务器的 `buybacks` 表 {n_bb_rows:,} 行，已实施金额大于 0 的 {n_bb_done:,} 行，但公告日在 2018 年之前的只有 {facts['plan_rows_before_2018']} 行——这个表是后来才开始系统性采集的，所以"回购计划"代理只从 2018-01 起定义（{facts['plan_events']:,} 个事件、{facts['plan_event_symbols']:,} 只）。
- 池内"近 12 个月有回购注销"的股票数逐年是：

%%T_SR%%

  2006–2011 年只有个位数到十几只（2008、2009 年是 2–3 只），2013 年之后才上百。所以这个信号前几年的"有回购"组不构成一个组合（§4）。

### 2.5 行业和平减指数

- OrgCap 的行业标准化用申万一级行业（{facts['l1_groups']} 个），主口径取每只股票最新一行的行业码（{facts['l1_static_unclassified']} 只面板股票没有有效行业码，记为未分类、不参与标准化）；金融（银行 480000、非银金融 490000，{facts['l1_static_financial']} 只）按原文剔除 SIC 6000–6999 的做法剔除。
- 按"月末当时有效的分类"查，池内有一级行业码的比例是 {'、'.join(f"{k} {v * 100:.0f}%" for k, v in pit.items())}——2014 年之前只有六七成，所以主口径是 back-cast，`OrgCap_pit` 是真正的时点口径。
- 原文用美国 GNP 平减指数（FRED `GNPCTPI`），我们用世界银行的中国 GDP 平减指数：{facts['deflator_first']:.4f}（{facts['deflator_years'][0]}）→ {facts['deflator_last']:.4f}（{facts['deflator_years'][1]}）。

## 3. 构造口径

- **Investment**（Titman, Wei & Xie 2004，Sign −1）：年报的 capex / revenue，除以公司自身过去 36 个月该比率的滚动均值（至少 24 个月有值），营收低于 {REV_MIN / 1e8:.1f} 亿元的剔除。OSAP 源码把年度数据铺在月度网格上（每个财年从可用月起用 12 个月），所以这个"36 个月"实际是三个财年。五分位，等量分组。
- **NumEarnIncrease**（Loh & Warachka 2012，Sign +1，价格 ≥ 5 元）：单季净利润（累计值差分）同比连续为正的季度数，最多 8；最新一季同比不为正记 0；没有可用数据的季度中断连续计数。主切分用断点切分（零值占池内 {ne_zero:.0f}%，最大并列值平均占 {ne_tie:.0f}%，等量分组会把零值股票分到各档）。五分位。
- **OrgCap**（Eisfeldt & Papanikolaou 2013，Sign +1）：SG&A ÷ GDP 平减指数后递归（首年 4 × SG&A，之后 0.85 × 上年 + 本年），除以总资产，每月 1%/99% 缩尾，再按行业去均值除标准差。五分位，等量分组。
- **ShareRepurchase**（Ikenberry, Lakonishok & Vermaelen 1995，Sign +1）：二值，主口径 = 近 12 个月股本变动原因含"回购"。凡是有股本变动记录的股票，从它最早一条记录起都有 0/1 值（从没回购过的公司是 0，不是缺失）；面板里 {facts['share_capital_first_known_missing']} 只股票完全没有股本变动记录，整段记缺失。两组比较。
- **BidAskSpread**（Amihud & Mendelson 1986，Sign +1）：Corwin & Schultz (2012) 的有效价差估计，逐步照搬 OSAP 库的 SAS 预处理脚本：(1) 高低价相等或非正的"坏区间"用最近一个有效区间替换（收盘价在区间内就沿用，低于下沿则下沿 = 收盘价、上沿同步下移，高于上沿同理）；(2) 高低价之比超过 8 的丢弃；(3) 隔夜调整（用前一交易日的收盘价修正当日区间）；(4) 相邻两个交易日算 β、γ、α，得到日度价差估计，负的记 0；(5) 按月取均值，日估计不足 12 个的月份记缺失。它本身就是价格的一个比例（"hlspread already divides by price"）。七分位，等量分组。

**手工复算**（`exp30_osap_final.py` 里的 check，每个信号独立重算 600519 的一个月份）：

- Investment：{ci['month']} 用 FY{ci['month'][:4]} 的比率 {ci['fy2019']:.6f} ÷ 窗口内 {ci['window_values']} 个月的均值 = {ci['hand']:.6f}，存储值 {ci['signal']:.6f}。
- NumEarnIncrease：{cs_['month']} 最新可用季度 {cs_['quarter']}，同比增量 {'、'.join(f"{k} {v / 1e8:.1f} 亿" for k, v in cs_['last_growth'].items())}，连续 {cs_['streak']:.0f} 个季度为正，存储值 {cs_['signal']:.0f}。
- OrgCap：{co['month']} 用 FY{co['fy']}，OrgCap / 总资产 = {co['oc_over_at']:.4f}，行业码 {co['l1_code']}，当月 {co['firms_in_month']:,} 家公司一起缩尾和标准化，手算 {co['hand']:.4f}，存储值 {co['signal']:.4f}。
- ShareRepurchase：{cb['month']} 往前 12 个月内的回购事件 {cb['events']}，存储值 {cb['signal']:.0f}。
- BidAskSpread：{csp['month']}，{csp['bars']:,} 个交易日逐日重算的月均值 {csp['hand']:.7f}，存储值 {csp['signal']:.7f}。

**和原文 / SignalDoc 的差异**：

1. **Investment**。原文样本 1973–1996、市值加权、12 个月持有期；我们按月、等权为主。库存阶段按 SignalDoc 文字猜的是"季度 capex、12 个连续季度"，源码里是年度数据。`Investment_ttm` 保留了季度滚动 12 个月的口径作对照。
2. **NumEarnIncrease**。OSAP 的 Stata 原文在"九个季度同比全为正"时记 0、某一季缺失时也记 0；Python 移植版把缺失当正。SignalDoc 的文字是"最多 8"，主口径按文字来（九个季度全正记 8，缺失的中断计数），库规则作为对照 `NumEarnIncrease_osap`。
3. **OrgCap**。原文用美国 GNP 平减指数和 FF17 行业（SIC），我们用中国 GDP 平减指数和申万一级；行业主口径是 back-cast。原文的安慰剂变量（不做行业标准化）也算了：`OrgCap_noadj`。
4. **ShareRepurchase**。原文是现金流表的回购金额 `prstkc > 0`，我们没有这个字段，三个代理见 §2.4。另一个差别是代理口径记录的是"回购注销"（股本减少），而回购后作为库存股持有的那部分算在 `ShareRepurchase_treasury` 里。
5. **BidAskSpread**。原文用 CRSP 不复权日线、样本 1961–1980、原文 t 缺失；主口径用后复权日线（§11 有不复权对照）。原文是"double sort no LS"（双向排序、不做多空），我们按 SignalDoc 的分位做七分位多空。

## 4. 生产池结果（all_ew，主切分）

%%T_MAIN%%

另一套切分（ShareRepurchase 是 0/1 变量，只有"两组"这一种切法；其余四个信号结论不变）：

%%T_OTHER_SPLIT%%

- 覆盖（股票-月数 / 每月中位只数 / 首个有值月）：

%%T_COV%%

- 各档的平均下月收益（%，全样本；组的编号 1 = 信号值最低，即 OSAP 的"差"组）：

%%T_GRP5%%

%%T_GRP7%%

%%T_GRP2%%

  NumEarnIncrease 的分档基本单调（Q1 {f(GRP[GRP.signal == 'NumEarnIncrease'].groupby('group').ret.mean().iloc[0] * 100)} → Q5 {f(GRP[GRP.signal == 'NumEarnIncrease'].groupby('group').ret.mean().iloc[-1] * 100)}，Q4 略高于 Q5），但 Q1（零连增）是 {f(g('NumEarnIncrease', 'short_mean'))}%、Q5 是 {f(g('NumEarnIncrease', 'long_mean'))}%，而池等权是 {f(g('NumEarnIncrease', 'bench_mean'))}%——多空 {f(g('NumEarnIncrease', 'ls_mean'))}% 里，大头来自"没连增的股票涨得少"。BidAskSpread 的七档里高流动性的六档差不多（{f(GRP[GRP.signal == 'BidAskSpread'].groupby('group').ret.mean().iloc[0] * 100)}–{f(GRP[GRP.signal == 'BidAskSpread'].groupby('group').ret.mean().iloc[5] * 100)}%），只有价差最大的那一档掉到 {f(GRP[GRP.signal == 'BidAskSpread'].groupby('group').ret.mean().iloc[6] * 100)}%。

- 断点切分失效的月份：NumEarnIncrease 有 {len(deg_ne)} 个月（{'、'.join(deg_ne.month)}，{deg_ne.share_at_breakpoint.min() * 100:.0f}–{deg_ne.share_at_breakpoint.max() * 100:.0f}% 的股票并列在断点上），按规则剔除，所以主口径是 {int(ne.months)} 个月；`NumEarnIncrease_osap` 有 {len(deg_osap)} 个月（2006-01..2012-03，几乎全是 0）。ShareRepurchase 是二值变量，不受断点影响，但要求两组各至少 {MIN_GROUP} 只，所以 2006-07 之前"有回购"的组不足 {MIN_GROUP} 只，主口径从 2006-07 起（{int(sr.months)} 个月）。

## 5. 分期间（all_ew，主切分）

%%T_PER%%

- **NumEarnIncrease**：2011-2012（{int(row('NumEarnIncrease', period='2006-2012').months)} 个月）{ls('NumEarnIncrease', period='2006-2012')}、2013-2020 {ls('NumEarnIncrease', period='2013-2020')}、2021-2023 {ls('NumEarnIncrease', period='2021-2023')}、2024-2026 {ls('NumEarnIncrease', period='2024-2026')}。收益集中在 2013-2020，样本内为负。
- **ShareRepurchase**：2006-2012 {ls('ShareRepurchase', period='2006-2012')}（只有 {int(row('ShareRepurchase', period='2006-2012').n_top_med)} 只 vs {int(row('ShareRepurchase', period='2006-2012').n_bot_med)} 只）、2013-2020 {ls('ShareRepurchase', period='2013-2020')}、2021-2023 {ls('ShareRepurchase', period='2021-2023')}、2024-2026 {ls('ShareRepurchase', period='2024-2026')}。
- **BidAskSpread**：2006-2012 {ls('BidAskSpread', period='2006-2012')}、2013-2020 {ls('BidAskSpread', period='2013-2020')}、2021-2023 {ls('BidAskSpread', period='2021-2023')}、2024-2026 {ls('BidAskSpread', period='2024-2026')}。前三个时期都是负的，2024 年后归零。
- **Investment、OrgCap**：四期都在 ±0.5 以内，没有一期 t 过 2。

## 6. 三个其他加权方式（全样本，主切分）

%%T_VAR%%

没有变体能救回任何信号，也没有变体让哪个信号反过来成立：NumEarnIncrease 市值加权 {ls('NumEarnIncrease', variant='all_vw')}、剔最小 20% {ls('NumEarnIncrease', variant='ex20_ew')}、最大 1/3 市值 {ls('NumEarnIncrease', variant='large_ew')}，方向都是正的但 t 掉到 2.2–3.3；ShareRepurchase 的 `large_ew` 是 {ls('ShareRepurchase', variant='large_ew')}。

## 7. rank IC 和与现有因子的相关（`exp30_diag.py`）

%%T_IC%%

%%T_ICP%%

%%T_CORR%%

- **NumEarnIncrease 和 `ni_yoy` 的秩相关 {f(c_ne_niyoy, 1)}**（和 `dni_yoy` {f(c_ne_dni, 1)}、`rev_yoy` {f(c_ne_rev, 1)}）：连续利润增长和"净利润同比"本来就是一回事，只是把连续为正的季度数出来。
- **BidAskSpread 和 `amplitude_20` {f(c_ba_amp, 1)}、`ivol_60` {f(c_ba_ivol, 1)}、`vol_60` {f(c_ba_vol, 1)}**（信号已乘 Sign，即价差越小、振幅和波动越低）；和 `ln_float_mcap` 是 {f(c_ba_mcap, 1)}。
- **Investment 和 27 个因子的相关绝对值最大只有 {f(c_iv_max, 1)}**，确实是个新维度，但没有收益（IC {ics('Investment')}）。
- **OrgCap 和 `bp` {f(c_oc_bp, 1)}、`gross_margin_ttm` {f(c_oc_gm, 1)}**，相关都不高，IC 是 {ics('OrgCap')}。
- **ShareRepurchase 和 27 个因子的相关绝对值最大只有 {f(c_sr_max, 1)}**（回购多的公司 ROE 略高、市值略小）。

## 8. 累计 BH 和对照信号

累计家族（`exp30_bh_combined.py`，在第十七组 116 / 113 的基础上加这 {len(keep)} 个）：

%%T_BH%%

累计家族里多空 q 最小的 10 个（本批有 {n_top10_new} 个进前 10：NumEarnIncrease）：

%%T_BHTOP%%

替换口径（把 MomSeason06YrPlus 原始版换成加工版，{n_rep} 个测试）下这 {len(keep)} 个信号的多空 q 是：{'、'.join(f"{n} {f(cr.loc[n, 'bh_q_ls'], 4)}" for n in ORDER)}，是否过 0.05 的结论不变；OSAP-only 口径（去掉两个稳健性行）是 {n_add_osap} / {n_rep_osap} 个。

对照信号（不计入 BH）：

%%T_CHECK%%

%%T_CHECKP%%

- **Investment**：用公告日 {ls('Investment_notice')}，季度滚动 12 个月口径 {ls('Investment_ttm')}（{int(row('Investment_ttm').months)} 个月，2013-05 起）。三个口径都是零。
- **NumEarnIncrease**：OSAP 库规则 {ls('NumEarnIncrease_osap')}（{int(osap_check.months)} 个月，断点切分；等量分组 {f(osap_check_cnt.ls_mean)}，t {f(osap_check_cnt.ls_t)}，{int(osap_check_cnt.months)} 个月）、全部季报按公告日 {ls('NumEarnIncrease_notice')}。两个对照都过 t = 3，方向一致——这个信号对"怎么数"不敏感。
- **OrgCap**：十分位 {ls('OrgCap_d10')}、不平减 {ls('OrgCap_nodefl')}、截断公司改用稳态初值 {ls('OrgCap_steady')}、时点行业 {ls('OrgCap_pit')}、公告日 {ls('OrgCap_notice')}、不做行业标准化 {ls('OrgCap_noadj')}——没有一个过 t = 2。唯一接近的是 `OrgCap_notice` 的 2006-2012（{ls('OrgCap_notice', period='2006-2012')}，{int(row('OrgCap_notice', period='2006-2012').months)} 个月），后面两期都是零。
- **ShareRepurchase**：回购计划 {ls('ShareRepurchase_plan')}（{int(plan_check.months)} 个月，2018-09 起）、库存股 {ls('ShareRepurchase_treasury')}（{int(treas_check.months)} 个月）。三个代理里只有主口径显著。回购计划口径 2024-2026 是 {ls('ShareRepurchase_plan', period='2024-2026')}，但 2021-2023 是 {ls('ShareRepurchase_plan', period='2021-2023')}。
- **BidAskSpread**：十分位 {ls('BidAskSpread_d10')}，和七分位一样。

## 9. 是不是现有因子的换皮（`exp30_incr.py`）

样本：27 个面板因子里 12 个起得晚（bp、leverage 2016-04，7 个 2017-02，3 个增长因子 2017-04），要求 27 个全部有值，所以这一节是 2017-04 起的 {int(inc_full.loc[('Investment', 'Investment~raw')].months)} 个月，和主表的月数不同；本节内的原始值和残差值在同一样本上可比。`~raw` = 原始信号主切分，`~count` = 原始信号等量分组，`~close` = 对相关最高的 5 个因子取秩残差，`~all27` = 对全部 27 个取秩残差（ShareRepurchase 是 0/1 变量，这两行用的是另一种算法，见本节末尾）。

%%T_INCS%%

%%T_INCC%%

%%T_INC%%

%%T_INCP%%

- **NumEarnIncrease**：原始（等量）{f(ne_cnt.ls_mean)}（t {f(ne_cnt.ls_t)}）→ 对 5 个最相关因子取残差 {f(ne_close.ls_mean)}（t {f(ne_close.ls_t)}）→ 对 27 个 {f(ne_all.ls_mean)}（t {f(ne_all.ls_t)}）；IC 从 {f(ne_cnt.ic_mean)}（t {f(ne_cnt.ic_t)}）降到 {f(ne_all.ic_mean)}（t {f(ne_all.ic_t)}）。去掉增长因子后多空只剩两三成。
- **BidAskSpread**：原始 {f(ba_raw.ls_mean)}（t {f(ba_raw.ls_t)}）→ 对 5 个最相关因子 {f(ba_close.ls_mean)}（t {f(ba_close.ls_t)}）→ 对 27 个 {f(ba_all.ls_mean)}（t {f(ba_all.ls_t)}）。残差后符号翻正、幅度归零，是振幅 / 波动率因子的换皮。
- **ShareRepurchase**：原始 {f(sr_raw.ls_mean)}（t {f(sr_raw.ls_t)}）→ {f(sr_close.ls_mean)}（t {f(sr_close.ls_t)}）→ {f(sr_all.ls_mean)}（t {f(sr_all.ls_t)}）。本来 t 就不到 2，扣掉因子效应后剩一半。
- **Investment、OrgCap**：残差前后都是零。

**二值信号的残差要换一种算法**。ShareRepurchase 只有 0/1 两个值，对因子取残差后，每个组内部的残差排序正好是拟合值排序的镜像（组内秩相关 {f(INCB.corr_fit_resid_within.iloc[0], 4)}），所以"秩残差"的多空和 IC 量的其实是因子、不是信号：

%%T_INCB%%

  秩残差的 IC 是 {f(INCB.ic_rank_resid.iloc[0] * 100)}（t {f(INCB.ic_rank_resid_t.iloc[0])}），看着像"去掉因子后符号反转"；按未排序的残差算只有 {f(INCB.ic_level_resid.iloc[0] * 100)}（t {f(INCB.ic_level_resid_t.iloc[0])}），原始 IC 是 {f(INCB.ic_raw.iloc[0] * 100)}（t {f(INCB.ic_raw_t.iloc[0])}）。所以上表里 ShareRepurchase 的 `~close` / `~all27` 用的是另一种口径：把因子效应从收益里扣掉（当月收益对因子秩做 OLS），再比较同样的两组。残差检验本来就是探索性的，不在 ADR-009 闸门里。

## 10. 成本和持有期（`exp30_checks.py`）

项目费率（佣金万 {COMMISSION * 10000:.1f}、滑点 {SLIPPAGE * 10000:.0f}bp、印花税卖出方、过户费双向），往返 {cost_lo:.3f}%–{cost_hi:.3f}%；净多空按两条腿各自的月换手扣：

%%T_COST%%

持有期（重叠的月度组合、复利，NW t 用 h 阶滞后）：

%%T_HOLD%%

- **NumEarnIncrease** 月换手只有 {f(cost_ne.turn_long, 1)}% / {f(cost_ne.turn_short, 1)}%，毛多空 {f(cost_ne.gross_ls)} 扣完成本是 {f(cost_ne.net_ls)}（t {f(cost_ne.net_ls_t)}）；只做多超额毛 {f(cost_ne.gross_ex)} → 净 {f(cost_ne.net_ex)}（t {f(cost_ne.net_ex_t)}）。持有 3 个月多空 {f(h3_ne.ls_mean)}%/期（t {f(h3_ne.ls_t)}）。
- **ShareRepurchase** 净多空 {f(cost_sr.net_ls)}（t {f(cost_sr.net_ls_t)}），净只做多超额 {f(cost_sr.net_ex)}（t {f(cost_sr.net_ex_t)}）；持有 12 个月全样本 {f(h12_sr.ls_mean)}%/期（t {f(h12_sr.ls_t)}），但 2021 年后是零（§5）。
- **BidAskSpread** 月换手 {f(cost_ba.turn_long, 0)}% / {f(cost_ba.turn_short, 0)}%，毛多空 {f(cost_ba.gross_ls)} 扣完成本 {f(cost_ba.net_ls)}（t {f(cost_ba.net_ls_t)}）；持有 3 个月 {f(h3_ba.ls_mean)}%/期（t {f(h3_ba.ls_t)}）。
- **Investment、OrgCap** 净多空 {f(cost_iv.net_ls)}（t {f(cost_iv.net_ls_t)}）、{f(cost_oc.net_ls)}（t {f(cost_oc.net_ls_t)}）。

## 11. BidAskSpread 用不复权价格重算（`exp30_rawprice.py`）

Corwin–Schulz 的原始代码用的是不复权价格。它的隔夜调整要把前一交易日的收盘价和当日的高低价比——日内高低价之比在两种价格下完全一样，差别主要在除权除息日：不复权价格在这天跳空（前收高于当日最高价），多触发一次隔夜调整；后复权价把这个跳空抹平了，不触发。所以主口径（后复权）和原文有一处差别，这里用不复权价格把整条链重算了一遍作对照。

%%T_CS%%

隔夜调整去重后：不复权口径独有 {rpf['overnight_raw_only']:,} 次，后复权口径独有 {rpf['overnight_hfq_only']:,} 次，两个口径都触发 {rpf['overnight_both']:,} 次，独有的合计只占 {only_share:.1f}%。按分支统计，不复权口径的"前收高于当日最高价"多 {d_above:,} 次、"前收低于当日最低价"少 {-d_below:,} 次——除权除息日不复权价格跳空（前收落在当日最高价之上），复权后跳空被抹平。（同一格可能在不同分支、不同口径下各触发一次，所以分支计数不能拆回去重后的总数。）

%%T_RPCMP%%

不复权口径的结果（等量七分位）：

%%T_RP%%

%%T_RPV%%

%%T_RPI%%

两个口径的月均值几乎相同（逐月秩相关中位 {rpf['rank_corr_median']:.4f}），多空 {rps()}、IC {rpi()}，和主口径的 {ls('BidAskSpread')}、{ics('BidAskSpread')} 一样。**价格基准不是问题**，结论（方向和 OSAP 相反、是振幅 / 波动率的换皮、2024 年后归零）不变。

## 12. 每个信号一句话

- **NumEarnIncrease**：生产池 {ls('NumEarnIncrease')}、IC {ics('NumEarnIncrease')}、累计 q {f(gate['NumEarnIncrease']['q_ls'], 4)}，字面过闸门；但和 `ni_yoy` 相关 {f(c_ne_niyoy, 0)}、对 27 个因子取残差后 {f(ne_all.ls_mean)}（t {f(ne_all.ls_t)}）、样本内为负、只做多超额弱 → **只记录**。
- **ShareRepurchase**：{ls('ShareRepurchase')}，靠累计 q {f(gate['ShareRepurchase']['q_ls'], 4)} 过线；但口径是代理、另两个代理不显著、2021 年后为零、扣因子后 {f(sr_all.ls_mean)}（t {f(sr_all.ls_t)}）→ **只记录**。
- **BidAskSpread**：{ls('BidAskSpread')}、IC {ics('BidAskSpread')}，方向和 OSAP 相反（不翻符号）；对振幅 / 波动率取残差后归零；不复权口径相同 → **只记录**。
- **Investment**：{ls('Investment')}、IC {ics('Investment')}，三个口径都是零，不成立。
- **OrgCap**：{ls('OrgCap')}、IC {ics('OrgCap')}，六个对照口径都不过 t = 2，不成立。

## 13. 局限

- **ShareRepurchase 是代理口径**，而且主口径记的是"回购注销"；回购计划表 2018 年之前基本没有数据（§2.4）。前几年"有回购"的组只有十几只股票。
- **NumEarnIncrease 的主口径按 SignalDoc 文字写**（九个季度全正记 8），和 OSAP 库代码（记 0）不同；两个口径都过 t = 3（§8）。
- **OrgCap 的行业是回推的**（2014 年前池内只有六七成股票有一级行业码，§2.5），时点口径 `OrgCap_pit` 也只有 {ls('OrgCap_pit')}。SG&A 的口径有两次变化：FY2017 研发费用从管理费用拆出（已加回，§2.3），FY2020 销售费用率下了一个台阶（§2.3），后者对信号的影响没有单独做对照。
- **扩展报表的公告日偏晚**（FY2005–FY2009 有 {late_early * 100:.0f}% 晚于法定截止日，§2.3），主口径按日历定最新可用财年，用公告日的对照结果相同。
- **BidAskSpread 主口径用后复权价格**，和原文的不复权价格有一处差别（除权日的隔夜调整），§11 的不复权对照显示结论不变。日估计为负被记 0 的比例近四成（{facts['cs_zero_share'] * 100:.1f}%），这是 Corwin–Schulz 估计的常态。
- 本批没有做加工版（生产口径：MAD 去极值 → 行业 + 市值中性化 → z 分数）。NumEarnIncrease 字面过了闸门，如果要进一步考虑它，下一步是先做加工版重测（RD、RevenueSurprise、DelDRC 都走过这一步）。
- 残差检验（§9）是探索性的，不在 ADR-009 闸门里；OLS 用秩做，结果对选哪些因子敏感。

## 14. 文件与下一步

- 脚本：`research/factor_check/export_group7.py`、`export_group8.py`、`export_group9.py`、`convert_wb_deflator.py`、`exp30_osap_final.py`、`exp30_diag.py`、`exp30_incr.py`、`exp30_checks.py`、`exp30_bh_combined.py`、`exp30_rawprice.py`、`exp30_report.py`（主脚本 {main_seconds:.0f} 秒跑完）
- 输出（不入 git）：`data/exp30_*`、`data8/daily_ohlc.npz`、`data8/hfq_factor_points.csv`、`data8/buybacks.csv`、`data9/cn_gdp_deflator.csv`、`data9/raw_wb_gdp_deflator/`

**库存**（按 SignalDoc 2026.10 的 {n_pred} 个 predictor 和各批结果文件里出现过的名字统计）：测完这批是 {n_tested} 个，剩 {n_pred - n_tested} 个——会计 {untested_by_cat['Accounting']}、分析师 {untested_by_cat['Analyst']}、Options {untested_by_cat['Options']}、Other {untested_by_cat['Other']}、价格 {untested_by_cat['Price']}、13F {untested_by_cat['13F']}、交易 {untested_by_cat['Trading']}、Event {untested_by_cat['Event']}。

- 会计 {untested_by_cat['Accounting']} 个 = {len(acc['own_factor'])} 个我们现有 27 因子的 OSAP 原版（BM、BMdec、CF、cfp、DivYieldST、EP、GP、Leverage、roaq、RoE、SP）+ {len(acc['variant_of'])} 个已测信号或现有因子的变体 + {len(acc['impossible'])} 个缺字段（广告费、递延费用、在手订单、养老金、脏盈余项目、房地产、回购 / 增发金额、分析师一致预期等）+ RDAbility（要研发费用 8 年窗口，FY2027 才够、2028-06 才可用）。按你 12-30 的决定，这 {untested_by_cat['Accounting']} 个不再验证。
- 分析师 {untested_by_cat['Analyst']} 个需要一致预期历史（你 12-29 定：先不买）；Options {untested_by_cat['Options']} 个是个股期权信号，A 股没有个股期权（第十五组）。
- 小类别剩下 {len(left_small)} 个：{'、'.join(f'`{x}`' for x in left_small)}。逐个看定义：hire 要员工人数（服务器没有这个字段）；CitationsRD / PatentsRD 要专利和引用数；CustomerMomentum / iomom_cust / iomom_supp / retConglomerate / sinAlgo 要分部数据或 BEA 投入产出表；Mom6mJunk 要信用评级；BetaLiquidityPS 要 Pastor 的流动性创新序列；ProbInformedTrading 要从已存档的网站下载参数估计；Governance / Activism1 / Activism2 要 IRRC 治理指数；Spinoff 要分拆上市事件清单。
- **这批的结论都是"只记录"**。OSAP 这条线到这里按你的要求收尾了；候选名单仍是 RD #3、RevenueSurprise #4。
"""
    placeholders = [("%%T_SIG%%", T_SIG), ("%%T_SR%%", T_SR), ("%%T_MAIN%%", T_MAIN),
                    ("%%T_OTHER_SPLIT%%", T_OTHER_SPLIT), ("%%T_COV%%", T_COV), ("%%T_GRP5%%", T_GRP5),
                    ("%%T_GRP7%%", T_GRP7), ("%%T_GRP2%%", T_GRP2), ("%%T_PER%%", T_PER), ("%%T_VAR%%", T_VAR),
                    ("%%T_IC%%", T_IC), ("%%T_ICP%%", T_ICP), ("%%T_CORR%%", T_CORR), ("%%T_BH%%", T_BH),
                    ("%%T_BHTOP%%", T_BHTOP), ("%%T_CHECK%%", T_CHECK), ("%%T_CHECKP%%", T_CHECKP),
                    ("%%T_INCS%%", T_INCS), ("%%T_INCC%%", T_INCC), ("%%T_INC%%", T_INC), ("%%T_INCP%%", T_INCP),
                    ("%%T_INCB%%", T_INCB), ("%%T_COST%%", T_COST), ("%%T_HOLD%%", T_HOLD), ("%%T_CS%%", T_CS),
                    ("%%T_RPCMP%%", T_RPCMP), ("%%T_RP%%", T_RP), ("%%T_RPV%%", T_RPV), ("%%T_RPI%%", T_RPI)]
    for key, val in placeholders:
        assert text.count(key) == 1, f"{key} appears {text.count(key)} times"
        text = text.replace(key, val)
    check(text, "factor-check18")
    DOC.write_text(text, encoding="utf-8")
    print("wrote", DOC, f"({len(text.encode('utf-8')) / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
