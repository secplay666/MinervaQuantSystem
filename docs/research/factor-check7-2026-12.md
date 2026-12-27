# 因子体检第七组：OSAP 会计类第二批回测（2026-12-27）

来源：Chen & Zimmermann (2022) 开源因子库（OSAP）的第三批 10 个信号（外部融资 / 质量 / 估值 / 困境），见 `docs/research/factor-check4-2026-12.md` §5.5 的建议顺序。你 12-27 说"继续做下一批"。

第三批：**PS（Piotroski F-score）、OScore（Ohlson O-score）、EntMult、CBOperProf、OPLeverage、NetDebtFinance、ShareIss1Y、CompositeDebtIssuance、XFIN、RD**。

脚本 `research/factor_check/exp16_osap_accounting2.py`（信号 + 回测）、`exp16_diag.py`（IC、换手、相关）、`exp16_incr.py`（对最相关的现有因子做秩回归取残差后再测）；数据 `data4/` 新增 `fin_income_fy2.csv`（利润表补充字段）、`share_capital.csv`、`dividends.csv`，与 `fin_{balance,income,cashflow}_fy.csv` 一起由服务器只读查询经 ssh 标准输出拉回（不入 git）。输入 `data/panel.npz`、`data3/daily_close.npz`、`data4/`。输出在 `data/`：`exp16_signals.npz`、`exp16_raw.npz`、`exp16_monthly.csv`、`exp16_summary.csv`、`exp16_deciles.csv`、`exp16_bh_ls.csv`、`exp16_ic.csv`、`exp16_ic_summary.csv`、`exp16_bh_ic.csv`、`exp16_corr_existing.csv`、`exp16_corr_signals.csv`（对称化后 `exp16_corr_signals_sym.csv`）、`exp16_incr.csv`、`exp16_bh_combined.csv`、`exp16_log.txt`、`exp16_diag_log.txt`、`exp16_incr_log.txt`。

## 结论先说

1. **10 个里只有 RD 一个干净地过 ADR-009 闸门（|t|>3 或 BH q<0.05），记作候选因子；OScore 靠 BH q 过线但 IS 弱、大半是杠杆+盈利的镜像；PS 只在批内 BH 过线（全库 BH q 0.14），不记。** 全样本等权十分位多空（方向已按 OSAP 的 Sign 乘好，%/月，NW t）：RD +1.26（t 3.67）、PS +1.01（2.45）、OScore +0.86（2.96）、CBOperProf +0.54（1.52）、OPLeverage +0.40（2.25）、EntMult +0.34（0.51）、ShareIss1Y +0.11（0.51）、NetDebtFinance −0.26（−1.01）、XFIN −0.44（−1.11）、CompositeDebtIssuance −0.86（−1.50）。
2. **BH q（全样本多空 t）**：批内 10 个 —— RD 0.002、OScore 0.016、PS 0.048、OPLeverage 0.061，其余 ≥ 0.22。**累计到 OSAP 全部 28 个信号**（第一批 7 + 对照 3、第二批 8 + 对照 2、第三批 10；含对照共 30 个）—— RD 0.007、OScore 0.047（28 个 OSAP 口径 0.044）、PS 0.143、OPLeverage 0.182。IC 的累计 BH q：OScore 0.000、RD 0.000、CBOperProf 0.001、PS 0.004、EntMult 0.020、OPLeverage 0.061。
3. **RD（研发费用 / 总市值）是这批唯一各项都像样的**：多空 +1.26%/月（t 3.67，胜率 63.5%），只做多超额 +0.60（t 2.37），IC 4.07%（t 4.56，胜率 64.4%），换手 17.8%；三个子期多空都为正且后两期强（2018–2020 +0.36 / 2021–2023 +1.54（t 2.91）/ 2024–2026 +1.87（t 2.82）），IC 1.37 / 5.56（3.35）/ 5.18（3.99）。十分位大体单调（D1 −0.34 → D10 +0.92）。**但**：市值加权后只剩 +0.39（t 0.82），剔最小 20% 后 +1.04（3.11），大市值组 +0.81（2.03）；和 `sp_ttm` 相关 0.41、`bp` 0.32。对 `sp_ttm`+`bp` 取秩残差后多空 +0.84（t 2.55）、IC 2.32（t 3.02）；对全部 27 个现有因子取残差后 +0.69（t 2.23）、IC 1.82（2.57），OOS 残差多空 +1.23（2.33）、IC 2.62（2.72）——增量是真的，但 IS（2021–2023）残差多空只有 +0.42（t 0.66）。样本只有披露了研发费用的公司（池内中位 1,631 只，约 95%）。
4. **OScore（Dichev 1998 的二元破产风险信号）**：多空 +0.86%（t 2.96），IC 4.09%（t 6.70，胜率 76.9%），换手 11.4%；只做多超额只有 +0.08（t 2.88，因为"好"组占 70%、超额波动很小）。**子期不稳**：2018–2020 +1.45（t 3.53），2021–2023（IS）+0.29（t 0.64），2024–2026 +0.88（t 1.54）；IC 三期都显著（5.28 / 2.96 / 4.11）。大市值组多空 −0.23（t −0.34）。和 `leverage` 相关 0.44、`roa_ttm` 0.34、`ep_ttm` 0.29、`dy_ttm` 0.25、`gross_margin_ttm` 0.23、`ln_float_mcap` −0.21；对 `leverage`+`roa_ttm` 取残差后 +0.84（t 2.18）、IC 2.38（3.80），对全部 27 个取残差后只剩 +0.38（t 1.46）、IC 0.84（1.96）。本质是"高杠杆、亏损、小市值"的尾部风险，不是独立的新信息。
5. **PS（Piotroski F-score，只在最高 BM 五分位内）**：多空 +1.01%（t 2.45），IC 3.29%（t 3.44），只做多超额 +0.50（t 2.31）；三个子期多空都为正（0.65 / 1.16 / 1.20）但 t ≤ 1.74，IC 2.78–3.87。池内只有 ~318 只（最高 BM 五分位），每月 2026-06 不足 200 只被跳过（102 个月）。和 `cfp_ttm` 0.30、`accruals` 0.21；对 `cfp_ttm`+`accruals` 残差 +0.36（t 1.24），对全部 27 个残差 +0.57（t 2.35，IC 1.30，t 1.71）。全库 BH q 0.14。不够格。
6. **CBOperProf 值得记一笔但不是候选**：多空 +0.54（t 1.52）不显著，IC 3.12%（t 3.87，批内 BH q 0.000，累计 0.001）；收益全在 2018–2020（多空 +1.53，t 4.24；IC 5.85），2021–2023 多空 −0.29、IC 1.06，2024–2026 +0.43、IC 2.58（2.08）。有意思的是对全部 27 个现有因子取残差后多空 +0.66（t 3.20）、IC 1.64（2.98）——全样本增量还在，但同样主要来自 2018–2020（IS 残差 0.63，t 1.58；OOS 0.57，t 1.39）。和 `roa_ttm` 0.37、`gross_margin_ttm` 0.35、`leverage` 0.30。
7. **其余 6 个不成立**：EntMult 多空 0.34（0.51）但 IC 4.45（2.84）——和 `ep_ttm` 0.53、`bp` 0.52、`sp_ttm` 0.49、`cfp_ttm` 0.42 高度重叠，残差归零（+0.05）；OPLeverage 多空 0.40（2.25）、IC 1.21（2.36）——就是 `sp_ttm`（0.53）/ `gross_margin_ttm`（−0.48）的翻版，残差 +0.22（0.62）；NetDebtFinance、ShareIss1Y、CompositeDebtIssuance（只有 56 个月，2022-03 起）、XFIN 四个外部融资类多空全不显著（|t| ≤ 1.50），OSAP 在美股是强信号（t 5.7–8.6），在 A 股没有。
8. **外部融资类彼此相关高**：NetDebtFinance–XFIN 0.54、NetDebtFinance–CompositeDebtIssuance 0.42、XFIN–CompositeDebtIssuance 0.38、PS–XFIN 0.40、PS–NetDebtFinance 0.37（PS 的第 4 条应计项和第 9 条不增发与融资流同向）；RD 和 OPLeverage 0.27、EntMult 0.21、CBOperProf 0.18。PS 和 OScore 同月重叠样本不够，相关算不出。
9. **结论**：RD 记作候选因子（按 ADR-009 进候选名单，不进 `"factors":"all"`，等你看要不要做成加工版 / 再看市值加权的问题）；OScore、PS 只记录，不做候选；其余 7 个不做。下一步可以补原清单里剩下的可选信号（EarningsSurprise、RevenueSurprise、ChTax、CompEquIss、NetEquityFinance、ShareIss5Y），或会计类改中报半年频扩样本；等你定。

## 1. 信号定义与和 OSAP 的差别

年报行（report_type = 年报）、一般行业公司（company_type = G，金融 B/S/I 不在此表，等于 OSAP 剔金融）；时点按 ADR-004（`fundamentals/pit.py`：version 1 从 notice_date，version ≥ 2 从 max(notice_date, update_date)）；每个月末取"可用日 ≤ 月末交易日"的最新财年报表，滞后取上一财年（`l12`）/ 五年前（`l60`）的报表。2016 年报是库里最早的（没有 2015 年报），需要上年的信号从 FY2017 年报起：PS 2018-04 起 102 个月、OScore / CBOperProf / NetDebtFinance / RD 2018-03 起 104 个月、CompositeDebtIssuance 要五年（FY2021 年报起）2022-03 起 56 个月；EntMult / OPLeverage / ShareIss1Y / XFIN 不需要上年报表，2017-04 起 115 个月（2026-11 月末的年报还没公告，所有信号到 2026-10 止）。

市值：`mve = uclose_m（data3/daily_close.npz，月末未复权收盘）× total_shares（share_capital 按 change_date ≤ 月末）`，池内覆盖率 100%。总股本（含限售）而不是流通股本，对应 Compustat 的 `mve_permco` / CRSP 的 `shrout`。

字段映射（Compustat → 我们的字段；库里"零余额"存成 NULL，缺失记 0 的项按 OSAP 的做法处理）：

| Compustat | 我们的字段 | 说明 |
|---|---|---|
| at / lt / act / lct / che | total_assets / total_liabilities / current_assets / current_liabilities / cash | che 只含货币资金（Compustat 含短期投资） |
| dltt | long_loans + bonds_payable | 长期借款 + 应付债券（各缺失记 0）；缺一年内到期的非流动负债 |
| dlc | short_loans | 短期借款（缺失记 0） |
| ceq | parent_equity − other_equity_instruments | 同生产 `book`（other 缺失时用 preferred + perpetual） |
| rect / invt | accounts_receivable / inventory | 缺失记 0 |
| sale / cogs | revenue / operate_cost | |
| xsga | sale_expense + manage_expense | 缺失记 0 |
| xrd | research_expense | |
| ib / oancf / fincf | net_profit / operating_cash_flow / financing_cash_flow | ib 是含少数股东的全部净利润 |
| fopt | operating_cash_flow（缺失不补） | 我们没有"营业利润(经营现金流口径)"，用经营现金流 |
| oibdp | operate_profit + finance_expense + depreciation + amortization | 营业利润 + 财务费用 + 折旧 + 摊销（近似 EBITDA） |
| tempebit | total_profit + finance_expense | 利润总额 + 财务费用（txt、xint 记 0） |
| txt / xint / xpp / drc / drlt / ap / xacc / dc | 0 | 库中没有对应字段 |
| shrout | share_capital.total_shares | 原始总股本；送转用 dividends 的 bonus/transfer 复权 |
| mve_permco | uclose_m × total_shares | 总市值 |
| prc | uclose_m | 未复权月末收盘 |
| sic | 申万一级（ind2_names 前 6 位） | 只用于 OScore 的行业剔除 |

| 信号 | OSAP 原定义（按仓库 `Predictors/*.py` 逐行对照） | 我们的实现 | 差别 |
|---|---|---|---|
| PS | Piotroski (2000) F-score 9 条：p1 ib>0；p2 fopt>0（fopt 缺失用 oancf）；p3 ROA 同比升；p4 fopt−ib>0；p5 长期负债率同比降；p6 流动比率同比升；p7 tempebit/sale 同比升（= ib+txt+xint）；p8 资产周转率同比升；p9 shrout 12 个月没增加（shrout_{t−12} − shrout_t ≥ 0）；需 fopt/ib/at/dltt/sale/act/lct/tempebit/shrout 齐全；过滤 ceq>0，BM = log(ceq/mve) 当月全市场五分位只留第 5 组；方向 +1 | 同，fopt = 经营现金流，tempebit = total_profit + finance_expense；p7 照抄 OSAP/Stata 的写法（分子用当期 tempebit 对上年 sale）；p9 用原始 total_shares；BM 五分位在全截面（有 BM 的全部股票）上分 | OSAP 里缺上年数据时 Stata NaN→inf 让指标记 0（p9 记 1），我们要求上年报表和 12 个月前的股本存在才算，否则缺失；txt、xint 记 0；BM 五分位是"全市场"而不是"池内"；送转导致的股本增加照 OSAP 计入 p9（不做复权） |
| OScore | Ohlson O-score：−1.32 − 0.407·log(at/gnpdefl) + 6.03·lt/at − 1.43·(act−lct)/at + 0.076·lct/act − 1.72·I(lt>at) − 2.37·ib/at − 1.83·fopt/lt + 0.285·I(ib+ib_lag12<0) − 0.521·(ib−ib_lag12)/(|ib|+|ib_lag12|)；fopt 缺失用 oancf；剔 sic 4000–4999 和 >5999；当月十分位：第 10 组 = 1（坏）、1–7 组 = 0、8–9 组缺失；方向 −1（好 − 坏） | 同，fopt = 经营现金流；去掉 gnpdefl（同月所有股票同一个常数，对当月十分位排序无影响）；行业剔除用申万一级近似：410000 公用事业、420000 交运、430000 房地产、460000 社会服务、510000 综合、710000 计算机、720000 传媒、730000 通信、760000 环保；价格过滤 uclose_m ≥ 5；十分位在有 OScore 的全部股票上分 | sic 用申万一级近似；gnpdefl 省略；`lt > at` 用"负债 > 资产"（资不抵债）判断；ib_lag12 取上一财年 net_profit；OSAP 的 Filter 是 abs(prc)>5，我们同 |
| EntMult | (mve_permco + dltt + dlc + dc − che) / oibdp；ceq < 0 或 oibdp < 0 设缺失；方向 −1 | 同，dc = 0；oibdp = operate_profit + finance_expense + dep + amort；ceq < 0 或 oibdp ≤ 0 设缺失 | oibdp 是近似（营业利润 + 财务费用 + 折旧 + 摊销）；dc = 0 |
| CBOperProf | [revt − cogs − (xsga − xrd) − Δrect − Δinvt − Δxpp + (drc + drlt − l12) + Δap + Δxacc] / at；revt/cogs/xsga/xrd/rect/invt/xpp/drc/drlt/ap/xacc 缺失记 0；剔 shrcd>11、mve_c 缺失、BM 缺失、at 缺失、sic 6000–6999；方向 +1 | 同，xpp / drc / drlt / ap / xacc = 0，所以 = [revt − cogs − (xsga − xrd) − Δrect − Δinvt] / at；要求上年报表存在；要求 mve > 0 且 ceq > 0（BM 存在） | 数据只有 G 行业，sic 6000–6999（金融）本来就不在；没有 shrcd（用全部 A 股，池子已剔除 ST / 新股）；xsga = 销售 + 管理费用 |
| OPLeverage | (xsga + cogs) / at；方向 +1 | 同 | xsga 含销售 + 管理费用；at 用当期 |
| NetDebtFinance | (dltis − dltr + dlcch) / (0.5·(at + l12.at))；|比值| > 1 设缺失；方向 −1 | 资产负债表近似：Δ(dltt + dlc) / (0.5·(at + l12.at))；|比值| > 1 设缺失 | 没有 dltis / dltr / dlcch 三个现金流字段；借款变化 = 长期借款 + 应付债券 + 短期借款的同比变化，漏掉一年内到期的非流动负债重分类和债券溢折价 |
| ShareIss1Y | temp = shrout × cfacshr；ShareIss1Y = (temp_{t−6} − temp_{t−18}) / temp_{t−18}（拆分复权后的股本 6 个月对 18 个月前的增长）；方向 −1 | total_shares(t−6) / [total_shares(t−18) × ∏ 送转因子（ex_date 在 (t−18, t−6]）] − 1 | 送转因子来自 dividends 的 bonus_per_10 + transfer_per_10（f = 1 + (bonus+transfer)/10），和 share_capital 的股本跳变对得上（抽查 000065 f 1.5 / 股本比 1.5，603021 2.6 / 2.6，920247 1.676 / 1.676）；定增、回购、债转股照 OSAP 计入股本变化；没有单独的拆股事件 |
| CompositeDebtIssuance | log((dltt + dlc)_t / (dltt + dlc)_{t−5 年})；方向 −1 | 同，要求两期都 > 0 | dltt 近似同 NetDebtFinance |
| XFIN | (sstk − dv − prstkc + dltis − dltr + dlcch) / at；方向 −1 | financing_cash_flow / at（筹资活动现金流净额 / 总资产） | 没有分项；筹资净额 = 吸收投资 + 借款收到 − 偿还债务 − 分配股利利润偿付利息 − 回购等，包含利息支出，比 OSAP 的六项多几项 |
| RD | xrd / mve_permco，缺失删掉；方向 +1 | research_expense / (uclose_m × total_shares)，缺失删掉 | 只算披露了研发费用的公司（池内中位 1,631 只；2018 年后 research_expense 覆盖率约 93–94%）；OSAP 也是 dropna，没有做缺失记 0 |

**评估口径**（与 exp1/exp6/exp8/exp14/exp15 相同）：池子 = `panel.npz` 的 universe（1,800 只流动性池）；收益 = `ret_1m_oo`；信号是原始值（没有做去极值 / 行业+市值中性化 / 标准化）；十分位等权多空 = 最高信号十分位 − 最低信号十分位（信号已乘 Sign，D10 = OSAP 认为最好的一端）；只做多超额 = D10 − 池等权；NW t（3 阶 Bartlett）；四个变体：`all_ew`（主）、`all_vw`、`ex20_ew`（剔流通市值最小 20%）、`large_ew`（流通市值前 1/3）；期间：全样本 2018-01..2026-12（各信号实际起点见上）、2018–2020（IS 前参照）、2021–2023（IS）、2024–2026（OOS）。**OScore 是二元的**（好组 0 / 坏组 −1，坏组约占评估样本的 9.3%，每月中位 83 只），按"好组 − 坏组"评估，不做十分位拆分。PS 只在最高 BM 五分位里，池内每月 230–421 只（中位 318）。

## 2. 全样本结果（all_ew，十分位多空与只做多超额，%/月）

| 信号 | 月数 | 多空 | t | 胜率% | 多头均值 | 超额 | t | 超额胜率% | IC×100 | IC t | 换手% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| PS | 102 | 1.01 | 2.45 | 65.7 | 1.01 | 0.50 | 2.31 | 62.8 | 3.29 | 3.44 | 23 |
| OScore | 104 | 0.86 | 2.96 | 64.4 | 0.50 | 0.08 | 2.88 | 64.4 | 4.09 | 6.70 | 11 |
| EntMult | 106 | 0.34 | 0.51 | 48.1 | 0.55 | 0.23 | 0.62 | 48.1 | 4.45 | 2.84 | 16 |
| CBOperProf | 104 | 0.54 | 1.52 | 55.8 | 0.39 | 0.13 | 0.58 | 56.7 | 3.12 | 3.87 | 12 |
| OPLeverage | 106 | 0.40 | 2.25 | 58.5 | 0.29 | 0.03 | 0.22 | 50.9 | 1.21 | 2.36 | 13 |
| NetDebtFinance | 104 | −0.26 | −1.01 | 51.0 | 0.11 | −0.15 | −1.41 | 47.1 | 0.02 | 0.03 | 20 |
| ShareIss1Y | 106 | 0.11 | 0.51 | 61.3 | 0.43 | 0.18 | 1.48 | 51.9 | −0.11 | −0.23 | 20 |
| CompositeDebtIssuance | 56 | −0.86 | −1.50 | 48.2 | −0.09 | −0.36 | −1.75 | 44.6 | −0.36 | −0.40 | 20 |
| XFIN | 106 | −0.44 | −1.11 | 50.0 | 0.02 | −0.23 | −1.24 | 47.2 | 0.55 | 0.66 | 18 |
| RD | 104 | 1.26 | 3.67 | 63.5 | 0.92 | 0.60 | 2.37 | 57.7 | 4.07 | 4.56 | 18 |

（多头均值 = D10 即 OSAP 方向的"好"端；OScore 是"好组"；池等权均值 = 多头均值 − 超额，约 0.26%/月（PS 0.51、OScore 0.42、EntMult 0.23、OPLeverage / ShareIss1Y / XFIN 0.17——各自样本不同，池等权均值不同）。换手 = top decile 下月换掉的股票比例；OScore 的换手是好组。多空 BH q（批内 10 个）：RD 0.002、OScore 0.016、PS 0.048、OPLeverage 0.061、CBOperProf / CompositeDebtIssuance 0.22、XFIN 0.38、NetDebtFinance 0.39、EntMult / ShareIss1Y 0.61。IC BH q：OScore / CBOperProf / RD 0.000、PS 0.001、EntMult 0.009、OPLeverage 0.031、XFIN 0.73、CompositeDebtIssuance 0.86、ShareIss1Y 0.91、NetDebtFinance 0.97。）

累计 BH（第一批 7 + 对照 3、第二批 8 + 对照 2、第三批 10，共 30 个，`data/exp16_bh_combined.csv`）：多空 q —— RD 0.007、OScore 0.047（不含对照 28 个 0.044）、PS 0.143、OPLeverage 0.182，其余 ≥ 0.23；IC q —— OScore 0.000、RD 0.000、CBOperProf 0.001、PS 0.004、EntMult 0.020、OPLeverage 0.061。

## 3. 四个变体（全样本，多空 %/月，括号为 NW t）

| 信号 | all_ew | all_vw | ex20_ew | large_ew |
|---|---:|---:|---:|---:|
| PS | 1.01 (2.45) | 0.94 (1.47) | 0.83 (2.09) | 0.47 (1.01) |
| OScore | 0.86 (2.96) | 0.61 (1.33) | 0.88 (2.83) | −0.23 (−0.34) |
| EntMult | 0.34 (0.51) | 0.09 (0.10) | 0.15 (0.21) | −0.11 (−0.13) |
| CBOperProf | 0.54 (1.52) | 0.57 (1.12) | 0.63 (1.73) | 0.43 (0.94) |
| OPLeverage | 0.40 (2.25) | 0.00 (0.01) | 0.29 (1.33) | 0.11 (0.40) |
| NetDebtFinance | −0.26 (−1.01) | 0.08 (0.26) | −0.22 (−0.86) | 0.10 (0.31) |
| ShareIss1Y | 0.11 (0.51) | 0.39 (1.30) | 0.25 (1.14) | 0.02 (0.06) |
| CompositeDebtIssuance | −0.86 (−1.50) | −0.63 (−0.94) | −0.75 (−1.22) | −0.41 (−0.63) |
| XFIN | −0.44 (−1.11) | −0.10 (−0.18) | −0.39 (−0.93) | −0.22 (−0.39) |
| RD | 1.26 (3.67) | 0.39 (0.82) | 1.04 (3.11) | 0.81 (2.03) |

只做多超额（全样本，all_ew）：RD +0.60（t 2.37）、PS +0.50（2.31）、EntMult +0.23（0.62）、ShareIss1Y +0.18（1.48）、CBOperProf +0.13（0.58）、OScore +0.08（2.88，好组占 70% 所以波动小）、OPLeverage +0.03（0.22）、NetDebtFinance −0.15（−1.41）、XFIN −0.23（−1.24）、CompositeDebtIssuance −0.36（−1.75）。all_vw 的只做多超额：PS +0.64（t 2.01）、OScore +0.02（1.71）、ShareIss1Y +0.35（1.75）、RD +0.14（0.44）；ex20_ew：OScore +0.07（3.17）、PS +0.47（2.05）、RD +0.41（1.55）；large_ew：CompositeDebtIssuance −0.45（−1.85）、OPLeverage −0.18（−0.86）。

## 4. 分期间（all_ew，多空 %/月，括号 NW t）

| 信号 | 2018–2020 | 2021–2023（IS） | 2024–2026（OOS） |
|---|---:|---:|---:|
| PS | 0.65 (0.91) | 1.16 (1.74) | 1.20 (1.59) |
| OScore | 1.45 (3.53) | 0.29 (0.64) | 0.88 (1.54) |
| EntMult | −0.54 (−0.61) | 2.15 (1.80) | −0.64 (−0.47) |
| CBOperProf | 1.53 (4.24) | −0.29 (−0.46) | 0.43 (0.63) |
| OPLeverage | 0.64 (1.88) | 0.42 (1.85) | 0.12 (0.38) |
| NetDebtFinance | −0.52 (−1.53) | 0.47 (1.31) | −0.78 (−1.47) |
| ShareIss1Y | 0.23 (0.64) | 0.31 (0.86) | −0.23 (−0.64) |
| CompositeDebtIssuance | — | 0.20 (0.49)（22 个月） | −1.54 (−1.84) |
| XFIN | −0.65 (−1.30) | 0.54 (0.81) | −1.25 (−1.54) |
| RD | 0.36 (0.68) | 1.54 (2.91) | 1.87 (2.82) |

IC（×100，括号 NW t）：

| 信号 | 2018–2020 | 2021–2023 | 2024–2026 |
|---|---:|---:|---:|
| PS | 3.27 (1.78) | 2.78 (1.97) | 3.87 (2.20) |
| OScore | 5.28 (5.93) | 2.96 (2.70) | 4.11 (3.98) |
| EntMult | 1.30 (0.51) | 8.76 (3.05) | 3.21 (1.19) |
| CBOperProf | 5.85 (5.04) | 1.06 (0.75) | 2.58 (2.08) |
| OPLeverage | 1.62 (2.05) | 1.65 (1.88) | 0.33 (0.38) |
| NetDebtFinance | −0.08 (−0.09) | 0.98 (1.33) | −0.91 (−0.95) |
| ShareIss1Y | −0.55 (−0.64) | 0.87 (0.97) | −0.69 (−0.83) |
| CompositeDebtIssuance | — | 1.24 (1.10) | −1.40 (−1.12) |
| XFIN | 0.10 (0.08) | 2.61 (1.80) | −1.18 (−0.82) |
| RD | 1.37 (0.88) | 5.56 (3.35) | 5.18 (3.99) |

只做多超额（all_ew）：2018–2020 CBOperProf +0.84（3.26）、OScore +0.15（3.67），RD +0.26（0.79）；2021–2023 PS +0.97（2.46）、RD +1.12（2.94）、EntMult +1.20（1.77），CBOperProf −0.47（−1.15）；2024–2026 RD +0.38（0.70）、PS +0.26（0.79）、XFIN −0.49（−1.25）、CompositeDebtIssuance −0.46（−1.70）。三个子期里多空都为正的只有 PS（0.65 / 1.16 / 1.20，都不显著）和 RD（0.36 / 1.54 / 1.87）。

## 5. 十分位平均下月收益（all_ew，全样本，%）

D1 = 信号最小（OSAP 认为最差），D10 = 信号最大（OSAP 认为最好，已乘 Sign）。OScore 是二元的，没有十分位表。

| 信号 | D1 | D2 | D3 | D4 | D5 | D6 | D7 | D8 | D9 | D10 | D10−D1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| PS | 0.00 | 0.21 | 0.32 | 0.93 | 0.40 | 0.62 | 0.63 | 0.55 | 0.41 | 1.01 | 1.01 |
| EntMult | 0.01 | 0.03 | 0.26 | 0.14 | 0.17 | 0.20 | 0.26 | 0.31 | 0.36 | 0.58 | 0.57 |
| CBOperProf | −0.15 | −0.24 | 0.11 | 0.11 | 0.48 | 0.32 | 0.50 | 0.50 | 0.59 | 0.39 | 0.54 |
| OPLeverage | −0.16 | −0.09 | 0.25 | 0.12 | 0.23 | 0.41 | 0.25 | 0.22 | 0.18 | 0.24 | 0.40 |
| NetDebtFinance | 0.38 | 0.23 | 0.30 | 0.18 | 0.29 | 0.25 | 0.41 | 0.16 | 0.31 | 0.11 | −0.26 |
| ShareIss1Y | 0.21 | 0.66 | 0.12 | −0.11 | −0.01 | −0.12 | −0.15 | 0.51 | 0.21 | 0.34 | 0.13 |
| CompositeDebtIssuance | 0.76 | 0.01 | 0.44 | −0.04 | 0.44 | 0.31 | 0.33 | 0.24 | 0.21 | −0.09 | −0.86 |
| XFIN | 0.33 | 0.07 | 0.26 | 0.21 | 0.16 | 0.35 | 0.19 | 0.09 | 0.03 | −0.03 | −0.36 |
| RD | −0.34 | −0.10 | −0.01 | 0.29 | 0.28 | 0.33 | 0.51 | 0.45 | 0.91 | 0.92 | 1.26 |

RD 是这批里最像单调的：D1–D3 为负，D4 起转正，D9/D10 最高（0.91 / 0.92），价差主要来自低端（D1 −0.34）和高端（D9–D10 约 0.9）。PS 是 D10 一枝独秀（1.01，其他组 0–0.93 且不单调）——F-score 最高分（8–9 分）的公司才有超额。CBOperProf 的 D1/D2 为负、D5–D9 在 0.3–0.6，D10 反而只有 0.39，不是单调的。EntMult 单调上升但幅度小。NetDebtFinance / CompositeDebtIssuance / XFIN 是 D1 最高、D10 最低——OSAP 方向（低融资为好）下是负价差，即"融资多的一端"跑赢。

## 6. 和现有 27 个因子的截面秩相关（%，全样本月均）

| 信号 | bp | ep_ttm | sp_ttm | cfp_ttm | dy_ttm | accruals | gross_margin_ttm | leverage | roa_ttm | roe_ttm | mom_12_1 | ivol_60 | ln_float_mcap | rev_yoy |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| PS | −3 | 10 | 3 | 30 | 6 | 21 | 10 | 6 | 11 | 10 | 8 | 2 | −4 | 0 |
| OScore | 15 | 29 | −11 | 8 | 25 | −14 | 23 | 44 | 34 | 26 | −4 | 13 | −21 | 0 |
| EntMult | 52 | 53 | 49 | 42 | 38 | 11 | −14 | −18 | 0 | 9 | −24 | 32 | −15 | −17 |
| CBOperProf | −14 | 15 | −12 | 16 | 20 | 10 | 35 | 30 | 37 | 29 | −1 | 1 | −15 | −11 |
| OPLeverage | 3 | 12 | 53 | 10 | 9 | 6 | −48 | −26 | 0 | 10 | 0 | 4 | −2 | −4 |
| NetDebtFinance | 3 | 0 | −2 | 12 | 1 | 13 | 2 | 17 | 2 | −3 | 3 | 1 | 2 | −9 |
| ShareIss1Y | 6 | 0 | 5 | 6 | 4 | 6 | −3 | 0 | −6 | −7 | 2 | 3 | 2 | −7 |
| CompositeDebtIssuance | 10 | 1 | 5 | 9 | −1 | 9 | −4 | 16 | −3 | −8 | 4 | 5 | 2 | −10 |
| XFIN | 4 | 9 | 3 | 23 | 14 | 19 | 6 | 15 | 10 | 6 | 3 | 5 | −5 | −11 |
| RD | 32 | 15 | 41 | 18 | 15 | 7 | −8 | −19 | −14 | −8 | −18 | 20 | 2 | −11 |

（完整 27 列在 `data/exp16_corr_existing.csv`。每个信号最大 |相关|：PS `cfp_ttm` 30，OScore `leverage` 44，EntMult `ep_ttm` 53，CBOperProf `roa_ttm` 37，OPLeverage `sp_ttm` 53，NetDebtFinance `leverage` 17，ShareIss1Y `rev_yoy` −7.5，CompositeDebtIssuance `leverage` 16，XFIN `cfp_ttm` 23，RD `sp_ttm` 41。）

信号之间（%，全样本月均，对称化后 `data/exp16_corr_signals_sym.csv`）：

| | PS | OScore | EntMult | CBOperProf | OPLeverage | NetDebtFinance | ShareIss1Y | CompositeDebtIssuance | XFIN | RD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| PS | — | — | 19 | 28 | 4 | 37 | 12 | 25 | 40 | −9 |
| OScore | — | — | 10 | 25 | −7 | 8 | −1 | 7 | 12 | −5 |
| EntMult | 19 | 10 | — | 4 | 18 | 5 | 7 | 12 | 19 | 21 |
| CBOperProf | 28 | 25 | 4 | — | 10 | 21 | 4 | 9 | 31 | 18 |
| OPLeverage | 4 | −7 | 18 | 10 | — | 2 | 2 | 3 | 9 | 27 |
| NetDebtFinance | 37 | 8 | 5 | 21 | 2 | — | 0 | 42 | 54 | −2 |
| ShareIss1Y | 12 | −1 | 7 | 4 | 2 | 0 | — | 13 | 25 | 3 |
| CompositeDebtIssuance | 25 | 7 | 12 | 9 | 3 | 42 | 13 | — | 38 | −3 |
| XFIN | 40 | 12 | 19 | 31 | 9 | 54 | 25 | 38 | — | −4 |
| RD | −9 | −5 | 21 | 18 | 27 | −2 | 3 | −3 | −4 | — |

（PS–OScore 同月重叠样本太少，算不出。）

- 外部融资簇：NetDebtFinance–XFIN 0.54、NetDebtFinance–CompositeDebtIssuance 0.42、XFIN–CompositeDebtIssuance 0.38，三个都不显著；ShareIss1Y 和它们只有 0.13–0.25。
- PS 和 XFIN 0.40、NetDebtFinance 0.37：F-score 的"应计"和"不增发"两条，以及 BM 五分位里的低估值公司偏少融资，是同一件事的两面。
- RD 和 `sp_ttm` 0.41、`bp` 0.32：高研发/市值 ≈ 低市销率、低市净率；和 `roa_ttm` −0.14、`leverage` −0.19、`mom_12_1` −0.18、`ivol_60` 0.20——一半是价值，一半是高波动成长。
- OScore 和 `leverage` 0.44、`roa_ttm` 0.34、`ep_ttm` 0.29、`dy_ttm` 0.25、`ln_float_mcap` −0.21：破产风险 ≈ 高杠杆 + 亏损 + 小市值。

### 6b. 去掉现有因子后的残差（`exp16_incr.py`，`data/exp16_incr.csv`）

每个月在池内把信号和现有因子都转成秩，做 OLS 取残差，再按残差十分位等权多空、算 IC（NW t）。`~close` = 只对最相关的 1–3 个现有因子取残差（RD：`sp_ttm`+`bp`；OScore：`leverage`+`roa_ttm`；PS：`cfp_ttm`+`accruals`；CBOperProf：`roa_ttm`+`gross_margin_ttm`；EntMult：`ep_ttm`+`bp`+`sp_ttm`；OPLeverage：`sp_ttm`+`gross_margin_ttm`），`~all27` = 对全部 27 个现有因子同时取残差。

| 信号 | 口径 | 全样本多空 (t) | 全样本 IC (t) | 2021–2023 多空 (t) | 2024–2026 多空 (t) |
|---|---|---:|---:|---:|---:|
| RD | ~close | 0.84 (2.55) | 2.32 (3.02) | 0.52 (0.79) | 1.60 (3.09) |
| RD | ~all27 | 0.69 (2.23) | 1.82 (2.57) | 0.42 (0.66) | 1.23 (2.33) |
| OScore | ~close | 0.84 (2.18) | 2.38 (3.80) | 0.51 (0.72) | 0.76 (1.00) |
| OScore | ~all27 | 0.38 (1.46) | 0.84 (1.96) | −0.12 (−0.28) | 0.68 (1.28) |
| PS | ~close | 0.36 (1.24) | 1.85 (1.94) | 0.26 (0.53) | 0.63 (1.11) |
| PS | ~all27 | 0.57 (2.35) | 1.30 (1.71) | 0.55 (1.29) | 1.13 (2.99) |
| CBOperProf | ~close | 0.62 (2.13) | 2.08 (2.91) | 0.74 (1.24) | 0.20 (0.36) |
| CBOperProf | ~all27 | 0.66 (3.20) | 1.64 (2.98) | 0.63 (1.58) | 0.57 (1.39) |
| EntMult | ~close | 0.05 (0.08) | 0.40 (0.31) | 1.73 (2.29) | −1.26 (−1.07) |
| EntMult | ~all27 | −0.22 (−0.41) | −0.21 (−0.18) | 1.21 (1.52) | −1.30 (−1.16) |
| OPLeverage | ~close | 0.22 (0.62) | 0.79 (1.08) | −0.58 (−0.95) | −0.07 (−0.12) |
| OPLeverage | ~all27 | 0.49 (1.59) | 0.99 (1.69) | 0.50 (0.89) | 0.27 (0.44) |

残差多空是探索性检验，不在 ADR-009 闸门里。读法：RD 去掉价值（`sp_ttm`+`bp`）后全样本还有 +0.84（t 2.55）、IC 2.32（3.02），去掉全部 27 个后还有 +0.69（2.23），OOS 1.23（2.33）——增量是有的；但 2021–2023 残差只剩 0.42（0.66），IS 期的 RD 收益大半是价值暴露。OScore 去掉 `leverage`+`roa_ttm` 还在，去掉 27 个后只剩 0.38（1.46）。PS 去掉 `cfp_ttm`+`accruals` 后 0.36（1.24）。CBOperProf 去掉 27 个后反而更显著（0.66，t 3.20），但仍是 2018–2020 的事。EntMult、OPLeverage 的残差基本归零。

## 7. 每个信号一句话

- **PS**（Piotroski F-score，最高 BM 五分位内）：多空 +1.01%（t 2.45），IC 3.29%（t 3.44），只做多超额 +0.50%（t 2.31）；三个子期都正但 t ≤ 1.74；D10 一枝独秀（1.01），最高分（8–9 分）公司才有超额；池内只有 ~318 只；批内 BH q 0.048，全库 0.14；和 `cfp_ttm` 0.30、`accruals` 0.21，残差 0.36（1.24）。不记候选。
- **OScore**（Ohlson O-score，坏组 = 最高十分位）：好 − 坏 +0.86%（t 2.96），IC 4.09%（t 6.70，胜率 76.9%），换手 11%；只做多超额 +0.08（t 2.88）；2018–2020 +1.45（3.53）→ 2021–2023 +0.29（0.64）→ 2024–2026 +0.88（1.54）；大市值组 −0.23（−0.34）；和 `leverage` 0.44、`roa_ttm` 0.34，对全部 27 个因子取残差后 0.38（1.46）。批内 BH q 0.016、全库 0.047，但 IS 不显著且大半是杠杆+盈利的镜像。不记候选，只记录。
- **EntMult**（EV/EBITDA）：多空 +0.34%（t 0.51），IC 4.45%（t 2.84，2021–2023 8.76 / t 3.05）；和 `ep_ttm` 0.53、`bp` 0.52、`sp_ttm` 0.49、`cfp_ttm` 0.42，残差 0.05（0.08）——是现有价值因子的换装。不成立。
- **CBOperProf**（现金口径营业利润率）：多空 +0.54%（t 1.52），IC 3.12%（t 3.87，批内 BH q 0.000，全库 0.001）；2018–2020 +1.53（4.24）、IC 5.85 → 之后弱（IS −0.29、IC 1.06）；对 27 个因子取残差后 +0.66（t 3.20）、IC 1.64（2.98），但 IS 残差 0.63（1.58）、OOS 0.57（1.39）；和 `roa_ttm` 0.37、`gross_margin_ttm` 0.35。不成立，记一笔。
- **OPLeverage**（营业杠杆 (xsga+cogs)/at）：多空 +0.40%（t 2.25），IC 1.21%（t 2.36）；和 `sp_ttm` 0.53、`gross_margin_ttm` −0.48，残差 0.22（0.62）；all_vw 0.00。不成立。
- **NetDebtFinance**（净债务融资 / 平均总资产）：多空 −0.26%（t −1.01），IC 0.02；和 XFIN 0.54、CompositeDebtIssuance 0.42。不成立。
- **ShareIss1Y**（拆送复权后 6 个月对 18 个月前的股本增长）：多空 +0.11%（t 0.51），IC −0.11；和所有现有因子 |相关| ≤ 7.5——是这批里最"新"的信号，但没有预测力。不成立。
- **CompositeDebtIssuance**（5 年债务对数增长）：只有 56 个月（2022-03 起），多空 −0.86%（t −1.50），2024–2026 −1.54（−1.84）；D1 最高 0.76、D10 最低 −0.09。不成立。
- **XFIN**（筹资活动现金流净额 / 总资产）：多空 −0.44%（t −1.11），IC 0.55；和 `cfp_ttm` 0.23、accruals 0.19。不成立。
- **RD**（研发费用 / 总市值）：多空 +1.26%（t 3.67），IC 4.07%（t 4.56），只做多超额 +0.60（t 2.37），换手 18%；三个子期 0.36 / 1.54（2.91）/ 1.87（2.82），IC 1.37 / 5.56 / 5.18；十分位大体单调（D1 −0.34 → D10 0.92）；批内 BH q 0.002、全库 0.007。短板：all_vw 0.39（0.82），large_ew 0.81（2.03）；和 `sp_ttm` 0.41、`bp` 0.32；对 `sp_ttm`+`bp` 残差 0.84（2.55）、对 27 个残差 0.69（2.23），OOS 残差 1.23（2.33），但 IS 残差 0.42（0.66）。**记作候选因子。**

## 8. 局限

- **样本短**：年报最早只有 FY2016；需要上年的信号 2018-03/04 起 104 个月左右，CompositeDebtIssuance 只有 56 个月；IS 只有 36 个月，OOS 34 个月。年度信号一年才更新一次，换手 11–23%/月就是公告季（3–4 月）的那一下。
- **时点**：用公告日（ADR-004）而不是 OSAP 的统一 6 个月滞后；version ≥ 2 的重述按 max(notice, update) 可用。
- **字段缺失导致的近似**（见 §1 表）：fopt = 经营现金流（不是"营业利润"）；oibdp = 营业利润 + 财务费用 + 折旧 + 摊销；tempebit = 利润总额 + 财务费用；没有 xpp / drc / drlt / ap / xacc / dc（CBOperProf、EntMult 记 0）；没有 dltis / dltr / dlcch（NetDebtFinance 用资产负债表债务同比变化）；XFIN 用筹资活动现金流净额（含利息支出）；dltt = 长期借款 + 应付债券（缺一年内到期的非流动负债）；che 只含货币资金；xsga = 销售 + 管理费用；share_capital 的送转复权来自 dividends 表（bonus/transfer），没有单独拆股事件。
- **OScore**：gnpdefl 省略（同月常数，对十分位排序无影响）；SIC 过滤用申万一级近似（9 个一级行业），不是 SIC 4000–4999 / >5999 的精确口径；十分位在有 OScore 的全部股票上分（不是池内）。OSAP 的样本是 1981–1995 年、价格 > 5 美元的美股；A 股退市制度和壳价值不同，破产风险信号的含义不一样。
- **PS**：要求上年报表存在（OSAP 里缺上年时指标记 0，p9 记 1）；BM 五分位在全截面分；只在最高 BM 五分位里，池内每月 ~318 只，2026-06 只有 198 只被跳过（样本数阈值 200）。
- **RD**：只算披露了 research_expense 的公司（池内中位 1,631 只，占池约 95%）；没有测试"缺失记 0"的版本（OSAP 也是 dropna）；mve 用总市值。
- **只做一般行业（G）**：金融（B/S/I）不在信号里；池子是 1,800 只流动性池，信号是原始值，没有做去极值 / 行业+市值中性化 / 标准化。
- **残差检验（§6b）是探索性的**，不在 ADR-009 闸门里；OLS 用秩做，结果对权重不敏感但对选哪些因子敏感。

## 9. 文件与下一步

- `research/factor_check/exp16_osap_accounting2.py`：信号构造（10 个）+ 回测 + BH
- `research/factor_check/exp16_diag.py`：rank IC、换手、和现有因子及信号之间的秩相关
- `research/factor_check/exp16_incr.py`：对最相关的现有因子 / 全部 27 个因子取秩残差后再测
- 数据（不入 git）：`data4/fin_income_fy2.csv`、`data4/share_capital.csv`、`data4/dividends.csv`（服务器只读查询经 ssh 标准输出拉回；之前的 `data4/fin_{balance,income,cashflow}_fy.csv`）
- 输出（不入 git）：`data/exp16_signals.npz`、`exp16_raw.npz`、`exp16_monthly.csv`、`exp16_summary.csv`、`exp16_deciles.csv`、`exp16_bh_ls.csv`、`exp16_ic.csv`、`exp16_ic_summary.csv`、`exp16_bh_ic.csv`、`exp16_corr_existing.csv`、`exp16_corr_signals.csv`、`exp16_corr_signals_sym.csv`、`exp16_incr.csv`、`exp16_bh_combined.csv`、`exp16_bh_combined_osap.csv`、`exp16_log.txt`、`exp16_diag_log.txt`、`exp16_incr_log.txt`

**没做的 / 下一步**：
- RD 只做了原始值和秩残差，没有做我们的加工版（去极值 / 行业+市值中性化 / 标准化）重测；all_vw 不显著、large_ew 只有 0.81（2.03）是它的主要短板。
- 原清单里剩下的可选信号：EarningsSurprise、RevenueSurprise（需要分析师预期，服务器有 `earnings_forecast` 表，历史深度待查）、ChTax、CompEquIss、NetEquityFinance（缺 sstk / prstkc / dv 分项）、ShareIss5Y（用 share_capital 可以直接做）。
- 会计类改中报半年频扩样本（和 OSAP 的年度口径不同，只算对照）。
- 第四批 / 剩余信号要不要做、什么时候做，等你定。
