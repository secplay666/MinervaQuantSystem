"""Experiment 29f (2026-12-29): write docs/research/factor-check17-2026-12.md (the OSAP leftovers batch 17:
ShortInterest, betaVIX, FirmAge, Herf, HerfAsset, HerfBE) from the outputs of the exp29 scripts, so that no
number is typed by hand.

Usage: python exp29_report.py
"""
from __future__ import annotations

import glob
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import false_discovery_control, norm

from exp29_checks import COMMISSION, SLIPPAGE, round_trip_cost
from exp29_incr import FUNDAMENTAL, LISTED_SIGNALS
from exp29_osap_misc import (BETA_VIX_MINOBS, CHECKS, DECILE_CHECKS, FAMILY, HHI_MIN_FIRMS, MIN_POOL, NQ,
                             PERIODS, PIT_START, PRIMARY, REGULATED_L1, VARIANTS)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
D = HERE / "data"
DOC = ROOT / "docs" / "research" / "factor-check17-2026-12.md"
UNIV = {"pool": "生产池", "listed": "全部上市 A 股"}
SIGNAL_ORDER = ["ShortInterest", "betaVIX", "FirmAge", "Herf", "HerfAsset", "HerfBE"]
SIGNALS_URL = {
    "c7437244": "https://www.csrc.gov.cn/csrc/c100028/c7437244/content.shtml",
    "c7459730": "https://www.csrc.gov.cn/csrc/c100028/c7459730/content.shtml",
    "c7493852": "https://www.csrc.gov.cn/csrc/c100028/c7493852/content.shtml",
    "rmrb": "https://paper.people.com.cn/rmrb/html/2024-07/11/nw.D110000renmrb_20240711_2-07.htm",
}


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
    S = pd.read_csv(D / "exp29_summary.csv")
    I = pd.read_csv(D / "exp29_ic_summary.csv")
    C = pd.read_csv(D / "exp29_corr_existing.csv", index_col=0)
    BHL = pd.read_csv(D / "exp29_bh_ls.csv").set_index("signal")
    BHI = pd.read_csv(D / "exp29_bh_ic.csv").set_index("signal")
    CUMA = pd.read_csv(D / "exp29_bh_combined_add.csv")
    CUMR = pd.read_csv(D / "exp29_bh_combined_replace.csv")
    INC = pd.read_csv(D / "exp29_incr.csv")
    INCS = pd.read_csv(D / "exp29_incr_sample.csv")
    INCC = pd.read_csv(D / "exp29_incr_close.csv")
    INCL = pd.read_csv(D / "exp29_incr_listed.csv")
    INCLS = pd.read_csv(D / "exp29_incr_listed_sample.csv")
    INCLT = pd.read_csv(D / "exp29_incr_listed_ties.csv")
    COST = pd.read_csv(D / "exp29_cost.csv")
    HOLD = pd.read_csv(D / "exp29_hold.csv")
    GRP = pd.read_csv(D / "exp29_groups.csv")
    DEG = pd.read_csv(D / "exp29_degenerate.csv")
    LEG = pd.read_csv(D / "exp29_herf_legs.csv")
    facts = json.loads((D / "exp29_facts.json").read_text(encoding="utf-8"))
    sd = pd.read_csv(ROOT / "research" / "osap" / "SignalDoc.csv")
    rules = json.loads((ROOT / "configs" / "market_rules" / "cn_a_share.json").read_text(encoding="utf-8"))

    # ---- the vendor files, re-read for the facts that exp29_facts.json does not store -----------------------
    mg = pd.read_csv(HERE / "data5" / "em_margin_monthend.csv", dtype={"SCODE": str},
                     usecols=["SCODE", "DATE", "RQYL", "TRADE_MARKET"])
    file_rows, file_syms = len(mg), int(mg.SCODE.nunique())
    file_dates, file_first, file_last = int(mg.DATE.nunique()), str(mg.DATE.min()), str(mg.DATE.max())
    mg["ym"] = mg.DATE.str[:7]
    g = mg.groupby("SCODE").ym.agg(first="min", last="max", nmonths="nunique")
    g["span"] = ((g["last"].str[:4].astype(int) - g["first"].str[:4].astype(int)) * 12
                 + (g["last"].str[5:7].astype(int) - g["first"].str[5:7].astype(int)) + 1)
    gap_syms, gap_months = int(((g.span - g.nmonths) > 0).sum()), int((g.span - g.nmonths).sum())
    zero_rows = int((mg.RQYL == 0).sum())
    neg_rows = int((mg.RQYL < 0).sum())
    assert zero_rows == 81424 and neg_rows == 0 and int(mg.RQYL.isna().sum()) == 0
    dup_rows = int(mg.duplicated(["SCODE", "DATE"]).sum())
    markets = mg.TRADE_MARKET.value_counts()
    n_market_groups = int((markets > 5000).sum())
    del mg, g

    inc = pd.read_csv(HERE / "data4" / "fin_income_ext_q.csv", dtype={"symbol": str},
                      usecols=["symbol", "report_date", "report_type", "notice_date", "revenue"])
    a = inc[inc.report_type == "年报"].copy()
    a["fy"] = a.report_date.str[:4].astype(int)
    a["nd"] = pd.to_datetime(a.notice_date, errors="coerce")
    a["late"] = a.nd > pd.to_datetime((a.fy + 1).astype(str) + "-04-30")
    late_by_fy = a.groupby("fy").late.mean()
    late_early = float(late_by_fy.loc[2005:2009].mean())
    late_2010 = float(late_by_fy.loc[2010])
    late_late = float(late_by_fy.loc[2024:2025].mean())
    per = a[a.nd.notna()].groupby("symbol").late.agg(size="size", nuniq="nunique", mean="mean")
    per = per[per["size"] >= 2]
    n_firms_multi, n_firms_mixed = len(per), int((per.nuniq > 1).sum())
    del inc, a, per

    vix = pd.read_csv(HERE / "data6" / "vix_daily.csv")
    n_vix_rows = len(vix)
    assert vix.date.iloc[0] == "1986-01-02" and vix.date.iloc[-1] == "2026-12-24"
    del vix

    panel = np.load(D / "panel.npz", allow_pickle=True)
    panel_factors = [str(x) for x in panel["factors"]]

    # point-in-time coverage of the pool by the industry table: at each month end, the share of pool names whose
    # latest row (latest start_date <= month end) is still valid and carries a level-1 / level-3 name
    sw = pd.read_csv(HERE / "data6" / "industry_sw.csv", dtype={"symbol": str})
    sw["start"] = pd.to_datetime(sw.start_date)
    sw["end"] = pd.to_datetime(sw.end_date)
    syms = np.array([str(x) for x in panel["symbols"]])
    sess = np.array([str(x) for x in panel["sessions"]])
    mend = pd.to_datetime([str(x) for x in sess[np.asarray(panel["rows"], dtype=np.int64)]]).to_numpy("datetime64[ns]")
    puniv = panel["universe"].astype(bool)
    sw["j"] = pd.Index(syms).get_indexer(sw.symbol)
    in_panel = sw.j >= 0
    assert sw[in_panel].j.nunique() == len(syms), "a panel symbol is missing from the industry table"
    n_sw_rows_not_panel = int((~in_panel).sum())
    assert n_sw_rows_not_panel == 58, n_sw_rows_not_panel
    sw = sw[in_panel]
    pick_l3 = np.zeros(puniv.shape, bool)
    pick_l1 = np.zeros(puniv.shape, bool)
    for _, grp in sw.groupby("j", sort=False):
        grp = grp.sort_values("start")
        st, en = grp.start.to_numpy("datetime64[ns]"), grp.end.to_numpy("datetime64[ns]")
        ii = np.maximum(np.searchsorted(st, mend, side="right") - 1, 0)
        valid = (st[ii] <= mend) & (np.isnat(en[ii]) | (en[ii] > mend))
        pick_l3[:, grp.j.iloc[0]] = valid & grp.l3_name.notna().to_numpy()[ii]
        pick_l1[:, grp.j.iloc[0]] = valid & grp.l1_name.notna().to_numpy()[ii]
    cov_l3 = (pick_l3 & puniv).sum(axis=1) / puniv.sum(axis=1)
    cov_l1 = (pick_l1 & puniv).sum(axis=1) / puniv.sum(axis=1)
    pyear = np.array([str(m)[:4] for m in mend.astype("datetime64[M]")])
    cov_by_year = pd.DataFrame({"year": pyear, "l1": cov_l1, "l3": cov_l3}).groupby("year").mean()
    n_l3_rows = int(sw.l3_name.notna().sum())
    n_l3_rows_sw2021 = int((sw.l3_name.notna() & (sw.sw_version == "SW2021")).sum())
    n_sw_rows = len(sw)
    assert cov_by_year.loc["2006", "l3"] < 0.35 and cov_by_year.loc["2020", "l3"] < 0.5
    assert cov_by_year.loc["2022", "l3"] > 0.99 and cov_by_year.loc["2015", "l1"] > 0.99
    l3_early = cov_by_year.loc["2006":"2020", "l3"]
    l3_early_min, l3_early_max = l3_early.min() * 100, l3_early.max() * 100
    assert 0.29 < l3_early.min() < 0.31 and 0.46 < l3_early.max() < 0.48, (l3_early_min, l3_early_max)
    del sw, pick_l3, pick_l1

    pfac = [str(x) for x in panel_factors]
    pmonths = np.array([str(x)[:7] for x in panel["sessions"]])[np.asarray(panel["rows"], dtype=np.int64)]
    pvals, puniv = panel["values"], panel["universe"].astype(bool)
    fac_first = {}
    for j, nm in enumerate(pfac):
        has = (np.isfinite(pvals[:, :, j]) & puniv).any(axis=1)
        fac_first[nm] = str(pmonths[int(np.argmax(has))]) if has.any() else "-"
    fac_starts = sorted(set(fac_first.values()))
    n_fac_early = sum(1 for v in fac_first.values() if v == fac_starts[0])
    fac_late = {k: v for k, v in fac_first.items() if v != fac_starts[0]}
    fac_late_by_start = {s: sorted(k for k, v in fac_late.items() if v == s) for s in fac_starts[1:]}
    assert fac_starts == ["2006-01", "2016-04", "2017-02", "2017-04"] and n_fac_early == 15, fac_starts
    assert len(fac_late) == 12 and set(fac_late) <= set(FUNDAMENTAL)
    del pvals, puniv, panel
    assert len(pfac) == 27 and len(FUNDAMENTAL) == 13 and len([x for x in pfac if x not in FUNDAMENTAL]) == 14

    # ---- consistency of the inputs ---------------------------------------------------------------------------
    keep = facts["counted_bh"]
    assert keep == FAMILY and facts["dropped_bh"] == {}
    assert set(FAMILY) | set(CHECKS) == set(S.signal)
    n_add, n_rep = len(CUMA), len(CUMR)
    n_add_osap = len(pd.read_csv(D / "exp29_bh_combined_add_osap.csv"))
    n_rep_osap = len(pd.read_csv(D / "exp29_bh_combined_replace_osap.csv"))
    assert (n_add, n_rep, n_add_osap, n_rep_osap) == (116, 113, 114, 111), (n_add, n_rep, n_add_osap, n_rep_osap)
    assert set(CUMA[CUMA.batch == "exp29"].signal) == set(FAMILY)
    assert file_rows == 350631 and file_syms == 5040 and file_dates == 168 and dup_rows == 0
    assert (file_first, file_last) == ("2013-01-30", "2026-12-24") and gap_syms == 325 and gap_months == 8952
    assert facts["margin_rows"] == 320275 and facts["margin_months"] == 167 and facts["margin_first"] == "2013-01-30"
    assert facts["margin_last"] == "2026-11-27" and facts["margin_first_panel_month"] == "2013-01"
    assert n_vix_rows == 10358 and facts["vxo_obs"] == 9002 and facts["vix_obs"] == 9346
    assert facts["herf_groups"] == 337 and facts["herf_groups_in_table"] == 338 and facts["herf_l1pit_groups"] == 31
    assert facts["found_date_missing"] == 1624 and facts["list_date_missing"] == 0
    assert facts["panel_l3_missing"] == 70 and facts["panel_symbols_without_statement"] == 6
    assert facts["statement_fy"] == [2005, 2025] and facts["panel_first"] == "2006-01" and facts["panel_last"] == "2026-11"
    assert abs(facts["check_000001"]["rqyl"] / facts["check_000001"]["total_shares"] * 100
               - facts["check_000001"]["si_pct"]) < 1e-9
    assert abs(facts["check_600519"]["b2"] - facts["check_600519"]["b2_vix"]) < 1e-5
    assert abs(facts["check_600519_herf"]["three_year_mean"] - facts["check_600519_herf"]["signal"]) < 1e-12
    assert len({facts["check_600519_herf"]["years"][y]["firms"] for y in ("2021", "2022", "2023")}) == 1
    assert abs(facts["check_600519_age"]["age_months"] - 274) < 1e-9
    assert facts["ties"]["ShortInterest"]["degenerate_months"] == 1
    assert all(v["degenerate_months"] == 0 for k, v in facts["ties"].items() if k != "ShortInterest"
               and not k.startswith("ShortInterest_"))
    # the two regulated level-1 industries are excluded from the Herf family, so the legs hold fewer names
    assert int(LEG.month.nunique()) == 234 and LEG.l1.nunique() == 28 == len(facts["herf_leg_l1"])
    assert not (set(LEG.l1) & set(REGULATED_L1))

    o = sd[sd["Cat.Data"].isin(["Trading", "Price", "Other"]) & sd.Acronym.isin(FAMILY)].copy()
    o = o.rename(columns={"T-Stat": "t_stat", "Return": "ret_op", "LS Quantile": "ls_quantile",
                          "Portfolio Period": "hold_op"})
    assert len(o) == 6 and (o["Cat.Signal"] == "Predictor").all() and (o.Sign == -1).all()
    assert set(o.Acronym) == set(FAMILY)
    assert o.set_index("Acronym").loc["FirmAge", "ls_quantile"] != o.set_index("Acronym").loc["FirmAge", "ls_quantile"]
    o = o.set_index("Acronym").loc[SIGNAL_ORDER].reset_index()
    n_pred = int((sd["Cat.Signal"] == "Predictor").sum())
    n_by_cat = sd[sd["Cat.Signal"] == "Predictor"]["Cat.Data"].value_counts()

    # ---- accessors ------------------------------------------------------------------------------------------
    def row(name, ukey="pool", period="full", variant="all_ew", split=None):
        q = S[(S.signal == name) & (S.universe == ukey) & (S.period == period) & (S.variant == variant)
              & (S.split == (split or PRIMARY[name]))]
        assert len(q) <= 1, f"{name} {ukey} {period} {variant}: {len(q)} rows"
        return q.iloc[0] if len(q) else None

    def g(name, col, ukey="pool", period="full", variant="all_ew", split=None) -> float:
        r = row(name, ukey, period, variant, split)
        return float(r[col]) if r is not None else float("nan")

    def ls(name, ukey="pool", period="full", variant="all_ew", split=None) -> str:
        return f"{f(g(name, 'ls_mean', ukey, period, variant, split))}（t {f(g(name, 'ls_t', ukey, period, variant, split))}）"

    def exs(name, ukey="pool", period="full", variant="all_ew", split=None) -> str:
        return f"{f(g(name, 'ex_mean', ukey, period, variant, split))}（t {f(g(name, 'ex_t', ukey, period, variant, split))}）"

    def ic(name, ukey="pool", period="full") -> tuple[float, float, int]:
        q = I[(I.signal == name) & (I.universe == ukey) & (I.period == period)]
        assert len(q) <= 1, f"IC {name} {ukey} {period}: {len(q)} rows"
        return (float(q.ic_mean.iloc[0]), float(q.ic_t.iloc[0]), int(q.months.iloc[0])) if len(q) else (
            float("nan"), float("nan"), 0)

    def ics(name, ukey="pool", period="full") -> str:
        v = ic(name, ukey, period)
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

    tag = {n: ("家族" if n in FAMILY else "对照") for n in FAMILY + CHECKS}
    ca = CUMA.set_index("signal")
    cr = CUMR.set_index("signal")
    q_ic_batch = pd.Series(false_discovery_control(2 * norm.sf(np.abs(BHI.ic_t.to_numpy()))), index=BHI.index)
    gate = {}
    for n in keep:
        t = float(BHL.loc[n, "ls_t"])
        ql, qi = float(ca.loc[n, "bh_q_ls"]), float(ca.loc[n, "bh_q_ic"])
        gate[n] = {"ls_t": t, "q_ls": ql, "q_ic": qi, "pass_ls": abs(t) > 3 or ql < 0.05, "pass_ic": qi < 0.05}
    assert not any(v["pass_ls"] or v["pass_ic"] for v in gate.values()), gate
    assert all(float(BHL.loc[n, "bh_q_ls"]) > 0.05 for n in keep)

    costs = [round_trip_cost(str(p + 1), rules) for p in pd.period_range("2006-01", "2026-11", freq="M")]
    cost_lo, cost_hi = min(costs) * 100, max(costs) * 100
    assert 0.20 < cost_lo < 0.21 and 0.25 < cost_hi < 0.26, (cost_lo, cost_hi)

    # ---- tables ---------------------------------------------------------------------------------------------
    def sig_row(r) -> list:
        return [f"`{r['Acronym']}`", r["Cat.Data"], f"{r.Authors} {int(r.Year)} {r.Journal}", f(r.t_stat),
                f(r.ret_op), "缺（按 10）" if r.Acronym == "FirmAge" else "0.2", f(r.hold_op, 0)]

    T_SIG = table(["信号", "类别", "出处", "原文 t", "原文月收益 %", "分位", "持有期（月）"],
                  [sig_row(r) for _, r in o.iterrows()])

    mb = facts["margin_by_year"]
    T_MARGIN = table(["年份", "月数", "池内可融券只数（中位）", "池内零融券占比 %", "全部上市可融券只数（中位）",
                      "全部上市零融券占比 %", "全市场融券余量（十亿股，中位）"], [
        [y, int(v["months"]), f(v["pool_eligible"], 0), f(v["pool_zero_share"] * 100, 1), f(v["listed_eligible"], 0),
         f(v["listed_zero_share"] * 100, 1), f(v["balance_bn_shares"])]
        for y, v in mb.items()])
    bal = {y: v["balance_bn_shares"] for y, v in mb.items()}
    bal_peak, bal_2026 = bal["2021"], bal["2026"]
    assert bal_peak == max(bal.values()) and bal_2026 < 0.15 * bal_peak

    T_HERF = table(["财年", "有年报的公司数", "行业组数（≥5 家）", "组内公司数中位", "HHI 中位", "HHI 10 分位",
                    "HHI 90 分位"], [[int(r["fy"]), f"{int(r['firms']):,}", int(r["groups"]), f(r["median_firms"], 0),
                                      f(r["median_hhi"], 3), f(r["p10_hhi"], 3), f(r["p90_hhi"], 3)]
                                     for r in facts["herf_by_fy"] if r["fy"] in (2005, 2010, 2015, 2020, 2025)])
    T_SWCOV = table(["年份", "一级行业名有效 %", "三级行业名有效 %"], [
        [y, f(r.l1 * 100, 1), f(r.l3 * 100, 1)] for y, r in cov_by_year.iterrows()])
    hb = {r["fy"]: r for r in facts["herf_by_fy"]}
    T_MAIN = table(["信号", "主切分", "月数", "起始", "末月", "池中位", "顶部只数", "底部只数", "多空", "t（3 阶）",
                    "t（6 阶）", "多空为正 %", "只做多超额", "t"], [
        [f"`{n}`", PRIMARY[n], int(r.months), r["first"], r["last"], int(r.n_med), int(r.n_top_med), int(r.n_bot_med),
         f(r.ls_mean), f(r.ls_t), f(r.ls_t_nw6), f(r.ls_pos, 1), f(r.ex_mean), f(r.ex_t)]
        for n in FAMILY for r in [row(n)]])
    T_OTHER_SPLIT = table(["信号", "另一套切分", "月数", "池中位", "顶部只数", "底部只数", "多空", "t", "只做多超额", "t"], [
        [f"`{n}`", "count" if PRIMARY[n] == "break" else "break", int(r.months), int(r.n_med), int(r.n_top_med),
         int(r.n_bot_med), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)]
        for n in FAMILY for r in [row(n, split="count" if PRIMARY[n] == "break" else "break")]])

    T_COV = table(["信号", "股票池", "股票-月数", "每月中位只数", "首个有值月"], [
        [f"`{n}`", UNIV[u], f"{int(p[0]):,}", f"{int(p[1]):,}", p[2]]
        for n in FAMILY + CHECKS for u in ("pool", "listed") if f"{n}|{u}" in facts["coverage"]
        for p in [facts["coverage"][f"{n}|{u}"].split(" / ")]])

    def grp_row(name: str, ukey: str = "pool") -> list:
        h = GRP[(GRP.signal == name) & (GRP.universe == ukey)]
        gg = h.groupby("group")["ret"].mean() * 100
        return [f"`{name}`", int(h.month.nunique())] + [f(gg.loc[d]) for d in gg.index] + [
            f(gg.loc[gg.index.max()] - gg.loc[gg.index.min()])]

    T_GRP5 = table(["信号", "月数", "Q1", "Q2", "Q3", "Q4", "Q5", "Q5−Q1"],
                   [grp_row(n) for n in FAMILY if NQ[n] == 5])
    T_GRP10 = table(["信号", "月数"] + [f"D{d}" for d in range(1, 11)] + ["D10−D1"],
                    [grp_row(n) for n in ("FirmAge", "ShortInterest_d10", "betaVIX_d10", "Herf_d10")])
    assert NQ["FirmAge"] == 10 and all(NQ[n] == 5 for n in FAMILY if n != "FirmAge")
    assert all(not GRP[(GRP.signal == n) & (GRP.universe == "pool")].groupby("group")["ret"].mean()
               .is_monotonic_increasing for n in FAMILY)

    T_PER = table(["信号", "期间", "月数", "多空", "t", "只做多超额", "t"], [
        [f"`{n}`", p, int(r.months), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)]
        for n in FAMILY for p, _, _ in PERIODS[1:] for r in [row(n, period=p)] if r is not None])
    T_VAR = table(["信号", "变体", "月数", "池中位", "多空", "t", "只做多超额", "t"], [
        [f"`{n}`", v, int(r.months), int(r.n_med), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)]
        for n in FAMILY for v in VARIANTS[1:] for r in [row(n, variant=v)] if r is not None])

    T_IC = table(["信号", "股票池", "月数", "IC×100", "t（简单）", "IC 为正 %"], [
        [f"`{n}`", UNIV[u], v[2], f(v[0]), f(v[1]), f(one(I, signal=n, universe=u, period="full").ic_pos, 1)]
        for n in FAMILY for u in ("pool", "listed") for v in [ic(n, u)] if v[2]])
    T_ICP = table(["信号", "期间", "月数", "IC×100", "t（简单）"], [
        [f"`{n}`", p, ic(n, "pool", p)[2], f(ic(n, "pool", p)[0]), f(ic(n, "pool", p)[1])]
        for n in FAMILY for p, _, _ in PERIODS[1:] if ic(n, "pool", p)[2]])

    def corr_top(name: str, k: int = 5) -> str:
        c = C[name].dropna()
        c = c.reindex(c.abs().sort_values(ascending=False).index)
        return " / ".join(f"{i} {f(v * 100, 1)}" for i, v in c.head(k).items())

    T_CORR = table(["信号", "和现有 27 个因子的截面秩相关 ×100（信号已乘 Sign；绝对值前 5）"],
                   [[f"`{n}`", corr_top(n)] for n in FAMILY])

    T_BH = table(["信号", "月数", "池中位", "多空", "t", "批内 q（多空）", "IC×100", "t", "批内 q（IC）",
                  f"累计 q（多空，{n_add}）", f"累计 q（IC，{n_add}）"], [
        [f"`{n}`", int(BHL.loc[n, "months"]), int(BHL.loc[n, "n_med"]), f(BHL.loc[n, "ls"]), f(BHL.loc[n, "ls_t"]),
         f(BHL.loc[n, "bh_q_ls"], 4), f(BHI.loc[n, "ic"]), f(BHI.loc[n, "ic_t"]), f(q_ic_batch[n], 4),
         f(ca.loc[n, "bh_q_ls"], 4), f(ca.loc[n, "bh_q_ic"], 4)] for n in keep])
    top10 = CUMA.nsmallest(10, "bh_q_ls")
    T_BHTOP = table(["信号", "批次", "多空", "t", f"累计 q（多空，{n_add}）", f"累计 q（IC，{n_add}）"], [
        [f"`{r.signal}`", r.batch, f(r.ls), f(r.ls_t), f(r.bh_q_ls, 4), f(r.bh_q_ic, 4)] for r in top10.itertuples()])
    assert not (set(top10.signal) & set(FAMILY))

    T_INC = table(["信号", "口径", "月数", "样本中位", "顶部只数", "底部只数", "多空", "t", "只做多超额", "t", "IC×100",
                   "t"], [[f"`{r.signal}`", f"`{r.spec.split('~')[1]}`", *spread(r, True)]
                          for r in INC[INC.period == "full"].itertuples()])
    T_INCS = table(["信号", "月数", "起始", "样本中位"], [
        [f"`{n}`", int(len(gg)), gg.month.min(), f(gg.n.median(), 0)]
        for n in FAMILY for gg in [INCS[INCS.signal == n]]])
    T_INCC = table(["信号", "相关最高的 5 个因子"], [[f"`{r.signal}`", r.close_factors] for r in INCC.itertuples()])

    check_label = {
        "ShortInterest_elig": "ShortInterest 只保留有融券记录的股票（其余记缺失而不是 0）",
        "ShortInterest_float": "ShortInterest 分母换成东财自己的流通股本（SZ ÷ SPJ）",
        "ShortInterest_lag1": "ShortInterest 用上个月的融券余量",
        "ShortInterest_d10": "ShortInterest 十分位",
        "betaVIX_vix": "betaVIX 全样本改用 S&P 500 的 VIX（2006-01..2026-10）",
        "betaVIX_splice": "betaVIX 2021-09 之前用 VXO、之后用 VIX",
        "betaVIX_d10": "betaVIX 十分位",
        "FirmAge_found": "FirmAge 改用公司成立日期",
        "Herf_l2": "Herf 用申万二级行业",
        "Herf_3yr": "Herf 要求三年齐全（不是至少两年）",
        "Herf_notice": "Herf 用公告日决定哪些公司的报表已知",
        "Herf_pit": f"Herf 用月末当时有效的申万三级行业（{PIT_START} 起）",
        "Herf_l1pit": "Herf 用月末当时有效的申万一级行业（全样本）",
        "Herf_d10": "Herf 十分位", "HerfAsset_d10": "HerfAsset 十分位", "HerfBE_d10": "HerfBE 十分位",
    }
    assert set(check_label) == set(CHECKS), sorted(set(check_label) ^ set(CHECKS))
    T_CHECK = table(["对照", "月数", "起始", "样本中位", "顶部只数", "底部只数", "多空", "t", "只做多超额", "t"], [
        [check_label[n], int(r.months), r["first"], int(r.n_med), int(r.n_top_med), int(r.n_bot_med), f(r.ls_mean),
         f(r.ls_t), f(r.ex_mean), f(r.ex_t)] for n in CHECKS for r in [row(n)] if r is not None])
    T_CHECKP = table(["对照", "期间", "月数", "多空", "t", "只做多超额", "t"], [
        [check_label[n], p, int(r.months), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)]
        for n in ("ShortInterest_elig", "betaVIX_vix", "betaVIX_d10", "FirmAge_found", "Herf_l1pit")
        for p, _, _ in PERIODS[1:] for r in [row(n, period=p)] if r is not None])

    T_LISTED = table(["信号", "股票池", "月数", "样本中位", "多空", "t", "只做多超额", "t", "IC×100", "t"], [
        [f"`{n}`", UNIV[u], int(r.months), int(r.n_med), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t),
         f(ic(n, u)[0]), f(ic(n, u)[1])]
        for n in ("ShortInterest", "FirmAge") for u in ("pool", "listed") for r in [row(n, u)]])
    T_LISTEDP = table(["信号", "期间", "月数", "多空", "t", "只做多超额", "t"], [
        [f"`{n}`", p, int(r.months), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)]
        for n in ("ShortInterest", "FirmAge") for p, _, _ in PERIODS[1:]
        for r in [row(n, "listed", period=p)] if r is not None])

    T_TIES = table(["年份", "月数", "上市 A 股中位只数", "零融券占比 %"], [
        [y, int(v.months), f(v.n_med, 0), f(v.zero_share * 100, 1)]
        for y, v in INCLT.groupby("year").agg(months=("month", "size"), n_med=("n", "median"),
                                              zero_share=("zero_share", "mean")).iterrows()])
    zero_min, zero_max, zero_mean = INCLT.zero_share.min() * 100, INCLT.zero_share.max() * 100, INCLT.zero_share.mean() * 100
    assert 40 < zero_min < 50 and 85 < zero_max < 90

    raw_l_label = {n: ("原始，断点切分（主口径）" if PRIMARY[n] == "break" else "原始，等量十分位（主口径）")
                   for n in LISTED_SIGNALS}
    listed_spec_label = {
        "raw_l": "原始，主切分", "count_l": "原始，等量分组", "cap_l": "对 ln 流通市值取秩残差",
        "raw_l_mcap": "原始（只有 ln_float_mcap 值的样本）", "mcap_l": "对 ln_float_mcap 取秩残差",
        "raw_l_price14": "原始（14 个价格 / 交易因子齐全的样本）", "price14_l": "对 14 个价格 / 交易因子取秩残差",
    }
    T_LINC = table(["信号", "口径", "期间", "月数", "样本中位", "顶部只数", "底部只数", "多空", "t", "只做多超额", "t",
                    "IC×100", "t"], [
        [f"`{r.signal}`", raw_l_label[r.signal] if r.spec.endswith("~raw_l") else listed_spec_label[r.spec.split("~")[1]],
         r.period, int(r.months), int(r.n_med),
         int(r.n_top_med), int(r.n_bot_med), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t), f(r.ic_mean),
         f(r.ic_t)]
        for r in INCL[INCL.period.isin(["full", "2021-2023", "2024-2026"])].itertuples()])
    assert set(INCL.spec.str.split("~").str[1]) == set(listed_spec_label)
    assert PRIMARY["ShortInterest"] == "break" and PRIMARY["FirmAge"] == "count"
    lsample = INCLS.pivot_table(index=["signal", "month"], columns="sample", values="n")
    share_mcap = (lsample["mcap"] / lsample["all"]).dropna()
    share_p14 = (lsample["price14"] / lsample["all"]).dropna()
    assert 0.30 < share_mcap.min() < 0.35 and 0.30 < share_p14.min() < 0.35 and share_mcap.max() < 0.95

    T_LSAMPLE = table(["信号", "样本", "月数", "起始", "中位只数"], [
        [f"`{s}`", {"all": "全部上市 A 股", "mcap": "有 ln_float_mcap 值", "price14": "14 个价格 / 交易因子齐全"}[k],
         int(v.months), v["first"], f(v.n_med, 0)]
        for (s, k), v in INCLS.groupby(["signal", "sample"]).agg(months=("month", "size"), first=("month", "min"),
                                                                 n_med=("n", "median")).iterrows()])

    T_COST = table(["信号", "期间", "月数", "多头月换手 %", "空头月换手 %", "毛多空", "净多空", "t", "毛只做多超额",
                    "净只做多超额", "t"], [
        [f"`{r.signal}`", r.period, int(r.months), f(r.turn_long, 1), f(r.turn_short, 1), f(r.gross_ls), f(r.net_ls),
         f(r.net_ls_t), f(r.gross_ex), f(r.net_ex), f(r.net_ex_t)] for r in COST.itertuples()])
    T_HOLD = table(["信号", "持有期（月）", "期间", "月数", "多空 %/期", "t", "只做多超额 %/期", "t"], [
        [f"`{r.signal}`", int(r.hold), r.period, int(r.months), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)]
        for r in HOLD[HOLD.period.isin(["full", "2021-2023", "2024-2026"])].itertuples()])

    leg = facts["herf_leg_l1"]
    leg_df = pd.DataFrame(leg).T.sort_values("top", ascending=False)
    T_LEG = table(["申万一级行业", "高集中度组（做多）占比 %", "低集中度组（做空）占比 %"], [
        [i, f(r.top * 100, 1), f(r.bottom * 100, 1)] for i, r in leg_df.head(8).iterrows()] + [
        ["（合计）", f(leg_df.top.sum() * 100, 1), f(leg_df.bottom.sum() * 100, 1)]])

    # ---- numbers quoted in the text -------------------------------------------------------------------------
    c0 = facts["check_000001"]
    cv = facts["check_600519"]
    ch = facts["check_600519_herf"]
    ca_age = facts["check_600519_age"]
    si_pool = row("ShortInterest")
    si_l = row("ShortInterest", "listed")
    si_l_cnt = row("ShortInterest", "listed", split="count")
    fa_pool = row("FirmAge")
    fa_l = row("FirmAge", "listed")
    bv = row("betaVIX")
    hf = row("Herf")
    assert int(si_pool.months) == 165 and int(si_l.months) == 163 and int(fa_pool.months) == 250
    assert int(bv.months) == 189 and int(hf.months) == 233
    linc = INCL.set_index(["signal", "spec", "period"])
    si_raw_l = linc.loc[("ShortInterest", "ShortInterest~raw_l", "full")]
    si_cnt_l = linc.loc[("ShortInterest", "ShortInterest~count_l", "full")]
    si_cap_l = linc.loc[("ShortInterest", "ShortInterest~cap_l", "full")]
    si_cnt_21 = linc.loc[("ShortInterest", "ShortInterest~count_l", "2021-2023")]
    si_cap_21 = linc.loc[("ShortInterest", "ShortInterest~cap_l", "2021-2023")]
    si_cap_24 = linc.loc[("ShortInterest", "ShortInterest~cap_l", "2024-2026")]
    fa_raw_l = linc.loc[("FirmAge", "FirmAge~raw_l", "full")]
    fa_cap_l = linc.loc[("FirmAge", "FirmAge~cap_l", "full")]
    fa_cap_21 = linc.loc[("FirmAge", "FirmAge~cap_l", "2021-2023")]
    assert abs(si_cnt_l.ls_mean - si_l_cnt.ls_mean) < 1e-6 and abs(si_cnt_l.ls_t - si_l_cnt.ls_t) < 1e-6
    assert si_cap_l.ls_mean < 0.2 * si_cnt_l.ls_mean and fa_cap_l.ls_mean < 0
    inc_full = INC[INC.period == "full"].set_index(["signal", "spec"])
    for n in FAMILY:
        for sp in ("raw", "count", "close", "all27"):
            assert (n, f"{n}~{sp}") in inc_full.index, (n, sp)
    pool_raw = inc_full.loc[("ShortInterest", "ShortInterest~raw")]
    pool_close = inc_full.loc[("ShortInterest", "ShortInterest~close")]
    pool_all = inc_full.loc[("ShortInterest", "ShortInterest~all27")]
    fa_close = inc_full.loc[("FirmAge", "FirmAge~close")]
    fa_all = inc_full.loc[("FirmAge", "FirmAge~all27")]
    assert abs(fa_all.ls_mean - 0.71) < 0.01 and abs(fa_all.ls_t - 2.43) < 0.01
    si_elig = row("ShortInterest_elig")
    bv_d10 = row("betaVIX_d10")
    fa_found = row("FirmAge_found")
    h1 = one(HOLD, signal="FirmAge", hold=1, period="full")
    h12 = one(HOLD, signal="FirmAge", hold=12, period="full")
    h12_21 = one(HOLD, signal="FirmAge", hold=12, period="2021-2023")
    h12_24 = one(HOLD, signal="FirmAge", hold=12, period="2024-2026")
    cost_bv = one(COST, signal="betaVIX", period="full")
    cost_si = one(COST, signal="ShortInterest", period="full")
    cost_fa = one(COST, signal="FirmAge", period="full")
    cost_hf = one(COST, signal="Herf", period="full")
    assert 75 < cost_bv.turn_long < 85 and cost_si.turn_long < 30
    c_si = C["ShortInterest"].dropna()
    c_si_mcap = float(c_si["ln_float_mcap"]) * 100
    c_bv_max = float(C["betaVIX"].dropna().abs().max()) * 100
    c_fa_bp = float(C.loc["bp", "FirmAge"]) * 100
    assert 40 < c_si_mcap < 50 and c_bv_max < 3 and -32 < c_fa_bp < -24
    deg = DEG[(DEG.signal == "ShortInterest") & (DEG.universe == "pool") & (DEG.variant == "all_ew")]
    assert len(deg) == 1 and deg.iloc[0].month == "2013-01"
    tested = set()
    for fn in glob.glob(str(D / "exp*_summary.csv")):
        d = pd.read_csv(fn)
        if "signal" in d.columns:
            tested |= set(d.signal.astype(str))
    pred = sd[sd["Cat.Signal"] == "Predictor"]
    untested_by_cat = pred[~pred.Acronym.isin(tested)].groupby("Cat.Data").size().to_dict()
    n_tested = int(pred.Acronym.isin(tested).sum())
    assert n_tested == 121 and untested_by_cat == {"Accounting": 55, "Analyst": 11, "Options": 9, "Other": 8,
                                                   "Price": 3, "13F": 2, "Trading": 2, "Event": 1}, untested_by_cat
    untested_names = sorted(pred[~pred.Acronym.isin(tested)].Acronym)
    big_cats = set(pred[pred["Cat.Data"].isin(["Accounting", "Analyst", "Options"])].Acronym)
    left_small = [n for n in untested_names if n not in big_cats]      # Options (9) are impossible, see doc 15
    assert left_small == ["Activism1", "Activism2", "BetaLiquidityPS", "BidAskSpread", "CitationsRD", "CustomerMomentum",
                          "Governance", "Mom6mJunk", "PatentsRD", "ProbInformedTrading", "Spinoff", "hire", "iomom_cust",
                          "iomom_supp", "retConglomerate", "sinAlgo"], left_small
    n_share = float(facts["pool_regulated_share"]) * 100

    text = f"""# 因子体检第十七组：OSAP 零散类别信号（2026-12-29）

来源：你 12-29 说"RIO_MB只记录吧，帮我commit 并推送，然后测下一批，看看还剩下哪些没测的？"。前两件已做完（`56055d4` 已推送）；第三件先盘了库存：SignalDoc 2026.10 的 {n_pred} 个 predictor 里，第十四至十六组做完之后还剩 97 个没测过。这一批从中挑了 **{len(FAMILY)} 个**——都是小类别（交易 / 价格 / Other）里、数据现在能拿到、而且相对现有 27 个因子是新维度的信号：ShortInterest（融券）、betaVIX（波动率指数）、FirmAge（上市时间）、Herf / HerfAsset / HerfBE（行业集中度）。会计类还剩 55 个，留到下一批。

脚本（`research/factor_check/`）：`export_group6.py`（服务器只读导出申万三级行业表）、`convert_fred.py`（FRED 的 VXO / VIX → `data6/vix_daily.csv`）、`exp29_osap_misc.py`（构造 + 回测）、`exp29_diag.py`（rank IC + 与现有因子的相关）、`exp29_incr.py`（对现有因子的秩残差，含全部上市 A 股口径）、`exp29_checks.py`（成本、持有期）、`exp29_bh_combined.py`（累计 BH）、`exp29_report.py`（生成本文）。输出在 `data/`：`exp29_*`；新数据在 `data5/`、`data6/`（不入 git）。

## 结论先说

1. **0 个候选。** {len(FAMILY)} 个全部计入 BH 家族，累计 {n_add} 个（加进去）/ {n_rep} 个（替换）。按闸门（多空 |t| > 3 或累计 BH q < 0.05，多空或 IC 任一）**没有一个过线**：多空 |t| 最大的 FirmAge 是 {f(abs(float(BHL.loc['FirmAge', 'ls_t'])))}，累计多空 q 最小的是 FirmAge 的 {f(gate['FirmAge']['q_ls'], 4)}。ADR-009 候选名单不变（RD #3、RevenueSurprise #4）。
2. **生产池结果**（等权、主切分、全样本，%/月，NW t）：FirmAge {ls('FirmAge')}、Herf {ls('Herf')}、ShortInterest {ls('ShortInterest')}、betaVIX {ls('betaVIX')}、HerfBE {ls('HerfBE')}、HerfAsset {ls('HerfAsset')}。没有信号接近闸门，方向和 OSAP 一致的有 FirmAge、Herf、HerfBE、ShortInterest（正），betaVIX 和 HerfAsset 基本是零。
3. **唯一像样的结果在池外**：全部上市 A 股 口径下 ShortInterest 2021-2023 多空 {ls('ShortInterest', 'listed', period='2021-2023')}。但查下来是市值换皮，不是融券信号本身——(a) 零融券的股票占上市 A 股的 {f(zero_min, 0)}–{f(zero_max, 0)}%，按断点分组时"高组"就是全部零融券股票（中位 {int(si_raw_l.n_top_med):,} 只），"低组"才是融券最多的五分之一，这个多空其实是"没被融券的股票 − 融券最多的五分之一"；(b) 换成等量五分位后 2021-2023 是 {f(si_cnt_21.ls_mean)}（t {f(si_cnt_21.ls_t)}），全样本 {f(si_cnt_l.ls_mean)}（t {f(si_cnt_l.ls_t)}）；(c) 对 ln 流通市值取秩残差后全样本只剩 {f(si_cap_l.ls_mean)}（t {f(si_cap_l.ls_t)}）、2021-2023 {f(si_cap_21.ls_mean)}（t {f(si_cap_21.ls_t)}）、2024-2026 {f(si_cap_24.ls_mean)}（t {f(si_cap_24.ls_t)}）——2021-2023 是小盘股行情，去掉市值就基本没了（§9）。
4. **FirmAge 在上市口径下同样靠市值**：全部上市 A 股 {ls('FirmAge', 'listed')}，对 ln 流通市值取残差后变成 {f(fa_cap_l.ls_mean)}（t {f(fa_cap_l.ls_t)}），符号反过来；生产池里它和 bp / sp_ttm 的秩相关是 {f(c_fa_bp, 1)} / {f(C.loc['sp_ttm', 'FirmAge'] * 100, 1)}（老公司更"价值"），本身就是现有因子的代理。持有 12 个月时全样本 {f(h12.ls_mean)}%/期（t {f(h12.ls_t)}），但 2021-2023 是 {f(h12_21.ls_mean)}（t {f(h12_21.ls_t)}）、2024-2026 是 {f(h12_24.ls_mean)}（t {f(h12_24.ls_t)}），符号来回翻，不是稳定的东西。
5. **betaVIX 几乎和所有现有因子都不相关**（和 27 个因子的秩相关绝对值最大只有 {f(c_bv_max, 1)}），但正因为如此它就是个纯噪声：生产池 {ls('betaVIX')}，IC {ics('betaVIX')}，扣成本后净多空 {f(cost_bv.net_ls)}（t {f(cost_bv.net_ls_t)}，月换手 {f(cost_bv.turn_long, 0)}%）。十分位口径下只做多超额是 {exs('betaVIX_d10')}——方向和 OSAP 相反，按规则不翻符号。
6. **行业集中度三个（Herf / HerfAsset / HerfBE）不成立**，而且有硬伤：申万行业表按"月末当时有效的分类"查，池内三级行业名 2006–2020 年只有 {l3_early_min:.0f}–{l3_early_max:.0f}% 的股票有（旧版 SW2014 的行大多没有三级行业名），2022 年起才接近 100%，所以主口径只能用每家公司"最新的"三级行业名回推到 2006（back-cast）。真正的时点口径只有两个：三级行业 2021-07 起 {ls('Herf_pit')}（{int(row('Herf_pit').months)} 个月），一级行业全样本 {ls('Herf_l1pit')}。多空两档的行业构成差别很大（高集中度组里医药生物占 {leg['医药生物']['top'] * 100:.1f}%，前三个行业占 {facts['herf_leg_top3_share']['top'] * 100:.1f}%），所以这个信号在 A 股上更像"行业轮动"而不是"集中度"。

## 1. {len(FAMILY)} 个信号各自要什么

%%T_SIG%%

SignalDoc 的 2026.10 版一共 {n_pred} 个 predictor，按数据类别分：{"、".join(f"{k} {int(v)}" for k, v in n_by_cat.items())}。这 {len(FAMILY)} 个 Sign 都是 −1（值越高预期收益越低），分位都是五分位，只有 FirmAge 的 `LS Quantile` 缺失、按前十批的惯例用十分位。原文 t 最高的是 betaVIX（{f(o.loc[o.Acronym == 'betaVIX', 't_stat'].iloc[0])}）和 FirmAge（{f(o.loc[o.Acronym == 'FirmAge', 't_stat'].iloc[0])}）。

## 2. 数据

| 文件（不入 git） | 来源 | 行数 | 覆盖 | 用途 |
|---|---|---|---|---|
| `data5/em_margin_monthend.csv` | 东财 `RPTA_WEB_RZRQ_GGMX` | {file_rows:,} | {file_dates} 个月末 {file_first} .. {file_last}，{file_syms:,} 只股票 | 融券余量（ShortInterest） |
| `data6/vix_daily.csv` | FRED `VXOCLS` + `VIXCLS` | {n_vix_rows:,} | VXO {facts['vxo_obs']:,} 个观测 {str(facts['vxo_first'])[:10]}..{str(facts['vxo_last'])[:10]}；VIX {facts['vix_obs']:,} 个 {str(facts['vix_first'])[:10]}..{str(facts['vix_last'])[:10]} | betaVIX |
| `data6/industry_sw.csv` | 服务器 `industry_sw`（只读导出） | {facts['industry_rows']:,} | {facts['industry_symbols']:,} 只股票，三级行业名 {facts['industry_l3_names']} 个 | Herf 家族 |
| `data4/instruments.csv`、`data5/company_profile.csv` | 12-28 已导出 / 12-29 拉的 | — | 上市日期 {facts['list_date_missing']} 个缺失；成立日期缺 {facts['found_date_missing']:,} 个 | FirmAge |
| `data4/fin_income_ext_q.csv`、`fin_balance_ext_q.csv` | 12-28 已拉 | {facts['statement_annual_rows']['income']:,} / {facts['statement_annual_rows']['balance']:,} 行年报 | FY{facts['statement_fy'][0]}–FY{facts['statement_fy'][1]}，{facts['statement_symbols']:,} 只 | Herf 家族的收入 / 总资产 / 账面权益 |

### 2.1 融券余量

- 每个日期都是当月倒数第二个交易日（交易所收盘后才公布当天的数，所以取前一个），{file_rows:,} 行、无重复的（股票, 日期）、融券余量没有负数；其中 {zero_rows:,} 行余量为 0。面板内用上 {facts['margin_rows']:,} 行、{facts['margin_months']} 个月（{facts['margin_first']} .. {facts['margin_last']}）。
- **有 {gap_syms} 只股票在区间内有缺口**，合计 {gap_months:,} 个股票-月没有记录。这些股票按"不是融券标的、融券余量为 0"处理（主口径）；只保留有记录的股票的对照 `ShortInterest_elig` 池内 {ls('ShortInterest_elig')}。
- 板块分布（按 `TRADE_MARKET`）：{'、'.join(f"{k} {int(v):,}" for k, v in markets.head(6).items())} 等 {n_market_groups} 类。
- 逐年情况（"可融券" = 当月有记录）：

%%T_MARGIN%%

  全市场融券余量 2021 年中位 {f(bal_peak)} 十亿股是峰值，2026 年只有 {f(bal_2026)}（{bal_2026 / bal_peak * 100:.0f}%）。这不是数据问题，是监管：2023-10-14 证监会宣布融券保证金比例由 50% 上调到 80%（私募 100%），自 2023-10-30 起实施，并限制战略投资者出借（[证监会公告]({SIGNALS_URL['c7437244']})）；2024-01-28 全面暂停限售股出借，自 1-29 起实施（[证监会公告]({SIGNALS_URL['c7459730']})）；2024-07-11 起暂停转融券，存量合约展期不得晚于 9-30，2024-07-22 起融券保证金比例由 80% 上调到 100%（私募 120%）（[证监会公告]({SIGNALS_URL['c7493852']})、[人民日报 2024-07-11]({SIGNALS_URL['rmrb']})）。所以 2024 年之后这个信号的交易含义已经和 2021 年完全不同，主口径 2024-2026 是 {ls('ShortInterest', period='2024-2026')}。

### 2.2 VXO / VIX

FRED 的两个序列：`VXOCLS`（CBOE S&P 100 波动率指数，定义里用的就是它）到 {str(facts['vxo_last'])[:10]} 为止，`VIXCLS`（S&P 500）一直到 {str(facts['vix_last'])[:10]}。两者在重叠的 {facts['vxo_vix_overlap_days']:,} 个交易日里水平值相关 {f(facts['vxo_vix_level_corr'], 4)}、日变化相关 {f(facts['vxo_vix_change_corr'], 4)}。主口径只用 VXO，所以 betaVIX 到 2021-09 为止；全样本用 VIX 和 2021-09 后切换的两个对照见 §8。

### 2.3 申万行业表

{facts['industry_rows']:,} 行、{facts['industry_symbols']:,} 只股票，每行是一个行业分类的有效区间（面板里的 {len(syms):,} 只全部在表内；表里另有 {n_sw_rows_not_panel} 行属于面板外的股票）。有三级行业名的行 {n_l3_rows:,} 行，其中 {n_l3_rows_sw2021:,} 行是 SW2021 版——**旧版 SW2014 的行大多只有一级行业名**。按"月末取 start_date 不晚于月末的最新一行、且该行仍在有效期内"的口径，池内覆盖率逐年是：

%%T_SWCOV%%

  三级行业名在 2006–2020 年只有 {l3_early_min:.0f}–{l3_early_max:.0f}% 的池内股票有，2021-07 换版后当年平均 {cov_by_year.loc['2021', 'l3'] * 100:.0f}%，2022 年起接近 100%；一级行业名 2014 年起就接近 100%（2006–2013 年 {cov_by_year.loc['2006', 'l1'] * 100:.0f}–{cov_by_year.loc['2013', 'l1'] * 100:.0f}%）。最新一行里三级行业名缺失 {facts['industry_l3_missing_latest']} 只、版本 SW2021 {facts['industry_versions_latest']['SW2021']:,} 只 / SW2014 {facts['industry_versions_latest']['SW2014']:,} 只。两套版本的三级行业名只有 95 个重名（按"同名算同一组"的规则会丢掉面板里 5,831 只中的 3,838 只），所以没法把两个版本拼成一条长历史。主口径因此是 back-cast，§3 和 §12 都写了这一点。

### 2.4 年报公告日

Herf 用的是 FY{facts['statement_fy'][0]}–FY{facts['statement_fy'][1]} 的年报。扩展报表的公告日问题第十组已经发现过，这里再核了一遍：公告日晚于法定披露截止日（财年 + 1 年 4 月 30 日）的比例，FY2005–FY2009 平均 {late_early * 100:.1f}%，FY2010 {late_2010 * 100:.1f}%，FY2024–FY2025 平均 {late_late * 100:.1f}%；有 {n_firms_multi:,} 家公司至少有两份年报，其中 {n_firms_mixed:,} 家"有的年份晚、有的年份不晚"，所以这不是公司层面的固定效应。面板里 {facts['panel_symbols_without_statement']} 只股票完全没有年报行（池内 {facts['panel_pool_stock_months_without_statement']} 个股票-月）。主口径因此按日历定"最新可用财年"（FY y 从 y+1 年 6 月末开始用），`Herf_notice` 改用公告日（§8）。

## 3. 构造口径

- **ShortInterest**（Dechow et al. 2001）：融券余量 ÷ 当月末已知的总股本（`share_capital.csv` 里 change_date 和 notice_date 都不晚于月末的最新一行）。没有融券记录的上市股票记 0；2013-01 之前没有数据，整段记缺失。五分位，Sign −1。
- **betaVIX**（Ang et al. 2006）：当月日频，个股后复权日收益对 [1, 沪深 300 全收益, ΔVXO] 回归，取 ΔVXO 的系数，至少 {BETA_VIX_MINOBS} 个有效观测。市场用 H00300，rf = 0。**没有偷看**：美股收盘晚于同一日历日的 A 股收盘，所以第 d 个交易日用的是"严格早于 d 的最后两个美股收盘"之间的变化。五分位，Sign −1。
- **FirmAge**（Barry & Brown 1984）：上市日到月末的月数。十分位，Sign −1。
- **Herf / HerfAsset / HerfBE**（Hou & Robinson 2006）：申万三级行业内的收入 / 总资产 / 账面权益（归母权益 − 其他权益工具）Herfindahl 指数的三年平均（最近三个财年里至少两年有值），每组至少 {HHI_MIN_FIRMS} 家；剔除管制行业（申万一级 {'、'.join(sorted(REGULATED_L1))}，占池内股票-月的 {n_share:.2f}%）。指数用全部有年报的公司算，不只是池内。五分位，Sign −1。

指数的规模（每 5 年一行）：

%%T_HERF%%

  申万三级行业一共 {facts['herf_groups']} 个组，组内公司数从 FY2005 的中位 {hb[2005]['median_firms']:.0f} 家涨到 FY2025 的 {hb[2025]['median_firms']:.0f} 家，HHI 中位数随之从 {hb[2005]['median_hhi']:.3f} 降到 {hb[2025]['median_hhi']:.3f}——公司数越多的行业 HHI 越低，所以这个指数在 A 股上同时混着"行业里有几家公司"和"份额集不集中"两件事。

**手工复算**（`exp29_osap_misc.py` 里的 check）：

- ShortInterest：000001 在 {c0['date']} 融券余量 {c0['rqyl']:,.0f} 股 ÷ 总股本 {c0['total_shares']:,.0f} 股 = {c0['si_pct']:.4f}%；用东财自己的流通股本 {c0['vendor_float_shares']:,.0f} 股算是 {c0['si_float_pct']:.4f}%（`ShortInterest_float`）。
- betaVIX：600519 在 {cv['month']} 有 {cv['sessions']} 个交易日，系数 b2 = {cv['b2']:.6f}（b1 = {cv['b1']:.4f}），向量化结果 {cv['b2_vix']:.6f}，一致。
- FirmAge：600519 在 {ca_age['month']} 上市 {ca_age['list_date']} → {ca_age['age_months']:.0f} 个月；按成立日期 {ca_age['found_date']} 是 {ca_age['age_found_months']:.0f} 个月。
- Herf：600519 在 {ch['month']} 属于"白酒Ⅲ"，FY2021–FY2023 每年 {ch['years']['2021']['firms']} 家，HHI {' / '.join(f"{ch['years'][y]['hhi']:.4f}" for y in ('2021', '2022', '2023'))}，三年平均 {ch['three_year_mean']:.4f} = 存储值 {ch['signal']:.4f}；FY2023 前五家 {'、'.join(f"{s} {p:.1f}%" for s, p in ch['years']['2023']['top5'])}。

**和原文 / SignalDoc 的差异**：

1. **ShortInterest**。原文用 Compustat 的双周融券数据、月中观测（保证实时可得）；我们只有月末（倒数第二个交易日）的余量，交易所当天收盘后公布，次日开盘建仓时已知。分母是总股本而不是流通股（`ShortInterest_float` 用东财流通股本作对照，结果几乎一样）。原文 t 缺失。
2. **betaVIX**。定义里是 S&P 100 波动率指数（VXO），我们只有它到 2021-09；市场是沪深 300 而不是美股指数，rf = 0。
3. **FirmAge**。原文是"CRSP 开始覆盖的月数"（≈ 上市日），过滤 exchcd == 1（NYSE）——A 股没有对应物，四个板块都用。
4. **Herf 家族**。原文用三位 SIC 行业，我们用申万三级（{facts['herf_groups']} 个组，表里共 {facts['herf_groups_in_table']} 个）；原文剔除的管制行业是 SIC 4000 段和 4900–4999，我们用申万一级 {'、'.join(sorted(REGULATED_L1))} 近似。**主口径是 back-cast**（见 §2.3），`Herf_pit`（三级，{PIT_START} 起）和 `Herf_l1pit`（一级，全样本）是真正的时点口径。
5. **切分**。主切分在跑之前定死：ShortInterest 和 Herf 家族用断点切分（有大量并列值——ShortInterest 的零值占池内 {facts['tie_structure']['ShortInterest']['mean_largest_tie_share'] * 100:.0f}%，Herf 在同一行业内是常数），betaVIX 和 FirmAge 用等量分组。每个信号两套切分都算了（§4）。

## 4. 生产池结果（all_ew，主切分）

%%T_MAIN%%

另一套切分（结论不变）：

%%T_OTHER_SPLIT%%

- 覆盖（股票-月数 / 每月中位只数 / 首个有值月）：

%%T_COV%%

- 各档的平均下月收益（%，全样本；组的编号 1 = 信号值最低，即 OSAP 的"差"组）：

%%T_GRP5%%

%%T_GRP10%%

  六个信号的分档都不单调。ShortInterest 2013-01 那个月两个断点重合（{deg.iloc[0].share_at_breakpoint * 100:.1f}% 的股票余量为 0），按规则剔除，所以主口径是 {int(si_pool.months)} 个月（{si_pool['first']} 起）。

## 5. 分期间（all_ew，主切分）

%%T_PER%%

- **ShortInterest**：2013-2020 {ls('ShortInterest', period='2013-2020')}、2021-2023 {ls('ShortInterest', period='2021-2023')}、2024-2026 {ls('ShortInterest', period='2024-2026')}。只有 2021-2023 单期 t 过 2，而且只做多超额是 {exs('ShortInterest', period='2021-2023')}——多头那组（零融券）并没有跑赢市场。
- **FirmAge**：2006-2012 {ls('FirmAge', period='2006-2012')}、2013-2020 {ls('FirmAge', period='2013-2020')}、2021-2023 {ls('FirmAge', period='2021-2023')}、2024-2026 {ls('FirmAge', period='2024-2026')}，符号来回翻。
- **betaVIX** 主口径只到 2021-09；**Herf 家族**四期都在 ±0.6 以内，没有一期 t 过 2。

## 6. 三个其他加权方式（全样本，主切分）

%%T_VAR%%

没有变体能救回任何信号：市值加权的 betaVIX {ls('betaVIX', variant='all_vw')} 是唯一 t 接近 2 的，但等权是 {ls('betaVIX')}，不稳定。

## 7. rank IC 和与现有因子的相关（`exp29_diag.py`）

%%T_IC%%

%%T_ICP%%

%%T_CORR%%

- **ShortInterest 和 ln_float_mcap 的秩相关 {f(c_si_mcap, 1)}**（信号已乘 Sign，即融券越少、市值越大）：大公司才有券可融，这和美股一样，所以池内信号弱、上市口径下"零融券组"基本等于小盘股组（§9）。
- **betaVIX 和 27 个因子的相关绝对值最大只有 {f(c_bv_max, 1)}**：确实是个新维度，但 IC 是 {ics('betaVIX')}，没有收益。
- **FirmAge 和 bp / sp_ttm 是 {f(c_fa_bp, 1)} / {f(C.loc['sp_ttm', 'FirmAge'] * 100, 1)}，和毛利率、ROA 是 {f(C.loc['gross_margin_ttm', 'FirmAge'] * 100, 1)} / {f(C.loc['roa_ttm', 'FirmAge'] * 100, 1)}**（同样是乘过 Sign 的信号，值越高上市越短）：上市越久，bp / sp_ttm 越高（更"价值"）、毛利率和 ROA 越高（更赚钱）。
- **Herf 家族相关都很低**（最高是毛利率 {f(C.loc['gross_margin_ttm', 'Herf'] * 100, 1)}）。

## 8. 累计 BH 和对照信号

累计家族（`exp29_bh_combined.py`，在第十六组 110 / 107 的基础上加这 {len(keep)} 个）：

%%T_BH%%

累计家族里多空 q 最小的 10 个（和前几组一样，本批没有一个进前 10）：

%%T_BHTOP%%

替换口径（把 MomSeason06YrPlus 原始版换成加工版，{n_rep} 个测试）下这 {len(keep)} 个信号的 q 略有变化，是否过 0.05 的结论不变；OSAP-only 口径（去掉两个稳健性行）是 {n_add_osap} / {n_rep_osap} 个。

对照信号（不计入 BH）：

%%T_CHECK%%

%%T_CHECKP%%

- **ShortInterest_elig**（只保留有融券记录的股票，池内中位 {int(si_elig.n_med):,} 只）：{ls('ShortInterest_elig')}，2021-2023 {ls('ShortInterest_elig', period='2021-2023')}。分母换成东财流通股本 {ls('ShortInterest_float')}、用上个月余量 {ls('ShortInterest_lag1')}、十分位 {ls('ShortInterest_d10')} 都更弱。
- **betaVIX**：全样本用 VIX {ls('betaVIX_vix')}（{int(row('betaVIX_vix').months)} 个月）、2021-09 后切换 {ls('betaVIX_splice')}、十分位 {ls('betaVIX_d10')}。十分位的只做多超额 {exs('betaVIX_d10')} 方向和 OSAP 相反，不翻符号。
- **FirmAge_found**（成立日期，缺 {facts['found_date_missing']:,} 个，池内中位 {int(fa_found.n_med):,} 只）：{ls('FirmAge_found')}，2013-2020 {ls('FirmAge_found', period='2013-2020')}。
- **Herf 家族**：二级行业 {ls('Herf_l2')}、三年齐全 {ls('Herf_3yr')}、用公告日 {ls('Herf_notice')}、三级时点 {ls('Herf_pit')}、一级时点 {ls('Herf_l1pit')}、十分位 {ls('Herf_d10')} / {ls('HerfAsset_d10')} / {ls('HerfBE_d10')}——没有一个过 t = 2。Herf 主口径下多空两档的行业构成（各一级行业占该档股票数的比例，全样本平均）：

%%T_LEG%%

  高集中度组（做多）只落在 {facts['herf_leg_l1_count']['top']} 个一级行业里，前三个占 {facts['herf_leg_top3_share']['top'] * 100:.1f}%；低集中度组分散在 {facts['herf_leg_l1_count']['bottom']} 个行业，前三个只占 {facts['herf_leg_top3_share']['bottom'] * 100:.1f}%。这个信号的多空在 A 股上很大程度是"医药 / 计算机 / 地产 / 非银 对 化工 / 电子 / 机械"的行业差。

## 9. 是不是现有因子的换皮（`exp29_incr.py`）

### 9.1 生产池（2017-04 起，27 个因子齐全的样本）

样本：27 个面板因子里 {n_fac_early} 个从 {fac_starts[0]} 起就有值，另外 {len(fac_late)} 个（都在 13 个基本面因子里）起得晚——{'；'.join(f'{s} 起 {len(v)} 个（{"、".join(v)}）' for s, v in fac_late_by_start.items())}。要求 27 个全部有限，所以这一节是 {INCS.month.min()} 起的 {int(inc_full.loc[('ShortInterest', 'ShortInterest~raw')].months)} 个月（betaVIX 只有 {int(inc_full.loc[('betaVIX', 'betaVIX~raw')].months)} 个月），和主表的月数不同；本节内的原始值和残差值在同一样本上可比。

%%T_INCS%%

%%T_INCC%%

%%T_INC%%

- **ShortInterest**：原始（断点）{f(pool_raw.ls_mean)}（t {f(pool_raw.ls_t)}）→ 对 5 个最相关因子取残差 {f(pool_close.ls_mean)}（t {f(pool_close.ls_t)}）→ 对 27 个 {f(pool_all.ls_mean)}（t {f(pool_all.ls_t)}）。本来就没有收益，残差后也是零。
- **FirmAge**：原始 {f(inc_full.loc[('FirmAge', 'FirmAge~raw')].ls_mean)}（t {f(inc_full.loc[('FirmAge', 'FirmAge~raw')].ls_t)}）→ 对 5 个最相关因子 {f(fa_close.ls_mean)}（t {f(fa_close.ls_t)}）→ 对 27 个 {f(fa_all.ls_mean)}（t {f(fa_all.ls_t)}）。残差后 t 略升到 {f(fa_all.ls_t)}，但 IC 是 {f(fa_all.ic_mean)}（t {f(fa_all.ic_t)}），而且 2021-2023 的残差是 {f(one(INC, signal='FirmAge', spec='FirmAge~all27', period='2021-2023').ls_mean)}（t {f(one(INC, signal='FirmAge', spec='FirmAge~all27', period='2021-2023').ls_t)}）——只是一个很弱的独立信号，达不到闸门。
- **betaVIX、Herf 家族**：残差前后都是零。

### 9.2 全部上市 A 股（ShortInterest、FirmAge）

先看两个股票池的对照（主切分）：

%%T_LISTED%%

%%T_LISTEDP%%

面板的因子值在池外只有一部分股票有（ln_float_mcap 覆盖上市 A 股的 {share_mcap.min() * 100:.0f}–{share_mcap.max() * 100:.0f}%、中位 {share_mcap.median() * 100:.0f}%；14 个价格 / 交易因子 {share_p14.min() * 100:.0f}–{share_p14.max() * 100:.0f}%、中位 {share_p14.median() * 100:.0f}%），所以这两个样本接近生产池；要覆盖全部上市 A 股，用的是面板自带的 ln 流通市值（`float_cap`，上市口径里每只都有）：

%%T_LSAMPLE%%

%%T_TIES%%

%%T_LINC%%

- **ShortInterest 的"零融券组"基本就是小盘股组**。零融券占比 {f(zero_min, 0)}–{f(zero_max, 0)}%（均值 {f(zero_mean, 0)}%），断点切分下顶部组中位 {int(si_raw_l.n_top_med):,} 只、底部 {int(si_raw_l.n_bot_med):,} 只。等量五分位下全样本 {f(si_cnt_l.ls_mean)}（t {f(si_cnt_l.ls_t)}）、2021-2023 {f(si_cnt_21.ls_mean)}（t {f(si_cnt_21.ls_t)}）；对 ln 流通市值取残差后全样本 {f(si_cap_l.ls_mean)}（t {f(si_cap_l.ls_t)}）、2021-2023 {f(si_cap_21.ls_mean)}（t {f(si_cap_21.ls_t)}）、只做多超额 {f(si_cap_21.ex_mean)}（t {f(si_cap_21.ex_t)}）。
- **FirmAge** 同样：原始 {f(fa_raw_l.ls_mean)}（t {f(fa_raw_l.ls_t)}）→ 对 ln 流通市值取残差 {f(fa_cap_l.ls_mean)}（t {f(fa_cap_l.ls_t)}），2021-2023 是 {f(fa_cap_21.ls_mean)}（t {f(fa_cap_21.ls_t)}）。上市越久市值越大，去掉市值后符号反过来。
- 在接近生产池的两个样本上（`raw_l_mcap` / `mcap_l`、`raw_l_price14` / `price14_l`），ShortInterest 的多空本来就是 {f(linc.loc[('ShortInterest', 'ShortInterest~raw_l_mcap', 'full')].ls_mean)}（t {f(linc.loc[('ShortInterest', 'ShortInterest~raw_l_mcap', 'full')].ls_t)}），和池内一致。

## 10. 成本和持有期（`exp29_checks.py`）

项目费率（佣金万 {COMMISSION * 10000:.1f}、滑点 {SLIPPAGE * 10000:.0f}bp、印花税卖出方、过户费双向），往返 {cost_lo:.3f}%–{cost_hi:.3f}%；净多空按两条腿各自的月换手扣：

%%T_COST%%

持有期（重叠的月度组合、复利，NW t 用 h 阶滞后）：

%%T_HOLD%%

- **betaVIX** 月换手 {f(cost_bv.turn_long, 0)}%，毛多空 {f(cost_bv.gross_ls)} 扣完成本是 {f(cost_bv.net_ls)}（t {f(cost_bv.net_ls_t)}）。
- **FirmAge** 月换手只有 {f(cost_fa.turn_long, 1)}% / {f(cost_fa.turn_short, 1)}%，扣成本后 {f(cost_fa.net_ls)}（t {f(cost_fa.net_ls_t)}），1 个月持有 {f(h1.ls_mean)}（t {f(h1.ls_t)}）；持有 12 个月全样本 {f(h12.ls_mean)}%/期（t {f(h12.ls_t)}），但 2021-2023 {f(h12_21.ls_mean)}（t {f(h12_21.ls_t)}）、2024-2026 {f(h12_24.ls_mean)}（t {f(h12_24.ls_t)}，只有 {int(h12_24.months)} 个月），不能当结论。
- **ShortInterest** 净多空 {f(cost_si.net_ls)}（t {f(cost_si.net_ls_t)}）；**Herf** 净多空 {f(cost_hf.net_ls)}（t {f(cost_hf.net_ls_t)}，月换手约 10%）。

## 11. 每个信号一句话

- **ShortInterest**：生产池 {ls('ShortInterest')}，不成立；上市口径 2021-2023 的 {ls('ShortInterest', 'listed', period='2021-2023')} 是市值换皮，等量五分位 {f(si_cnt_21.ls_mean)}（t {f(si_cnt_21.ls_t)}）、去市值后 {f(si_cap_21.ls_mean)}（t {f(si_cap_21.ls_t)}），只记录。
- **betaVIX**：{ls('betaVIX')}，IC {ics('betaVIX')}，和现有因子几乎不相关但没有收益；扣成本后为负，只记录。
- **FirmAge**：{ls('FirmAge')}，是 bp / sp_ttm 的代理；上市口径去市值后符号反转，只记录。
- **Herf / HerfAsset / HerfBE**：{ls('Herf')} / {ls('HerfAsset')} / {ls('HerfBE')}，不成立；主口径是 back-cast，时点口径也只有 {ls('Herf_pit')} / {ls('Herf_l1pit')}。

## 12. 局限

- **行业分类是回推的**。按月末当时有效的分类查，池内三级行业名 2006–2020 年只有 {l3_early_min:.0f}–{l3_early_max:.0f}% 的股票有（§2.3），主口径把每家公司最新的三级行业名用到 2006；真正的时点口径（三级 {PIT_START} 起、一级全样本）样本短或行业太粗。
- **年报公告日在扩展报表里偏晚**（FY2005–FY2009 有 {late_early * 100:.0f}% 晚于法定截止日，§2.4），所以主口径按日历定最新可用财年，用公告日的对照 {ls('Herf_notice')} 结果相同。
- **融券数据 2013-01 起**，而且 2023-10 之后监管连续收紧（§2.1），2024 年以后的样本和 2021 年不是一回事。
- **betaVIX 只能到 2021-09**（VXO 停更），全样本用 VIX 的对照和主口径一样是零。
- **FirmAge 的成立日期缺 {facts['found_date_missing']:,} 个**，上市日期是全的。
- 池外因子覆盖不全（§9.2），上市口径的残差核查只能用市值和 14 个价格 / 交易因子。
- OSAP 源码仍然下载不到，定义全部来自 SignalDoc 文字。本批没有做加工版（生产口径：MAD 去极值 → 行业 + 市值中性化 → z 分数）。

## 13. 文件与下一步

- 脚本：`research/factor_check/export_group6.py`、`convert_fred.py`、`exp29_osap_misc.py`、`exp29_diag.py`、`exp29_incr.py`、`exp29_checks.py`、`exp29_bh_combined.py`、`exp29_report.py`
- 输出（不入 git）：`data/exp29_*`、`data5/em_margin_monthend.csv`、`data6/vix_daily.csv`、`data6/industry_sw.csv`、`data6/raw_vxo/`、`data6/raw_vix/`

**没做的 / 下一步**：

- 按 SignalDoc 2026.10 的 {n_pred} 个 predictor 和各批结果文件里出现过的名字统计：出现过 {n_tested} 个（其中有些是"做不了"或没有可评估月，见各组报告），剩 {n_pred - n_tested} 个——会计 {untested_by_cat['Accounting']}、分析师 {untested_by_cat['Analyst']}、Options {untested_by_cat['Options']}、Other {untested_by_cat['Other']}、价格 {untested_by_cat['Price']}、13F {untested_by_cat['13F']}、交易 {untested_by_cat['Trading']}、Event {untested_by_cat['Event']}。
- 小类别里剩下的 {len(left_small)} 个：{'、'.join(f'`{x}`' for x in left_small)}。按 SignalDoc 的定义逐个看：BidAskSpread 要日频高低价（Corwin–Schulz 有效价差）——服务器 `daily_bars` 的 high / low 齐全（16,339,952 行、0 个缺失、0 个高低价倒挂），只差一次导出；hire 要员工人数，服务器没有这个字段；CitationsRD / PatentsRD 要专利和引用数；CustomerMomentum / iomom_cust / iomom_supp / retConglomerate / sinAlgo 要分部数据或 BEA 投入产出表；Mom6mJunk 要信用评级；BetaLiquidityPS 要 Pastor 的流动性创新序列；ProbInformedTrading 要从已存档的网站下载参数估计；Governance / Activism1 / Activism2 要 IRRC 治理指数；Spinoff 要分拆上市事件清单。
- 会计类 {untested_by_cat['Accounting']} 个是最大的一块（第十三组报告估计我们数据能做的约 30 个）；分析师类 {untested_by_cat['Analyst']} 个需要一致预期历史（你 12-29 定：先不买）。
- 下一批做哪簇，等你定。
"""
    placeholders = [("%%T_SIG%%", T_SIG), ("%%T_MARGIN%%", T_MARGIN), ("%%T_HERF%%", T_HERF), ("%%T_SWCOV%%", T_SWCOV), ("%%T_MAIN%%", T_MAIN),
                    ("%%T_OTHER_SPLIT%%", T_OTHER_SPLIT), ("%%T_COV%%", T_COV), ("%%T_GRP5%%", T_GRP5),
                    ("%%T_GRP10%%", T_GRP10), ("%%T_PER%%", T_PER), ("%%T_VAR%%", T_VAR), ("%%T_IC%%", T_IC),
                    ("%%T_ICP%%", T_ICP), ("%%T_CORR%%", T_CORR), ("%%T_BH%%", T_BH), ("%%T_BHTOP%%", T_BHTOP),
                    ("%%T_CHECK%%", T_CHECK), ("%%T_CHECKP%%", T_CHECKP), ("%%T_LEG%%", T_LEG),
                    ("%%T_INCS%%", T_INCS), ("%%T_INCC%%", T_INCC), ("%%T_INC%%", T_INC), ("%%T_LSAMPLE%%", T_LSAMPLE),
                    ("%%T_TIES%%", T_TIES), ("%%T_LINC%%", T_LINC), ("%%T_LISTED%%", T_LISTED),
                    ("%%T_LISTEDP%%", T_LISTEDP), ("%%T_COST%%", T_COST), ("%%T_HOLD%%", T_HOLD)]
    for key, val in placeholders:
        assert text.count(key) == 1, f"{key} appears {text.count(key)} times"
        text = text.replace(key, val)
    check(text, "factor-check17")
    DOC.write_text(text, encoding="utf-8")
    print("wrote", DOC, f"({len(text.encode('utf-8')) / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
