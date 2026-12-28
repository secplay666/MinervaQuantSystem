"""One-off (2026-12-28): write the two addenda and the ledger row for

  1. the processed retest of MomSeason06YrPlus  -> docs/research/factor-check12-2026-12.md  section 13
  2. the high-turnover hard exclusion test       -> docs/research/factor-check11-2026-12.md  section 10

Tables are built from the CSV outputs of exp23_processed*.py / exp24_exclusion.py, so no number is typed
by hand. Run once from research/factor_check on 2026-12-28; kept for the record.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from exp24_exclusion import nw_tstat

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
D = HERE / "data"
DOC12 = ROOT / "docs" / "research" / "factor-check12-2026-12.md"
DOC11 = ROOT / "docs" / "research" / "factor-check11-2026-12.md"
LEDGER = ROOT / "docs" / "ledger.md"
P = "MomSeason06YrPlus_proc"
PS = P + "_strict"
PA = "MomSeason06YrPlus_A_proc"
PERIOD_ORDER = ["full", "2013-2020", "2021-2023", "2024-2026"]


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
    print(f"{name}: {len(lines)} lines, {sum(1 for ln in lines if ln.startswith('|'))} table lines, 0 malformed")


def insert_after_line_starting(text: str, prefix: str, new_line: str) -> str:
    lines = text.splitlines()
    hits = [i for i, ln in enumerate(lines) if ln.startswith(prefix)]
    assert len(hits) == 1, f"prefix {prefix!r} matched {len(hits)} lines"
    lines.insert(hits[0] + 1, new_line)
    return "\n".join(lines) + ("\n" if text.endswith("\n") else "")


def replace_line_starting(text: str, prefix: str, new_line: str) -> str:
    lines = text.splitlines()
    hits = [i for i, ln in enumerate(lines) if ln.startswith(prefix)]
    assert len(hits) == 1, f"prefix {prefix!r} matched {len(hits)} lines"
    lines[hits[0]] = new_line
    return "\n".join(lines) + ("\n" if text.endswith("\n") else "")


# ---------------------------------------------------------------------------------------------------------
# 1. processed retest tables
# ---------------------------------------------------------------------------------------------------------
S = pd.read_csv(D / "exp23_processed_summary.csv")
I = pd.read_csv(D / "exp23_processed_ic_summary.csv")
R = pd.read_csv(D / "exp23_processed_incr.csv")
C = pd.read_csv(D / "exp23_processed_cost.csv")
CAL = pd.read_csv(D / "exp23_processed_cal.csv")
DEC = pd.read_csv(D / "exp23_processed_deciles.csv")
DC = pd.read_csv(D / "exp23_processed_decomp.csv")
R2 = pd.read_csv(D / "exp23_processed_decomp_r2.csv", index_col=0).iloc[:, 0]
NEU = pd.read_csv(D / "exp23_processed_neutral.csv")


def row_main(name: str, label: str) -> list:
    s = S[(S.signal == name) & (S.period == "full") & (S.variant == "all_ew")].iloc[0]
    i = I[(I.signal == name) & (I.period == "full")].iloc[0]
    return [label, int(s.months), s["first"], int(s.n_med), f(s.ls_mean), f(s.ls_t), f(s.ex_mean), f(s.ex_t),
            f(i.ic_mean), f(i.ic_t), f(i.turnover, 1)]


T_MAIN = table(["规格", "月数", "起始", "池中位", "多空", "t", "只做多超额", "t", "IC×100", "t", "多头月换手 %"],
               [row_main(P, "`MomSeason06YrPlus_proc`（加工，计入 BH）"),
                row_main(P + "~raw", "`MomSeason06YrPlus_proc~raw`（同样本原始值）"),
                row_main(PS, "`MomSeason06YrPlus_proc_strict`（严格窗口，对照）"),
                row_main(PS + "~raw", "`…_strict~raw`（同样本原始值）"),
                row_main(PA, "`MomSeason06YrPlus_A_proc`（对齐对照）"),
                row_main(PA + "~raw", "`…_A_proc~raw`（同样本原始值）")])

T_VAR = table(["变体", "池中位", "多空", "t", "只做多超额", "t"],
              [[v, int(S[(S.signal == P) & (S.period == "full") & (S.variant == v)].iloc[0].n_med),
                f(S[(S.signal == P) & (S.period == "full") & (S.variant == v)].iloc[0].ls_mean),
                f(S[(S.signal == P) & (S.period == "full") & (S.variant == v)].iloc[0].ls_t),
                f(S[(S.signal == P) & (S.period == "full") & (S.variant == v)].iloc[0].ex_mean),
                f(S[(S.signal == P) & (S.period == "full") & (S.variant == v)].iloc[0].ex_t)]
               for v in ("all_ew", "all_vw", "ex20_ew", "large_ew")])

rows = []
for name, label in ((P, "加工"), (P + "~raw", "同样本原始值")):
    for per in PERIOD_ORDER:
        s = S[(S.signal == name) & (S.period == per) & (S.variant == "all_ew")]
        i = I[(I.signal == name) & (I.period == per)]
        if not len(s):
            continue
        s, i = s.iloc[0], i.iloc[0]
        rows.append([label, per, int(s.months), f(s.ls_mean), f(s.ls_t), f(s.ex_mean), f(s.ex_t),
                     f(i.ic_mean), f(i.ic_t)])
T_PER = table(["规格", "期间", "月数", "多空", "t", "只做多超额", "t", "IC×100", "t"], rows)

rows = []
for name, label in ((P, "加工（家族窗口）"), (PS, "加工（严格窗口）")):
    g = DEC[DEC.signal == name].groupby("decile")["ret"].mean() * 100
    rows.append([label] + [f(g[d]) for d in range(1, 11)] + [f(g[10] - g[1])])
T_DEC = table(["规格"] + [f"D{d}" for d in range(1, 11)] + ["D10−D1"], rows)

rows = []
for step, label in (("raw", "原始值"), ("win", "只去极值（MAD 3 倍）"), ("ind", "只去行业"),
                    ("size", "只去市值"), ("win_ind", "去极值 + 去行业"), ("win_size", "去极值 + 去市值"),
                    ("proc", "完整加工（去极值 + 行业 + 市值 + z）")):
    r = DC[(DC.step == step) & (DC.period == "full")].iloc[0]
    per = {p: DC[(DC.step == step) & (DC.period == p)].iloc[0].ls_mean for p in PERIOD_ORDER[1:]}
    rows.append([label, int(r.months), f(r.ls_mean), f(r.ls_t), f(r.ex_mean), f(r.ex_t), f(r.ic_mean), f(r.ic_t)]
                + [f(per[p]) for p in PERIOD_ORDER[1:]])
T_DECOMP = table(["步骤", "月数", "多空", "t", "只做多超额", "t", "IC×100", "t",
                  "2013–2020", "2021–2023", "2024–2026"], rows)

rows = []
for name, label in ((P, "加工（家族窗口）"), (PS, "加工（严格窗口）"), (PA, "加工（对齐对照）")):
    for spec in ("~raw", "~proc", "~close", "~raw27", "~proc27", "~all27"):
        r = R[(R.signal == name) & (R.spec == spec) & (R.period == "full")]
        if len(r):
            r = r.iloc[0]
            rows.append([label, spec, int(r.months), f(r.ls_mean), f(r.ls_t), f(r.ic_mean), f(r.ic_t)])
T_INCR = table(["规格", "残差", "月数", "多空", "t", "IC×100", "t"], rows)

rows = []
for name, label in ((P, "加工"), (P + "~raw", "同样本原始值"), (PS, "加工（严格窗口）"),
                    (PS + "~raw", "严格窗口原始值"), (PA, "加工（对齐对照）"), (PA + "~raw", "对齐对照原始值")):
    for per in PERIOD_ORDER:
        c = C[(C.signal == name) & (C.period == per)]
        if not len(c):
            continue
        c = c.iloc[0]
        rows.append([label, per, int(c.months), f(c.turn_long, 1), f(c.gross_ls), f(c.net_ls), f(c.net_ls_t),
                     f(c.gross_ex), f(c.net_ex), f(c.net_ex_t)])
T_COST = table(["规格", "期间", "月数", "多头换手 %", "毛多空", "净多空", "t", "毛超额", "净超额", "t"], rows)

rows = []
for _, r in CAL.iterrows():
    rows.append([f"`{r.signal}`"] + [f(r[f"m{c}"]) for c in range(1, 13)] + [f(r.nonJan), f(r.nonJan_t), f(r.Jan)])
T_CAL = table(["规格"] + [str(c) for c in range(1, 13)] + ["剔除 1 月", "t", "1 月"], rows)

neu = NEU.set_index("signal").loc[P, "close"]
r2 = {k: f(v, 1) for k, v in R2.items()}

sec13 = f"""
## 13. 追加（12-28）：MomSeason06YrPlus 加工版重测

来源：你 12-28 说"MomSeason06YrPlus这个做加工版，再测一下"。脚本：`exp23_processed.py`（加工 + 回测 + 同样本原始值对照 + 秩残差 + 成本 + 日历月）、`exp23_processed_decomp.py`（把加工的每一步拆开单算）、`exp23_bh_processed.py`（累计 BH）。加工口径 = 生产口径，和 exp17 / exp19 / exp21 加工版完全一样：池内有限值的股票 → MAD 3 倍去极值（每月被截断 1.7%–2.0%，最多 4.1%）→ 申万一级行业哑变量 + 中心化 ln 流通市值 OLS 残差 → z 分数；方向 +1。

三个规格：`MomSeason06YrPlus_proc`（家族版，**计入 BH 家族**）、`MomSeason06YrPlus_proc_strict`（严格窗口，对照，不计入）、`MomSeason06YrPlus_A_proc`（参考月取信号月的对齐对照，不计入）。每个规格都带一个同样本原始值对照 `<规格>~raw`——原始信号在完全相同的股票和月份上算，用来配对比较。

### 13.1 结论

1. **加工版字面过闸门，但只是刚过线。** 全样本等权十分位多空 **+0.51（t 3.03）**，同样本原始值 +0.98（t 3.71）；只做多超额 **+0.30（t 2.55）**，原始 +0.44（3.14）；rank IC **0.97（t 2.58）**，原始 2.13（3.25）。累计 BH：加进去 100 个测试 q 0.0206，替换 97 个 q 0.0239（原始值在"加进去"口径下仍是 0.0029）。
2. **少掉的一半是行业和市值暴露。** 把加工拆开单算（§13.6）：原始 0.98 → 只去行业 0.65（3.60）→ 只去市值 0.69（2.82）→ 完整加工 0.51（3.03）；MAD 去极值本身没有任何影响（0.98）。行业哑变量解释原始信号截面方差的 {r2['industry']}%，市值 {r2['size']}%，合计 {r2['industry+size']}%。也就是说原始信号里约一半的收益来自"哪些行业 / 多大的公司"，不是同月季节性本身。
3. **扣成本后归零。** 月度换手 90%，按项目费率扣完：净多空 **+0.07（t 0.41）**、净只做多超额 **+0.09（t 0.73）**。2013–2020 段加工版多空 +0.24（t 1.30），净 −0.22（−1.24）；2024–2026 段净多空 +0.74（1.64）。
4. **加工后增量更小。** 2017-04 起（27 个因子全部有值）对全部 27 个因子取秩残差：加工版 +0.22（t 1.46），同样本原始值 +0.64（2.64）。
5. **两个对照同样不过关。** 严格窗口加工版 +0.39（t 2.07），对齐对照加工版 −0.12（−0.89）。
6. **建议：只记录，不进候选名单。** 和 DelDRC 加工版同一标准：多空 t 只是刚过 3、只做多超额 t 2.55 不显著、成本后归零、2013–2020 段不显著。ADR-009 候选名单不变（RD #3、RevenueSurprise #4）。

### 13.2 全样本（all_ew）

%%T_MAIN%%

### 13.3 四个加权方式（`MomSeason06YrPlus_proc`，全样本）

%%T_VAR%%

### 13.4 分期间（all_ew）

%%T_PER%%

### 13.5 十分位平均下月收益（all_ew，全样本，%）

%%T_DEC%%

### 13.6 加工逐步拆解（`exp23_processed_decomp.py`）

%%T_DECOMP%%

最后三列是分期间多空。`raw` 和 `proc` 两行与 §13.2 的 `MomSeason06YrPlus_proc~raw` / `MomSeason06YrPlus_proc` 逐位一致（脚本里断言）。

### 13.7 秩残差（`exp23_incr.py` 同一套做法）

%%T_INCR%%

`~raw` / `~proc` = 原始值 / 加工值本身（全样本）；`~close` = 加工值对最相关的 4 个现有因子取残差（`MomSeason06YrPlus_proc` 是 {neu}，相关都在 −1% 左右）；`~raw27` / `~proc27` / `~all27` = 2017-04 起（27 个因子全部有值）的同样本原始值 / 加工值 / 加工值对全部 27 个因子取残差。

### 13.8 扣成本（项目费率，同 §8）

%%T_COST%%

### 13.9 日历月（持有月，多空 %/月）

%%T_CAL%%

加工后 12 个日历月里 10 个为正（原始值 11 个），1 月 +1.18；剔除 1 月后 t 2.46（原始 3.50）。

### 13.10 和现有因子的相关

加工后和现有 27 个因子的截面秩相关全部在 ±3% 以内（最大：sp_ttm −2.1、bp −1.9、gross_margin_ttm 1.7），和原始值的秩相关 92.1%。加工没有把它变成别的东西，只是削掉了行业 / 市值那部分。

### 13.11 局限

- 加工和原始值在同一批股票上算，但加工会改变十分位的成员，所以"加工版 − 原始值"不是严格配对；同样本对照 `<规格>~raw` 才是配对的。
- 成本测算同 §8（无市场冲击、无涨跌停）。
- 2017-04 起的 27 因子残差样本只有 115 个月，2013–2020 段在其中只有 45 个月。

### 13.12 文件

- `research/factor_check/exp23_processed.py`、`exp23_processed_decomp.py`、`exp23_bh_processed.py`
- 输出（不入 git）：`data/exp23_processed_*`、`exp23_processed_log.txt`
"""
for key, val in (("%%T_MAIN%%", T_MAIN), ("%%T_VAR%%", T_VAR), ("%%T_PER%%", T_PER), ("%%T_DEC%%", T_DEC),
                 ("%%T_DECOMP%%", T_DECOMP), ("%%T_INCR%%", T_INCR), ("%%T_COST%%", T_COST),
                 ("%%T_CAL%%", T_CAL)):
    assert sec13.count(key) == 1, key
    sec13 = sec13.replace(key, val)
check(sec13, "doc12 section 13")

t = DOC12.read_text(encoding="utf-8")
assert "## 13. 追加" not in t
t = t.rstrip("\n") + "\n" + sec13
t = insert_after_line_starting(
    t, "   - **严格窗口版（要求 5 年齐全）在相同样本上明显更弱**",
    "   - **加工版重测（§13）：多空 +0.51（t 3.03）、只做多超额 +0.30（t 2.55），扣成本后净 +0.07 / +0.09 归零 → 仍然只记录，不进候选。**")
lines = t.splitlines()
i = next(k for k, ln in enumerate(lines) if ln.startswith("11. **结论**：价格类 0 个候选。"))
anchor = "**MomSeason06YrPlus 是本批唯一值得做加工版重测的信号，等你决定**"
j = lines[i].index(anchor)
lines[i] = lines[i][:j] + "MomSeason06YrPlus 加工版重测已做（§13），结论不变：只记录、不进候选。下一批已定为分析师类 18 个。"
t = "\n".join(lines) + "\n"
t = replace_line_starting(
    t, "- **信号是原始值**：没有去极值 / 中性化 / 标准化。本批没有进候选，所以没有做加工版。",
    "- **信号是原始值**：没有去极值 / 中性化 / 标准化。本批只对 MomSeason06YrPlus 做了加工版（§13），其余 26 个没有做。")
t = replace_line_starting(
    t, "- **MomSeason06YrPlus 是否做加工版重测**",
    "- **MomSeason06YrPlus 加工版重测已做**（§13）：多空 +0.51（t 3.03）、净多空 +0.07（t 0.41）→ 只记录、不进候选名单。是否把它做成一个只在持有月生效的月度调仓因子，等你决定。")
t = replace_line_starting(
    t, "- 上一批留的一个问题还没做：zerotrade / 高换手股",
    "- 上一批留的高换手硬排除已测（`exp24_exclusion.py`，报告见 `factor-check11-2026-12.md` §10）：前 100 里平均每月只有 0.2 只命中，差异不显著 → 不加这条规则。")
DOC12.write_text(t, encoding="utf-8")
print("wrote", DOC12)

# ---------------------------------------------------------------------------------------------------------
# 2. hard exclusion tables
# ---------------------------------------------------------------------------------------------------------
E = pd.read_csv(D / "exp24_exclusion_summary.csv")
H = pd.read_csv(D / "exp24_exclusion_hits.csv")
RULE_LABEL = {"ex05_pool": "`ex05_pool`（池内最高 5%）", "ex10_pool": "`ex10_pool`（池内最高 10%，主规则）",
              "ex20_pool": "`ex20_pool`（池内最高 20%）", "ex10_mkt": "`ex10_mkt`（全市场最高 10%）",
              "ex10_turn20": "`ex10_turn20`（面板 turn_20 的同规则）",
              "low10_pool": "`low10_pool`（诊断：最低 10%）"}

rows = []
for rule in RULE_LABEL:
    d = H[H.rule == rule]
    if not len(d):
        continue
    has = d[d.n_flag > 0]
    rows.append([RULE_LABEL[rule], len(d), f(d.n_flag.mean(), 1), f((d.n_flag > 0).mean() * 100, 0),
                 int(d.n_flag.max()), f(d.flag_excess.mean() * 100),
                 f(nw_tstat(d.flag_excess.dropna().to_numpy())), len(has), f(has.flag_minus_rest.mean() * 100),
                 f(nw_tstat(has.flag_minus_rest.to_numpy()))])
T_HITS = table(["规则", "月数", "平均命中只数", "有命中的月份 %", "最多命中", "命中股下月超额 %", "t",
                "有命中的月数", "命中 − 保留 %/月", "配对 t"], rows)

rows = []
for rule in RULE_LABEL:
    for mode in ("refill", "drop"):
        e = E[(E.rule == rule) & (E.mode == mode) & (E.period == "full")]
        if not len(e):
            continue
        e = e.iloc[0]
        rows.append([RULE_LABEL[rule], mode, int(e.months), f(e.ret), f(e.excess), f(e.excess_t),
                     f(e.diff_vs_base), f(e.diff_t), f(e.diff_cost), f(e.turnover, 1), f(e.mdd, 1), f(e.n, 1)])
T_EFULL = table(["规则", "执行", "月数", "月均收益", "超额", "t", "对基线差", "配对 t", "扣成本后差",
                 "换手 %", "最大回撤 %", "平均只数"], rows)

rows = []
for per in ("full", "2013-01+", "2017-04+", "2021-01+"):
    for rule in ("ex10_pool", "ex20_pool", "ex10_mkt"):
        for mode in ("refill", "drop"):
            e = E[(E.rule == rule) & (E.mode == mode) & (E.period == per)]
            if not len(e):
                continue
            e = e.iloc[0]
            rows.append([per, RULE_LABEL[rule], mode, int(e.months), f(e.excess), f(e.excess_t),
                         f(e.diff_vs_base), f(e.diff_t), f(e.diff_cost), f(e.turnover, 1)])
T_EPER = table(["期间", "规则", "执行", "月数", "超额", "t", "对基线差", "配对 t", "扣成本后差", "换手 %"], rows)

sec10 = f"""
## 10. 追加（12-28）：高换手硬排除（`exp24_exclusion.py`）

来源：你 12-28 说"上组留的那个也测一下"。上一组（exp22）的结论是 zerotrade / 换手类信号都是现有 `turn_20` 的镜像，所以留下的不是"再找一个因子"，而是一个操作问题：**永远不买月换手最高的 10%，对前 100 组合有没有好处？**

**组合框架**（和 exp5 / exp12 同一个复现）：27 个加工因子家族等权合成 → 取合成得分最高的 100 只 → 等权 → 月度调仓；收益 = 持仓 `ret_1m_oo` 的均值；基准 = 池内等权；成本 = 每单位换手 0.10%。月换手 = 当月成交量 / 月末总股本（`data3/monthly_trading.csv` + `data4/share_capital.csv`，和 exp22 同一构造）。t 月末按 t 月换手定规则，赚 t+1 月的收益。

**规则**：`ex05_pool` / `ex10_pool` / `ex20_pool` = 池内月换手最高的 5% / 10% / 20%；`ex10_mkt` = 全市场有换手数据的股票里最高的 10%（OSAP 式的全市场切分）；`ex10_turn20` = 用面板自己的 `turn_20` 做同一条规则（稳健性：结果取决于度量还是规则）；`low10_pool` = 诊断，反过来排除换手**最低**的 10%。每条规则两种执行：`refill`（剔除后从下一名补齐到 100 只，补进来的也不能是被规则打中的）和 `drop`（剔除后剩余等权）。

**基线**（250 个月）：月均 2.61%、基准 1.35%、超额 1.26%（t 8.96）、月换手 62.0%、最大回撤 −65.2%——和 `exp5.log` 逐位一致。

### 10.1 结论

1. **主规则 `ex10_pool` 几乎打不到组合。** 平均每月只命中 0.2 只，81% 的月份一只都没有，最多 5 只。有命中的 47 个月里，命中股下月超额 −0.03%（t −0.02），相对保留组合 −1.04%/月（配对 t −0.67）。组合超额与基线的差 +0.00~+0.01%/月，不显著。
2. **放宽阈值也救不了。** `ex20_pool` 平均每月命中 1.7 只、72% 的月份有命中，命中股 −1.15%（配对 t −1.70）；对基线差 +0.02%（t 1.84），扣成本后 +0.02%。`ex05_pool` 平均 0.1 只，只有 5% 的月份有命中。
3. **全市场切分 `ex10_mkt` 的命中股确实更差，但对组合没用。** 命中股相对保留组合 −2.78%/月（配对 t −2.43，89 个月有命中），但平均只命中 0.6 只，组合差异 +0.01%（t 1.79）。
4. **换成面板 `turn_20` 结果一样**（+0.01%，t 1.09）——说明结论和度量无关。面板里 `turn_20` 的方向是"值越高换手越低"（与月换手秩相关 −0.61），脚本里已把符号校正回来。
5. **诊断 `low10_pool` 说明组合本身就在吃低换手溢价。** 换手最低的 10% 平均占持仓 15.6 只，它们下月超额 +0.96%（t 3.70）；剔除它们并补位后对基线差 +0.02%（t 0.44），也不显著。
6. **结论：不加这条硬排除规则。** 合成得分里的 `turn_20` / `turn_vol_20` / `amihud_20` 已经让前 100 基本避开高换手股，规则在八成的月份是空操作，剩下月份的改进量级是 0.01%/月。

### 10.2 命中情况

%%T_HITS%%

"命中股下月超额"是所有月份的均值（无命中月不计）；"命中 − 保留"只在有命中的月份算，配对 t 用 Newey-West（3 阶）。

### 10.3 各规则对基线（全样本 250 个月）

%%T_EFULL%%

"扣成本后差" = 对基线差 − 换手差 × 0.10%。`drop` 的平均只数少于 100 是因为被剔除后不补位。

### 10.4 主规则分期间

%%T_EPER%%

其余规则（`ex05_pool`、`ex10_turn20`、`low10_pool`）的四个期间见 `data/exp24_exclusion_summary.csv`。

### 10.5 局限

- 只测了"月换手"这一个口径；用日频换手（`turn_20` 原始定义）只是近似。
- 前 100 组合本身换手 62%/月，这条规则的边际影响天然很小；结论不能推广到换手更高的小市值组合。
- `drop` 执行方式下持仓不足 100 只（`ex20_pool` 平均 98 只、`low10_pool` 平均 84 只），和基线不完全可比。

### 10.6 文件

- `research/factor_check/exp24_exclusion.py`
- 输出（不入 git）：`data/exp24_exclusion_{{hits,summary}}.csv`、`exp24_exclusion_log.txt`
"""
for key, val in (("%%T_HITS%%", T_HITS), ("%%T_EFULL%%", T_EFULL), ("%%T_EPER%%", T_EPER)):
    assert sec10.count(key) == 1, key
    sec10 = sec10.replace(key, val)
check(sec10, "doc11 section 10")

t = DOC11.read_text(encoding="utf-8")
assert "## 10. 追加" not in t
t = t.rstrip("\n") + "\n" + sec10
t = insert_after_line_starting(
    t, "- 本批 0 个候选；zerotrade 三个（方向相反）",
    "- **上一批留的高换手硬排除已测（§10）**：前 100 里平均每月只打中 0.2 只、81% 的月份空操作，差异不显著 → 不加这条规则。")
DOC11.write_text(t, encoding="utf-8")
print("wrote", DOC11)

# ---------------------------------------------------------------------------------------------------------
# 3. ledger row
# ---------------------------------------------------------------------------------------------------------
row = ("| ✅ | 峨眉峰第十二组补充：MomSeason06YrPlus 加工版重测 + 高换手硬排除（12-28 研究完成） | "
       "你 12-28 说\"1. MomSeason06YrPlus这个做加工版，再测一下。2. 一下组做分析师类18个。3. 上组留的那个也测一下\"。"
       "**加工版**（`exp23_processed.py`、`exp23_processed_decomp.py`、`exp23_bh_processed.py`，报告 `factor-check12-2026-12.md` §13）："
       "生产口径（MAD 3 倍去极值 → 申万一级行业 + ln 流通市值中性化 → z 分数）。"
       "多空 +0.51（t 3.03，同样本原始值 0.98 / 3.71）、只做多超额 +0.30（2.55，原始 0.44 / 3.14）、IC 0.97（2.58，原始 2.13 / 3.25）；"
       "累计 BH 加进去 100 个 q 0.0206、替换 97 个 q 0.0239。"
       "逐步拆解：MAD 去极值无影响（0.98），只去行业 0.65（3.60）、只去市值 0.69（2.82）、完整加工 0.51（3.03）"
       "——行业解释原始信号截面方差 8.5%、市值 1.8%。"
       "扣项目费率后净多空 +0.07（0.41）、净只做多 +0.09（0.73）；2013–2020 段 +0.24（1.30）、净 −0.22（−1.24）；"
       "2017-04 起对全部 27 个因子残差 +0.22（1.46，原始值 0.64 / 2.64）；严格窗口加工版 +0.39（2.07）、对齐对照加工版 −0.12（−0.89）。"
       "**建议只记录、不进候选名单**（同 DelDRC 加工版的处理），等你确认。"
       "**高换手硬排除**（`exp24_exclusion.py`，报告 `factor-check11-2026-12.md` §10）："
       "exp5 / exp12 的前 100 等权组合（基线 250 个月超额 1.26%、t 8.96、换手 62.0%、最大回撤 −65.2%，与 `exp5.log` 一致），"
       "月换手 = 当月成交量 / 月末总股本。"
       "\"永不买月换手最高的 10%\"在池内平均每月只打中 0.2 只、81% 的月份空操作，命中股下月超额 −0.03%（t −0.02）；"
       "5% / 20% / 全市场 / turn_20 四种变体同样不显著（对基线差 +0.00~+0.02%/月）；"
       "反过来剔除最低换手 10%（诊断）平均打中 15.6 只，被打中的下月超额 +0.96%（t 3.70），说明组合本身就在吃低换手溢价。"
       "**结论：不加这条硬排除规则。** |")
lines = LEDGER.read_text(encoding="utf-8").splitlines()
hits = [i for i, ln in enumerate(lines) if ln.startswith("| ✅ | 峨眉峰第十二组：OSAP 价格类信号回测")]
assert len(hits) == 1, hits
lines.insert(hits[0] + 1, row)
LEDGER.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("wrote", LEDGER, f"({len(lines)} lines)")
