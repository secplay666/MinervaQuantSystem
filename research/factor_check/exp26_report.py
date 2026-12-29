"""Experiment 26e (2026-12-29): write docs/research/factor-check14-2026-12.md (the OSAP Event batch)
from the outputs of exp26_osap_event.py, exp26_diag.py, exp26_bh_combined.py and exp26_exch_check.py, so
that no number is typed by hand.

Usage: python exp26_report.py
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import false_discovery_control, norm

from exp26_osap_event import (BINARY, CHECKS, FAMILY, GRID_START, IPO_SIGNALS, MIN_GROUP, MIN_POOL, MIN_POOL_LOOSE,
                              PERIODS, VARIANTS, listed_universe, load_dividends)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
D = HERE / "data"
DOC = ROOT / "docs" / "research" / "factor-check14-2026-12.md"
UNIV = {"pool": "生产池", "listed": "全部上市"}

# what became of each of the 8 OSAP Event predictors: (acronym, sign, status, note)
FEAS = [
    ("DivInit", "+1", "已构造", "过去 6 个月里首次现金分红（前 24 个月没分过）；分红历史 2003-08 起，2005-08 之后才算"),
    ("DivOmit", "−1", "已构造", "持续分红者过去 2 个月里漏付；A 股一年一次、除权日会漂移，字面定义大量误报（见结论 3）"),
    ("DivSeason", "+1", "已构造", "下次分红的预期月份；OSAP 靠 CRSP distcd 的频率代码，A 股没有，用历史推断频率套同样的滞后月份"),
    ("ExchSwitch", "−1", "代理口径，池内恒为 0", "A 股没有 AMEX / NASDAQ → NYSE 的转板；用“新三板挂牌后转到主板 / 创业板 / 科创板上市、未满 12 个月”代理，"
     "生产池里没有上市不满 12 个月的股票"),
    ("IndIPO", "−1", "已构造", "上市 6–36 个月；生产池里只有 12 个月以上的那一半"),
    ("RDIPO", "−1", "已构造，无可评估月", "无研发费用且 IndIPO；A 股年报研发费用 2018 年起才普遍披露，已披露里为 0 的只有千分之二"),
    ("AgeIPO", "+1", "已构造", "公司年龄（当年 − 成立年），只在 IndIPO 的股票上有值；五分位"),
    ("Spinoff", "+1", "做不了", "需要分拆上市事件清单（CRSP acquisition file）；服务器没有，公告文件只有财报，东财概念板块无日期且本机拉不到"),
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
    S = pd.read_csv(D / "exp26_summary.csv")
    I = pd.read_csv(D / "exp26_ic_summary.csv")
    PART = pd.read_csv(D / "exp26_ic_by_ls.csv")
    ICM = pd.read_csv(D / "exp26_ic.csv")
    C = pd.read_csv(D / "exp26_corr_existing.csv", index_col=0)
    DEC = pd.read_csv(D / "exp26_deciles.csv")
    M26 = pd.read_csv(D / "exp26_monthly.csv")
    BHL = pd.read_csv(D / "exp26_bh_ls.csv").set_index("signal")
    BHI = pd.read_csv(D / "exp26_bh_ic.csv").set_index("signal")
    CUMA = pd.read_csv(D / "exp26_bh_combined_add.csv")
    CUMR = pd.read_csv(D / "exp26_bh_combined_replace.csv")
    EX = pd.read_csv(D / "exp26_exch_size.csv")
    facts = json.loads((D / "exp26_facts.json").read_text(encoding="utf-8"))
    pre = json.loads((D / "exp26_em_pre2003.json").read_text(encoding="utf-8"))["counts_by_report_year"]
    prof = pd.read_csv(HERE / "data5" / "company_profile.csv", dtype={"symbol": str})
    panel = np.load(D / "panel.npz", allow_pickle=True)
    pool_med = int(np.median(panel["universe"].sum(axis=1)))
    names = FAMILY + CHECKS
    # RDIPO has no long-short record on either universe (event group too small), so it is in no summary row
    assert set(names) - {"RDIPO"} <= set(S.signal), sorted(set(names) - {"RDIPO"} - set(S.signal))
    assert "RDIPO" not in set(S.signal)
    primary = {n: ("group" if n in BINARY else "count") for n in names}
    tag = {n: ("家族" if n in FAMILY else "对照") for n in names}
    kind = {n: ("二值" if n in BINARY else "连续") for n in names}
    assert len(FEAS) == 8, f"feasibility table has {len(FEAS)} rows"
    keep = facts["counted_bh"]
    n_bin = len(BINARY & set(FAMILY))

    def row(name: str, ukey: str, period: str = "full", variant: str = "all_ew"):
        q = S[(S.signal == name) & (S.universe == ukey) & (S.period == period) & (S.variant == variant)
              & (S.split == primary[name])]
        assert len(q) <= 1, f"{name} {ukey} {period} {variant}: {len(q)} rows"
        return q.iloc[0] if len(q) else None

    def g(name: str, ukey: str, col: str, period: str = "full", variant: str = "all_ew") -> float:
        r = row(name, ukey, period, variant)
        return float(r[col]) if r is not None else float("nan")

    def gm(name: str, ukey: str, period: str = "full", variant: str = "all_ew") -> int:
        r = row(name, ukey, period, variant)
        return int(r.months) if r is not None else 0

    def ls(name: str, ukey: str, period: str = "full", variant: str = "all_ew") -> str:
        return f"{f(g(name, ukey, 'ls_mean', period, variant))}（t {f(g(name, ukey, 'ls_t', period, variant))}）"

    def ic(name: str, ukey: str, period: str = "full") -> tuple[float, float, int]:
        q = I[(I.signal == name) & (I.universe == ukey) & (I.period == period)]
        assert len(q) <= 1, f"IC {name} {ukey} {period}: {len(q)} rows"
        return (float(q.ic_mean.iloc[0]), float(q.ic_t.iloc[0]), int(q.months.iloc[0])) if len(q) else (
            float("nan"), float("nan"), 0)

    def ict(name: str, ukey: str, period: str = "full") -> str:
        v = ic(name, ukey, period)
        return f"{f(v[0])}（简单 t {f(v[1])}，{v[2]} 个月）"

    def part(name: str, ukey: str, has: bool):
        q = PART[(PART.signal == name) & (PART.universe == ukey) & (PART.has_ls == has)]
        assert len(q) == 1, f"ic_by_ls {name} {ukey} {has}: {len(q)} rows"
        return q.iloc[0]

    def pl(name: str, ukey: str, has: bool) -> str:
        r = part(name, ukey, has)
        return f"{f(r.ic_mean)}（t {f(r.ic_t)}，{int(r.months)} 个月）"

    def exrow(name: str, spec: str):
        q = EX[(EX.signal == name) & (EX.spec == spec)]
        assert len(q) == 1, f"exch {name} {spec}: {len(q)} rows"
        return q.iloc[0]

    # -- tables ----------------------------------------------------------------------------------------------
    # -- derived facts, so that nothing below is typed by hand ---------------------------------------------------
    sessions = np.array([str(x) for x in panel["sessions"]])
    rows = np.asarray(panel["rows"], dtype=np.int64)
    me = pd.to_datetime([str(x) for x in sessions[rows]])
    months = np.array([x[:7] for x in sessions[rows]])
    symbols = np.array([str(x) for x in panel["symbols"]])
    grid = [str(p) for p in pd.period_range(GRID_START, "2026-12", freq="M")]
    paid, _, _ = load_dividends({s: j for j, s in enumerate(symbols)}, {m: i for i, m in enumerate(grid)})
    # one row per (stock, month): the payment matrix is boolean, so two payments in the same month count once
    pay_sm = paid[["gi", "j"]].drop_duplicates()
    pay_year = np.array([grid[i][:4] for i in pay_sm.gi.to_numpy()])
    pay_by_year = {y: int((pay_year == y).sum()) for y in sorted(set(pay_year))}
    for y, n in facts["payments_by_year"].items():       # the same count the main script wrote, for 2004+
        assert pay_by_year[y] == n, (y, pay_by_year[y], n)
    pay_same_month = int(len(paid) - len(pay_sm))
    # initiations before init_clean_from are dropped by construction, so 2003 and 2004 have none
    assert facts["init_clean_from"] > "2003-12"
    assert all(v == 0 for y, v in facts["init_events_by_year"].items() if y < "2005")
    year_rows = [[y, f"{pay_by_year[y]:,}", f"{facts['init_events_by_year'].get(y, 0):,}"] for y in sorted(pay_by_year)]

    # RDIPO event group: how many names have "no R&D + recent IPO" at all
    sig = np.load(D / "exp26_signals.npz", allow_pickle=True)
    listed_u, _ = listed_universe(me, symbols, panel["float_cap"].astype(np.float64),
                                  panel["ret_1m_oo"].astype(np.float64))
    rd_ev = sig["RDIPO"] == -1.0                       # signed: Sign = -1, so an event is -1
    rd_listed = (rd_ev & listed_u).sum(axis=1)
    rd_pool = (rd_ev & panel["universe"]).sum(axis=1)
    rd_listed_months, rd_listed_max = int((rd_listed > 0).sum()), int(rd_listed.max())
    rd_listed_med = int(np.median(rd_listed[rd_listed > 0]))
    rd_pool_sm, rd_pool_months = int(rd_pool.sum()), int((rd_pool > 0).sum())
    rd_pool_max = int(rd_pool.max())
    rd_first = str(months[int(np.argmax(rd_listed > 0))])
    rd_ic_months = set(ICM[(ICM.signal == "RDIPO") & (ICM.universe == "listed")].month)
    assert len(rd_ic_months) == ic("RDIPO", "listed")[2], (len(rd_ic_months), ic("RDIPO", "listed"))
    rd_ic_first = min(rd_ic_months)
    rd_pre_ic = int(sum(1 for k in range(len(months)) if rd_listed[k] > 0 and months[k] not in rd_ic_months))
    pre_k = [k for k in range(len(months)) if rd_listed[k] > 0 and months[k] not in rd_ic_months]
    rd_pre_cov = (listed_u[pre_k] & np.isfinite(sig["RDIPO"][pre_k])).sum(axis=1)
    rd_pre_cov_min, rd_pre_cov_max = int(rd_pre_cov.min()), int(rd_pre_cov.max())
    assert rd_listed_max < MIN_GROUP and rd_pool_months > 0, (rd_listed_max, rd_pool_months)
    assert facts["rdipo_one_pool_median"] == 0
    assert rd_first < rd_ic_first and rd_pre_ic > 0, (rd_first, rd_ic_first, rd_pre_ic)
    assert rd_pre_cov_max < MIN_POOL_LOOSE, rd_pre_cov_max

    # -- tables
    xr = facts["xrd_disclosed_share_pool"]
    T_DATA = table(["项目", "内容"], [
        ["分红历史", f"东方财富 `RPT_SHAREBONUS_DET` 2003–2026（`fetch_em_dividends.py` → `data5/em_dividends.csv`，不入 git）："
                     f"{facts['em_rows']:,} 行、{facts['em_symbols']:,} 只股票，除权除息日 {facts['em_ex_min']} .. {facts['em_ex_max']}。"
                     f"和服务器 `dividends` 表（{facts['server_rows']:,} 行）重合的 {facts['matched_rows']:,} 行里现金分红金额不一致的有 "
                     f"{facts['cash_diff_rows']} 行；服务器独有的 {facts['server_only_rows']} 行已并入。"
                     f"合计 {facts['cash_rows']:,} 笔现金分红、{facts['cash_symbols']:,} 只股票"],
        ["成立日期", f"东方财富 `RPT_F10_BASIC_ORGINFO`（`fetch_company_profile.py` → `data5/company_profile.csv`）：{len(prof):,} 条，"
                     f"覆盖面板全部 {len(panel['symbols']):,} 只股票，缺失 {facts['found_year_missing']} 个"],
        ["上市 / 退市日期、板块", "服务器 `security_master` 导出（`data4/instruments.csv`，沿用）"],
        ["新三板挂牌", f"`data4/share_capital.csv` 的“新三板上市”变动原因：A 股上市前有该记录的 {facts['neeq_then_ashare']} 只，"
                       f"其中 {facts['neeq_bse']} 只是北交所"],
        ["研发费用", f"`data4/fin_income_ext_q.csv` 年报，按公告日可用；池内披露率 2017 年 {xr['2017'] * 100:.1f}%、2018 年 "
                     f"{xr['2018'] * 100:.1f}%、2020 年 {xr['2020'] * 100:.1f}%、2026 年 {xr['2026'] * 100:.1f}%；已披露里为 0 的占 "
                     f"{facts['xrd_zero_share_of_disclosed'] * 100:.2f}%"],
        ["分拆上市", "没有数据源（服务器没有；`data2/announce_events.csv` 只有财报公告；东财概念板块无日期且本机拉不到）"],
    ])
    T_YEAR = table(["年", "现金分红笔数", "首次分红事件"], year_rows)
    T_FEAS = table(["OSAP 信号", "Sign", "状态", "说明"], [[f"`{a}`", b, c, d] for a, b, c, d in FEAS])

    def main_table(ukey: str) -> str:
        rows = []
        for n in names:
            if ukey == "listed" and n not in IPO_SIGNALS:
                continue
            r = row(n, ukey)
            if r is None:
                continue
            rows.append([f"`{n}`", f"{tag[n]}·{kind[n]}", int(r.months), r["first"], r["last"], int(r.n_med),
                         int(r.n_top_med), int(r.n_bot_med), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)])
        return table(["信号", "类别", "月数", "起始", "末月", "池中位", "顶部只数", "底部只数", "多空", "t",
                      "只做多超额", "t"], rows)

    def per_table(ukey: str) -> str:
        rows = []
        for n in names:
            if ukey == "listed" and n not in IPO_SIGNALS:
                continue
            for pname, _, _ in PERIODS[1:]:
                r = row(n, ukey, pname)
                if r is None:
                    continue
                rows.append([f"`{n}`", pname, int(r.months), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)])
        return table(["信号", "期间", "月数", "多空", "t", "只做多超额", "t"], rows)

    var_rows = []
    for n in names:
        for ukey in ("pool", "listed"):
            if ukey == "listed" and n not in IPO_SIGNALS:
                continue
            for v in VARIANTS[1:]:
                r = row(n, ukey, "full", v)
                if r is None:
                    continue
                var_rows.append([f"`{n}`", UNIV[ukey], v, int(r.months), int(r.n_med), f(r.ls_mean), f(r.ls_t),
                                 f(r.ex_mean), f(r.ex_t)])
    T_VAR = table(["信号", "股票池", "变体", "月数", "池中位", "多空", "t", "只做多超额", "t"], var_rows)

    ic_rows = []
    for n in names:
        for ukey in ("pool", "listed"):
            if ukey == "listed" and n not in IPO_SIGNALS:
                continue
            v = ic(n, ukey)
            if v[2]:
                ic_rows.append([f"`{n}`", UNIV[ukey], v[2], f(v[0]), f(v[1])])
    T_IC = table(["信号", "股票池", "月数", "IC×100", "t（简单）"], ic_rows)
    icp_rows = []
    for n in FAMILY:
        for ukey in ("pool", "listed"):
            if ukey == "listed" and n not in IPO_SIGNALS:
                continue
            for pname, _, _ in PERIODS[1:]:
                v = ic(n, ukey, pname)
                if v[2]:
                    icp_rows.append([f"`{n}`", UNIV[ukey], pname, v[2], f(v[0]), f(v[1])])
    T_IC_PER = table(["信号", "股票池", "期间", "月数", "IC×100", "t（简单）"], icp_rows)
    T_IC_LS = table(["信号", "股票池", "该月有多空记录", "月数", "池中位", "IC×100", "t（简单）"],
                    [[f"`{r.signal}`", UNIV[r.universe], "有" if r.has_ls else "无", int(r.months), int(r.n_med),
                      f(r.ic_mean), f(r.ic_t)] for r in PART.itertuples()])
    c = C["AgeIPO"].dropna()
    c = c.reindex(c.abs().sort_values(ascending=False).index)
    T_CORR = table(["信号", "和现有 27 个因子的截面秩相关 ×100（前 5）"],
                   [["`AgeIPO`", " / ".join(f"{k} {v * 100:.1f}" for k, v in c.head(5).items())]])
    q = DEC[DEC.signal == "AgeIPO"].groupby(["universe", "decile"]).ret.mean().unstack() * 100
    T_QUINT = table(["股票池"] + [f"Q{d}" for d in range(1, 6)] + ["Q5−Q1"],
                    [[UNIV[u]] + [f(q.loc[u, d]) for d in range(1, 6)] + [f(q.loc[u, 5] - q.loc[u, 1])]
                     for u in q.index])
    ex_ls_rows = []
    for n in ("ExchSwitch", "ExchSwitch_main"):
        for v in VARIANTS:
            r = row(n, "listed", "full", v)
            if r is None:
                continue
            ex_ls_rows.append([f"`{n}`", f"多空·{v}", int(r.months), int(r.n_top_med), int(r.n_bot_med),
                               f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t)])
    ex_diff_rows = [[f"`{r.signal}`", f"收益差·{r.spec}", int(r.months), "-", "-", f(r.diff_mean), f(r.diff_t),
                     "-", "-"] for r in EX.itertuples()]
    T_EXCH = table(["信号", "口径", "月数", "非事件组只数", "事件组只数", "多空 / 差值", "t", "只做多超额", "t"],
                   ex_ls_rows + ex_diff_rows)
    ca = CUMA[CUMA.batch == "exp26"].set_index("signal")
    crp = CUMR[CUMR.batch == "exp26"].set_index("signal")
    q_ic_batch = pd.Series(false_discovery_control(2 * norm.sf(np.abs(BHI.ic_t.to_numpy()))), index=BHI.index)
    T_BH = table(["信号", "月数", "池中位", "多空", "t", "批内 q（多空）", "IC×100", "t", "批内 q（IC）",
                  f"累计 q（多空，{len(CUMA)}）", f"累计 q（IC，{len(CUMA)}）"],
                 [[f"`{n}`", int(BHL.loc[n, "months"]), int(BHL.loc[n, "n_med"]), f(BHL.loc[n, "ls"]),
                   f(BHL.loc[n, "ls_t"]), f(BHL.loc[n, "bh_q_ls"], 4), f(BHI.loc[n, "ic"]), f(BHI.loc[n, "ic_t"]),
                   f(q_ic_batch[n], 4), f(ca.loc[n, "bh_q_ls"], 4), f(ca.loc[n, "bh_q_ic"], 4)] for n in keep])

    # -- numbers for the prose --------------------------------------------------------------------------------
    ds = M26[(M26.signal == "DivSeason") & (M26.universe == "pool") & (M26.variant == "all_ew")
             & (M26.split == "group")]
    ds_mar_jul = float(ds.month.str[5:7].isin(["03", "04", "05", "06", "07"]).mean() * 100)
    esm = row("ExchSwitch_main", "listed")
    ex_raw, ex_lncap, ex_board = (exrow("ExchSwitch_main", s) for s in ("raw", "~lncap", "~lncap+board"))
    ic_sig = ca[ca.bh_q_ic < 0.05].index.tolist()
    ls_min = ca.bh_q_ls.min()
    assert gm("ExchSwitch", "pool") == 0 and gm("RDIPO", "pool") == 0, "ExchSwitch / RDIPO must have no pool month"
    assert gm("RDIPO", "listed") == 0, "RDIPO has no long-short record on the listed universe"
    assert facts["exch_pool_stock_months"] == 0
    assert len(keep) == 5 and len(CUMA) == 105 and len(CUMR) == 102, (keep, len(CUMA), len(CUMR))
    assert ic_sig == ["DivInit"], ic_sig
    # IndIPO_3 == IndIPO in the pool: the pool has no name in its first 12 months after listing
    for col in ("months", "ls_mean", "ls_t", "ex_mean", "ex_t"):
        assert g("IndIPO", "pool", col) == g("IndIPO_3", "pool", col), col
    assert np.isclose(g("RDIPO_nan0", "pool", "ls_mean", "2006-2012"), g("IndIPO", "pool", "ls_mean", "2006-2012"))
    # nothing passes the gate: no counted signal has |t| > 3 on the long-short side, and no cumulative q < 0.05
    fam_full = S[(S.signal.isin(keep)) & (S.universe == "pool") & (S.period == "full") & (S.variant == "all_ew")
                 & (S.split == S.signal.map(primary))]      # one row per counted signal: variant all_ew
    assert sorted(fam_full.signal) == sorted(keep), fam_full.signal.tolist()
    assert fam_full.ls_t.abs().max() < 3 and ls_min >= 0.05, (fam_full.ls_t.abs().max(), ls_min)

    text = f"""# 因子体检第十四组：OSAP 事件类信号（2026-12-29）

来源：你 12-29 说"好的，继续分析下一组吧，下一组做Event 8 个"。SignalDoc 2026.10 里 Cat.Data = Event 的 8 个 predictor：DivInit、DivOmit、DivSeason、ExchSwitch、IndIPO、RDIPO、AgeIPO、Spinoff。这批的信号都很小众（分红事件、转板、IPO 年龄），能构造的 7 个里有 {n_bin} 个是二值的。

脚本（`research/factor_check/`）：`fetch_em_dividends.py`、`fetch_company_profile.py`（下载）、`exp26_osap_event.py`（构造 + 回测）、`exp26_diag.py`（rank IC、与现有因子相关）、`exp26_exch_check.py`（转板代理口径的市值检验）、`exp26_bh_combined.py`（累计 BH）、`exp26_report.py`（生成本文）。输出在 `data/`：`exp26_*`。

## 结论先说

1. **8 个里 7 个能构造、1 个做不了（Spinoff，没有分拆上市事件清单）；7 个里 {len(keep)} 个计入 BH 家族；0 个过闸门、0 个候选。** 累计家族 {len(CUMA)} 个（"加进去"）/ {len(CUMR)} 个（"替换"）。ADR-009 候选名单不变（RD #3、RevenueSurprise #4）。
2. **唯一显著的是 `DivInit` 的 IC，但方向和 OSAP 相反。** 首次现金分红的股票下月跑输：IC {ict('DivInit', 'pool')}，累计 IC q {f(ca.loc['DivInit', 'bh_q_ic'], 4)}。但多空 {ls('DivInit', 'pool')} 不显著；IC 分期间 2006–2012 {ict('DivInit', 'pool', '2006-2012')}、2013–2020 {ict('DivInit', 'pool', '2013-2020')}、2021–2023 {ict('DivInit', 'pool', '2021-2023')}、2024–2026 {ict('DivInit', 'pool', '2024-2026')}——一路为负，但只有最近两年 t 接近 2。按规则不翻符号 → **只记录**。
3. **A 股的"分红事件"和美股不是一回事：一年一次，除权日逐年漂移。** `DivOmit` 字面定义下有 {facts['omit_events']:,} 次"漏付"，其中 {facts['omit_suppressed_by_announcement']:,} 次是分红方案已经公告、钱还没付（除权日还没到），剩下 {facts['omit_events_ann']:,} 次；剔除后的对照 `DivOmit_ann` 多空 {ls('DivOmit_ann', 'pool')}，也不显著。字面版 `DivOmit` {ls('DivOmit', 'pool')}。
4. **`DivSeason` 只在年报分红季有样本**（{len(ds)} 个可评估月里 {ds_mar_jul:.0f}% 落在 3–7 月），全样本多空 {ls('DivSeason', 'pool')}；放宽一个月容差的对照 `DivSeason_wide` {ls('DivSeason_wide', 'pool')}。分期间 2006–2012 是负的（{ls('DivSeason', 'pool', '2006-2012')}），之后三个期间都是正的（2013–2020 {ls('DivSeason', 'pool', '2013-2020')}、2021–2023 {ls('DivSeason', 'pool', '2021-2023')}、2024–2026 {ls('DivSeason', 'pool', '2024-2026')}），符号不稳。
5. **生产池里没有上市不满 12 个月的股票**（`min_listing_sessions=250`），所以 `IndIPO` / `RDIPO` / `AgeIPO` / `ExchSwitch` 在池里只有"12 个月以上"的那一半，`ExchSwitch` 在池里恒为 0。放到全部上市 A 股上：`IndIPO` {ls('IndIPO', 'listed')}、`AgeIPO` {ls('AgeIPO', 'listed')}，同样不成立。
6. **`ExchSwitch` 是代理口径，家族版本不显著；剔除北交所的对照 `ExchSwitch_main` 值得记一笔但不是候选。** 家族版本（全部上市 A 股）{ls('ExchSwitch', 'listed')}，{gm('ExchSwitch', 'listed')} 个月。`ExchSwitch_main` 多空 {ls('ExchSwitch_main', 'listed')}、市值加权 {ls('ExchSwitch_main', 'listed', 'full', 'all_vw')}、去市值残差后 {f(ex_lncap.diff_mean)}（t {f(ex_lncap.diff_t)}），事件组中位只有 {int(esm.n_bot_med)} 只。方向和 OSAP 一致（转板上市后跑输），但口径是代理、样本薄、生产池里触发不了 → 只记录。
7. **`RDIPO` 没有可评估月（两个池子都是）**：A 股年报的研发费用 2018 年才普遍披露（池内披露率 2018 年 {xr['2018'] * 100:.0f}%，2020 年起 {xr['2020'] * 100:.0f}% 以上），已披露里为 0 的只有 {facts['xrd_zero_share_of_disclosed'] * 100:.2f}%，"无研发 + 次新"这个组合在全部上市 A 股里 {rd_listed_months} 个月出现过、最多 {rd_listed_max} 只（有事件的月份里中位 {rd_listed_med} 只），在生产池里只有 {rd_pool_sm} 个股票月（{rd_pool_months} 个月）。

## 1. 数据

%%T_DATA%%

服务器原有的 `data4/dividends.csv` 只从 2015-12 的年报开始，DivInit / DivOmit 要 24 个月干净历史、DivSeason 要分红频率，信号只能从 2018–2019 年起算，所以从同一个东财接口把 2003–2026 全部拉了下来。重合的 {facts['matched_rows']:,} 行里现金分红金额逐行一致。

东方财富接口 2003 年以前也有数据（按年报年度：{"、".join(f"{y} 年 {n} 行" for y, n in pre.items())}，`data/exp26_em_pre2003.json`），但本批没有用：面板从 2006-01 开始，2003-08 起的历史已经够 DivInit 的 24 个月窗口。

### 1.1 分红历史按年

%%T_YEAR%%

### 1.2 8 个信号的可行性

%%T_FEAS%%

## 2. 构造口径

**DivInit**：m0 月有现金分红、前 24 个月没有 → m0 起 6 个月内记 1，其它记 0。文件里第一笔分红在 2003-08，所以 24 个月窗口从 {facts['init_clean_from']} 起才完整，此前的 {facts['init_events_left_truncated']} 次"文件里第一次分红"不算。同一只股票同一个月里有两笔除权的只算一次（{pay_same_month} 例）。池内每月中位 {facts['divinit_pool_median']} 只触发。对照 `DivInit_2y` 要求公司在这 24 个月里一直上市（否则"没分过红"只是因为上市晚）。

**DivOmit**：按截至上一笔分红的支付历史推断分红频率——季付（18 个月内 ≥ 4 笔、间隔 ≤ 4 个月）、半年付（≥ 3 笔、间隔 ≤ 7 个月）、年付（24 个月内 ≥ 2 笔、间隔 11–13 个月）；"漏付" = 距上一笔已满一个周期（3 / 6 / 12 个月）还没付，记 2 个月。推断出的支付段：季付 {facts['payer_stretches_quarterly']} 段、半年付 {facts['payer_stretches_semiannual']:,} 段、年付 {facts['payer_stretches_annual']:,} 段——A 股几乎都是年付。两个对照：`DivOmit_grace`（多等 3 个月）、`DivOmit_ann`（已经公告了分红方案、还没到除权日的不算漏付）。

**DivSeason**：按上面的频率，在下次分红的预期月份记 1（季付：2 / 5 / 8 / 11 个月前付过；半年付：5 / 11；年付：11；且当月没付），其它"过去 12 个月付过、频率已识别"的记 0，其余缺失。对照 `DivSeason_wide` 把滞后月份前后各放宽一个月。

**ExchSwitch**：A 股上市日期在最近 12 个月内、且上市前在 `share_capital` 里有"新三板上市"记录 → 记 1。对照 `ExchSwitch_main` 去掉北交所（北交所本身就是新三板升上来的，家族版本里它们占了事件组的大头）。

**IndIPO / RDIPO / AgeIPO**：上市 6–36 个月记 1；无研发费用（已披露且为 0）且 IndIPO 记 1；公司年龄 = 当年 − 成立年，只在 IndIPO 上有值。`RDIPO` 要求研发费用已披露，缺失不算 0；对照 `RDIPO_nan0` 把缺失当 0（2018 年以前这个对照没有意义，只是复刻了 `IndIPO`）。

**股票池**。主结果用面板的生产池（前几批都是），中位 {pool_med} 只。四个和上市有关的信号另外在"全部上市 A 股"上算：月末已上市、有流通市值、有下月收益的所有股票（含北交所），中位 {facts['listed_median_names']:,} 只。生产池里上市时间最短的股票是 {facts['pool_min_months_since_listing']} 个月，两个池子的数字不能直接比。

**切分和符号**：二值信号两组直接比（每组至少 {MIN_GROUP} 只，池子至少 {MIN_POOL} 只，事件类信号放宽到 {MIN_POOL_LOOSE} 只）；`AgeIPO` 按 OSAP 的五分位，同时给出十分位断点作对照。多空 = 顶部 − 底部（%/月），顶部是**按 OSAP 的 Sign 乘过之后**数值高的一组——所以 Sign = −1 的信号（`DivOmit`、`ExchSwitch`、`IndIPO`、`RDIPO`）底部才是事件组，多空为正表示事件组跑输。t 为 Newey-West（3 阶）。

## 3. 生产池结果（all_ew，主切分）

%%T_POOL%%

`ExchSwitch` 和 `RDIPO` 在生产池里没有可评估月，所以表里没有。`RDIPO` 在生产池里一共只有 {rd_pool_sm} 个"无研发 + 次新"的股票月（{rd_pool_months} 个月，单月最多 {rd_pool_max} 只），凑不出事件组；§7.2 表里它那 {int(part('RDIPO', 'pool', False).months)} 个月的 IC（{pl('RDIPO', 'pool', False)}）就是这几只股票凑出来的，纯属噪声。`DivOmit` 只有 {gm('DivOmit', 'pool')} 个可评估月，是因为漏付组要凑够 {MIN_GROUP} 只。

## 4. 全部上市 A 股（all_ew，主切分）

%%T_LISTED%%

只有和上市有关的信号在这个池子上算。`ExchSwitch` 在生产池里恒为 0、在全部上市 A 股上要到 {row('ExchSwitch', 'listed')['first']} 才凑够事件组，放到 §8 细看。`RDIPO` 在这个池子上事件组最多 {rd_listed_max} 只、凑不够 {MIN_GROUP} 只，没有多空记录。IC（{ict('RDIPO', 'listed')}）只用上 {rd_ic_first} 起的 {len(rd_ic_months)} 个月：{rd_first} 起、{rd_ic_first} 之前还有 {rd_pre_ic} 个月有事件，但那几个月已披露研发费用的股票总共只有 {rd_pre_cov_min}–{rd_pre_cov_max} 只、凑不够 {MIN_POOL_LOOSE} 只，IC 算不出来。事件组只有个位数，这个 t 不能当结论。

## 5. 分期间（all_ew，主切分）

### 5.1 生产池

%%T_PER_POOL%%

### 5.2 全部上市 A 股

%%T_PER_LISTED%%

`IndIPO` 在生产池里 2021–2023 是 {ls('IndIPO', 'pool', '2021-2023')}、2024–2026 是 {ls('IndIPO', 'pool', '2024-2026')}：符号来回翻，四个期间没有一个稳定。

## 6. 三个其他加权方式（全样本，主切分）

%%T_VAR%%

## 7. rank IC 和与现有因子的相关（`exp26_diag.py`）

%%T_IC%%

### 7.1 家族信号分期间

%%T_IC_PER%%

### 7.2 有多空记录的月份 vs 没有的月份

%%T_IC_LS%%

`DivInit` 的 IC 在有多空记录的月份里是 {pl('DivInit', 'pool', True)}，在事件组不到 {MIN_GROUP} 只、没法做多空的月份里是 {pl('DivInit', 'pool', False)}——两边一致，不是少数月份凑出来的。`ExchSwitch_main` 反过来：有多空记录的 {pl('ExchSwitch_main', 'listed', True)}，没有的 {pl('ExchSwitch_main', 'listed', False)}，只有事件组够大的那几年才有信号。

### 7.3 和现有因子的相关、AgeIPO 的五分位

%%T_CORR%%

`AgeIPO` 和现有 27 个因子的秩相关全部在 ±10% 以内（最大 {c.index[0]} {c.iloc[0] * 100:.1f}），确实是个新东西——只是不赚钱。

%%T_QUINT%%

## 8. ExchSwitch 代理口径细看（`exp26_exch_check.py`）

%%T_EXCH%%

前 {len(ex_ls_rows)} 行是常规的多空（"全部上市 A 股"），后 {len(ex_diff_rows)} 行是事件组与非事件组下月收益之差，分别用原始收益、对 ln 流通市值取月度残差、对 ln 流通市值 + 板块哑变量取残差。事件组的流通市值中位只有 {f(ex_raw.event_cap_med_yi, 1)} 亿，非事件组 {f(ex_raw.rest_cap_med_yi, 1)} 亿；去掉市值和板块的差异后差值还在（{f(ex_board.diff_mean)}，t {f(ex_board.diff_t)}），所以不只是小盘效应。

怎么读：`ExchSwitch_main` 方向和 OSAP 一致（转到更大的板上市后一年里跑输），全样本 {ls('ExchSwitch_main', 'listed')}、市值加权 {ls('ExchSwitch_main', 'listed', 'full', 'all_vw')}、去最小 20% 市值 {ls('ExchSwitch_main', 'listed', 'full', 'ex20_ew')}；分期间 2013–2020 {ls('ExchSwitch_main', 'listed', '2013-2020')}、2021–2023 {ls('ExchSwitch_main', 'listed', '2021-2023')}、2024–2026 {ls('ExchSwitch_main', 'listed', '2024-2026')}（只有 {gm('ExchSwitch_main', 'listed', '2024-2026')} 个月）。但它是**对照而不是家族信号**——家族版本 `ExchSwitch`（含北交所）{ls('ExchSwitch', 'listed')}，不显著；这个代理口径说的是"有新三板历史的次新股跑输"，更像是 IPO 定价偏高的一般现象（`IndIPO` 本身在全部上市 A 股上 {ls('IndIPO', 'listed')}，不显著）；事件组中位 {int(esm.n_bot_med)} 只、生产池里一只都触发不了。**只记录。**

## 9. 累计 BH

%%T_BH%%

本批计入 {len(keep)} 个（`ExchSwitch`、`RDIPO` 没有可评估月），累计 {len(CUMA)} 个（加进去，`data/exp26_bh_combined_add.csv`）/ {len(CUMR)} 个（替换，`data/exp26_bh_combined_replace.csv`）。多空 q 最低的是 {ca.bh_q_ls.idxmin()}（{f(ls_min, 4)}），没有一个低于 0.05；IC q 低于 0.05 的只有 {", ".join(f"`{n}`" for n in ic_sig)}（{f(ca.loc['DivInit', 'bh_q_ic'], 4)}），而它的方向和 OSAP 相反。替换口径下 `DivInit` 的 IC q 是 {f(crp.loc['DivInit', 'bh_q_ic'], 4)}，其余四个都不低于 {f(crp.drop('DivInit').bh_q_ic.min(), 4)}。

## 10. 每个信号一句话

- **`DivInit`**：多空 {ls('DivInit', 'pool')}，IC {ict('DivInit', 'pool')}（方向相反）。要求上市满 24 个月的对照 `DivInit_2y` {ls('DivInit_2y', 'pool')}。
- **`DivOmit`**：{ls('DivOmit', 'pool')}。字面定义 {facts['omit_events']:,} 次里 {facts['omit_suppressed_by_announcement']:,} 次是已公告未除权；`DivOmit_ann` {ls('DivOmit_ann', 'pool')}、`DivOmit_grace` {ls('DivOmit_grace', 'pool')}。
- **`DivSeason`**：{ls('DivSeason', 'pool')}，只在 3–7 月有样本；`DivSeason_wide` {ls('DivSeason_wide', 'pool')}。
- **`ExchSwitch`**：生产池恒为 0；全部上市 A 股 {ls('ExchSwitch', 'listed')}；对照 `ExchSwitch_main` {ls('ExchSwitch_main', 'listed')}（§8）。
- **`IndIPO`**：生产池 {ls('IndIPO', 'pool')}，全部上市 {ls('IndIPO', 'listed')}；`IndIPO_3`（3–36 个月）在生产池里和它完全一样。
- **`RDIPO`**：没有可评估月；`RDIPO_nan0` 在生产池 {ls('RDIPO_nan0', 'pool')}（2018 年以前等同于 `IndIPO`）。
- **`AgeIPO`**：生产池 {ls('AgeIPO', 'pool')}，全部上市 {ls('AgeIPO', 'listed')}；五分位不单调。
- **`Spinoff`**：做不了。

## 11. 局限

- **分红历史从 2003-08 开始**（服务器表从 2015-12 开始）。DivInit 的 24 个月窗口到 {facts['init_clean_from']} 才完整；DivOmit 的"持续分红者"频率在 {facts['init_clean_from']} 之前判断不完整。
- **A 股一年一次分红，除权日逐年漂移**：字面 DivOmit 的 {facts['omit_events']:,} 次里 {facts['omit_suppressed_by_announcement']:,} 次是"已公告未付"。
- **DivSeason 的 OSAP 定义依赖 CRSP `distcd` 第三位**（分红频率代码），A 股没有；我们用历史推断频率、套同样的滞后月份，这是最接近的代理。
- **ExchSwitch 是代理口径**，家族版本在生产池里恒为 0。
- **RDIPO 的研发费用 2018 年起才普遍披露**。
- **"全部上市 A 股"和生产池不是同一个池子**：包含北交所和上市不满一年的股票，没有 250 个交易日、流动性、风险警示的筛选。
- **Spinoff 没有数据源**。
- **没有做加工版**：本批 0 个候选，按前几批的惯例不做。
- **信号是原始值**，没有去极值 / 中性化 / 标准化。

## 12. 文件与下一步

- `research/factor_check/fetch_em_dividends.py`、`fetch_company_profile.py`：下载分红历史（按年报年度分页、失败重试）和成立日期
- `research/factor_check/exp26_osap_event.py`、`exp26_diag.py`、`exp26_exch_check.py`、`exp26_bh_combined.py`、`exp26_report.py`
- 数据（不入 git）：`data5/em_dividends.csv`、`data5/company_profile.csv`、`data/panel.npz`（沿用）、`data4/instruments.csv`、`data4/share_capital.csv`、`data4/dividends.csv`、`data4/fin_income_ext_q.csv`（沿用）
- 输出（不入 git）：`data/exp26_*`、`exp26_osap_event_log.txt`、`exp26_diag_log.txt`、`exp26_exch_check_log.txt`、`exp26_bh_combined_log.txt`

**没做的 / 下一步**：

- 本批 0 个候选，全部只记录。`DivInit`（IC 显著为负、方向与 OSAP 相反）和 `ExchSwitch_main`（代理口径、样本薄、池内触发不了）是两条值得记着的线索。
- 按第十三组报告的清单，OSAP 331 个里还没测的：会计类约 30 个、Options 9 个（12-29 已核对：全是 A 股不存在的个股期权信号，见 `factor-check15-2026-12.md`，0 个计入 BH）、13F 8 个、Other 12 个、交易类 3 个。下一批做哪簇，等你定。
"""
    for key, val in (("%%T_DATA%%", T_DATA), ("%%T_YEAR%%", T_YEAR), ("%%T_FEAS%%", T_FEAS),
                     ("%%T_POOL%%", main_table("pool")), ("%%T_LISTED%%", main_table("listed")),
                     ("%%T_PER_POOL%%", per_table("pool")), ("%%T_PER_LISTED%%", per_table("listed")),
                     ("%%T_VAR%%", T_VAR), ("%%T_IC%%", T_IC), ("%%T_IC_PER%%", T_IC_PER),
                     ("%%T_IC_LS%%", T_IC_LS), ("%%T_CORR%%", T_CORR), ("%%T_QUINT%%", T_QUINT),
                     ("%%T_EXCH%%", T_EXCH), ("%%T_BH%%", T_BH)):
        assert text.count(key) == 1, key
        text = text.replace(key, val)
    check(text, "factor-check14")
    DOC.write_text(text, encoding="utf-8")
    print("wrote", DOC, f"({len(text.encode('utf-8')) / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
