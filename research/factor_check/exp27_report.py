"""Experiment 27c (2026-12-29): write docs/research/factor-check15-2026-12.md (the OSAP Options batch).

The nine Cat.Data = Options predictors of SignalDoc 2026.10 are single-stock option signals.  This batch has no
backtest: the script collects what the signals need (SignalDoc), what the server holds
(data/exp27_option_inventory.csv, data/exp27_facts.json from exp27_export_options.py) and what the exchanges list
today (data/exp27_exchange_underlyings.json from exp27_exchange_check.py), and writes the report from them, so
that no number is typed by hand.

Usage: python exp27_report.py
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
D = HERE / "data"
DOC = ROOT / "docs" / "research" / "factor-check15-2026-12.md"

# what each signal needs as input, read off SignalDoc's Detailed Definition (qualitative, no numbers)
NEEDS = {
    "CPVolSpread": "个股平值认购隐含波动率 − 个股平值认沽隐含波动率",
    "dVolCall": "个股 30 天到期、delta 0.5 的认购隐含波动率的月度一阶差分",
    "dVolPut": "同上，认沽",
    "dCPVolSpread": "dVolCall 与 dVolPut 之差（SignalDoc 的 LongDescription 写“认沽变化 − 认购变化”，"
                    "Detailed Definition 写“dVolCall 和 dVolPut 之差”，两者符号相反，原文代码没下载到）",
    "OptionVolume1": "个股期权月成交量（认购 + 认沽）÷ 个股月成交量",
    "RIVolSpread": "个股过去 30 天已实现波动率 − 个股平值隐含波动率",
    "SmileSlope": "个股 30 天到期、delta ±0.5 的认沽隐含波动率 − 认购隐含波动率",
    "OptionVolume2": "OptionVolume1 ÷ 过去 6 个月 OptionVolume1 的均值",
    "skew1": "个股 10–60 天到期、最接近平值的认沽隐含波动率 − 最接近平值的认购隐含波动率",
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
    print(f"{name}: {len(lines)} lines, {sum(1 for ln in lines if ln.startswith('|'))} table lines, 0 malformed")


def main() -> None:
    sd = pd.read_csv(ROOT / "research" / "osap" / "SignalDoc.csv")
    inv = pd.read_csv(D / "exp27_option_inventory.csv")
    facts = json.loads((D / "exp27_facts.json").read_text(encoding="utf-8"))
    ex = json.loads((D / "exp27_exchange_underlyings.json").read_text(encoding="utf-8"))
    n_add = len(pd.read_csv(D / "exp26_bh_combined_add.csv"))
    n_rep = len(pd.read_csv(D / "exp26_bh_combined_replace.csv"))

    o = sd[sd["Cat.Data"] == "Options"].copy()
    o = o.rename(columns={"Stock Weight": "stock_weight", "LS Quantile": "ls_quantile", "T-Stat": "t_stat",
                          "Signal Rep Quality": "rep_quality"})
    assert len(o) == 9 and (o["Cat.Signal"] == "Predictor").all(), len(o)
    assert set(o.Acronym) == set(NEEDS), sorted(set(o.Acronym) ^ set(NEEDS))
    n_pred = int((sd["Cat.Signal"] == "Predictor").sum())
    n_by_cat = sd[sd["Cat.Signal"] == "Predictor"]["Cat.Data"].value_counts()

    assert len(inv) == facts["n_underlyings"] == 8
    assert facts["n_underlyings_in_security_master"] == 0, "an option underlying is in security_master"
    assert facts["n_sse_underlyings"] == 5 and facts["n_cffex_underlyings"] == 3
    assert facts["n_contracts_total"] == facts["n_call_contracts"] + facts["n_put_contracts"]
    assert ex["n_stock_like_underlyings"] == 0, ex["all_underlyings"]
    assert len(ex["sse"]["underlyings"]) == 5 and len(ex["szse"]["underlyings"]) == 4
    assert set(ex["sse"]["underlyings"][i]["underlying"] for i in range(5)) == set(
        inv[inv.exchange == "SSE"].underlying), "SSE underlyings on the exchange and in our tables differ"
    assert n_add == 105 and n_rep == 102, (n_add, n_rep)

    T_SIG = table(["信号", "Sign", "出处", "权重", "分位", "原文 t", "需要的输入"], [
        [f"`{r.Acronym}`", f"{'+' if r.Sign > 0 else '−'}1", f"{r.Authors} {int(r.Year)} {r.Journal}",
         r.stock_weight, f(r.ls_quantile, 1), f(r.t_stat), NEEDS[r.Acronym]] for r in o.itertuples()])
    T_INV = table(["交易所", "标的", "起始日", "截止日", "交易日数", "合约数", "日线行数", "有成交量", "有持仓量",
                   "风险指标行数", "有 IV", "分钟汇总交易日"], [
        [r.exchange, r.underlying, r.first_date, r.last_date, f"{int(r.n_sessions):,}", f"{int(r.n_contracts):,}",
         f"{int(r.n_bar_rows):,}", f"{int(r.n_volume):,}", f"{int(r.n_open_interest):,}", f"{int(r.n_risk_rows):,}",
         f"{int(r.n_iv):,}", f"{int(r.n_minute_sessions):,}"] for r in inv.itertuples()])
    T_EX = table(["交易所", "交易日", "标的", "名称", "合约数 / 当日成交量（张）"], (
        [[f"上交所", ex["sse"]["session"], r["underlying"], r["name"], f"{int(r['contracts']):,} 个合约"]
         for r in ex["sse"]["underlyings"]]
        + [[f"深交所", ex["szse"]["session"], r["underlying"], r["name"],
            f"{int(r['volume']):,}（持仓 {int(r['open_interest']):,}）"] for r in ex["szse"]["underlyings"]]))
    sse_iv = inv[inv.exchange == "SSE"]
    sse_vol = int(sse_iv.n_volume.sum())
    sse_min = int(sse_iv.n_minute_sessions.min())
    cffex = inv[inv.exchange == "CFFEX"]
    cffex_vol = int(cffex.n_volume.sum())
    cffex_rows = int(cffex.n_bar_rows.sum())
    sse_call, sse_put = ex["sse"]["n_call_contracts"], ex["sse"]["n_put_contracts"]

    text = f"""# 因子体检第十五组：OSAP 期权类信号（2026-12-29）

来源：你 12-29 说"好的，继续测下一批，Options 9个"。SignalDoc 2026.10 里 Cat.Data = Options 的 {len(o)} 个 predictor。

脚本（`research/factor_check/`）：`exp27_export_options.py`（服务器期权表清单，只读）、`exp27_exchange_check.py`（交易所今日挂牌合约）、`exp27_report.py`（生成本文）。输出在 `data/`：`exp27_*`。

## 结论先说

1. **{len(o)} 个全部做不了，而且不是"缺数据可以买"的那种——A 股场内没有个股期权。** 0 个计入 BH 家族，累计家族仍是 {n_add} 个（加进去）/ {n_rep} 个（替换），ADR-009 候选名单不变（RD #3、RevenueSurprise #4）。
2. **这 {len(o)} 个信号全部是个股层面的期权信号**：个股自己的认购 / 认沽隐含波动率、个股期权成交量 ÷ 股票成交量。原文用的是 OptionMetrics 的个股期权数据。
3. **交易所今天挂牌的期权没有一只个股**：上交所 {len(ex['sse']['underlyings'])} 只 ETF（{ex['sse']['rows']:,} 个合约，{sse_call} 认购 + {sse_put} 认沽），深交所 {len(ex['szse']['underlyings'])} 只 ETF，加中金所 3 个股指期权产品（沪深 300、中证 1000、上证 50）。
4. **我们库里的期权数据也只有这 8 个标的**（5 只上交所 ETF + 3 个中金所股指产品），{facts['n_contracts_total']:,} 个合约；服务器 `security_master` 里的 {"、".join(f"{v:,} 只 {k}" for k, v in facts['security_master_types'].items())} 没有一只是期权标的。
5. **不能拿 ETF 期权代替**：ETF 期权一个标的只有一组数，OSAP 的检验是股票横截面上的分位组合，9 个标的凑不出横截面。这是数据不存在，不是"A 股不成立"。

## 1. {len(o)} 个信号各自要什么

%%T_SIG%%

SignalDoc 的 2026.10 版一共 {n_pred} 个 predictor，按数据类别分：{"、".join(f"{k} {int(v)}" for k, v in n_by_cat.items())}。期权类 {len(o)} 个里有 {int((o.rep_quality == '1_good').sum())} 个标为 1_good、{int((o.rep_quality == '2_fair').sum())} 个 2_fair，原文 t 最高的是 `SmileSlope`（{f(o.loc[o.Acronym == 'SmileSlope', 't_stat'].iloc[0])}）和 `dCPVolSpread`（{f(o.loc[o.Acronym == 'dCPVolSpread', 't_stat'].iloc[0])}）——美股上这是很硬的结果，但都建立在个股期权上。

## 2. 我们有什么期权数据

服务器 `data/market.duckdb` 的期权表（{'、'.join(f'`{t}`' for t in facts['option_tables'])}）：

%%T_INV%%

- **上交所 5 只 ETF**：日线（开高低收）从 {sse_iv.first_date.min()} 起；风险指标（Delta、Gamma、Theta、Vega、Rho、IV）覆盖 {int(sse_iv.n_risk_rows.sum()):,} 行；**成交量和持仓量在日线表里全为空**（{sse_vol:,} 行有值），只有分钟线汇总的那 {sse_min} 个交易日有。
- **中金所 3 个股指期权**：日线 {cffex_rows:,} 行，成交量、持仓量、结算价、交易所 Delta 都有（{cffex_vol:,} 行），没有 IV（`option_risk` 只存上交所）。
- **深交所的 ETF 期权我们没有**（期权页上线时没找到免费的逐合约历史数据），不影响这一批的结论。

## 3. 交易所今天挂牌的期权

%%T_EX%%

上交所的数字来自今天的合约列表（`ak.option_current_day_sse`，{ex['sse']['rows']:,} 行），深交所来自 {ex['szse']['session']} 的每日统计（`ak.option_daily_stats_szse`）。脚本按代码前缀判断过：{ex['n_underlyings']} 个标的里像股票代码的（60 / 00 / 30 开头）有 {ex['n_stock_like_underlyings']} 个。

## 4. 为什么不能拿 ETF 期权代替

- **横截面不存在**。`CPVolSpread` 这类信号要在几千只股票上各算一个"认购 IV − 认沽 IV"再分十档；ETF 期权只有 {ex['n_underlyings']} 个标的、每个标的一组数。
- **落到指数成分股上是另一个信号**。"沪深 300 成分股都套用沪深 300 股指期权的 IV"之类的构造不是 OSAP 的信号，本文没有测；而且股指期权在我们的库里最早只到 {cffex.first_date.min()}（IO），上证 50 股指期权 {cffex[cffex.underlying == 'HO'].first_date.iloc[0]}、中证 1000 股指期权 {cffex[cffex.underlying == 'MO'].first_date.iloc[0]}，样本比因子面板短得多。
- **港股有个股期权，但不是我们的池子**。港交所 2026 年 11 月 9 日新增了 12 只股票期权类别（周度和月度到期都有），正股是在港交所上市的股票；我们的因子面板是 A 股，池子、交易成本、融券规则都不一样。

## 5. 局限

- **"A 股没有个股期权"是截至 2026-12-29 的事实**，依据是 §3 的当日挂牌合约，不是公告检索。我另外查过上交所期权专栏，没有看到推出个股期权的公告（上交所 2026 年的动作是 6 月修订《证券公司股票期权经纪业务指南》，12 月的公告仍是上证 50 / 沪深 300 / 中证 500 三只 ETF 期权的做市商名单），但我没有逐条翻交易所公告，不排除以后会推。
- **本批没有任何回测**，所以没有 IC、没有分期间、没有加工版；上面的表只是数据和口径的核对。
- `dCPVolSpread` 的定义在 SignalDoc 里有歧义（见 §1），要正经做还得先拿到 OSAP 源码。

## 6. 文件与下一步

- `research/factor_check/exp27_export_options.py`、`exp27_exchange_check.py`、`exp27_report.py`
- 输出（不入 git）：`data/exp27_option_inventory.csv`、`data/exp27_facts.json`、`data/exp27_exchange_underlyings.json`

**没做的 / 下一步**：

- 本批 0 个候选、0 个计入 BH，结论是"数据不存在"。
- 按第十四组报告的清单，OSAP 331 个里还没测的：会计类约 30 个、13F 8 个、Other 12 个、交易类 3 个。下一批做哪簇，等你定。
"""
    for key, val in (("%%T_SIG%%", T_SIG), ("%%T_INV%%", T_INV), ("%%T_EX%%", T_EX)):
        assert text.count(key) == 1, key
        text = text.replace(key, val)
    check(text, "factor-check15")
    DOC.write_text(text, encoding="utf-8")
    print("wrote", DOC, f"({len(text.encode('utf-8')) / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
