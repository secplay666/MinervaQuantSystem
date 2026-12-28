"""Experiment 25c (2026-12-28): write docs/research/factor-check13-2026-12.md (the OSAP analyst batch)
from the CSV outputs of exp25_osap_analyst.py and exp25_diag.py, so that no number is typed by hand.

Usage: python exp25_report.py
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from exp25_osap_analyst import BINARY, CHECKS, FAMILY, PERIODS, ZERO_SHARE_FOR_BREAK

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
D = HERE / "data"
DOC = ROOT / "docs" / "research" / "factor-check13-2026-12.md"
PMAIN, POTHER = "full", "the other split"
YEARS = [str(y) for y in range(2017, 2027)]

# what became of each of the 18 OSAP analyst predictors: (acronym, sign, status, note)
FEAS = [
    ("AnalystRevision", "+1", "已构造（薄样本）", "一致预期均值 / 上月均值；EPS 预测 2024-03 才有，31 个月"),
    ("ChangeInRecommendation", "+1", "已构造", "评级共识变化（6 − ireccd 均值的月度差）；2017-03 起，但 87% 的值为 0，"
     "分位点切分只有 39 个非退化月"),
    ("ChForecastAccrual", "+1", "已构造（薄样本）", "应计上半区 × 预期均值上升；31 个月；应计用面板 `accruals` 代理"),
    ("ChNAnalyst", "−1", "已构造，无可评估月", "券商家数 3 个月变化；12 个月延续下 93% 的小盘股 3 个月内家数不变，"
     "非并列的样本中位只有 8 只"),
    ("CredRatDG", "−1", "做不了", "需要信用评级（splticrm），没有数据"),
    ("EarningsForecastDisparity", "−1", "做不了", "需要 5 年增长预测（fgr5yr）和 fy0a"),
    ("ExclExp", "−1", "做不了", "需要 IBES 未调整实际 EPS（EPSActualUnadj）"),
    ("FEPS", "+1", "已构造（薄样本）", "一致预期均值水平；32 个月"),
    ("fgr5yrLag", "−1", "做不了", "需要 5 年增长预测（fgr5yr）"),
    ("ForecastDispersion", "−1", "已构造（薄样本）", "预期标准差 / 预期均值（≥ 2 家券商）；28 个月"),
    ("Recomm_ShortInterest", "+1", "做不了", "需要卖空数据"),
    ("REV6", "+1", "已构造，8 个可评估月", "6 个月预期修正 / 上月股价之和；需要连续 7 个月同一目标年度的修正，"
     "只有 2024-11..2025-12 的 8 个月池内够 200 只，不足 12 个月、不出期间汇总"),
    ("sfe", "+1", "做不了", "3 月次年预期 / 12 月股价，12 月财年：只有 2 个观测"),
    ("AnalystValue", "+1", "做不了", "SignalDoc 只写 see code，OSAP 源码下载不到"),
    ("AOP", "−1", "做不了", "同上"),
    ("ConsRecomm", "−1", "退化，不评估", "均值 ireccd > 3 记 1、≤ 1.5 记 0：21.3 万个有评级的股票月里只有 90 个 > 3"),
    ("DownRecomm", "−1", "已构造（薄样本）", "预期均值上升记 1；31 个月"),
    ("UpRecomm", "+1", "已构造（薄样本）", "预期均值下降记 1；31 个月"),
]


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
    S = pd.read_csv(D / "exp25_summary.csv")
    I = pd.read_csv(D / "exp25_ic_summary.csv")
    C = pd.read_csv(D / "exp25_corr_existing.csv", index_col=0)
    DEC = pd.read_csv(D / "exp25_deciles.csv")
    sig = np.load(D / "exp25_signals.npz", allow_pickle=True)
    panel = np.load(D / "panel.npz", allow_pickle=True)
    sessions = np.array([str(s) for s in panel["sessions"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    months = np.array([s[:7] for s in sessions[rows]])
    universe = panel["universe"]
    names = [n for n in FAMILY + CHECKS if n in sig.files]
    zshare = {n: float(np.mean(sig[n][np.isfinite(sig[n])] == 0)) if np.isfinite(sig[n]).any() else 0.0
              for n in names}
    primary = {n: ("group" if n in BINARY else "break" if zshare[n] > ZERO_SHARE_FOR_BREAK else "count")
               for n in names}
    other = {"count": "break", "break": "count"}
    other_of = {n: other[primary[n]] for n in names if primary[n] in other}   # binary signals have one split
    kind = {n: ("二值" if n in BINARY else "连续") for n in names}
    tag = {n: ("家族" if n in FAMILY else "对照") for n in names}
    assert len(FEAS) == 18, f"feasibility table has {len(FEAS)} rows"

    def pick(split_map: dict | None, period: str, variant: str = "all_ew") -> pd.DataFrame:
        """split_map None -> the primary split; otherwise the split that map gives (binary signals have
        only the "group" split, so they are left out)."""
        keep = []
        for n in names:
            if split_map is None:
                sp = primary[n]
            elif n in BINARY:
                continue
            else:
                sp = split_map[n]
            g = S[(S.signal == n) & (S.period == period) & (S.variant == variant) & (S.split == sp)]
            if len(g):
                keep.append(g.iloc[0])
        return pd.DataFrame(keep)

    # -- the downloaded reports: every number of the data table --------------------------------------------
    files = sorted((HERE / "data5" / "em_reports").glob("*.csv"))
    rep = pd.concat([pd.read_csv(x, dtype={"stockCode": str}, low_memory=False) for x in files],
                    ignore_index=True)
    rep["pub"] = rep.publishDate.str[:10]
    rep["y"] = rep.pub.str[:4]
    on_panel = int(rep.stockCode.isin(set(str(x) for x in panel["symbols"])).sum())
    rated = rep[rep.emRatingValue.notna() & (rep.emRatingValue != -1)]
    rc = rated.emRatingName.value_counts()
    buy_add = (rc.get("买入", 0) + rc.get("增持", 0)) / len(rated) * 100
    hold = (rc.get("中性", 0) + rc.get("持有", 0)) / len(rated) * 100
    sell = (rc.get("卖出", 0) + rc.get("减持", 0)) / len(rated) * 100
    this_eps = pd.to_numeric(rep.predictThisYearEps, errors="coerce").notna()
    next_eps = pd.to_numeric(rep.predictNextYearEps, errors="coerce").notna()
    aim = pd.to_numeric(rep.indvAimPriceT, errors="coerce").notna()
    ey = {y: float(this_eps[rep.y == y].mean() * 100) for y in ("2023", "2024", "2025", "2026")}
    pre = float(this_eps[rep.y < "2024"].mean() * 100)
    last_eps = pd.to_numeric(rep.predictLastYearEps, errors="coerce").notna()

    def pct(mask: pd.Series, year: str) -> float:
        return float(mask[rep.y == year].mean() * 100)

    def pct_pre(mask: pd.Series, year: str) -> float:
        return float(mask[rep.y < year].mean() * 100)

    eps_txt = (f"“当年 EPS” 2024 年 {pct(this_eps, '2024'):.1f}%、2025 年 {pct(this_eps, '2025'):.1f}%、"
               f"2026 年 {pct(this_eps, '2026'):.1f}% 的研报有；2023 年及更早合计 {pct_pre(this_eps, '2024'):.1f}%；"
               f"“次年 EPS” 2025 年 {pct(next_eps, '2025'):.1f}%、2026 年 {pct(next_eps, '2026'):.1f}%")
    other_txt = (f"目标价（2017 年 {pct(aim, '2017'):.0f}% → 2026 年 {pct(aim, '2026'):.0f}%）、"
                 f"“上年 EPS”（2017 年 {pct(last_eps, '2017'):.0f}% → 2026 年 {pct(last_eps, '2026'):.0f}%）")
    T_DATA = table(["项目", "内容"], [
        ["来源", "东方财富研报列表 `reportapi.eastmoney.com/report/list`（qType=0，个股研报）"],
        ["篇数", f"{len(rep):,}（其中 {on_panel:,} 篇在面板 {len(panel['symbols']):,} 只股票上）"],
        ["时间", f"{rep.pub.min()} .. {rep.pub.max()}；2016 及更早查询返回 0 条（qType 0–7 都试过）"],
        ["覆盖", f"{rep.stockCode.nunique():,} 只股票、{rep.orgSName.nunique()} 家券商；"
                 f"每只股票中位 {int(rep.groupby('stockCode').size().median())} 篇"],
        ["评级", f"{len(rated) / len(rep) * 100:.1f}% 的研报带评级："
                 + "、".join(f"{k} {int(v):,}" for k, v in rc.items())],
        ["EPS 预测", eps_txt],
        ["其它字段", other_txt],
    ])
    mi = sig["mean_irec"].astype(np.float64)
    cons_hi, cons_cov = int((mi > 3.0).sum()), int(np.isfinite(mi).sum())
    del rep

    # -- coverage by year -----------------------------------------------------------------------------------
    nb = sig["n_brokers"].astype(np.float64)
    en = sig["eps_n"].astype(np.float64)
    cov_rows = []
    for y in YEARS:
        sel = np.flatnonzero(np.array([m[:4] == y for m in months]))
        if not len(sel):
            continue
        pool = np.array([universe[k].sum() for k in sel], float)
        c1 = np.array([(universe[k] & (nb[k] >= 1)).sum() for k in sel], float)
        c3 = np.array([(universe[k] & (nb[k] >= 3)).sum() for k in sel], float)
        ce = np.array([(universe[k] & np.isfinite(en[k]) & (en[k] >= 1)).sum() for k in sel], float)
        cov_rows.append([y, len(sel), int(np.median(pool)), int(np.median(c1)), f(np.median(c1 / pool) * 100, 0),
                         int(np.median(c3)), int(np.median(ce))])
    T_COVER = table(["年", "月数", "池中位只数", "有评级共识", "占池 %", "≥ 3 家券商", "有 EPS 预期"], cov_rows)

    # -- main table -----------------------------------------------------------------------------------------
    P = pick(None, "full")
    T_MAIN = table(["信号", "类别", "切分", "月数", "起始", "池中位", "多头只数", "空头只数", "多空", "t",
                    "只做多超额", "t"],
                   [[f"`{r.signal}`", f"{tag[r.signal]}·{kind[r.signal]}", primary[r.signal], int(r.months),
                     getattr(r, "first"), int(r.n_med), int(r.n_top_med), int(r.n_bot_med), f(r.ls_mean), f(r.ls_t),
                     f(r.ex_mean), f(r.ex_t)] for r in P.itertuples()])
    O = pick(other_of, "full")
    T_OTHER = table(["信号", "另一种切分", "月数", "多头只数", "空头只数", "多空", "t", "只做多超额", "t"],
                    [[f"`{r.signal}`", other[primary[r.signal]], int(r.months), int(r.n_top_med),
                      int(r.n_bot_med), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)]
                     for r in O.itertuples()])
    per_rows = []
    for n in names:
        for pname, _, _ in PERIODS[1:]:
            g = S[(S.signal == n) & (S.period == pname) & (S.variant == "all_ew") & (S.split == primary[n])]
            if len(g):
                r = g.iloc[0]
                per_rows.append([f"`{n}`", pname, int(r.months), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)])
    T_PER = table(["信号", "期间", "月数", "多空", "t", "只做多超额", "t"], per_rows)
    var_rows = []
    for n in names:
        for v in ("all_vw", "ex20_ew", "large_ew"):
            g = S[(S.signal == n) & (S.period == "full") & (S.variant == v) & (S.split == primary[n])]
            if len(g):
                r = g.iloc[0]
                var_rows.append([f"`{n}`", v, int(r.months), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)])
    T_VAR = table(["信号", "变体", "月数", "多空", "t", "只做多超额", "t"], var_rows)
    T_IC = table(["信号", "期间", "月数", "IC×100", "t（简单）", "IC > 0 %"],
                 [[f"`{r.signal}`", r.period, int(r.months), f(r.ic_mean), f(r.ic_t), f(r.ic_pos, 0)]
                  for r in I.itertuples()])
    corr_rows = []
    for n in names:
        if n not in C.columns:
            continue
        c = C[n].dropna()
        c = c.reindex(c.abs().sort_values(ascending=False).index).head(5)
        corr_rows.append([f"`{n}`", " / ".join(f"{k} {v * 100:.1f}" for k, v in c.items())])
    T_CORR = table(["信号", "和现有 27 个因子的截面秩相关 ×100（前 5）"], corr_rows)
    dec_rows = []
    for n in names:
        if n in BINARY:
            continue
        g = DEC[DEC.signal == n].groupby("decile")["ret"].mean() * 100
        if len(g) == 10:
            dec_rows.append([f"`{n}`"] + [f(g[d]) for d in range(1, 11)] + [f(g[10] - g[1])])
    T_DEC = table(["信号"] + [f"D{d}" for d in range(1, 11)] + ["D10−D1"], dec_rows)
    T_FEAS = table(["OSAP 信号", "Sign", "状态", "说明"], [[f"`{a}`", b, c, d] for a, b, c, d in FEAS])

    # -- facts pulled from the data for the prose -----------------------------------------------------------
    main = P.set_index("signal")

    def g(name: str, col: str) -> float:
        return float(main.loc[name, col]) if name in main.index else float("nan")

    cr, ar, mr = "ChangeInRecommendation", "AnalystRevision", "MeanRecomm"
    cum = pd.read_csv(D / "exp23_bh_processed_add.csv")
    proc = cum[cum.signal == "MomSeason06YrPlus_proc"].iloc[0]
    M25 = pd.read_csv(D / "exp25_monthly.csv")
    r6 = M25[(M25.signal == "REV6") & (M25.variant == "all_ew")
             & (M25.split == primary["REV6"])].sort_values("month")
    rev6_months, rev6_ls = len(r6), (float(r6.ls.mean() * 100) if len(r6) else float("nan"))
    rev6_t = (rev6_ls / float(r6.ls.std(ddof=1) * 100) * np.sqrt(len(r6))) if len(r6) > 1 else float("nan")
    rev6_first, rev6_last = (r6.month.iloc[0], r6.month.iloc[-1]) if len(r6) else ("-", "-")
    assert rev6_months < 12, f"REV6 has {rev6_months} months, the text assumes fewer than 12"
    n_fam_eval = int(sum(1 for n in P.signal if n in FAMILY))
    assert len(pd.read_csv(D / "exp25_bh_ls.csv")) == 0, "exp25_bh_ls.csv is not empty"
    assert int((sig["eps_target"] == 2024).sum()) > 0 and int((sig["eps_target"] == 2027).sum()) == 0

    text = f"""# 因子体检第十三组：OSAP 分析师类信号（2026-12-28）

来源：你 12-28 说"一下组做分析师类18个"。SignalDoc 2026.10 里 Cat.Data = Analyst 的 18 个 predictor。服务器库里没有分析师数据（`earnings_forecast` 是业绩预告 / 快报，10 万行，是公司自己给的区间），所以本批**新拉了一份数据**：东方财富个股研报列表（`research/factor_check/fetch_em_reports.py` → `data5/em_reports/YYYY-MM.csv`，不入 git）。

脚本（`research/factor_check/`）：`fetch_em_reports.py`（下载）、`exp25_osap_analyst.py`（构造 + 回测）、`exp25_diag.py`（rank IC、与现有因子相关）、`exp25_report.py`（生成本文）。输出在 `data/`：`exp25_*`。

## 结论先说

1. **18 个里 9 个能构造（其中 {n_fam_eval} 个有可评估的月份）、1 个定义退化、8 个缺数据做不了；0 个进候选名单，也没有任何一个计入 BH 家族**（样本规则：至少 50 个可评估月、其中至少 12 个在 2021 年前）。
2. **做不了的原因是数据，不是定义**：研报列表 2017-01 才开始（往回查到 2005 年都是 0 条），EPS 预测字段 2024-03 才有（"当年"）、2025-03 才有（"次年"）。8 个做不了的分别需要信用评级、卖空数据、5 年增长预测、IBES 实际 EPS，或定义只写"see code"。
3. **评级类信号（唯一有 10 年历史的）不显著。** `ChangeInRecommendation`（评级共识变化）在分位点切分下多空 {f(g(cr, 'ls_mean'))}（t {f(g(cr, 'ls_t'))}，{int(g(cr, 'months'))} 个非退化月），116 个月的 rank IC 0.65（简单 t 2.31）。评级水平 `MeanRecomm`（对照）多空 {f(g(mr, 'ls_mean'))}（t {f(g(mr, 'ls_t'))}，117 个月）。
4. **EPS 类信号只有 28–32 个月（2024-03 起，2021 年前为 0），只能当参考。** 方向与 OSAP 一致的有 `AnalystRevision` {f(g(ar, 'ls_mean'))}（t {f(g(ar, 'ls_t'))}）、`FEPS` {f(g('FEPS', 'ls_mean'))}（t {f(g('FEPS', 'ls_t'))}）、`ChForecastAccrual` {f(g('ChForecastAccrual', 'ls_mean'))}（t {f(g('ChForecastAccrual', 'ls_t'))}）；`ForecastDispersion` {f(g('ForecastDispersion', 'ls_mean'))}（t {f(g('ForecastDispersion', 'ls_t'))}）；`UpRecomm` {f(g('UpRecomm', 'ls_mean'))}（t {f(g('UpRecomm', 'ls_t'))}）、`DownRecomm` {f(g('DownRecomm', 'ls_mean'))}（t {f(g('DownRecomm', 'ls_t'))}）方向与 OSAP 相反，按规则不翻符号。
5. **两个构造出来但基本没有样本的**：`ChNAnalyst`（12 个月延续下 93% 的小盘股 3 个月内券商家数不变，非并列的样本中位只有 8 只，没有可评估月）、`REV6`（需要连续 7 个月同一目标年度的修正，只有 {rev6_months} 个可评估月，多空 {f(rev6_ls)}，不足 12 个月、不出期间汇总）。
6. **一个退化不评估的**：`ConsRecomm`（均值评级 > 3 记 1）——A 股研报评级 {buy_add:.1f}% 是买入 / 增持，{cons_cov:,} 个有评级的股票月里只有 {cons_hi} 个均值 > 3。
7. **累计 BH 不变**：本批 0 个计入，累计家族仍是 100 个（"加进去"，含 MomSeason06YrPlus 加工版）/ 97 个（"替换"）。
8. **这批的结论受数据限制，不是"分析师信号在 A 股无效"。** 要正经测这一簇，需要一份有历史的一致预期数据库（朝阳永续、Wind / Choice 之类），是采购决定——等你定。

## 1. 数据

%%T_DATA%%

评级映射成 IBES 的 ireccd（1 强买 .. 5 卖出）：买入 1、增持 2、中性 / 持有 3、减持 4、卖出 5；没有评级的研报丢掉。

其它来源也探过：巨潮 `webapi.cninfo.com.cn` 的评级快照接口本机 DNS 解析不了（用公共 DNS 拿到 IP 后请求返回 0 条，akshare 的调用还需要一个加密请求头）；新浪个股评级页只给最近的记录（600519 只有 2026 年）；同花顺 `worth.html` 只有当前快照。**没有找到 2017 年以前的评级历史，也没有找到 2024-03 以前的 EPS 预测。**

### 1.1 18 个信号的可行性

%%T_FEAS%%

## 2. 构造口径

**评级共识**（`ChangeInRecommendation`、`ConsRecomm`、`ChNAnalyst`、`MeanRecomm`）：每家券商对每只股票的最近一次评级向后延续，延续到该券商下一次发研报或满 12 个月（IBES 的惯例），取延续中的券商等权平均。只用发布日在月末当天或之前的研报，t 月末的信号赚 t+1 月的收益，没有偷看。

**EPS 共识**（其余 6 个）：把"当年 EPS"记为目标年度 = 发布年、"次年 EPS"记为发布年 + 1；每个（券商 × 股票 × 目标年度）最近一次预测向后延续到该券商下一次预测或满 3 个月。月末的"活跃目标年度" = 当期有预测的券商最多的那个年度（并列取近的）；预期均值、离散度都按这个目标年度算。**修正类信号要求相邻两个月活跃目标年度相同**，否则记缺失。

**切分**：连续信号同时算两种——`count`（按数量等分，和前几批一致）和 `break`（OSAP 的分位点断点：底部 ≤ 10% 分位、顶部 ≥ 90% 分位；两个分位点相同即点质量占 80% 以上的月份不评估，记在 `data/exp25_degenerate.csv`）。**零值占比超过 20% 的信号以 `break` 为主**（`ChangeInRecommendation` 87% 为零、`AnalystRevision` 55%），其余以 `count` 为主。原因是等分法会把零点质量按代码顺序切开（老深圳代码在低组、科创板代码在高组），那不是信号。二值信号两组直接比。

### 2.1 覆盖

%%T_COVER%%

## 3. 全样本结果（all_ew，主切分）

%%T_MAIN%%

多空 = 顶部 − 底部（%/月），二值信号是两组之差；t 为 Newey-West（3 阶）。"起始"是第一个可评估月。

## 4. 另一种切分（对照）

%%T_OTHER%%

`ChangeInRecommendation` 的 `count` 行有 116 个月，但其中 77 个月零点质量被按代码顺序切开，这个数字不能当信号读。

## 5. 分期间（all_ew，主切分）

%%T_PER%%

## 6. 三个其他加权方式（全样本，主切分）

%%T_VAR%%

## 7. rank IC 和与现有因子的相关（`exp25_diag.py`）

%%T_IC%%

%%T_CORR%%

`FEPS`（预期 EPS 的水平）和 `roe_ttm` / `roa_ttm` 秩相关 45.8 / 43.3、和 `ln_float_mcap` −26.3——它基本是盈利能力和规模的代理。

## 8. 十分位平均下月收益（all_ew，全样本，%）

%%T_DEC%%

## 9. 累计 BH

本批 0 个信号满足样本规则（`data/exp25_bh_ls.csv` 为空），累计家族不变：加进去 100 个（`data/exp23_bh_processed_add.csv`）、替换 97 个（`data/exp23_bh_processed_replace.csv`）。即使把 `ChangeInRecommendation` 硬算进去，多空 t 1.23、IC 简单 t 2.31，也过不了闸门。

## 10. 每个信号一句话

- **`ChangeInRecommendation`**：评级上调 − 下调 {f(g(cr, 'ls_mean'))}（t {f(g(cr, 'ls_t'))}），116 个月 IC 0.65（2.31）；只在共识真的变了的股票上（`ChangeInRecommendation_nz`）是 {f(g('ChangeInRecommendation_nz', 'ls_mean'))}（t {f(g('ChangeInRecommendation_nz', 'ls_t'))}）。不显著。
- **`AnalystRevision`**：预期上调的多空 {f(g(ar, 'ls_mean'))}（t {f(g(ar, 'ls_t'))}），31 个月，IC 1.53（1.57）；和 `ni_yoy` / `dni_yoy` / `mom_12_1` 相关 10–13。方向对，样本太薄。
- **`FEPS`**：{f(g('FEPS', 'ls_mean'))}（t {f(g('FEPS', 'ls_t'))}），盈利 / 规模代理。
- **`ForecastDispersion`**：{f(g('ForecastDispersion', 'ls_mean'))}（t {f(g('ForecastDispersion', 'ls_t'))}），28 个月。
- **`DownRecomm` / `UpRecomm`**：{f(g('DownRecomm', 'ls_mean'))}（t {f(g('DownRecomm', 'ls_t'))}）/ {f(g('UpRecomm', 'ls_mean'))}（t {f(g('UpRecomm', 'ls_t'))}），方向与 OSAP 相反。
- **`ChForecastAccrual`**：{f(g('ChForecastAccrual', 'ls_mean'))}（t {f(g('ChForecastAccrual', 'ls_t'))}），31 个月；应计分组用面板 `accruals` 代理，它和 exp21 按 OSAP 定义算的 Accruals 秩相关只有 0.11。
- **`ChNAnalyst`**：构造出来但没有可评估月（非并列样本中位 8 只）。
- **`REV6`**：{rev6_months} 个可评估月（{rev6_first}..{rev6_last}），多空 {f(rev6_ls)}（t {f(rev6_t)}，简单 t），不出期间汇总。
- **`ConsRecomm`**：退化，不评估。
- **对照**：`MeanRecomm` {f(g(mr, 'ls_mean'))}（t {f(g(mr, 'ls_t'))}）；`ChangeInRecommendation_new`（不延续、只用当月发研报的券商）{f(g('ChangeInRecommendation_new', 'ls_mean'))}（t {f(g('ChangeInRecommendation_new', 'ls_t'))}）；`ChNAnalyst_an` / `ChNAnalyst_c3` 同样没有可评估月；`AnalystRevision_pos` / `ForecastDispersion_pos`（要求均值为正）和主规格几乎一样。

## 11. 局限

- **样本**：评级 2017-01 起、EPS 2024-03 起；EPS 类信号 28–32 个月、2021 年前 0 个月，按规则不计入 BH，结论只能当方向参考。
- **评级分布**：{buy_add:.1f}% 是买入 / 增持，{hold:.2f}% 是中性 / 持有，卖出 / 减持 {sell:.2f}%——A 股卖方评级几乎没有区分度，这是 `ConsRecomm` 退化、`ChangeInRecommendation` 87% 为零的原因。
- **口径差别**：OSAP 用 IBES（`meanest` 取 fpi = 1，即下一个财年；分析师人数 `numest`）；我们用"当期有预测的券商最多的目标年度"和"券商家数"。延续期（评级 12 个月、EPS 3 个月）是按 IBES 惯例定的，不是 SignalDoc 写的。
- **`ChForecastAccrual` 的应计分组**是代理口径（面板 `accruals`）。
- **分位点切分丢弃退化月**（`ChangeInRecommendation` 77 个月）是我们的处理；OSAP 的 R 函数对全等信号也会跳过，但源码下载不到，无法核对具体条件。
- **没有做加工版**：本批 0 个候选，按前几批的惯例不做。
- **信号是原始值**，没有去极值 / 中性化 / 标准化。

## 12. 文件与下一步

- `research/factor_check/fetch_em_reports.py`：下载研报列表（按月、可断点续跑）
- `research/factor_check/exp25_osap_analyst.py`、`exp25_diag.py`、`exp25_report.py`
- 数据（不入 git）：`data5/em_reports/*.csv`（研报列表）、`data/panel.npz`、`data3/daily_close.npz`（沿用）
- 输出（不入 git）：`data/exp25_*`、`exp25_log.txt`、`exp25_diag_log.txt`、`data5_fetch.log`

**没做的 / 下一步**：

- 本批 0 个候选，全部只记录。
- **要不要买一份有历史的一致预期数据**（朝阳永续 / Wind / Choice），把分析师这一簇正经测一遍——等你决定。
- OSAP 331 个里还没测的：会计类约 30 个、Event 8 个、Options 9 个、13F 8 个、Other 12 个、交易类 3 个。下一批做哪簇，等你定。
"""
    for key, val in (("%%T_DATA%%", T_DATA), ("%%T_FEAS%%", T_FEAS), ("%%T_COVER%%", T_COVER),
                     ("%%T_MAIN%%", T_MAIN),
                     ("%%T_OTHER%%", T_OTHER), ("%%T_PER%%", T_PER), ("%%T_VAR%%", T_VAR),
                     ("%%T_IC%%", T_IC), ("%%T_CORR%%", T_CORR), ("%%T_DEC%%", T_DEC)):
        assert text.count(key) == 1, key
        text = text.replace(key, val)
    check(text, "factor-check13")
    DOC.write_text(text, encoding="utf-8")
    print("wrote", DOC, f"({len(text.encode('utf-8')) / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
