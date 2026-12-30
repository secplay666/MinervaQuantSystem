"""Experiment 28i (2026-12-29): write docs/research/factor-check16-2026-12.md (the OSAP 13F batch) from the
outputs of the exp28 scripts, so that no number is typed by hand.

Usage: python exp28_report.py
"""
from __future__ import annotations

import glob
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import false_discovery_control, norm

from exp28_checks import COMMISSION, SLIPPAGE, round_trip_cost
from exp28_incr import PROBES
from exp28_osap_13f import CHECKS, FAMILY, LAG_MONTHS, PERIODS, VARIANTS

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
D = HERE / "data"
DOC = ROOT / "docs" / "research" / "factor-check16-2026-12.md"
UNIV = {"pool": "生产池", "listed": "全部上市 A 股"}
SIGNAL_ORDER = ["DelBreadth", "RIO_MB", "RIO_Turnover", "RIO_Volatility", "RIO_Disp", "IO_ShortInterest",
                "Activism1", "Activism2"]
STATUS = {
    "Activism1": ("做不了", "需要 IRRC 治理指数（24 条反收购条款）和双重股权标记；A 股没有对应物，用代理治理指数就是另一个信号"),
    "Activism2": ("做不了", "样本限定在 24 − G ≥ 19 且无双重股权的公司，A 股无法识别"),
    "DelBreadth": ("已构造", "五类机构家数的半年变化（Q1 / Q3 只披露前十大重仓，季度差不可比，见 §2.3）；SignalDoc 的 3 个月持有期也测了"),
    "RIO_MB": ("已构造", "市净率（MB = 总市值 / 归母权益）最高五分位内的 RIO 五分位；原文里这一组是成长股"),
    "RIO_Turnover": ("已构造", "换手率最高五分位内的 RIO 五分位；SignalDoc 文字写的是波动率五分位，原文 Table 2 Panel D 是换手率"),
    "RIO_Volatility": ("已构造", "波动率最高五分位内的 RIO 五分位"),
    "RIO_Disp": ("已构造，无可评估月", "分析师分歧 4–5 分位内的 RIO 五分位；EPS 预测 2024-01 起，底部档中位 3 只"),
    "IO_ShortInterest": ("已构造，薄样本", "融券余量 / 总股本 ≥ 全市场 99 分位的主板股里的五类机构持股比例；2013-01 起，池内中位 27 只"),
}
TYPE_NAMES = {"00": "机构汇总", "01": "基金", "02": "QFII", "03": "社保", "04": "券商", "05": "保险",
              "06": "信托", "07": "其他"}
TYPE_ROLE = {"00": "对照（`_all`）：含控股股东、香港中央结算、汇金、证金", "01": "主口径", "02": "主口径",
             "03": "主口径", "04": "主口径", "05": "对照（`_6type`）：混着保险集团的控制权", "06": "主口径",
             "07": "不用"}
RQ_DATE = {"Q3": "03-31", "Q6": "06-30", "Q9": "09-30", "Q12": "12-31"}
RQ_LABEL = {"Q1": "Q1（03-31）", "Q2": "Q2（06-30）", "Q3": "Q3（09-30）", "Q4": "Q4（12-31）"}


def f(v, n: int = 2) -> str:
    if pd.isna(v):
        return "-"
    s = f"{float(v):.{n}f}"
    if float(s) == 0:
        s = f"{0:.{n}f}"
    return s.replace("-", "−")


def sgn(v: float, n: int = 2) -> str:
    """Coefficient with an explicit + / − sign, for a polynomial written out in the text."""
    return f"{'+' if v >= 0 else '−'} {abs(float(v)):.{n}f}"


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
    S = pd.read_csv(D / "exp28_summary.csv")
    I = pd.read_csv(D / "exp28_ic_summary.csv")
    C = pd.read_csv(D / "exp28_corr_existing.csv", index_col=0)
    BHL = pd.read_csv(D / "exp28_bh_ls.csv").set_index("signal")
    BHI = pd.read_csv(D / "exp28_bh_ic.csv").set_index("signal")
    CUMA = pd.read_csv(D / "exp28_bh_combined_add.csv")
    CUMR = pd.read_csv(D / "exp28_bh_combined_replace.csv")
    INC = pd.read_csv(D / "exp28_incr.csv")
    CT = pd.read_csv(D / "exp28_cont.csv")
    FM = pd.read_csv(D / "exp28_cont_fm.csv")
    CZ = pd.read_csv(D / "exp28_cont_zero.csv")
    CZS = pd.read_csv(D / "exp28_cont_zero_same.csv")
    COST = pd.read_csv(D / "exp28_cost.csv")
    HOLD = pd.read_csv(D / "exp28_hold.csv")
    STALE = pd.read_csv(D / "exp28_stale.csv")
    SEA = pd.read_csv(D / "exp28_season.csv")
    SEAD = pd.read_csv(D / "exp28_season_diff.csv")
    CAL = pd.read_csv(D / "exp28_season_calendar.csv")
    GRP = pd.read_csv(D / "exp28_groups.csv")
    facts = json.loads((D / "exp28_facts.json").read_text(encoding="utf-8"))
    ex = json.loads((D / "exp28_examples.json").read_text(encoding="utf-8"))
    dc = json.loads((D / "exp28_dates_check.json").read_text(encoding="utf-8"))
    sd = pd.read_csv(ROOT / "research" / "osap" / "SignalDoc.csv")
    rules = json.loads((ROOT / "configs" / "market_rules" / "cn_a_share.json").read_text(encoding="utf-8"))

    # ---- the vendor files, re-read for the facts that exp28_facts.json does not store -----------------------
    panel = np.load(D / "panel.npz", allow_pickle=True)
    psym = np.array([str(s) for s in panel["symbols"]])
    pmonths = np.array([str(s)[:7] for s in panel["sessions"]])[np.asarray(panel["rows"], dtype=np.int64)]
    puniv = panel["universe"].astype(bool)
    pvals, pfac = panel["values"], [str(x) for x in panel["factors"]]
    fac_first = {}
    for j, nm in enumerate(pfac):
        has = (np.isfinite(pvals[:, :, j]) & puniv).any(axis=1)
        fac_first[nm] = str(pmonths[int(np.argmax(has))]) if has.any() else "-"
    fac_starts = sorted(set(fac_first.values()))
    n_fac_early = sum(1 for v in fac_first.values() if v == fac_starts[0])
    assert len(pfac) == 27 and fac_starts[0] == "2006-01" and fac_starts[-1] == "2017-04", fac_starts
    del pvals
    T5 = pd.read_csv(HERE / "data5" / "em_orghold_type.csv", dtype={"SECUCODE": str}, low_memory=False,
                     usecols=["SECUCODE", "REPORT_DATE", "ORG_TYPE", "HOULD_NUM", "TOTAL_SHARES",
                              "TOTALSHARES_RATIO", "FREESHARES_RATIO"])
    T5["symbol"] = T5.SECUCODE.str[:6]
    T5p = T5[T5.symbol.isin(set(psym))]
    assert len(T5p) == facts["hold_type_rows"], (len(T5p), facts["hold_type_rows"])
    d0 = T5[T5.REPORT_DATE == facts["hold_first"]]
    first_types, first_stocks = sorted(int(x) for x in d0.ORG_TYPE.unique()), int(d0.symbol.nunique())
    assert first_types == [0, 1], first_types
    fr = pd.to_numeric(T5p.FREESHARES_RATIO, errors="coerce")
    tr = pd.to_numeric(T5p.TOTALSHARES_RATIO, errors="coerce")
    free_diff_share = float((np.abs(fr - tr) > 0.01).mean())
    free_over_100 = int((fr > 100).sum())
    assert 0.5 < free_diff_share < 0.9 and 0 < free_over_100 < 1000, (free_diff_share, free_over_100)
    cap = pd.read_csv(HERE / "data4" / "share_capital.csv", dtype={"symbol": str})
    denom = {}
    for sym in ("600519", "000001"):
        r = T5[(T5.symbol == sym) & (T5.REPORT_DATE == ex["date"]) & (T5.ORG_TYPE == 0)].iloc[0]
        ts = float(cap[(cap.symbol == sym) & (cap.change_date <= ex["date"])].sort_values("change_date")
                   .total_shares.iloc[-1])
        implied = float(r.TOTAL_SHARES) / (float(r.TOTALSHARES_RATIO) / 100.0)
        assert abs(implied - ts) / ts < 1e-6, (sym, implied, ts)
        denom[sym] = {"held": float(r.TOTAL_SHARES), "total": ts, "pct": float(r.TOTALSHARES_RATIO),
                      "implied": implied}
    del T5, T5p, fr, tr, cap

    # ---- consistency of the inputs ---------------------------------------------------------------------------
    keep = facts["counted_bh"]
    assert keep == ["DelBreadth", "RIO_MB", "RIO_Turnover", "RIO_Volatility", "IO_ShortInterest"], keep
    assert list(facts["dropped_bh"]) == ["RIO_Disp"] and "median of 3 names" in facts["dropped_bh"]["RIO_Disp"]
    assert set(facts["not_built"]) == {"Activism1", "Activism2"}
    n_add, n_rep = len(CUMA), len(CUMR)
    n_add_osap = len(pd.read_csv(D / "exp28_bh_combined_add_osap.csv"))
    n_rep_osap = len(pd.read_csv(D / "exp28_bh_combined_replace_osap.csv"))
    assert (n_add, n_rep, n_add_osap, n_rep_osap) == (110, 107, 108, 105), (n_add, n_rep, n_add_osap, n_rep_osap)
    assert dc["type00_mismatch_dates"] == 0 and dc["pre2003"]["rows_unaccounted"] == 0
    assert dc["pre2003"]["rows_not_in_file"] == dc["pre2003"]["rows_accounted"] == 5211
    assert dc["live_minus_file_by_type"] == {"00": 5211, "01": 5211, "02": 0, "03": 0, "04": 0, "05": 0, "06": 0,
                                             "07": 0}
    assert ex["count_mismatch"] == 0 and ex["ratio_mismatch_over_0p01pp"] == 0
    assert ex["stock_dates_checked"] == facts["type_rows_checked"] == facts["hold_sum_rows"]
    assert facts["hold_notice_missing"] == 18 and facts["hold_quarters"] == 95
    assert set(FAMILY) | set(CHECKS) <= set(S.signal)
    assert all(v["degenerate_months"] == 0 for v in facts["ties"].values())

    # the quotes used in the text are checked against the two papers (scratch/ is not in git: skip if absent)
    paper = ROOT / "scratch" / "fc13f" / "paper"
    for fn, quotes in (("shortbtm.txt", ["Regressions are run each quarter",
                                         "logit(INSTi,t) = -23.66 + 2.89 Log SZi,t - 0.09 (Log SZi,t)2",
                                         "high market-to-book (growth) stocks",
                                         "Small-cap stocks below the 20th NYSE/Amex size percentile"]),
                       ("breadth-jfe.txt", ["reductions in breadth should forecast lower returns"])):
        fp = paper / fn
        if fp.exists():
            txt = " ".join(fp.read_text(encoding="utf-8", errors="replace").split())
            for q in quotes:
                assert q in txt, (fn, q)

    o = sd[sd["Cat.Data"] == "13F"].copy()
    o = o.rename(columns={"Stock Weight": "stock_weight", "LS Quantile": "ls_quantile", "T-Stat": "t_stat",
                          "Return": "ret_op", "Portfolio Period": "hold_op", "Signal Rep Quality": "rep_quality"})
    assert len(o) == 8 and (o["Cat.Signal"] == "Predictor").all() and (o.Sign == 1).all(), len(o)
    assert (o["rep_quality"] == "1_good").all()
    assert set(o.nlargest(2, "t_stat").Acronym) == {"RIO_MB", "RIO_Volatility"}
    assert set(o.Acronym) == set(SIGNAL_ORDER), sorted(set(o.Acronym) ^ set(SIGNAL_ORDER))
    o = o.set_index("Acronym").loc[SIGNAL_ORDER].reset_index()
    n_pred = int((sd["Cat.Signal"] == "Predictor").sum())
    n_by_cat = sd[sd["Cat.Signal"] == "Predictor"]["Cat.Data"].value_counts()

    # the two worked examples: the top-10 holders add up to the per-type rows (free float ~ total shares there)
    mt6 = {x["type"]: x for x in ex["stocks"]["600519"]["types"]}
    mt1 = {x["type"]: x for x in ex["stocks"]["000001"]["types"]}

    def holders(sym: str, kind: str) -> list[dict]:
        out = []
        for h in ex["stocks"][sym]["top_holders"]:
            fund, ins = "基金" in h["name"], "保险" in h["name"]
            if (kind == "fund" and fund) or (kind == "ins" and ins) or (kind == "other" and not fund and not ins):
                out.append(h)
        return out

    other6_holders, ins6_holders = holders("600519", "other"), holders("600519", "ins")
    other1_holders, ins1_holders = holders("000001", "other"), holders("000001", "ins")
    assert len(other6_holders) == mt6[7]["count"] and len(ins6_holders) == mt6[5]["count"]
    assert len(other1_holders) == mt1[7]["count"] and len(ins1_holders) == mt1[5]["count"]
    for hs, ty, t in ((other6_holders, 7, mt6), (ins6_holders, 5, mt6), (other1_holders, 7, mt1),
                      (ins1_holders, 5, mt1)):
        assert abs(sum(h["free_pct"] for h in hs) - t[ty]["pct"]) < 0.01, (hs, t[ty])
    for sym in ("600519", "000001"):
        x = {y["type"]: y for y in ex["stocks"][sym]["types"]}
        assert abs(sum(v["pct"] for k, v in x.items() if k != 0) - x[0]["pct"]) < 0.01
        assert sum(v["count"] for k, v in x.items() if k != 0) == x[0]["count"]
    SHORT = {"600519": {1: ("茅台集团", "贵州茅台酒厂(集团)有限责任公司"), 2: ("香港中央结算", "香港中央结算"),
                        3: ("贵州省国资运营", "贵州省国有资本运营"), 4: ("茅台技术开发", "技术开发"),
                        5: ("中央汇金", "中央汇金"), 7: ("中国证券金融", "中国证券金融"),
                        9: ("中国人寿传统险账户", "中国人寿")},
             "000001": {1: ("平安集团本级", "集团本级"), 2: ("平安人寿自有资金", "自有资金"),
                        3: ("香港中央结算", "香港中央结算"), 4: ("平安人寿传统险", "传统-普通保险产品"),
                        5: ("中国证券金融", "中国证券金融"), 8: ("深圳中电投资", "深圳中电投资"),
                        9: ("和谐健康", "和谐健康")}}

    def holder_parts(sym: str, hs: list[dict]) -> str:
        out = []
        for h in hs:
            short, key = SHORT[sym][h["rank"]]
            assert key in h["name"], (sym, h["rank"], h["name"])
            out.append(f"{short} {h['free_pct']:.2f}%")
        return " + ".join(out)

    n_other6 = len(other6_holders)
    other6_txt, ins6_txt = holder_parts("600519", other6_holders), holder_parts("600519", ins6_holders)
    other1_txt, ins1_txt = holder_parts("000001", other1_holders), holder_parts("000001", ins1_holders)

    # ---- accessors ------------------------------------------------------------------------------------------
    def row(name, ukey="pool", period="full", variant="all_ew"):
        q = S[(S.signal == name) & (S.universe == ukey) & (S.period == period) & (S.variant == variant)
              & (S.split == S.primary)]
        assert len(q) <= 1, f"{name} {ukey} {period} {variant}: {len(q)} rows"
        return q.iloc[0] if len(q) else None

    def g(name, col, ukey="pool", period="full", variant="all_ew") -> float:
        r = row(name, ukey, period, variant)
        return float(r[col]) if r is not None else float("nan")

    def ls(name, ukey="pool", period="full", variant="all_ew") -> str:
        return f"{f(g(name, 'ls_mean', ukey, period, variant))}（t {f(g(name, 'ls_t', ukey, period, variant))}）"

    def exs(name, ukey="pool", period="full", variant="all_ew") -> str:
        return f"{f(g(name, 'ex_mean', ukey, period, variant))}（t {f(g(name, 'ex_t', ukey, period, variant))}）"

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
    assert gate["RIO_MB"]["pass_ls"] and gate["RIO_MB"]["pass_ic"]
    assert not gate["RIO_Volatility"]["pass_ls"] and gate["RIO_Volatility"]["pass_ic"]
    assert not any(gate[n]["pass_ls"] or gate[n]["pass_ic"] for n in keep if n not in ("RIO_MB", "RIO_Volatility"))

    rr = facts["rio_regression"]
    hc = facts["check_600519"]
    mb = row("RIO_MB")
    assert int(mb.months) == 229 and int(mb.n_med) == 274, (mb.months, mb.n_med)
    assert abs(float(mb.ls_mean) - 1.387) < 0.005 and abs(float(mb.ls_t) - 4.445) < 0.005
    costs = [round_trip_cost(str(p + 1), rules) for p in pd.period_range("2006-01", "2026-11", freq="M")]
    cost_lo, cost_hi = min(costs) * 100, max(costs) * 100
    assert 0.20 < cost_lo < 0.21 and 0.25 < cost_hi < 0.26, (cost_lo, cost_hi)

    # ---- tables ---------------------------------------------------------------------------------------------
    T_SIG = table(["信号", "Sign", "出处", "权重", "分位", "原文 t", "原文月收益 %", "持有期（月）", "状态", "说明"], [
        [f"`{r.Acronym}`", "+1", f"{r.Authors} {int(r.Year)} {r.Journal}", r.stock_weight, f(r.ls_quantile, 2),
         f(r.t_stat), f(r.ret_op), f(r.hold_op, 0), STATUS[r.Acronym][0], STATUS[r.Acronym][1]]
        for r in o.itertuples()])

    T_DATA = table(["文件（`data5/`，不入 git）", "东财报表", "行数", "面板内行数", "覆盖", "用途"], [
        ["`em_orghold_type.csv`", "`RPT_MAIN_ORGHOLD`", f"{dc['file_type_rows']:,}", f"{facts['hold_type_rows']:,}",
         f"{facts['hold_quarters']} 个报告日 {facts['hold_first']} .. {facts['hold_last']}，"
         f"{facts['hold_stocks']:,} 只面板股票", "每个（股票, 报告日, 机构类型）一行：家数、持股比例"],
        ["`em_orghold_sum.csv`", "`RPT_F10_MAIN_ORGHOLD`", f"{dc['file_sum_rows']:,}", f"{facts['hold_sum_rows']:,}",
         "同上", "`NOTICE_DATE`（公告日，PIT 键）"],
        ["`em_margin_monthend.csv`", "`RPTA_WEB_RZRQ_GGMX`", f"{dc['file_margin_rows']:,}", f"{facts['margin_rows']:,}",
         f"{dc['margin_dates']} 个日期 {dc['margin_first']} .. {dc['margin_last']}（每月倒数第二个交易日）",
         "融券余量（IO_ShortInterest）"],
    ])
    T_TYPES = table(["类型", "名称", "文件行数", "东财现表行数", "本批用途"], [
        [t, TYPE_NAMES[t], f"{dc['file_type_rows_by_type'][t]:,}", f"{dc['live_type_rows_by_type'][t]:,}",
         TYPE_ROLE[t]]
        for t in ("00", "01", "02", "03", "04", "05", "06", "07")])

    def type_table(sym: str) -> str:
        d = ex["stocks"][sym]
        return table(["类型", "名称", "家数", "持股比例 %（÷ 总股本）"],
                     [[t["type"], t["name"], f"{t['count']:,}", f(t["pct"], 4)] for t in d["types"]])

    def holder_table(sym: str) -> str:
        d = ex["stocks"][sym]
        return table(["名次", "股东", "占流通股 %"],
                     [[h["rank"], h["name"], f(h["free_pct"], 3)] for h in d["top_holders"]])

    T_EX1, T_EX1H = type_table("600519"), holder_table("600519")
    T_EX2, T_EX2H = type_table("000001"), holder_table("000001")

    rq = facts["five_by_report_quarter"]
    cqc = facts["consecutive_quarter_rank_corr"]
    T_RQ = table(["报告季度", "股票-报告日数", "五类机构家数中位", "家数均值", "五类持股比例均值 %", "家数 ≤ 5 的占比 %",
                  "公告日中位滞后（天）", "从上一季度到本季度的家数秩相关", "从上一季度到本季度的比例秩相关", "从上一季度到本季度比例的中位倍数"], [
        [RQ_LABEL[q], f"{int(rq[k]['stock_dates']):,}", f(rq[k]["med_cnt"], 0), f(rq[k]["mean_cnt"], 1),
         f(rq[k]["mean_rat"]), f(rq[k]["share_cnt_le5"] * 100, 1),
         f(facts["notice_lag_days_by_quarter"][q], 0), f(cqc[m]["count"], 2), f(cqc[m]["ratio"], 2),
         f(cqc[m]["median_ratio_b_over_a"], 2)]
        for q, k, m in (("Q1", "Q3", "3"), ("Q2", "Q6", "6"), ("Q3", "Q9", "9"), ("Q4", "Q12", "12"))])

    T_MAIN = table(["信号", "类别", "月数", "起始", "末月", "池中位", "顶部只数", "底部只数", "多空", "t（3 阶）",
                    "t（6 阶）", "多空为正 %", "只做多超额", "t"], [
        [f"`{n}`", tag[n], int(r.months), r["first"], r["last"], int(r.n_med), int(r.n_top_med), int(r.n_bot_med),
         f(r.ls_mean), f(r.ls_t), f(r.ls_t_nw6), f(r.ls_pos, 1), f(r.ex_mean), f(r.ex_t)]
        for n in FAMILY for r in [row(n)] if r is not None])

    T_COV = table(["信号", "股票池", "股票-月数", "每月中位只数", "首个有值月"], [
        [f"`{n}`", UNIV[u], f"{int(p[0]):,}", f"{int(p[1]):,}", p[2]]
        for n in FAMILY for u in ("pool", "listed") if f"{n}|{u}" in facts["coverage"]
        for p in [facts["coverage"][f"{n}|{u}"].split(" / ")]])

    T_PER = table(["信号", "期间", "月数", "多空", "t", "只做多超额", "t"], [
        [f"`{n}`", p, int(r.months), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)]
        for n in FAMILY for p, _, _ in PERIODS[1:] for r in [row(n, period=p)] if r is not None])

    T_VAR = table(["信号", "变体", "月数", "池中位", "多空", "t", "只做多超额", "t"], [
        [f"`{n}`", v, int(r.months), int(r.n_med), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)]
        for n in FAMILY for v in VARIANTS[1:] for r in [row(n, variant=v)] if r is not None])

    def grp_row(name: str) -> list:
        h = GRP[(GRP.signal == name) & (GRP.universe == "pool")]
        gg = h.groupby("group")["ret"].mean() * 100
        return [f"`{name}`", int(h.month.nunique())] + [f(gg.loc[d]) for d in gg.index] + [
            f(gg.loc[gg.index.max()] - gg.loc[gg.index.min()])]

    g5 = [grp_row(n) for n in ("RIO_MB", "RIO_Volatility", "RIO_Turnover", "RIO_MB_6type", "RIO_MB_all", "RIO_only")]
    T_GRP5 = table(["信号", "月数", "Q1", "Q2", "Q3", "Q4", "Q5", "Q5−Q1"], g5)
    T_GRP10 = table(["信号", "月数"] + [f"D{d}" for d in range(1, 11)] + ["D10−D1"], [grp_row("DelBreadth")])

    ic_rows = []
    for n in FAMILY:
        for u in ("pool", "listed"):
            v = ic(n, u)
            if v[2]:
                ic_rows.append([f"`{n}`", UNIV[u], v[2], f(v[0]), f(v[1])])
    T_IC = table(["信号", "股票池", "月数", "IC×100", "t（简单）"], ic_rows)
    T_ICP = table(["信号", "期间", "月数", "IC×100", "t（简单）"], [
        [f"`{n}`", p, ic(n, "pool", p)[2], f(ic(n, "pool", p)[0]), f(ic(n, "pool", p)[1])]
        for n in FAMILY for p, _, _ in PERIODS[1:] if ic(n, "pool", p)[2]])

    def corr_top(name: str, k: int = 5) -> str:
        c = C[name].dropna()
        c = c.reindex(c.abs().sort_values(ascending=False).index)
        return " / ".join(f"{i} {f(v * 100, 1)}" for i, v in c.head(k).items())

    T_CORR = table(["信号", "和现有 27 个因子的截面秩相关 ×100（绝对值前 5）"],
                   [[f"`{n}`", corr_top(n)] for n in FAMILY])

    T_BH = table(["信号", "月数", "池中位", "多空", "t", "批内 q（多空）", "IC×100", "t", "批内 q（IC）",
                  f"累计 q（多空，{n_add}）", f"累计 q（IC，{n_add}）"], [
        [f"`{n}`", int(BHL.loc[n, "months"]), int(BHL.loc[n, "n_med"]), f(BHL.loc[n, "ls"]), f(BHL.loc[n, "ls_t"]),
         f(BHL.loc[n, "bh_q_ls"], 5), f(BHI.loc[n, "ic"]), f(BHI.loc[n, "ic_t"]), f(q_ic_batch[n], 5),
         f(ca.loc[n, "bh_q_ls"], 5), f(ca.loc[n, "bh_q_ic"], 5)] for n in keep])
    top10 = CUMA.nsmallest(10, "bh_q_ls")
    T_BHTOP = table(["信号", "批次", "多空", "t", f"累计 q（多空，{n_add}）", f"累计 q（IC，{n_add}）"], [
        [f"`{r.signal}`", r.batch, f(r.ls), f(r.ls_t), f(r.bh_q_ls, 5), f(r.bh_q_ic, 5)] for r in top10.itertuples()])
    assert "RIO_MB" in set(top10.signal)

    inc_specs = ["RIO_MB~raw", "RIO_MB~raw10", "RIO_MB~close", "RIO_MB~all27", "RIO_MB~bp", "RIO_MB~roa_ttm",
                 "RIO_MB~roe_ttm", "RIO_MB~pv_corr_20", "RIO_MB~high_52w", "RIO_MB~ln_float_mcap", "RIO_MB~ep_ttm",
                 "RIO_MB~gross_margin_ttm"]
    T_INC = table(["口径", "月数", "样本中位", "顶部只数", "底部只数", "多空", "t", "只做多超额", "t", "IC×100", "t"], [
        [f"`{s}`", *spread(one(INC, spec=s, period="full"), True)] for s in inc_specs])
    inc_other = INC[(INC.period == "full") & (INC.signal != "RIO_MB") & (INC.spec.str.endswith(("~raw", "~close", "~all27")))]
    T_INC_OTHER = table(["信号", "口径", "月数", "多空", "t", "只做多超额", "t", "IC×100", "t"], [
        [f"`{r.signal}`", f"`{r.spec.split('~')[1]}`", int(r.months), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t),
         f(r.ic_mean), f(r.ic_t)] for r in inc_other.itertuples()])

    ct_specs = ["sig", "sig_dropzero", "cont5", "cont5_dropzero", "cont10", "res_close5", "res_all27",
                "sig_f", "cont5_f", "res_close5_f", "res_all27_f"]
    ct_label = {"sig": "五值信号（RIO 最高档 − 最低档）", "sig_dropzero": "五值信号，剔除零持股",
                "cont5": "连续 RIO 五分位", "cont5_dropzero": "连续 RIO 五分位，剔除零持股",
                "cont10": "连续 RIO 十分位", "res_close5": "连续 RIO 对 5 个最相关因子取残差，五分位",
                "res_all27": "连续 RIO 对 27 个因子取残差，五分位",
                "sig_f": "五值信号（只用完整披露报告日）", "cont5_f": "连续 RIO 五分位（只用完整披露报告日）",
                "res_close5_f": "残差·5 因子（只用完整披露报告日）", "res_all27_f": "残差·27 因子（只用完整披露报告日）"}
    T_CONT = table(["口径", "月数", "样本中位", "顶部只数", "底部只数", "多空", "t", "只做多超额", "t", "IC×100", "t"], [
        [ct_label[s], *spread(one(CT, spec=s, period="full"), True)] for s in ct_specs])
    ctf = CT[CT.period == "full"].set_index("spec")
    ds = CT[CT.spec.str.startswith("ds_") & (CT.period == "full")].copy()
    ds["factor"] = ds.spec.str[3:]
    ds = ds.sort_values("ls_t", ascending=False)
    n_ds_25 = int((ds.ls_t >= 2.5).sum())
    ds_mcap = one(ds, factor="ln_float_mcap")
    assert len(ds) == 27 and n_ds_25 == 25 and int(ds_mcap.months) == 17
    T_DS = table(["因子", "月数", "顶部只数（三层合计）", "底部只数（三层合计）", "层内 RIO 5−1 平均", "t"], [
        [r.factor, int(r.months), int(r.n_top_med), int(r.n_bot_med), f(r.ls_mean), f(r.ls_t)]
        for r in ds.itertuples()])
    fm_label = {"fm_none": "不控制", "fm_close5": "控制 5 个最相关因子", "fm_all27": "控制全部 27 个因子"}
    T_FM = table(["口径", "期间", "月数", "rank(RIO) 斜率 %/月", "t"], [
        [fm_label[r.spec], r.period, int(r.months), f(r.slope_mean), f(r.slope_t)] for r in FM.itertuples()])

    zr = CZ[CZ.period == "full"].set_index("spec")
    zero_label = {"full_sig": f"原始（全部 {int(zr.loc['full_sig', 'months'])} 个月）",
                  "full_sig_same": f"原始（剔除版能成立的 {int(zr.loc['full_sig_same', 'months'])} 个月）",
                  "full_sig_dropzero": "剔除零持股股票", "full_zero_minus_rest": "零持股股票 − 其余股票"}
    T_ZERO = table(["口径", "月数", "样本中位", "顶部只数", "底部只数", "多空", "t", "只做多超额", "t",
                    "零持股占比 %（全部 / 顶部 / 底部）"], [
        [zero_label[s], *spread(zr.loc[s]), f"{zr.loc[s].zero_all * 100:.1f} / {zr.loc[s].zero_top * 100:.1f} / "
                                            f"{zr.loc[s].zero_bot * 100:.1f}"]
        for s in ("full_sig", "full_sig_same", "full_sig_dropzero", "full_zero_minus_rest")])
    T_ZEROSAME = table(["期间", "月数", "原始多空", "t", "剔除零持股后", "t", "差", "t"], [
        [r["period"], int(r["months"]), f(r["raw"]), f(r["raw_t"]), f(r["drop"]), f(r["drop_t"]), f(r["diff"]),
         f(r["diff_t"])] for _, r in CZS.iterrows()])

    sea_kind = {"full": "完整披露（06-30 / 12-31）", "partial": "不完整披露（09-30 / 03-31）", "all": "全部"}
    sea = SEA[SEA.period == "full"].copy()
    T_SEA = table(["信号", "剔除零持股", "报告日类型", "月数", "样本中位", "顶部只数", "底部只数", "多空", "t",
                   "只做多超额", "t", "底部零持股占比 %"], [
        [f"`{r.signal}`", "是" if r.dropzero else "否", sea_kind[r.kind], *spread(r), f(r.zero_bot * 100, 1)]
        for r in sea.itertuples()])
    T_SEAD = table(["信号", "剔除零持股", "期间", "月数（完整 / 不完整）", "完整披露", "不完整披露", "差", "t"], [
        [f"`{r['signal']}`", "是" if r["dropzero"] else "否", r["period"],
         f"{int(r['months_full'])} / {int(r['months_partial'])}", f(r["full"]), f(r["partial"]), f(r["diff"]),
         f(r["diff_t"])] for _, r in SEAD.iterrows()])
    def cal_dates(x: pd.Series) -> str:
        d = sorted(set(x))
        md = sorted({s[5:] for s in d})
        return (f"{'、'.join(md)}（{d[0][:4]}–{d[-1][:4]}，{len(d)} 个）" if len(md) == 1 else "、".join(d))

    cal = CAL.groupby("calendar_month").agg(months=("month", "size"), share_full=("share_full", "mean"),
                                            report_dates=("report_date", cal_dates))
    T_CAL = table(["日历月", "月数", "用完整披露报告日的股票占比 %", "所用的报告日"], [
        [f"{int(m)} 月", int(r.months), f(r.share_full * 100, 1), r.report_dates] for m, r in cal.iterrows()])
    assert (cal.loc[[1, 2, 6, 7, 8, 12], "share_full"] > 0.9).all()
    assert (cal.loc[[3, 4, 5, 9, 10, 11], "share_full"] < 0.1).all()

    def_label = {"RIO_MB": "主口径：五类机构、逐季回归、滞后 6 个月", "RIO_MB_6type": "六类机构（加保险）",
                 "RIO_MB_all": "机构汇总（含控股股东 / 名义持有人）", "RIO_MB_full": "只用完整披露的报告日",
                 "RIO_MB_nolag": "滞后 0 个月", "RIO_MB_lag3": "滞后 3 个月", "RIO_MB_lag12": "滞后 12 个月",
                 "RIO_MB_osapcoef": "OSAP 固定系数（美股系数）"}
    def_names = list(def_label)
    T_DEF = table(["口径", "月数", "样本中位", "顶部只数", "底部只数", "多空", "t", "只做多超额", "t"], [
        [def_label[n], *spread(row(n))] for n in def_names])
    T_DEFPER = table(["口径", "期间", "月数", "多空", "t", "只做多超额", "t"], [
        [def_label[n], p, int(r.months), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)]
        for n in def_names for p, _, _ in PERIODS[1:] for r in [row(n, period=p)] if r is not None])

    cost_rows = COST[(COST.period == "full") | (COST.signal == "RIO_MB")]
    T_COST = table(["信号", "期间", "月数", "多头月换手 %", "空头月换手 %", "毛多空", "净多空", "t", "毛只做多超额",
                    "净只做多超额", "t"], [
        [f"`{r.signal}`", r.period, int(r.months), f(r.turn_long, 1), f(r.turn_short, 1), f(r.gross_ls), f(r.net_ls),
         f(r.net_ls_t), f(r.gross_ex), f(r.net_ex), f(r.net_ex_t)] for r in cost_rows.itertuples()])
    T_HOLD = table(["信号", "持有期（月）", "月数", "多空 %/期", "t", "只做多超额 %/期", "t"], [
        [f"`{r.signal}`", int(r.hold), int(r.months), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)]
        for r in HOLD[HOLD.period == "full"].itertuples()])
    T_STALE = table(["信号", "期间", "月数", "起始", "多空", "t", "只做多超额", "t", "IC×100", "t"], [
        [f"`{r['signal']}`", r["period"], int(r["months"]), r["first"], f(r["ls_mean"]), f(r["ls_t"]), f(r["ex_mean"]),
         f(r["ex_t"]), f(r["ic_mean"]), f(r["ic_t"])] for _, r in STALE.iterrows()])

    check_label = {"DelBreadth_q": "DelBreadth 字面口径：季度变化", "DelBreadth_all": "DelBreadth 用机构汇总家数",
                   "DelBreadth_fund": "DelBreadth 只用基金家数", "RIO_MB_6type": "RIO_MB 六类机构",
                   "RIO_Turnover_6type": "RIO_Turnover 六类机构", "RIO_Volatility_6type": "RIO_Volatility 六类机构",
                   "RIO_MB_all": "RIO_MB 机构汇总", "RIO_Turnover_all": "RIO_Turnover 机构汇总",
                   "RIO_Volatility_all": "RIO_Volatility 机构汇总", "RIO_MB_full": "RIO_MB 只用完整披露报告日",
                   "RIO_Turnover_full": "RIO_Turnover 只用完整披露报告日",
                   "RIO_Volatility_full": "RIO_Volatility 只用完整披露报告日", "RIO_MB_nolag": "RIO_MB 滞后 0 个月",
                   "RIO_Turnover_nolag": "RIO_Turnover 滞后 0 个月", "RIO_Volatility_nolag": "RIO_Volatility 滞后 0 个月",
                   "RIO_only": "RIO 五分位本身（不挑条件变量）", "IO_level": "五类机构持股比例水平（十分位）",
                   "IO_ShortInterest_p95": "IO_ShortInterest 放宽到 95 分位", "RIO_MB_lag3": "RIO_MB 滞后 3 个月",
                   "RIO_MB_lag12": "RIO_MB 滞后 12 个月", "RIO_MB_osapcoef": "RIO_MB 用 OSAP 固定系数"}
    assert set(check_label) == set(CHECKS), sorted(set(check_label) ^ set(CHECKS))
    T_CHECK = table(["对照", "月数", "起始", "样本中位", "顶部只数", "底部只数", "多空", "t", "只做多超额", "t"], [
        [check_label[n], int(r.months), r["first"], int(r.n_med), int(r.n_top_med), int(r.n_bot_med), f(r.ls_mean),
         f(r.ls_t), f(r.ex_mean), f(r.ex_t)] for n in CHECKS for r in [row(n)] if r is not None])
    sel = ["DelBreadth_q", "RIO_Volatility_all", "RIO_Volatility_nolag", "RIO_Turnover_all", "RIO_only", "IO_level",
           "IO_ShortInterest_p95"]
    T_CHECKPER = table(["对照", "期间", "月数", "多空", "t", "只做多超额", "t"], [
        [check_label[n], p, int(r.months), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)]
        for n in sel for p, _, _ in PERIODS[1:] for r in [row(n, period=p)] if r is not None])
    T_LISTED = table(["信号", "股票池", "月数", "样本中位", "多空", "t", "只做多超额", "t", "IC×100", "t"], [
        [f"`{n}`", UNIV[u], int(r.months), int(r.n_med), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t),
         f(ic(n, u)[0]), f(ic(n, u)[1])]
        for n in ("IO_ShortInterest", "IO_ShortInterest_p95") for u in ("pool", "listed")
        for r in [row(n, u)] if r is not None])

    # ---- numbers quoted in the text -------------------------------------------------------------------------
    gmb = GRP[(GRP.signal == "RIO_MB") & (GRP.universe == "pool")].groupby("group")["ret"].mean()
    gdb = GRP[(GRP.signal == "DelBreadth") & (GRP.universe == "pool")].groupby("group")["ret"].mean()
    assert gmb.is_monotonic_increasing and not gdb.is_monotonic_increasing
    five_first, five_last = (list(facts["five_mean_ratio_first_last"].values())[k] for k in (0, 1))
    all_first, all_last = (list(facts["all_mean_ratio_first_last"].values())[k] for k in (0, 1))
    assert list(facts["five_mean_ratio_first_last"]) == [facts["hold_first"], facts["hold_last"]]
    assert abs(five_first - all_first) < 1e-9 and all_last - five_last > 20
    disp_ok = facts["disp_legs"]["months_both_legs_ok"]
    disp_ex20, disp_large = row("RIO_Disp", variant="ex20_ew"), row("RIO_Disp", variant="large_ew")
    assert disp_ok < 12 and disp_ex20 is not None and disp_large is not None
    c_mb = C["RIO_MB"].dropna()
    mb_top4 = c_mb.reindex(c_mb.abs().sort_values(ascending=False).index).head(4) * 100
    assert (mb_top4 > 0).all()
    io_mcap = float(C.loc["ln_float_mcap", "IO_ShortInterest"]) * 100
    ties = sorted(CUMA[np.isclose(CUMA.bh_q_ls, gate["RIO_MB"]["q_ls"], rtol=1e-6)].signal)
    assert ties == ["RIO_MB", "RealizedVol", "STreversal", "zerotrade1M"], ties
    assert set(CUMA.nsmallest(len(ties), "bh_q_ls").signal) == set(ties)
    r5 = cr.loc[["RIO_MB", "RIO_Volatility", "DelBreadth", "RIO_Turnover", "IO_ShortInterest"], "bh_q_ls"]
    assert ((r5 < 0.05) == (ca.loc[r5.index, "bh_q_ls"] < 0.05)).all()
    probes = INC[(INC.period == "full") & (INC.spec.isin([f"RIO_MB~{x}" for x in PROBES["RIO_MB"]]))].set_index("spec")
    p2 = probes.ls_mean.nsmallest(2).index.tolist()
    assert len(probes) == 8 and len(p2) == 2, probes.index.tolist()
    assert ctf.loc["cont5", "first"] == "2017-04" and int(ctf.loc["cont5", "months"]) == 115
    sm = pd.read_csv(D / "exp28_season_monthly.csv")
    sk = pd.read_csv(D / "exp28_season_skipped.csv")
    sm = sm[(sm.signal == "RIO_MB") & (~sm.dropzero)]
    m_all, m_full, m_part = (set(sm[sm.kind == k].month) for k in ("all", "full", "partial"))
    unclassified = sorted(m_all - m_full - m_part)
    assert not (m_full & m_part) and len(m_all) == int(mb.months) and len(unclassified) == 3
    sk_lost = sk[(sk.signal == "RIO_MB") & (~sk.dropzero) & (sk.month.isin(unclassified))]
    assert len(sk_lost) == 2 * len(unclassified)
    assert set(sk_lost[sk_lost.kind == "partial"].month) == set(unclassified)
    assert (CAL.set_index("month").loc[unclassified, "share_full"] < 0.5).all()
    cal_eval = CAL[CAL.month.isin(m_all)]
    share_full_min = float(cal_eval[cal_eval.share_full > 0.5].share_full.min())
    share_part_max = float(cal_eval[cal_eval.share_full < 0.5].share_full.max())
    assert share_full_min > 0.9 and share_part_max < 0.1
    n_partial_all = len(m_all) - len(m_full)
    n_cal = int(CAL.month.nunique())
    assert m_all <= set(CAL.month) and n_cal > len(m_all)
    T_SKIP = table(["月份", "所用的报告日", "不完整披露组的样本", "顶部只数", "底部只数"], [
        [m, CAL.set_index("month").loc[m, "report_date"], int(r.n), int(r.n_top), int(r.n_bot)]
        for m in unclassified for r in [sk_lost[(sk_lost.month == m) & (sk_lost.kind == "partial")].iloc[0]]])
    lag_ls = [g(n, "ls_mean") for n in ("RIO_MB_nolag", "RIO_MB_lag3", "RIO_MB", "RIO_MB_lag12")]
    assert all(a > b for a, b in zip(lag_ls, lag_ls[1:])), lag_ls
    h1 = one(HOLD, signal="RIO_MB", hold=1, period="full")
    assert int(h1.months) > int(mb.months)
    ex20 = row("RIO_MB", variant="ex20_ew")
    assert int(ex20.months) < int(mb.months)
    tested = set()
    for fn in glob.glob(str(D / "exp*_summary.csv")):
        # the inventory of this report is the one after exp28; later batches have their own reports
        if int(re.search(r"exp(\d+)_", fn).group(1)) > 28:
            continue
        d = pd.read_csv(fn)
        if "signal" in d.columns:
            tested |= set(d.signal.astype(str))
    pred = sd[sd["Cat.Signal"] == "Predictor"]
    untested_by_cat = pred[~pred.Acronym.isin(tested)].groupby("Cat.Data").size().to_dict()
    n_tested = int(pred.Acronym.isin(tested).sum())
    assert n_tested == 115 and untested_by_cat == {"13F": 2, "Accounting": 55, "Analyst": 11, "Event": 1,
                                                   "Options": 9, "Other": 12, "Price": 4, "Trading": 3}, untested_by_cat
    assert facts["leg_sizes"]["RIO_Disp|all_ew"]["median_bottom"] == 3 and int(row("IO_ShortInterest").n_med) == 27
    leg = facts["leg_sizes"]
    zb = SEA[(SEA.signal == "RIO_MB") & (~SEA.dropzero) & (SEA.kind == "all")].set_index("period")
    zf = one(SEA, signal="RIO_MB", dropzero=False, kind="full", period="full")
    zp = one(SEA, signal="RIO_MB", dropzero=False, kind="partial", period="full")
    sd_mb = one(SEAD, signal="RIO_MB", dropzero=False, period="full")
    sd_mbf = one(SEAD, signal="RIO_MB_full", dropzero=False, period="full")
    mbf_f = one(SEA, signal="RIO_MB_full", dropzero=False, kind="full", period="full")
    mbf_p = one(SEA, signal="RIO_MB_full", dropzero=False, kind="partial", period="full")
    raw5, close5, all27 = ctf.loc["cont5"], ctf.loc["res_close5"], ctf.loc["res_all27"]
    fm0, fm5, fm27 = (one(FM, spec=s, period="full") for s in ("fm_none", "fm_close5", "fm_all27"))
    inc_close, inc_all = one(INC, spec="RIO_MB~close", period="full"), one(INC, spec="RIO_MB~all27", period="full")
    cost_mb = one(COST, signal="RIO_MB", period="full")
    hold_mb3 = one(HOLD, signal="RIO_MB", hold=3, period="full")
    hold_db3 = one(HOLD, signal="DelBreadth", hold=3, period="full")
    stale_mb = one(STALE, signal="RIO_MB", period="2011-2026")
    osap = row("RIO_MB_osapcoef")
    corr_osap = float(C.loc["ln_float_mcap", "RIO_MB_osapcoef"]) * 100
    corr_mb = float(C.loc["ln_float_mcap", "RIO_MB"]) * 100
    assert corr_osap < -60 and abs(corr_mb) < 15, (corr_osap, corr_mb)
    share_explained = (1 - all27.ls_mean / raw5.ls_mean) * 100
    assert 30 < share_explained < 70, share_explained

    text = f"""# 因子体检第十六组：OSAP 13F 类信号（2026-12-29）

来源：你 12-29 说"继续测下一组，13F 8个"。SignalDoc 2026.10 里 Cat.Data = 13F 的 {len(o)} 个 predictor。

12-29 决定：RIO_MB 只记录、不进 ADR-009 候选名单（候选名单仍是 RD #3、RevenueSurprise #4）。

脚本（`research/factor_check/`）：`fetch_em_orghold.py`（拉数据）、`exp28_osap_13f.py`（构造 + 回测）、`exp28_diag.py`（rank IC + 与现有因子的相关）、`exp28_bh_combined.py`（累计 BH）、`exp28_incr.py`（五值信号的秩残差）、`exp28_cont.py`（连续 RIO 的残差、条件双排序、Fama–MacBeth、零持股）、`exp28_checks.py`（成本、持有期、陈旧账面、滞后长度）、`exp28_season.py`（按报告日类型拆分）、`exp28_examples.py`（两只股票的例子 + 分类型行数核对）、`exp28_dates_check.py`（文件与东财现表核对）、`exp28_report.py`（生成本文）。输出在 `data/`：`exp28_*`；新拉的数据在 `data5/`（不入 git）。

## 结论先说

1. **{len(o)} 个里 {len(facts['not_built'])} 个做不了**（Activism1、Activism2：都要 IRRC 治理指数和双重股权标记，A 股没有对应物）；{len(FAMILY)} 个构造了，其中 {len(keep)} 个计入 BH 家族，RIO_Disp 没有可评估月（分析师 EPS 预测 2024-01 起；两档都够 5 只的只有 {disp_ok} 个月，高分歧组里 RIO 最低档中位只有 {facts['leg_sizes']['RIO_Disp|all_ew']['median_bottom']:.0f} 只）。累计家族 {n_add} 个（加进去）/ {n_rep} 个（替换）。按闸门（多空 |t| > 3 或累计 BH q < 0.05，多空或 IC 任一）字面过线的只有两个：RIO_MB（多空和 IC 都过）和 RIO_Volatility（只有 IC 过）。
2. **RIO_MB 字面过闸门，但有保留；你 12-29 决定只记录、不进候选名单**（和 DelDRC、MomSeason06YrPlus 一样）：生产池等权多空 {ls('RIO_MB')}，只做多超额 {exs('RIO_MB')}，rank IC {ics('RIO_MB')}，批内 q {f(BHL.loc['RIO_MB', 'bh_q_ls'], 5)}、累计 {n_add} 个 q {f(gate['RIO_MB']['q_ls'], 5)}；五档收益单调（§4）。扣项目费率后净多空 {f(cost_mb.net_ls)}（t {f(cost_mb.net_ls_t)}）、净只做多超额 {f(cost_mb.net_ex)}（t {f(cost_mb.net_ex_t)}）。保留有四条：(a) 对现有因子的增量有限——连续 RIO 对最相关的 5 个因子取残差后多空 {f(close5.ls_mean)}（t {f(close5.ls_t)}）、对全部 27 个 {f(all27.ls_mean)}（t {f(all27.ls_t)}），原始值里大约 {share_explained:.0f}% 被现有因子解释（§9.1）；(b) 2021-2023 只有 {ls('RIO_MB', period='2021-2023')}，2024-2026 {ls('RIO_MB', period='2024-2026')}，收益集中在 2013-2020（{ls('RIO_MB', period='2013-2020')}）；(c) 大市值变体做不了（顶部三分之一市值里底部档中位只有 {leg['RIO_MB|large_ew']['median_bottom']:.0f} 只），市值加权 {ls('RIO_MB', variant='all_vw')} 弱于等权；(d) 机构口径换成含控股股东 / 名义持有人的"机构汇总"后归零（{ls('RIO_MB_all')}）——这在意料之中，那一栏本来就不是 13F 式的机构（§2.2），但也说明信号依赖"机构"怎么定义。
3. **RIO_Volatility 只记录**：多空 {ls('RIO_Volatility')}，多空 t 没到 3、累计 q {f(gate['RIO_Volatility']['q_ls'], 4)} 没过 0.05；IC {ics('RIO_Volatility')}，累计 IC q {f(gate['RIO_Volatility']['q_ic'], 4)} 过线。但对现有因子取残差后归零（{f(one(INC, spec='RIO_Volatility~close', period='full').ls_mean)}，t {f(one(INC, spec='RIO_Volatility~close', period='full').ls_t)}）。
4. **RIO_Turnover {ls('RIO_Turnover')}、DelBreadth {ls('DelBreadth')}、IO_ShortInterest {ls('IO_ShortInterest')} 不成立。** DelBreadth 换成 SignalDoc 标注的 3 个月持有期也只有 {f(hold_db3.ls_mean)}（t {f(hold_db3.ls_t)}）。IO_ShortInterest 方向与 OSAP 相反、样本薄（池内中位 {int(row('IO_ShortInterest').n_med)} 只）。
5. **数据是代理，不是 13F。** 服务器库里没有机构持股表，新拉了东方财富的三张表（§2.1）。东财的"机构"口径和 13F 不同——"其他"里是控股股东、香港中央结算、汇金、证金；"保险"里混着集团控制权（平安集团持平安银行 {ex['stocks']['000001']['top_holders'][0]['free_pct']:.2f}%，§2.2）。主口径用基金 + QFII + 社保 + 券商 + 信托五类。
6. **A 股基金只在半年报 / 年报披露全部持股，一季报 / 三季报只披露前十大重仓。** 03-31、09-30 报告日的五类机构家数中位数只有 {facts['five_by_report_quarter']['Q3']['med_cnt']:.0f} 家，06-30、12-31 是 {facts['five_by_report_quarter']['Q6']['med_cnt']:.0f} 家（§2.3）。主口径取"{LAG_MONTHS} 个月前的报告日"：{int(mb.months)} 个评估月里 {int(zf.months)} 个月用的是完整披露的报告日，{n_partial_all} 个月用的是不完整披露的（其中 {int(zp.months)} 个月拆分后底部档还够 15 只、能单独算多空）。拆开看：完整披露的 {int(zf.months)} 个月多空 {f(zf.ls_mean)}（t {f(zf.ls_t)}），不完整的 {int(zp.months)} 个月 {f(zp.ls_mean)}（t {f(zp.ls_t)}），差 {f(sd_mb['diff'])}（t {f(sd_mb.diff_t)}）不显著；把口径改成"始终只用完整披露的报告日"，同一组日历月上仍是 {f(mbf_f.ls_mean)}（t {f(mbf_f.ls_t)}）对 {f(mbf_p.ls_mean)}（t {f(mbf_p.ls_t)}），差 {f(sd_mbf['diff'])}（t {f(sd_mbf.diff_t)}）——差别跟着日历月走，不能归因于披露是否完整（§9.4）。

## 1. {len(o)} 个信号各自要什么

%%T_SIG%%

SignalDoc 的 2026.10 版一共 {n_pred} 个 predictor，按数据类别分：{"、".join(f"{k} {int(v)}" for k, v in n_by_cat.items())}。13F 类 {len(o)} 个全部标为 1_good、Sign 都是 +1，原文 t 最高的是 RIO_MB（{f(o.loc[o.Acronym == 'RIO_MB', 't_stat'].iloc[0])}）和 RIO_Volatility（{f(o.loc[o.Acronym == 'RIO_Volatility', 't_stat'].iloc[0])}）——美股上是很硬的结果，建立在 13F 的季度全量持仓上。

## 2. 数据

### 2.1 三张表

%%T_DATA%%

服务器 `data/market.duckdb` 里没有机构持股表（只有十大股东 / 十大流通股东那类 F10 明细），所以这批的数据全部是新拉的。抓取按报告日逐日进行、每页 500 行、每个日期和东财自己的行数核对过；`exp28_dates_check.py` 在 12-29 又对了一遍（§2.6）。

### 2.2 机构类型：谁是"机构"

%%T_TYPES%%

- **分类型行数加起来等于汇总行**：面板内 {facts['type_rows_checked']:,} 个（股票, 报告日）上，六类 + "其他"的家数和持股比例之和与"机构汇总"行不一致的有 {ex['count_mismatch']} 个（比例差超过 0.01 个百分点的不一致 {ex['ratio_mismatch_over_0p01pp']} 个）。
- **"其他"是控股股东和名义持有人，不是 13F 式的机构。** 600519 在 2024-06-30：

%%T_EX1%%

%%T_EX1H%%

  "其他" {mt6[7]['count']} 家 {mt6[7]['pct']:.2f}% 正好是前十大股东里除基金和保险以外的 {n_other6} 个（{other6_txt}）。"保险" {mt6[5]['count']} 家 {mt6[5]['pct']:.2f}% 是{ins6_txt}。

- **"保险"混着集团控制权。** 000001 在 2024-06-30：

%%T_EX2%%

%%T_EX2H%%

  "保险" {mt1[5]['count']} 家 {mt1[5]['pct']:.2f}% 是{ins1_txt}；"其他" {mt1[7]['count']} 家 {mt1[7]['pct']:.2f}% 是{other1_txt}。

- 所以主口径取**基金 + QFII + 社保 + 券商 + 信托**五类；加保险的六类（`_6type`）和含"其他"的机构汇总（`_all`）都作为对照（§10）。这两只股票流通股本 ≈ 总股本，所以前十大股东的占流通股比例能直接对上分类型比例（上面四处加总与分类型比例相差都不到 0.01 个百分点）。

### 2.3 披露季节：一季报 / 三季报只有前十大重仓

%%T_RQ%%

- **基金只在半年报和年报披露全部持股**，一季报、三季报只披露前十大重仓。所以 03-31、09-30 的五类机构家数中位数只有 {facts['five_by_report_quarter']['Q3']['med_cnt']:.0f} 家，06-30、12-31 是 {facts['five_by_report_quarter']['Q6']['med_cnt']:.0f} 家；家数 ≤ 5 家的股票-报告日占比分别是 {facts['five_by_report_quarter']['Q3']['share_cnt_le5'] * 100:.0f}% 和 {facts['five_by_report_quarter']['Q6']['share_cnt_le5'] * 100:.0f}%。持股比例的均值差得不多（{f(facts['five_by_report_quarter']['Q3']['mean_rat'])}% 对 {f(facts['five_by_report_quarter']['Q6']['mean_rat'])}%），因为重仓股本来占大头。
- 相邻季度的秩相关不低（家数 {min(v['count'] for v in cqc.values()):.2f}–{max(v['count'] for v in cqc.values()):.2f}，比例 {min(v['ratio'] for v in cqc.values()):.2f}–{max(v['ratio'] for v in cqc.values()):.2f}），但比例的中位倍数在 Q1→Q2 是 {cqc['6']['median_ratio_b_over_a']:.2f}、Q2→Q3 是 {cqc['9']['median_ratio_b_over_a']:.2f}，说明季度之间的变化主要是披露口径的切换。**DelBreadth 因此用半年变化**（最新完整披露报告日 − 两个季度前），字面的季度变化作为对照。
- 2024 年四个报告日的五类家数中位数是 {" / ".join(f'{v:.0f}' for v in facts['five_median_count_2024'].values())}（机构汇总 {" / ".join(f'{v:.0f}' for v in facts['all_median_count_2024'].values())}）。
- 五类持股比例均值从 {five_first:.2f}%（{facts['hold_first']}）升到 {five_last:.2f}%（{facts['hold_last']}）。机构汇总在 {facts['hold_last']} 是 {all_last:.1f}%，比五类高 {all_last - five_last:.1f} 个百分点，多出来的就是控股股东和名义持有人（§2.2 的两只股票）。注意 {facts['hold_first']} 那一期只有 {first_stocks} 只股票、而且只有"机构汇总"和"基金"两类（没有 QFII / 社保 / 券商 / 信托 / 保险 / 其他），所以那一期五类和机构汇总的均值相同（{five_first:.2f}%），不能拿来和后面的机构汇总比。

### 2.4 公告日（PIT）

`em_orghold_sum.csv` 的 `NOTICE_DATE` 是这套数据里唯一的时间戳。面板内 {facts['hold_notice_rows']:,} 行里缺公告日的 {facts['hold_notice_missing']} 行（按缺失处理，不使用该报告日）；公告日晚于报告日 200 天以上的占 {facts['notice_lag_gt200_share'] * 100:.2f}%。各季度的中位滞后见 §2.3 的表（Q1 / Q3 不到一个月，Q4 三个半月）。回测里每个月末只用"报告日已满 {LAG_MONTHS} 个月、且公告日不晚于该月末"的最新一期。

### 2.5 持股比例的分母是总股本

`TOTALSHARES_RATIO` = 该类机构的持股数 ÷ 总股本。600519 在 {ex['date']}：机构汇总持股 {denom['600519']['held'] / 1e8:.2f} 亿股 ÷ 总股本 {denom['600519']['total'] / 1e8:.2f} 亿股 = {denom['600519']['pct']:.2f}%，反推的分母 {denom['600519']['implied']:,.0f} 股与 `data4/share_capital.csv` 当日的总股本 {denom['600519']['total']:,.0f} 股相差 {abs(denom['600519']['implied'] - denom['600519']['total']):.0f} 股；000001：{denom['000001']['held'] / 1e8:.1f} 亿股 ÷ {denom['000001']['total'] / 1e8:.1f} 亿股 = {denom['000001']['pct']:.2f}%，相差 {abs(denom['000001']['implied'] - denom['000001']['total']):.0f} 股（比例只保留 8 位小数造成的）。列名 `TOTAL_SHARES` 是持股数而不是总股本；`FREESHARES_RATIO`（÷ 流通股）在面板内 {free_over_100} 行超过 100%，和 `TOTALSHARES_RATIO` 相差超过 0.01 个百分点的行占 {free_diff_share * 100:.1f}%，没有用。13F 的分母是流通股，这是第一处口径差异。

### 2.6 文件与东财现表核对

- 文件里 {dc['report_dates']} 个报告日（{dc['first_date']} .. {dc['last_date']}）的机构汇总行数与东财现表逐日一致，差异 {dc['type00_mismatch_dates']} 天。
- 东财现表比文件多 {dc['pre2003']['rows_not_in_file']:,} 行机构汇总和同样多的基金行（其他类型一行不多），全部落在 {dc['pre2003']['first_date_in_live_table']} 到 2002-12-31 的 {dc['pre2003']['dates_with_rows']} 个季度末上（逐月查过，未核对上的 {dc['pre2003']['rows_unaccounted']} 行）。这些是抓取起点（2003-03-31）之前的数据，面板从 2006-01 开始，用不到。

### 2.7 融券余量

`em_margin_monthend.csv` 是每月倒数第二个交易日的融券余量（交易所收盘后才公布当天的数，所以取前一个交易日），面板内 {facts['margin_rows']:,} 行，{facts['margin_first']} 起。99 分位阈值在 {facts['si_threshold_zero_months']} 个月里是 0（2006-2012 没有数据），有数据的月份里主板股达到阈值的只数中位 {facts['si_top1_main_median']:.0f} 只（最少 {facts['si_top1_main_min']}、最多 {facts['si_top1_main_max']}）；放宽到 95 分位是 {facts['si_top5_main_median']:.0f} 只。（文件最后一个日期 {dc['margin_last']} 在面板最后一个月末 {facts['panel_last']} 之后，没有用到。）

## 3. 构造口径

- **RIO（残差机构持股）**：每个报告日，在市值高于全市场 20 分位的上市股票上，把 logit(五类机构持股比例) 对 ln(总市值) 和 ln(总市值)² 做最小二乘，取残差。没有机构持股记录的上市股票记 0，比例截到 [0.0001, 0.9999]。A 股 {rr['quarters']} 个季度（{rr['first']} .. {rr['last']}，每季中位 {rr['n_median']:.0f} 只）的平均系数是 {f(rr['b0'])} {sgn(rr['b1'])}·x {sgn(rr['b2'], 3)}·x²（t {f(rr['t_b0'], 1)} / {f(rr['t_b1'], 1)} / {f(rr['t_b2'], 1)}），平均 R² {f(rr['r2'], 3)}；美股原文是 −23.66 + 2.89·x − 0.09·x²。零持股股票占 {rr['zero_share'] * 100:.1f}%，平均持股比例 {rr['mean_inst'] * 100:.2f}%。
- **RIO_MB**：在市净率最高五分位（MB = 总市值 ÷（归母权益 − 其他权益工具），年报，报告日已满 {LAG_MONTHS} 个月且已公告；权益为负、或为 0 算出无穷大的记缺失）里，取滞后 {LAG_MONTHS} 个月的 RIO 五分位。分位都在"市值高于 20 分位"的股票里算。注意 SignalDoc 的 MB 是市值 ÷ 账面权益（market-to-book），和"账面市值比"（账面 ÷ 市值）正好相反：MB 最高五分位是成长股，不是价值股（原文："high market-to-book (growth) stocks"）。本文和 `exp28_osap_13f.py` 一律按 SignalDoc 的定义。
- **RIO_Turnover / RIO_Volatility / RIO_Disp**：同样的 RIO 五分位，条件分别是换手率（近 3 个月成交量 / 总股本的均值）最高五分位、波动率（近 12 个月后复权月收益的标准差，12 个月齐全）最高五分位、分析师分歧（EPS 预测标准差 / 总资产，近 3 个月均值）4–5 分位。
- **DelBreadth**：最新完整披露报告日的五类机构家数 − 两个季度前的家数（两期都已公告），十分位。
- **IO_ShortInterest**：融券余量 / 总股本 ≥ 全市场 99 分位的主板股里，五类机构持股比例（最新已公告报告日），三分位。
- **手工复算**（`exp28_osap_13f.py` 的 check）：600519 在 {hc['month']} 月末用 {hc['report_date']} 报告日的五类机构持股 {hc['rat']:.4f}%，logit = {f(hc['logit'], 4)}；当季回归系数 {f(hc['b0'])} {sgn(hc['b1'], 4)}·x {sgn(hc['b2'], 5)}·x²（x = ln 总市值 = {f(hc['x'], 4)}），拟合值 {f(hc['fitted'], 4)}，RIO = {f(hc['rio'], 4)}，落在 RIO 最高五分位，市净率也在最高五分位，RIO_MB = 5。

**和原文 / SignalDoc 的差异**：

1. **RIO 回归**。原文每个季度重估（Nagel §3.2："Regressions are run each quarter"），SignalDoc 写的是固定系数：RIO = logit(机构持股比例) + 23.6 − 2.89·x + 0.08·x²（原文式 (2) 的回归右端是 −23.66 + 2.89·x − 0.09·x²）。主口径按原文逐季重估；固定系数版作为对照 `RIO_MB_osapcoef`：多空 {ls('RIO_MB_osapcoef')}、IC {ics('RIO_MB_osapcoef')}，但它和 ln_float_mcap 的秩相关是 {f(corr_osap, 1)}（主口径 {f(corr_mb, 1)}）——美股系数在 A 股上没有起到"固定规模"的作用，这个对照实际上是个市值倾斜的信号。
2. **RIO_Turnover 的条件变量**。SignalDoc 的 Detailed Definition 写 "Volatility quintile == 5"，但原文 Table 2 Panel D 是换手率（TURN），Panel E 才是波动率（VOL）；SignalDoc 的 RIO_Volatility 定义里变量名还写成了 RIO_Disp（笔误）。主口径按原文。
3. **滞后**。原文在季度末用 t−2 季度的 RIO（两个季度），SignalDoc 写 "lag RIO by 6 months"，两者一致；主口径用 6 个月并要求已公告，0 / 3 / 12 个月滞后都测了（§9.5）。
4. **DelBreadth**。原文是共同基金持有家数占比的变化，方向是"家数减少预示未来收益更低、家数增加预示更高"（Chen–Hong–Stein 摘要："reductions in breadth should forecast lower returns"），Sign +1 与此一致；主口径是五类机构家数的半年变化（原因见 §2.3），季度变化、只用基金家数、用机构汇总家数三个对照都测了（§10）。
5. **小市值剔除**。原文剔除 NYSE / Amex 市值最低 20% 的股票；主口径剔除全市场市值最低 20%（池内保留 {facts['size_ok_pool_share'] * 100:.1f}%）。
6. **分母**。13F 的机构持股比例 ÷ 流通股，东财 ÷ 总股本（§2.5）。
7. **IO_ShortInterest**。原文是 NYSE 股票、融券余额前 1%；主口径是主板股（沪深主板，面板内占 {facts['main_board_share_of_panel'] * 100:.1f}%）、融券余量 / 总股本 ≥ 全市场 99 分位。

## 4. 生产池结果（all_ew，主切分）

%%T_MAIN%%

- **RIO_MB** 是 RIO 五分位 5 − 1（`KIND = quint`），其余按计数分位（DelBreadth 十分位、IO_ShortInterest 三分位）。RIO_Disp 在生产池里没有可评估月：两档都够 5 只的只有 {disp_ok} 个月（不满 12 个月），只有放宽到剔除最小 20% 市值（{int(disp_ex20.months)} 个月）和最大三分之一市值（{int(disp_large.months)} 个月）才有记录，都不显著（§6）。
- 覆盖（股票-月数 / 每月中位只数 / 首个有值月）：

%%T_COV%%

- 各档的平均下月收益（%，全样本）：

%%T_GRP5%%

%%T_GRP10%%

  RIO_MB 五档单调（{f(gmb.iloc[0] * 100)} → {f(gmb.iloc[-1] * 100)}）；DelBreadth 十分位不单调。

## 5. 分期间（all_ew，主切分）

%%T_PER%%

RIO_MB 的多空在 2013-2020 是 {ls('RIO_MB', period='2013-2020')}，2021-2023 {ls('RIO_MB', period='2021-2023')}，2024-2026 {ls('RIO_MB', period='2024-2026')}。只做多超额四期都是正的（{exs('RIO_MB', period='2006-2012')} / {exs('RIO_MB', period='2013-2020')} / {exs('RIO_MB', period='2021-2023')} / {exs('RIO_MB', period='2024-2026')}），但 2021 年后单期不显著。

## 6. 三个其他加权方式（全样本，主切分）

%%T_VAR%%

- **RIO_MB 没有大市值变体**：在流通市值前三分之一的股票里，样本中位 {leg['RIO_MB|large_ew']['median_selected']:.0f} 只、顶部档中位 {leg['RIO_MB|large_ew']['median_top']:.0f} 只、底部档中位 {leg['RIO_MB|large_ew']['median_bottom']:.0f} 只，{leg['RIO_MB|large_ew']['months_with_names']} 个月里只有 {leg['RIO_MB|large_ew']['months_both_legs_ok']} 个月两档都够 15 只。
- 市值加权 {ls('RIO_MB', variant='all_vw')} 弱于等权；剔除最小 20% 市值 {ls('RIO_MB', variant='ex20_ew')}，但只剩 {int(ex20.months)} 个月（主口径 {int(mb.months)} 个月），底部档中位 {int(ex20.n_bot_med)} 只，样本不同不能直接比。

## 7. rank IC 和与现有因子的相关（`exp28_diag.py`）

%%T_IC%%

%%T_ICP%%

%%T_CORR%%

RIO_MB 相关最高的是 {'、'.join(mb_top4.index)}（{mb_top4.min():.1f}–{mb_top4.max():.1f}，都是正的），和 ln_float_mcap 只有 {f(corr_mb, 1)}（RIO 本身就是对规模回归的残差）。IO_ShortInterest 和 ln_float_mcap 是 {f(io_mcap, 1)}。

## 8. 累计 BH

%%T_BH%%

累计家族里多空 q 最小的 10 个：

%%T_BHTOP%%

RIO_MB 的累计多空 q {f(gate['RIO_MB']['q_ls'], 5)}、IC q {f(gate['RIO_MB']['q_ic'], 5)}；多空 q 最小的是 {'、'.join(ties)} 四个（并列）。替换口径（把 MomSeason06YrPlus 原始版换成加工版，{n_rep} 个测试）下这 5 个信号的 q 略有变化（RIO_MB 多空 q {f(cr.loc['RIO_MB', 'bh_q_ls'], 5)}），是否过 0.05 的结论不变；OSAP-only 口径（去掉两个稳健性行）是 {n_add_osap} / {n_rep_osap} 个。

## 9. RIO_MB 的六项核查

### 9.1 是不是现有因子的换皮

27 个面板因子里 {n_fac_early} 个从 {fac_starts[0]} 起就有值，其余从 {' / '.join(fac_starts[1:])} 起（最晚的是 {'、'.join(sorted(k for k, v in fac_first.items() if v == fac_starts[-1]))}）；要求 27 个全部有限，所以这一节的样本是 {ctf.loc['cont5', 'first']} 起的 {int(ctf.loc['cont5', 'months'])} 个月（和主表的 {int(mb.months)} 个月不同；本节内的原始值和残差值在同一样本上可比）。

**五值信号版**（`exp28_incr.py`：对 RIO_MB 的 1–5 档取秩，再对因子的秩回归取残差）：

%%T_INC%%

**连续版**（`exp28_cont.py`：直接对连续的 RIO 取秩残差）：

%%T_CONT%%

- 五值信号版看起来完全归零（~all27 {f(inc_all.ls_mean)}，t {f(inc_all.ls_t)}），但这个检验对五值信号不公平：信号只有 5 个取值，同一档内股票的残差排序完全由控制因子决定，残差排序里混进了因子倾斜。
- 连续版：原始五分位 {f(raw5.ls_mean)}（t {f(raw5.ls_t)}），对 5 个最相关因子取残差后 {f(close5.ls_mean)}（t {f(close5.ls_t)}），对 27 个 {f(all27.ls_mean)}（t {f(all27.ls_t)}）；残差的 rank IC {f(all27.ic_mean)}（t {f(all27.ic_t)}）。也就是原始多空里约 {share_explained:.0f}% 能被现有因子解释，剩下的一截在 2017-04 起的样本上 t≈2，达不到闸门的 |t| > 3。
- 单因子残差里，{p2[0].split('~')[1]}（{f(probes.loc[p2[0], 'ls_mean'])}，t {f(probes.loc[p2[0], 'ls_t'])}）和 {p2[1].split('~')[1]}（{f(probes.loc[p2[1], 'ls_mean'])}，t {f(probes.loc[p2[1], 'ls_t'])}）解释得最多。

其余四个家族信号的残差（`exp28_incr.py`，同一样本）：

%%T_INC_OTHER%%

### 9.2 条件双排序和 Fama–MacBeth（`exp28_cont.py`）

按单个因子分三层，在每层里算 RIO 5 − 1 再对三层取平均（层内两档都至少 5 只，所以月份数随因子变化）：

%%T_DS%%

27 个因子里 {n_ds_25} 个 t ≥ 2.5；turn_vol_20 是 {f(one(ds, factor='turn_vol_20').ls_mean)}（t {f(one(ds, factor='turn_vol_20').ls_t)}）；ln_float_mcap 只有 {int(ds_mcap.months)} 个月（RIO 本身就是对规模回归的残差，按市值分层没有意义）。

Fama–MacBeth：下月收益对 rank(RIO) 和因子的秩做横截面回归，系数取时间序列平均（%/月，rank 从 0 到 1）：

%%T_FM%%

控制全部 27 个因子后斜率 {f(fm27.slope_mean)}（t {f(fm27.slope_t)}），不控制是 {f(fm0.slope_mean)}（t {f(fm0.slope_t)}）。

### 9.3 空头组里的零持股股票

%%T_ZERO%%

%%T_ZEROSAME%%

- 空头组里平均 {zb.loc['full', 'zero_bot'] * 100:.0f}% 是"五类机构一股都没持"的股票（多头组 0%）：2006-2012 年 {zb.loc['2006-2012', 'zero_bot'] * 100:.0f}%，2013-2020 {zb.loc['2013-2020', 'zero_bot'] * 100:.0f}%，2021-2023 {zb.loc['2021-2023', 'zero_bot'] * 100:.0f}%，2024-2026 {zb.loc['2024-2026', 'zero_bot'] * 100:.0f}%。完整披露的月份里是 {zf.zero_bot * 100:.0f}%，不完整披露的月份里是 {zp.zero_bot * 100:.0f}%——后者多数只是"没进任何基金的前十大"。
- 在剔除版能成立的同样 {int(zr.loc['full_sig_same', 'months'])} 个月上：原始 {f(one(CZS, period='full').raw)}（t {f(one(CZS, period='full').raw_t)}）→ 剔除后 {f(one(CZS, period='full')['drop'])}（t {f(one(CZS, period='full').drop_t)}），差 {f(one(CZS, period='full')['diff'])}（t {f(one(CZS, period='full').diff_t)}）不显著。
- 零持股股票本身跑输同组其余股票 {f(zr.loc['full_zero_minus_rest'].ls_mean)}（t {f(zr.loc['full_zero_minus_rest'].ls_t)}，{int(zr.loc['full_zero_minus_rest'].months)} 个月）。
- 只用完整披露报告日的口径（`RIO_MB_full`）剔除零持股后：{int(one(SEA, signal='RIO_MB_full', dropzero=True, kind='all', period='full').months)} 个月 {f(one(SEA, signal='RIO_MB_full', dropzero=True, kind='all', period='full').ls_mean)}（t {f(one(SEA, signal='RIO_MB_full', dropzero=True, kind='all', period='full').ls_t)}），原始 {int(row('RIO_MB_full').months)} 个月 {ls('RIO_MB_full')}。这时"零"是真的没有基金持股。

### 9.4 披露季节：完整披露的月份 vs 不完整披露的月份（`exp28_season.py`）

主口径的 {int(mb.months)} 个评估月里，{int(zf.months)} 个月用的是完整披露的报告日，{n_partial_all} 个月用的是不完整披露的。每个月末绝大多数股票用的是同一个报告日（完整披露月份最低 {share_full_min * 100:.1f}%、不完整披露月份最高 {share_part_max * 100:.1f}% 的股票用完整披露的报告日），所以拆分实际上按日历月：1、2、6、7、8、12 月用 06-30 / 12-31 的报告日，3、4、5、9、10、11 月用 09-30 / 03-31 的。另有 {len(unclassified)} 个月（{'、'.join(unclassified)}）用的是不完整披露的报告日，但拆成子集后底部档不足 15 只，只有"全部"口径能成立：

下表是全部有足够样本的 {n_cal} 个月（主口径评估了其中 {int(mb.months)} 个月，其余月份底部档不足 15 只）：

%%T_CAL%%

%%T_SKIP%%

%%T_SEA%%

%%T_SEAD%%

- 主口径：完整披露的 {int(zf.months)} 个月 {f(zf.ls_mean)}（t {f(zf.ls_t)}），不完整的 {int(zp.months)} 个月 {f(zp.ls_mean)}（t {f(zp.ls_t)}），差 {f(sd_mb['diff'])}（t {f(sd_mb.diff_t)}）不显著。
- `RIO_MB_full`（始终只用完整披露的报告日，不完整月份里改用早一个季度的 06-30 / 12-31）：同一组日历月仍是 {f(mbf_f.ls_mean)}（t {f(mbf_f.ls_t)}，{int(mbf_f.months)} 个月）对 {f(mbf_p.ls_mean)}（t {f(mbf_p.ls_t)}，{int(mbf_p.months)} 个月），差 {f(sd_mbf['diff'])}（t {f(sd_mbf.diff_t)}）。所以两半年份的差别不是披露是否完整造成的，而是跟着日历月走；我只做了这一层拆分，没有再去解释日历月的差别。
- 剔除零持股后，主口径在不完整披露月份里只剩 {int(one(SEA, signal='RIO_MB', dropzero=True, kind='partial', period='full').months)} 个月能成立（底部档多数不足 15 只），不完整披露月份的"零持股"和完整披露月份的不是一回事。

### 9.5 机构口径、滞后长度、固定系数

%%T_DEF%%

%%T_DEFPER%%

- 五类 {ls('RIO_MB')}、六类 {ls('RIO_MB_6type')}、只用完整披露 {ls('RIO_MB_full')} 都稳；机构汇总 {ls('RIO_MB_all')} 归零。
- 滞后 0 / 3 / 6 / 12 个月：{ls('RIO_MB_nolag')} / {ls('RIO_MB_lag3')} / {ls('RIO_MB')} / {ls('RIO_MB_lag12')}，越新越强，没有"陈旧信号"的迹象。

### 9.6 成本、持有期、陈旧账面

项目费率（佣金万 {COMMISSION * 10000:.1f}、滑点 {SLIPPAGE * 10000:.0f}bp、印花税卖出方、过户费双向），往返 {cost_lo:.3f}%–{cost_hi:.3f}%；净多空按两条腿各自的月换手扣。这两节不要求流通市值、每档最少 5 只，样本比主表大（RIO_MB {int(h1.months)} 个月对 {int(mb.months)} 个月），所以 1 个月的数字和主表略有出入：

%%T_COST%%

持有期（重叠的月度组合、复利，NW t 用 h 阶滞后）：

%%T_HOLD%%

RIO_MB 持有 3 个月 {f(hold_mb3.ls_mean)}%/期（t {f(hold_mb3.ls_t)}），1 个月是 {f(h1.ls_mean)}（t {f(h1.ls_t)}）；DelBreadth 的 3 个月持有期救不回来（{f(hold_db3.ls_mean)}，t {f(hold_db3.ls_t)}）。

FY2005–FY2009 的年报公告日普遍晚一年（第十组报告 §"新发现的数据问题"），所以剔除 2011-03 之前的月份重算：

%%T_STALE%%

RIO_MB 2011-2026 {f(stale_mb.ls_mean)}（t {f(stale_mb.ls_t)}）、IC {f(stale_mb.ic_mean)}（t {f(stale_mb.ic_t)}），结论不变。

## 10. 对照信号（不计入 BH）

%%T_CHECK%%

%%T_CHECKPER%%

- **DelBreadth 的四个口径**（半年变化 {ls('DelBreadth')}、字面季度变化 {ls('DelBreadth_q')}、基金家数 {ls('DelBreadth_fund')}、机构汇总家数 {ls('DelBreadth_all')}）都不显著。字面季度变化在 2024-2026 是 {ls('DelBreadth_q', period='2024-2026')}。
- **RIO_Volatility / RIO_Turnover** 换成六类、机构汇总、只用完整披露、不滞后，结论不变（机构汇总归零）。
- **RIO_only**（不挑条件变量，全池 RIO 五分位，池中位 {int(row('RIO_only').n_med)} 只）：{ls('RIO_only')}；**IO_level**（五类机构持股比例水平）：{ls('IO_level')}。两者都远弱于 RIO_MB（池中位 {int(mb.n_med)} 只）——"高市净率 + 高 RIO"的组合才有 {ls('RIO_MB')}。
- **IO_ShortInterest**：池内 {ls('IO_ShortInterest')}、全部上市 A 股 {ls('IO_ShortInterest', 'listed')}，方向和 OSAP 相反；放宽到 95 分位（池内中位 {int(row('IO_ShortInterest_p95').n_med)} 只）多空 {ls('IO_ShortInterest_p95')} 不显著，IC {ics('IO_ShortInterest_p95')} 也没过 3。

全部上市 A 股口径（只有这两个信号在池外有区别）：

%%T_LISTED%%

## 11. 每个信号一句话

- **Activism1 / Activism2**：做不了，需要 IRRC 治理指数和双重股权标记。
- **DelBreadth**：{ls('DelBreadth')}，不成立；季度变化、基金口径、3 个月持有期都不行。
- **RIO_MB**：{ls('RIO_MB')}，字面过闸门、扣成本后仍显著；约 {share_explained:.0f}% 的多空能被现有因子解释，2021 年后弱，大市值变体做不了，机构口径依赖强。**12-29 决定：只记录，不进候选名单。**
- **RIO_Turnover**：{ls('RIO_Turnover')}，不成立。
- **RIO_Volatility**：{ls('RIO_Volatility')}，只有 IC 过线，残差归零，只记录。
- **RIO_Disp**：没有可评估月（数据 2024-01 起），不计入 BH。
- **IO_ShortInterest**：{ls('IO_ShortInterest')}，方向相反、样本薄，只记录。

## 12. 局限

- **代理数据**。东财"机构持股"和 13F 是两套披露制度：13F 每季全量、45 天内披露；A 股一季报 / 三季报只有前十大重仓，基金全量持股只在半年报 / 年报。§9.4 的拆分显示两半年份的多空都为正、差别不显著，但主口径的 {int(mb.months)} 个月里有 {n_partial_all} 个月用的是不完整披露。
- **"机构"是定义出来的**。五类 / 六类 / 机构汇总三种口径给出三种结果（{ls('RIO_MB')} / {ls('RIO_MB_6type')} / {ls('RIO_MB_all')}）；本文选了最接近 13F 的一种，没有独立证据说它"对"。
- **分母是总股本**而不是流通股（§2.5），对有大量限售股的公司会高估机构持股比例。
- **大市值变体做不了**（§6），所以不知道这个信号在大盘股上是否成立。
- **2021 年后弱**。2021-2023 多空 {ls('RIO_MB', period='2021-2023')}，2024-2026 {ls('RIO_MB', period='2024-2026')}，单期都不过闸门。
- **IO_ShortInterest** 的融券数据 2013-01 起，{facts['si_threshold_zero_months']} 个月阈值为 0；生产池中位只有 {int(row('IO_ShortInterest').n_med)} 只。
- **RIO_Disp** 需要有历史的分析师预测数据（第十三组报告已记：先不买）。
- **OSAP 源码仍然下载不到**，定义全部来自 SignalDoc 文字和两篇原文（`scratch/fc13f/paper/` 里的 `shortbtm.pdf`、`breadth-jfe.pdf`）。
- 本批没有做加工版（生产口径：MAD 去极值 → 行业 + 市值中性化 → z 分数）；RIO_MB 只记录，没有做。

## 13. 文件与下一步

- 脚本：`research/factor_check/fetch_em_orghold.py`、`exp28_osap_13f.py`、`exp28_diag.py`、`exp28_bh_combined.py`、`exp28_incr.py`、`exp28_cont.py`、`exp28_checks.py`、`exp28_season.py`、`exp28_examples.py`、`exp28_dates_check.py`、`exp28_report.py`
- 输出（不入 git）：`data/exp28_*`、`data5/em_orghold_type.csv`、`data5/em_orghold_sum.csv`、`data5/em_margin_monthend.csv`

**没做的 / 下一步**：

- RIO_MB 你 12-29 已定：只记录、不进 ADR-009 候选名单（候选名单仍是 RD #3、RevenueSurprise #4）。没有做加工版重测，也没有补大市值口径。
- 按 SignalDoc 2026.10 的 {n_pred} 个 predictor 和各批结果文件里出现过的名字统计：出现过 {n_tested} 个（其中有些是"做不了"或没有可评估月，见各组报告），剩 {n_pred - n_tested} 个——会计 {untested_by_cat['Accounting']}（第十三组报告估计其中我们数据能做的约 30 个）、分析师 {untested_by_cat['Analyst']}（第十三组已逐个核对：8 个缺数据、1 个退化、2 个构造了但没有可评估月）、Other {untested_by_cat['Other']}、价格 {untested_by_cat['Price']}、交易 {untested_by_cat['Trading']}；另外 Options {untested_by_cat['Options']}、13F {untested_by_cat['13F']}（Activism1 / Activism2）、Event {untested_by_cat['Event']}（Spinoff）做不了。交易类剩下的 3 个里，ShortInterest（融券余量 / 总股本）现在有数据源了（本批拉的 `em_margin_monthend.csv`，2013-01 起）；BidAskSpread 要日高低价，ProbInformedTrading 要从已存档的网站下载参数估计。其中 6 个（ShortInterest、betaVIX、FirmAge、Herf、HerfAsset、HerfBE）已在第十七组测过（`docs/research/factor-check17-2026-12.md`，exp29）：0 个候选，累计家族 116 / 113，现在剩 91 个。下一批做哪簇，等你定。
- 第十四、十五、十六组（exp26 / exp27 / exp28）已提交并推送（`56055d4`，12-29）。
"""
    placeholders = [("%%T_SIG%%", T_SIG), ("%%T_DATA%%", T_DATA), ("%%T_TYPES%%", T_TYPES), ("%%T_EX1%%", T_EX1),
                    ("%%T_EX1H%%", T_EX1H), ("%%T_EX2%%", T_EX2), ("%%T_EX2H%%", T_EX2H), ("%%T_RQ%%", T_RQ),
                    ("%%T_MAIN%%", T_MAIN), ("%%T_COV%%", T_COV), ("%%T_PER%%", T_PER), ("%%T_VAR%%", T_VAR),
                    ("%%T_GRP5%%", T_GRP5), ("%%T_GRP10%%", T_GRP10), ("%%T_IC%%", T_IC), ("%%T_ICP%%", T_ICP),
                    ("%%T_CORR%%", T_CORR), ("%%T_BH%%", T_BH), ("%%T_BHTOP%%", T_BHTOP), ("%%T_INC%%", T_INC),
                    ("%%T_INC_OTHER%%", T_INC_OTHER), ("%%T_CONT%%", T_CONT), ("%%T_DS%%", T_DS), ("%%T_FM%%", T_FM),
                    ("%%T_ZERO%%", T_ZERO), ("%%T_ZEROSAME%%", T_ZEROSAME), ("%%T_SEA%%", T_SEA),
                    ("%%T_SEAD%%", T_SEAD), ("%%T_CAL%%", T_CAL), ("%%T_SKIP%%", T_SKIP), ("%%T_DEF%%", T_DEF), ("%%T_DEFPER%%", T_DEFPER),
                    ("%%T_COST%%", T_COST), ("%%T_HOLD%%", T_HOLD), ("%%T_STALE%%", T_STALE),
                    ("%%T_CHECK%%", T_CHECK), ("%%T_CHECKPER%%", T_CHECKPER), ("%%T_LISTED%%", T_LISTED)]
    for key, val in placeholders:
        assert text.count(key) == 1, f"{key} appears {text.count(key)} times"
        text = text.replace(key, val)
    check(text, "factor-check16")
    DOC.write_text(text, encoding="utf-8")
    print("wrote", DOC, f"({len(text.encode('utf-8')) / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
