# OSAP 开源因子库验证总结（2026-12-27 至 12-30）

来源：你 12-30 说"帮我把OSAP开源因子库的验证，做个整体总结，然后一起commit 然后推送。"。这份文档把第五组到第十八组（exp14–exp30）的 OSAP 回测（`docs/research/factor-check5-2026-12.md` 至 `factor-check18-2026-12.md`）合成一张总表：测了哪些、哪些过了闸门、为什么大部分只记录、还剩什么没测。

生成方式：`research/factor_check/osap_summary.py` 从各批结果文件（`research/factor_check/data/`，不入 git）读出表格里的数字；批次说明、每个信号的"为什么"、§5 / §6 / §11 的读法和"没测的原因"是手写的，里面引用的数字在生成时逐个对过结果文件。

## 结论先说

1. **测了 126 个 predictor，进了累计 BH 家族 121 行（111 个 predictor）。** SignalDoc 2026.10 一共 212 个 predictor；按你的决定（12-30：只验证数据能拿到、又不是已测信号变体的），剩下 86 个不再验证，OSAP 这条线到此收尾。
2. **只有 2 个进候选名单：RD（#3）和 RevenueSurprise（#4）**，都是 12-27 定的；候选因子不进 `"factors": "all"`，也还没有实现成 `FactorSpec`。
3. **字面过闸门的（多空 t 绝对值 > 3 或累计 BH q < 0.05）一共 25 行**：t 过 3 的 15 行、只靠 q 的 10 行。其中 3 行方向和 OSAP 相反（不翻符号，不算过）。除两个候选外，23 行全部"只记录"。
4. **过线的原因大多是换皮。** 25 行里 15 行和某个现有因子的秩相关不低于 40%（MaxRet–`max_20` 84.2、STreversal–`rev_1m` 83.1、EBM–`bp` 71.2、RealizedVol–`amplitude_20` 70.4），这 15 行里 13 行对 27 个因子取秩残差后多空不再显著（剩 RD +0.69（t 2.23）、OperProf +0.67（t 2.93））；相关低于 40% 的 10 行里，残差仍显著的只有 RIO_MB +0.55（t 2.00）、MomSeason06YrPlus +0.64（t 2.64）（RIO_MB 是连续口径），其余 8 行残差不显著。OScore 是两值信号，它的残差是机械 artefact（§11）。
5. **方向大体和 OSAP 一致，但最显著的那一个是反的。** 家族里有事前方向的 111 行中，多空为正 68、为负 43（符号检验 p = 0.022）；多空显著的 34 行里 28 行同向、6 行反向（p = 0.0002）：zerotrade1M（t −4.60）、BidAskSpread（t −3.50）、zerotrade6M（t −2.60）、zerotrade12M（t −2.13）、grcapx（t −2.08）、AssetGrowth（t −2.06）。家族里多空 t 绝对值最大的那一行（zerotrade1M）恰好是反向的。
6. **我们现有的换手类因子比 OSAP 的交易类信号强得多。** 同一个池子里 `turn_20` 多空 +2.27（t 9.28）、`turn_vol_20` +2.73（t 11.91）、`amihud_20` +1.42（t 6.83）；测过的 12 个交易类信号里正向最大的是 VolSD +1.00（t 2.79）。
7. **分析师类和期权类没有结论，原因是数据不是定义。** 研报列表 2017-01 起、EPS 预测 2024-03 起；A 股场内没有个股期权。会计类信号受两处数据限制：FY2005–FY2009 的公告日普遍晚于法定截止日，研发费用从 FY2017 起才普遍披露。

## 1. 口径和方法

- **库**：Chen & Zimmermann (2022) "Open Source Cross-Sectional Asset Pricing"；SignalDoc 2026.10 的 212 个 predictor（不含 placebo）。方法移植和核对见 `docs/research/factor-check4-2026-12.md`。
- **股票池**：生产流动性池（`data/panel.npz`，251 个月 2006-01..2026-11；面板 5,901 只股票，池内每月最多 1,800 只，2006–2015 年不足 1,800、最少 722 只，先后进过池的 4,586 只；入池条件见 ADR-009 第 3 节）；收益是 `ret_1m_oo`（次月开盘到开盘）；无风险利率按 0。
- **信号**：原始值，不去极值、不中性化（加工版单独重测）；方向按 SignalDoc 的 `Sign` 事前乘好，不按结果翻符号。
- **组合**：主口径等权；变体 `all_vw` / `ex20_ew` / `large_ew`。分位：第五至十四组（exp14–exp26）一律十分位（AgeIPO 按 SignalDoc 用五分位）；第十六组起按 SignalDoc 的 `LS Quantile`（0.2 五分位、BidAskSpread 1/7 七分位、IO_ShortInterest 1/3 三分位，二值信号两组；FirmAge 没写，按十分位）。切分：等量（`count`）和 OSAP 断点（`break`）两种都算，主口径是二值信号用两组、RIO 五档用档位、ShortInterest / Herf / NumEarnIncrease 用断点、其余等量。RD 的 SignalDoc `LS Quantile` 是 0.2，我们用的是十分位。
- **统计**：多空 = 顶档 − 底档（已乘 `Sign`），Newey–West t（滞后 3）；rank IC。IC 的 t 各批不一致：exp14–exp23（含加工版重测）用 Newey–West（滞后 3），exp25 起用简单 t（均值 ÷ 标准误）。分期间：exp14 / exp20 是 2006-2020、2021-2023（IS）、2024-2026（OOS）；exp15–exp19 是 2018-2020、2021-2023、2024-2026；exp21 起是 2006-2012、2013-2020、2021-2023、2024-2026。exp15–exp19 的"全样本"固定从 2018-01 起，所以 EntMult / OPLeverage / ShareIss1Y / XFIN 有 115 个月的数据只用了 106 个月，CompEquIss / ShareIss5Y 有 185 个月只用了 106 个月。
- **闸门**（ADR-009）：多空 t 绝对值 > 3，或累计 BH q < 0.05，且方向与事前假设一致。本总结的"过闸门"只看多空，只看 IC 的另列（§6）。累计 BH 的样本规则（至少 50 个可评估月、其中至少 12 个在 2021 年前）是第十二组（exp23）才写进脚本的，第十一组及之前没有这条规则。
- **残差检验**（探索性，不在闸门里）：每月在池内把信号和现有因子都转成秩，OLS 取残差后再按等量分位做多空；`~close` = 只对最相关的 2–5 个因子取残差（各批不一样：exp16 / exp18 / exp19 是 2–3 个，exp20–exp23 是 3–4 个，exp28 是 4–5 个，exp29 / exp30 是 5 个），`~all27` = 对全部 27 个取残差。`~all27` 只能在 27 个因子都齐全的 2017-04 起做（多数 114–115 个月）；`~close` 在 exp20 / exp22 / exp23 用的是全样本，所以两列的样本常常不同。取值很少的信号（两值、五值、十值）这个检验是机械 artefact，见 §11。
- **成本**：项目费率（佣金万 2.5、滑点 5bp、印花税卖出方、过户费双向），往返 0.202%–0.255%。

## 2. 覆盖情况

"测过" = 名字出现在任一批的结果文件里（含构造了但没有可评估月的）；"进家族" = 在累计 BH 的 121 行里。

| 类别 | SignalDoc 里的 predictor | 测过 | 进家族 | 没测 |
|---|---|---|---|---|
| Accounting | 99 | 48 | 46 | 51 |
| Price | 45 | 42 | 39 | 3 |
| Analyst | 18 | 7 | 0 | 11 |
| Trading | 13 | 12 | 12 | 1 |
| Other | 12 | 4 | 4 | 8 |
| Options | 9 | 0 | 0 | 9 |
| 13F | 8 | 6 | 5 | 2 |
| Event | 8 | 7 | 5 | 1 |
| 合计 | 212 | 126 | 111 | 86 |

家族 121 行 = 111 个 predictor + 5 个加工版（RevenueSurprise_proc、ChTax_proc、OperProfRD_proc、DelDRC_proc、MomSeason06YrPlus_proc）+ 3 个变体（IndMom_L2、IndRetBig_L2、ResidualMomentum_MKT）+ 2 个对照（TotalAccruals_CF、ChAssetTurnover_TA）。累计口径有两套，结论一样："加进去" 121 行（原始版和加工版都算）、"替换" 118 行（DelDRC、MomSeason06YrPlus、OperProfRD 只留加工版）、"OSAP-only" 119 / 116 行（去掉 2 个对照）。

测过但没进家族的 15 个：

| 信号 | 类别 | 原因 |
|---|---|---|
| AnalystRevision | Analyst | 样本不够（EPS 预测 2024-03 起，2021 年前为 0） |
| ChForecastAccrual | Analyst | 样本不够（2024-03 起） |
| ChTax | Accounting | 家族里放的是加工版 ChTax_proc |
| ChangeInRecommendation | Analyst | 样本不够（研报列表 2017-01 起；87% 是 0，分位点切分后只剩 39 个非退化月） |
| DownRecomm | Analyst | 样本不够（2024-03 起） |
| ExchSwitch | Event | 没有可评估月（生产池里恒为 0） |
| FEPS | Analyst | 样本不够（2024-03 起） |
| ForecastDispersion | Analyst | 样本不够（2024-03 起） |
| MomOffSeason16YrPlus | Price | 要 16–20 年前的同月收益，只有 52 个月 |
| MomRev | Price | 两值信号，多头腿中位 24 只 |
| MomSeason16YrPlus | Price | 要 16–20 年前的同月收益，只有 46 个月 |
| RDIPO | Event | 没有可评估月（研发费用 FY2017 起才有，事件股每月最多 3 只） |
| RIO_Disp | 13F | 没有可评估月（EPS 预测 2024-01 起，高分歧组里 RIO 最低档中位 3 只） |
| RevenueSurprise | Accounting | 家族里放的是加工版 RevenueSurprise_proc |
| UpRecomm | Analyst | 样本不够（2024-03 起） |

## 3. 累计 BH 家族的整体形状

| 类别 | 家族行数 | 多空为正 | 多空为负 | 多空 t 绝对值 > 1.96 | 其中为负（反向） | 累计 q < 0.05（多空） | 累计 q < 0.05（IC） |
|---|---|---|---|---|---|---|---|
| Accounting | 46 | 24 | 22 | 14 | 2 | 7 | 16 |
| Price | 39 | 28 | 11 | 10 | 0 | 8 | 17 |
| Trading | 12 | 7 | 5 | 8 | 4 | 6 | 10 |
| Other | 4 | 3 | 1 | 0 | 0 | 0 | 0 |
| 13F | 5 | 4 | 1 | 2 | 0 | 1 | 2 |
| Event | 5 | 2 | 3 | 0 | 0 | 0 | 1 |
| （加工版 / 变体 / 对照） | 10 | 9 | 1 | 5 | 0 | 3 | 5 |
| 合计 | 121 | 77 | 44 | 39 | 6 | 25 | 51 |

多空和 IC 都不显著的 60 行；IC 过了 q < 0.05 但多空没过闸门的 27 行（下面 §6）；累计 q < 0.05（IC）的 51 行里 24 行多空也过了闸门。多空为正 / 为负是乘过 `Sign` 之后的，所以"为负"就是和原文方向相反。

## 4. 字面过闸门的 25 行

### 4.1 显著性（累计 121 行里的 q）

| 信号 | 批次 | 类别 | 多空 %/月 | t | IC×100 | t | 累计 q（多空） | 累计 q（IC） | 过线方式 |
|---|---|---|---|---|---|---|---|---|---|
| zerotrade1M | exp22 | Trading | −1.69 | −4.60 | −8.31 | −8.41 | 0.0003 | <0.0001 | t 绝对值 > 3，但方向相反 |
| RIO_MB | exp28 | 13F | +1.39 | +4.45 | +4.72 | +5.33 | 0.0003 | <0.0001 | t 绝对值 > 3 |
| RealizedVol | exp23 | Price | +1.58 | +4.59 | +9.15 | +10.78 | 0.0003 | <0.0001 | t 绝对值 > 3 |
| STreversal | exp23 | Price | +1.73 | +4.48 | +7.04 | +7.85 | 0.0003 | <0.0001 | t 绝对值 > 3 |
| DelDRC_proc | exp21 加工 | （加工版 / 变体 / 对照） | +0.46 | +4.36 | +1.04 | +4.15 | 0.0003 | 0.0002 | t 绝对值 > 3 |
| IdioVol3F | exp23 | Price | +1.91 | +3.88 | +11.21 | +10.22 | 0.0016 | <0.0001 | t 绝对值 > 3 |
| DelDRC | exp21 | Accounting | +0.43 | +3.87 | +0.88 | +3.00 | 0.0016 | 0.0091 | t 绝对值 > 3 |
| NumEarnIncrease | exp30 | Accounting | +0.71 | +3.93 | +3.48 | +5.21 | 0.0016 | <0.0001 | t 绝对值 > 3 |
| MomSeason06YrPlus | exp23 | Price | +0.98 | +3.71 | +2.13 | +3.25 | 0.0028 | 0.0047 | t 绝对值 > 3 |
| RD | exp16 | Accounting | +1.26 | +3.67 | +4.07 | +4.56 | 0.0029 | <0.0001 | t 绝对值 > 3 |
| BidAskSpread | exp30 | Trading | −0.99 | −3.50 | −6.88 | −7.13 | 0.0049 | <0.0001 | t 绝对值 > 3，但方向相反 |
| RevenueSurprise_proc | exp18 | （加工版 / 变体 / 对照） | +0.96 | +3.49 | +1.55 | +3.35 | 0.0049 | 0.0037 | t 绝对值 > 3 |
| MaxRet | exp23 | Price | +1.10 | +3.43 | +7.89 | +10.41 | 0.0057 | <0.0001 | t 绝对值 > 3 |
| ReturnSkew | exp20 | Price | +0.63 | +3.34 | +2.80 | +5.30 | 0.0073 | <0.0001 | t 绝对值 > 3 |
| MomSeason06YrPlus_proc | exp23 加工 | （加工版 / 变体 / 对照） | +0.51 | +3.03 | +0.97 | +2.58 | 0.0199 | 0.0263 | t 绝对值 > 3 |
| OScore | exp16 | Accounting | +0.86 | +2.96 | +4.09 | +6.70 | 0.0236 | <0.0001 | 累计 q < 0.05 |
| OperProf | exp21 | Accounting | +0.71 | +2.86 | +2.80 | +4.00 | 0.0280 | 0.0004 | 累计 q < 0.05 |
| VolumeTrend | exp22 | Trading | +0.79 | +2.85 | +4.72 | +6.91 | 0.0280 | <0.0001 | 累计 q < 0.05 |
| EBM | exp21 | Accounting | +0.76 | +2.87 | +4.21 | +5.99 | 0.0280 | <0.0001 | 累计 q < 0.05 |
| VolSD | exp22 | Trading | +1.00 | +2.79 | +3.01 | +3.16 | 0.0320 | 0.0059 | 累计 q < 0.05 |
| ShareRepurchase | exp30 | Accounting | +0.37 | +2.73 | +0.68 | +2.23 | 0.0362 | 0.0575 | 累计 q < 0.05 |
| MomOffSeason | exp23 | Price | +0.73 | +2.66 | +2.42 | +3.07 | 0.0401 | 0.0076 | 累计 q < 0.05 |
| DolVol | exp22 | Trading | +0.89 | +2.65 | +3.42 | +4.09 | 0.0401 | 0.0003 | 累计 q < 0.05 |
| MomSeason11YrPlus | exp23 | Price | +0.72 | +2.66 | +1.79 | +2.81 | 0.0401 | 0.0140 | 累计 q < 0.05 |
| zerotrade6M | exp22 | Trading | −0.96 | −2.60 | −5.76 | −5.72 | 0.0451 | <0.0001 | 累计 q < 0.05，但方向相反 |

### 4.2 稳健性（残差、分期、成本）

| 信号 | 同样本信号值 | 残差 ~close | 残差 ~all27 | ~all27 月数 | 最相关的现有因子（秩相关） | IS 2021-2023 | OOS 2024-2026 | 扣成本净多空 | 月换手 |
|---|---|---|---|---|---|---|---|---|---|
| zerotrade1M | −2.01（t −3.43） | +0.28（t 0.78） | −0.03（t −0.05） | 115 | `turn_20` -62.1 | −2.61（t −2.66） | −1.07（t −0.80） | — | 52% |
| RIO_MB | +1.54（t 3.97） | +0.80（t 2.05）（连续口径） | +0.55（t 2.00）（连续口径） | 115 | `roa_ttm` +17.2 | +0.61（t 1.13） | +1.67（t 2.11） | +1.22（t 3.83） | 24% |
| RealizedVol | +1.53（t 2.62） | +0.07（t 0.22） | +0.02（t 0.03） | 114 | `amplitude_20` +70.4 | +2.39（t 2.39） | +0.61（t 0.45） | +1.26（t 3.66） | 58% |
| STreversal | +1.35（t 2.08） | −0.14（t −0.43） | −0.13（t −0.27） | 115 | `rev_1m` +83.1 | +1.29（t 1.15） | +2.24（t 1.32） | +1.29（t 3.33） | 92% |
| DelDRC_proc | +0.42（t 3.00） | +0.11（t 0.78） | −0.09（t −0.63） | 115 | `rev_yoy` +18.0 | +0.38（t 1.33） | +0.18（t 0.80） | — | 20% |
| IdioVol3F | +1.75（t 3.26） | +0.68（t 1.69） | +0.27（t 0.70） | 114 | `amplitude_20` +70.3 | +2.50（t 2.70） | +1.06（t 0.82） | +1.61（t 3.27） | 54% |
| DelDRC | +0.50（t 3.06） | +0.14（t 1.03） | −0.13（t −0.84） | 115 | `rev_yoy` +18.1 | +0.24（t 0.76） | +0.42（t 1.54） | — | 14% |
| NumEarnIncrease | +0.98（t 2.99） | +0.32（t 1.75） | +0.18（t 1.21） | 115 | `ni_yoy` +60.7 | −0.41（t −1.32） | +0.67（t 1.28） | +0.62（t 3.42） | 16% |
| MomSeason06YrPlus | +1.06（t 3.20） | +0.65（t 2.88） | +0.64（t 2.64） | 115 | `ln_float_mcap` -2.7 | +1.23（t 2.88） | +1.58（t 2.33） | +0.54（t 2.04） | 90% |
| RD | +1.26（t 3.67） | +0.84（t 2.55） | +0.69（t 2.23） | 104 | `sp_ttm` +40.6 | +1.54（t 2.91） | +1.87（t 2.82） | — | 18% |
| BidAskSpread | −0.75（t −1.41） | +0.12（t 0.34） | +0.21（t 0.64） | 115 | `amplitude_20` -58.2 | −1.87（t −1.96） | +0.01（t 0.01） | −1.33（t −4.70） | 72% |
| RevenueSurprise_proc | +0.96（t 3.49） | +0.01（t 0.05） | −0.08（t −0.51） | 104 | `rev_yoy` +61.1 | +0.51（t 1.10） | +1.41（t 2.62） | — | 31% |
| MaxRet | +1.21（t 1.99） | +0.00（t 0.01） | −0.05（t −0.09） | 114 | `max_20` +84.2 | +2.04（t 2.11） | −0.12（t −0.08） | +0.72（t 2.25） | 73% |
| ReturnSkew | — | −0.01（t −0.07） | −0.37（t −1.35） | 114 | `max_20` +54.2 | +0.02（t 0.05） | −0.15（t −0.26） | — | 90% |
| MomSeason06YrPlus_proc | +0.60（t 2.67） | +0.44（t 3.22） | +0.22（t 1.46） | 115 | `sp_ttm` -2.1 | +0.66（t 2.22） | +1.11（t 2.45） | +0.07（t 0.41） | 90% |
| OScore | +0.86（t 2.96） | +0.84（t 2.18）（两值，机械 artefact） | +0.38（t 1.46）（两值，机械 artefact） | 104 | `leverage` +44.0 | +0.29（t 0.64） | +0.88（t 1.54） | — | 11% |
| OperProf | +0.82（t 2.24） | +0.71（t 2.84） | +0.67（t 2.93） | 115 | `roe_ttm` +58.7 | −0.29（t −0.54） | +0.95（t 1.30） | — | 10% |
| VolumeTrend | +0.86（t 2.03） | +0.03（t 0.19） | +0.12（t 0.42） | 115 | `turn_20` +27.9 | +1.26（t 2.31） | +0.30（t 0.28） | — | 17% |
| EBM | +0.59（t 1.15） | −0.26（t −0.62） | −0.23（t −0.59） | 115 | `bp` +71.2 | +2.45（t 2.99） | −0.10（t −0.09） | — | 21% |
| VolSD | +0.51（t 1.14） | +0.43（t 0.96） | +0.48（t 1.45） | 115 | `roa_ttm` +35.8 | −1.05（t −1.81） | +1.18（t 1.46） | — | 16% |
| ShareRepurchase | +0.23（t 1.87） | +0.15（t 1.31）（扣因子收益口径） | +0.11（t 1.04）（扣因子收益口径） | 115 | `roe_ttm` +5.6 | +0.04（t 0.20） | +0.14（t 0.76） | +0.31（t 2.31） | 13% |
| MomOffSeason | +0.40（t 1.05） | +0.68（t 2.92） | +0.07（t 0.23） | 115 | `bp` +29.2 | +1.57（t 2.44） | −0.54（t −0.86） | +0.55（t 2.00） | 42% |
| DolVol | −0.44（t −1.24） | −0.74（t −3.64） | −0.55（t −1.77） | 115 | `ln_float_mcap` +52.4 | +0.93（t 2.13） | −0.67（t −0.81） | — | 57% |
| MomSeason11YrPlus | +0.64（t 2.34） | +0.70（t 3.14） | +0.27（t 1.24） | 106 | `mom_6_1` -1.2 | +0.78（t 1.93） | +0.99（t 1.74） | +0.29（t 1.08） | 91% |
| zerotrade6M | −1.46（t −2.42） | +0.46（t 1.33） | +0.10（t 0.19） | 115 | `turn_20` -46.9 | −1.41（t −1.30） | −0.69（t −0.51） | — | 21% |

读法：

- **同样本信号值**：信号本身在 `~all27` 那份样本上的多空（`~raw27` / `~proc27` / `~raw` / `~proc` / `~count` 里月数相同的那一行；RD、RevenueSurprise_proc、OScore 的残差样本就是主结果样本，取 §4.1 的数）。ReturnSkew 没做同样本原始值，所以是"—"。它和 §4.1 的全样本多空常常不一样：比如 DolVol 全样本 +0.89（t 2.65），2017-04 起是 −0.44（t −1.24）。
- **残差样本**：exp16 / exp18 / exp19 的 `~close` 和 `~all27` 都和主结果同样本（102–106 个月）；exp20 的 `~close` 用全样本、`~all27` 用 2017-04 起（114–115 个月）；exp21 的三个口径都是 2017-04 起（114–115 个月）；exp22 / exp23 的 `~close` 用全样本（VolSD 的 `~close` 用了 `roa_ttm` / `roe_ttm`，只有 116 个月），`~all27` 和 `~raw27` 用 2017-04 起（MomSeason11YrPlus 从 2018-01 起，106 个月）；exp28–exp30 三个口径都是 2017-04 起（52–115 个月）。
- **取值很少的信号**（OScore 两值、RIO_MB 五值、ShareRepurchase 两值）：秩残差是机械 artefact。RIO_MB 这里用连续口径（`data/exp28_cont.csv`），ShareRepurchase 用"把因子效应从收益里扣掉"的口径（第十八组报告 §9），OScore 没有另做，见 §11。
- **月换手**：有成本文件的批次（exp23、exp28、exp29、exp30）是多头腿的月换手；其余取 IC 汇总里的换手。
- **扣成本**：只有 exp23、exp28、exp29、exp30 做了。

### 4.3 结论和原因

| 信号 | 结论 | 原因 |
|---|---|---|
| zerotrade1M | 只记录 | 方向与 OSAP 相反（不翻符号）。`turn_20`（−62.1）的镜像，残差后多空 −0.03（t −0.05）。服务器数据里零成交日恒为 0，字面定义退化成日均换手。 |
| RIO_MB | 只记录（你 12-29 定） | 约 64% 被现有因子解释（五值信号的秩残差是机械 artefact，这里用连续口径：对 27 个因子取残差后多空 +0.55（t 2.00））；2021 年后弱（IS +0.61（t 1.13））；没有大市值变体；换成机构汇总口径归零。 |
| RealizedVol | 只记录 | `ivol_60` / `amplitude_20` 的换皮（`amplitude_20`（+70.4）），残差后多空 +0.02（t 0.03）。 |
| STreversal | 只记录 | `rev_1m` 的换皮（`rev_1m`（+83.1）），残差后多空 −0.13（t −0.27）。 |
| DelDRC_proc | 只记录（你 12-28 定） | 剔除陈旧期后只做多不显著；IS / OOS 多空 +0.38（t 1.33） / +0.18（t 0.80）；对增长因子、对 27 个因子取残差后多空都归零（+0.11（t 0.78） / −0.09（t −0.63））。 |
| IdioVol3F | 只记录 | `ivol_60` / `amplitude_20` 的换皮（`amplitude_20`（+70.3）），残差后多空 +0.27（t 0.70）。 |
| DelDRC | 只记录（你 12-28 定） | 只做多超额不显著；对增长因子残差归零（−0.13（t −0.84））。 |
| NumEarnIncrease | 只记录（按先例，最终由你定） | 和 `ni_yoy`（+60.7）高度相关；对 27 个因子取残差后多空 +0.18（t 1.21）；IS 为负（−0.41（t −1.32））；扣成本后只做多超额 +0.21（t 1.97）。 |
| MomSeason06YrPlus | 只记录（你 12-29 定） | 和 27 个因子的秩相关都在 ±3% 内（该批报告称它是唯一真正新的信号），但月换手 90%，扣成本后净多空 +0.54（t 2.04）、净只做多超额 +0.23（t 1.60）。 |
| RD | 候选 #3（你 12-27 定） | 加工版重测仍过线；对 27 个因子取残差后多空 +0.69（t 2.23）。 |
| BidAskSpread | 只记录 | 方向与 OSAP 相反（不翻符号）。`amplitude_20`（−58.2）的换皮，残差后符号翻正、幅度归零（+0.21（t 0.64））；月换手 72%，扣成本后净多空 −1.33（t −4.70）。 |
| RevenueSurprise_proc | 候选 #4（你 12-27 定，带保留） | IS 弱（+0.51（t 1.10））；对增长因子、对 27 个因子取残差后多空都归零（+0.01（t 0.05） / −0.08（t −0.51）），IC 还剩一点（+0.66（t 2.28））。 |
| MaxRet | 只记录 | `max_20` 的换皮（`max_20`（+84.2）），残差后多空 −0.05（t −0.09）。 |
| ReturnSkew | 只记录 | `max_20` / `rev_1m` 的换皮（`max_20`（+54.2）），残差后多空 −0.37（t −1.35）；收益全在 2006–2020（IS +0.02（t 0.05）、OOS −0.15（t −0.26））。 |
| MomSeason06YrPlus_proc | 只记录（你 12-29 定） | 扣成本后净多空 +0.07（t 0.41）。 |
| OScore | 只记录 | 靠累计 q 过线。IS 弱（+0.29（t 0.64））；和 `leverage`（+44.0）重叠，残差后多空 +0.38（t 1.46）（两值信号，秩残差是机械 artefact，不能当增量读）。 |
| OperProf | 只记录 | 靠累计 q 过线。和 `roe_ttm`（+58.7）高度相关；对 27 个因子取残差后多空 +0.67（t 2.93）仍显著，但原始多空 t 只有 2.86、IS 为负（−0.29（t −0.54））。 |
| VolumeTrend | 只记录 | 靠累计 q 过线。残差后多空 +0.12（t 0.42）。 |
| EBM | 只记录 | 靠累计 q 过线。`bp` 的换皮（`bp`（+71.2）），残差后多空 −0.23（t −0.59）；IS +2.45（t 2.99）、OOS −0.10（t −0.09）。 |
| VolSD | 只记录 | 靠累计 q 过线。残差后多空 +0.48（t 1.45）；IS 为负（−1.05（t −1.81））。 |
| ShareRepurchase | 只记录（按先例，最终由你定） | 靠累计 q 过线。三个代理口径不一致（回购计划 +0.15（t 0.87）、库存股 +0.19（t 1.52））；2021 年后归零（IS +0.04（t 0.20）、OOS +0.14（t 0.76））；把因子效应从收益里扣掉后多空 +0.11（t 1.04）。 |
| MomOffSeason | 只记录 | 靠累计 q 过线。扣成本后净多空 +0.55（t 2.00）；OOS 为负（−0.54（t −0.86））。 |
| DolVol | 只记录 | 靠累计 q 过线。2017-04 起的同样本多空已经是负的（−0.44（t −1.24）），残差后 −0.55（t −1.77）；OOS 为负（−0.67（t −0.81））。 |
| MomSeason11YrPlus | 只记录 | 靠累计 q 过线。扣成本后净多空 +0.29（t 1.08）。 |
| zerotrade6M | 只记录 | 方向与 OSAP 相反。`turn_20`（−46.9）的镜像，残差后多空 +0.10（t 0.19）。 |

## 5. 方向与 OSAP 相反的

家族里多空或 IC 显著为负（乘过 `Sign` 之后）的 17 行。ADR-009 不允许按结果翻符号，所以这些都不算过闸门。

| 信号 | 类别 | 哪一项显著 | 多空 %/月 | t | IC×100 | t | 累计 q（多空） | 累计 q（IC） |
|---|---|---|---|---|---|---|---|---|
| zerotrade1M | Trading | 多空 | −1.69 | −4.60 | −8.31 | −8.41 | 0.0003 | <0.0001 |
| BidAskSpread | Trading | 多空 | −0.99 | −3.50 | −6.88 | −7.13 | 0.0049 | <0.0001 |
| zerotrade6M | Trading | 多空 | −0.96 | −2.60 | −5.76 | −5.72 | 0.0451 | <0.0001 |
| zerotrade12M | Trading | 多空 | −0.75 | −2.13 | −4.92 | −4.95 | 0.1157 | <0.0001 |
| grcapx | Accounting | 多空 | −0.30 | −2.08 | −0.43 | −1.19 | 0.1235 | 0.3595 |
| AssetGrowth | Accounting | 多空 | −0.94 | −2.06 | −1.88 | −1.78 | 0.1248 | 0.1404 |
| DelEqu | Accounting | 只有 IC | −0.67 | −1.86 | −2.52 | −2.60 | 0.1871 | 0.0251 |
| Mom12mOffSeason | Price | 只有 IC | −0.70 | −1.75 | −4.38 | −4.31 | 0.2193 | 0.0001 |
| Tax | Accounting | 只有 IC | −0.29 | −1.74 | −1.44 | −2.96 | 0.2193 | 0.0097 |
| PriceDelaySlope | Price | 只有 IC | −0.31 | −1.61 | −1.63 | −2.92 | 0.2731 | 0.0105 |
| PriceDelayTstat | Price | 只有 IC | −0.29 | −1.53 | −1.60 | −2.99 | 0.2976 | 0.0091 |
| DelLTI | Accounting | 只有 IC | −0.15 | −1.24 | −0.71 | −2.40 | 0.4181 | 0.0402 |
| Beta | Price | 只有 IC | −0.30 | −1.10 | −1.57 | −2.22 | 0.4701 | 0.0575 |
| PriceDelayRsq | Price | 只有 IC | −0.19 | −0.81 | −1.84 | −2.84 | 0.6039 | 0.0131 |
| MomVol | Price | 只有 IC | −0.23 | −0.66 | −2.65 | −3.32 | 0.6999 | 0.0038 |
| DivInit | Event | 只有 IC | −0.06 | −0.38 | −0.47 | −2.56 | 0.8318 | 0.0270 |
| TotalAccruals_CF | （加工版 / 变体 / 对照） | 只有 IC | +0.05 | +0.16 | −1.90 | −3.32 | 0.9279 | 0.0038 |

分五类：

- **交易类的零成交和价差**（zerotrade1M / 6M / 12M、BidAskSpread）：A 股的零成交日、买卖价差和美股不是一回事，这几个信号在 A 股就是换手率和振幅的镜像。2017-04 起的同样本多空仍然是负的（zerotrade1M −2.01（t −3.43）、zerotrade6M −1.46（t −2.42）、zerotrade12M −1.20（t −2.03）、BidAskSpread −0.75（t −1.41）），对 27 个因子取残差后归零（zerotrade1M −0.03（t −0.05）、zerotrade6M +0.10（t 0.19）、zerotrade12M +0.05（t 0.11）、BidAskSpread +0.21（t 0.64））。
- **会计类的投资 / 扩张 / 税负**（AssetGrowth、DelEqu、grcapx、Tax、DelLTI）：OSAP 认为"好"的一端（低增长、低扩张、高税负）在 A 股跑输，只做多超额都是负的（AssetGrowth −0.73（t −3.52）、DelEqu −0.72（t −3.12）、grcapx −0.38（t −3.64）、Tax −0.23（t −2.19）、DelLTI −0.10（t −1.02）），前四个显著。grcapx / Tax / DelLTI 对 27 个因子取残差后多空仍是负的（grcapx −0.50（t −2.91）、Tax −0.65（t −2.28）、DelLTI −0.16（t −1.23））；AssetGrowth、DelEqu 没有做残差检验。
- **价格类的延迟和动量**（PriceDelayRsq / Slope / Tstat、Mom12mOffSeason、MomVol、Beta）：多空不显著，只有 IC 反向。
- **事件类的首次分红**（DivInit）：多空 −0.06（t −0.38）不显著，只有 IC 反向（−0.47（t −2.56））；没有做残差检验。
- **TotalAccruals_CF**（应计的现金流口径，对照）：多空为零，只有 IC 反向。

## 6. 只有 IC 过线、多空没过闸门的 27 行

| 信号 | 类别 | 多空 %/月 | t | IC×100 | t | 累计 q（IC） | 残差 ~all27 多空 |
|---|---|---|---|---|---|---|---|
| IdioVolAHT | Price | +0.84 | +2.08 | +6.49 | +5.90 | <0.0001 | +0.05（t 0.09） |
| zerotrade12M | Trading | −0.75 | −2.13 | −4.92 | −4.95 | <0.0001 | +0.05（t 0.11） |
| std_turn | Trading | +0.83 | +2.31 | +4.59 | +4.80 | <0.0001 | +0.17（t 0.43） |
| Mom12mOffSeason | Price | −0.70 | −1.75 | −4.38 | −4.31 | 0.0001 | +0.24（t 0.54） |
| NetEquityFinance | Accounting | −0.06 | −0.17 | +2.97 | +4.07 | 0.0003 | −0.30（t −1.10） |
| OperProfRD_proc | （加工版 / 变体 / 对照） | +0.48 | +2.40 | +2.10 | +3.89 | 0.0005 | +0.55（t 4.24） |
| CBOperProf | Accounting | +0.54 | +1.52 | +3.12 | +3.87 | 0.0006 | +0.66（t 3.20） |
| PS | Accounting | +1.01 | +2.45 | +3.29 | +3.44 | 0.0028 | +0.57（t 2.35）（取值少，机械 artefact） |
| CashProd | Accounting | +0.48 | +1.29 | +3.41 | +3.37 | 0.0035 | −0.66（t −1.35） |
| TotalAccruals_CF | （加工版 / 变体 / 对照） | +0.05 | +0.16 | −1.90 | −3.32 | 0.0038 | — |
| MomVol | Price | −0.23 | −0.66 | −2.65 | −3.32 | 0.0038 | +0.21（t 0.47）（取值少，机械 artefact） |
| ReturnSkew3F | Price | +0.08 | +0.40 | +1.52 | +3.19 | 0.0055 | −0.48（t −2.35） |
| RIO_Volatility | 13F | +0.77 | +2.44 | +2.72 | +3.14 | 0.0062 | −0.15（t −0.37）（取值少，机械 artefact） |
| OperProfRD | Accounting | +0.62 | +2.31 | +2.30 | +3.05 | 0.0079 | +1.19（t 4.05） |
| PriceDelayTstat | Price | −0.29 | −1.53 | −1.60 | −2.99 | 0.0091 | +0.04（t 0.22） |
| Tax | Accounting | −0.29 | −1.74 | −1.44 | −2.96 | 0.0097 | −0.65（t −2.28） |
| VolMkt | Trading | +0.26 | +0.72 | +3.07 | +2.94 | 0.0101 | −0.13（t −0.32） |
| PriceDelaySlope | Price | −0.31 | −1.61 | −1.63 | −2.92 | 0.0105 | +0.06（t 0.29） |
| PriceDelayRsq | Price | −0.19 | −0.81 | −1.84 | −2.84 | 0.0131 | — |
| EntMult | Accounting | +0.34 | +0.51 | +4.45 | +2.84 | 0.0131 | −0.22（t −0.41） |
| MomSeason | Price | +0.48 | +2.43 | +1.34 | +2.69 | 0.0195 | +0.38（t 1.79） |
| DelEqu | Accounting | −0.67 | −1.86 | −2.52 | −2.60 | 0.0251 | — |
| DivInit | Event | −0.06 | −0.38 | −0.47 | −2.56 | 0.0270 | — |
| MomOffSeason06YrPlus | Price | +0.49 | +1.59 | +1.75 | +2.48 | 0.0335 | +0.08（t 0.24） |
| DelLTI | Accounting | −0.15 | −1.24 | −0.71 | −2.40 | 0.0402 | −0.16（t −1.23） |
| OPLeverage | Accounting | +0.40 | +2.25 | +1.21 | +2.36 | 0.0445 | +0.49（t 1.59） |
| ShareVol | Trading | −0.11 | −0.31 | +1.52 | +2.33 | 0.0475 | — |

IC 是全截面的秩相关，多空只看两端分位，两者可以不一致（分布两头翘、或中间档拖累）。这 27 行没有一个进候选。逐行的读法：

- **没做残差检验的 5 行**：DelEqu、DivInit、PriceDelayRsq、ShareVol、TotalAccruals_CF。
- **残差后多空仍显著为正的 4 行**：CBOperProf +0.66（t 3.20）、PS +0.57（t 2.35）、OperProfRD +1.19（t 4.05）、OperProfRD_proc +0.55（t 4.24）。CBOperProf 原始多空的收益全在 2018–2020（+1.53（t 4.24）；IS −0.29（t −0.46）、OOS +0.43（t 0.63）），残差在 IS 和 OOS 都是正的但不显著（+0.63（t 1.58）、+0.57（t 1.39））；OperProfRD 原始多空 t 只有 2.31、加工版 2.40，第十组报告的读法是"原始值残差里那部分主要是行业 / 市值暴露"；PS 只有 10 个取值，残差是机械 artefact（§11）。
- **残差后显著为负的 2 行**：ReturnSkew3F −0.48（t −2.35）、Tax −0.65（t −2.28），方向和事前假设相反。
- **其余 16 行**残差后多空不显著；其中 MomVol（10 个取值）、RIO_Volatility（5 个取值）的秩残差是机械 artefact，"归零"不能当结论读。

## 7. 两个候选因子

| 口径 | 月数 | 多空 %/月 | IC×100 | 只做多超额 | 2018-2020 | IS 2021-2023 | OOS 2024-2026 | all_vw | ex20_ew | large_ew | 累计 q（多空 / IC） |
|---|---|---|---|---|---|---|---|---|---|---|---|
| RD 原始 | 104 | +1.26（t 3.67） | +4.07（t 4.56） | +0.60（t 2.37） | +0.36（t 0.68） | +1.54（t 2.91） | +1.87（t 2.82） | +0.39（t 0.82） | +1.04（t 3.11） | +0.81（t 2.03） | 0.0029 / <0.0001 |
| RD 加工版 | 104 | +0.96（t 3.40） | +3.87（t 5.53） | +0.58（t 2.94） | +0.77（t 2.18） | +1.48（t 2.79） | +0.61（t 1.03） | +0.31（t 0.67） | +0.73（t 2.26） | +0.45（t 1.14） | — |
| RevenueSurprise 原始 | 104 | +1.18（t 3.38） | +1.92（t 3.01） | +0.59（t 2.54） | +1.00（t 3.01） | +0.62（t 0.91） | +1.96（t 3.10） | +0.76（t 1.75） | +1.17（t 2.99） | +0.82（t 1.82） | — |
| RevenueSurprise 加工版 | 104 | +0.96（t 3.49） | +1.55（t 3.35） | +0.55（t 2.56） | +0.98（t 2.90） | +0.51（t 1.10） | +1.41（t 2.62） | +0.49（t 1.20） | +0.93（t 2.88） | +0.60（t 1.59） | 0.0049 / 0.0037 |

残差（RD 原始版和 RevenueSurprise 原始版、加工版都做了）：

| 口径 | ~close 多空 | ~all27 多空 | ~close IC×100 | ~all27 IC×100 |
|---|---|---|---|---|
| RD 原始 | +0.84（t 2.55） | +0.69（t 2.23） | +2.32（t 3.02） | +1.82（t 2.57） |
| RevenueSurprise 原始 | +0.42（t 2.14） | +0.29（t 1.69） | +1.27（t 3.24） | +1.17（t 3.29） |
| RevenueSurprise 加工版 | +0.01（t 0.05） | −0.08（t −0.51） | +0.66（t 2.28） | +0.47（t 2.06） |

- **RD**（研发费用 / 总市值，方向 +1）：唯一各项都像样的信号。加工版（生产口径：MAD 去极值 → 申万一级行业 + ln 流通市值中性化 → z 分数）仍过线。样本只有 104 个月（2018-03..2026-10；研发费用从 FY2017 年报起才普遍披露，池内披露率 2017 年 0.4% → 2018 年 64.6%）。弱处：市值加权（`all_vw`）和大市值组不显著；SignalDoc 的 `LS Quantile` 是 0.2（五分位），我们用的是十分位。
- **RevenueSurprise**（单季营收同比的"意外"部分 / 过去 8 个季度的波动，方向 +1）：带保留进候选——IS 弱，和 `rev_yoy` 的秩相关高，去掉增长因子后多空归零、IC 还剩一点。
- 两个都只是研究候选：没有 `FactorSpec`、没有评估配置、不进 `"factors": "all"`；要转正需要你同意。ADR-009 把"顶部分位 − 股票池等权收益"列为纯多头的主指标，两个候选在它上面都没到 |t| > 3（见上表"只做多超额"列）——它们过线靠的是多空。

## 8. 和现有因子比

第十一组在同一池子里跑了现有的换手类因子（`data/exp22_turn20_check.txt`）：

| 因子 | 含义 | 月数 | 多空 %/月 | 只做多超额 |
|---|---|---|---|---|
| `turn_20` | 换手率 | 250 | +2.27（t 9.28） | +0.68（t 5.42） |
| `turn_vol_20` | 换手波动 | 250 | +2.73（t 11.91） | +1.06（t 8.48） |
| `amihud_20` | Amihud 非流动性 | 250 | +1.42（t 6.83） | +0.35（t 2.71） |

测过的 12 个 OSAP 交易类信号（第十一组 10 个 + BidAskSpread + ShortInterest）没有一个接近它们：正向最大的是 VolSD +1.00（t 2.79）。11 个做了残差检验（ShareVol 没做），对 27 个因子取残差后多空 t 最大的是 VolSD +0.48（t 1.45），没有一个过 1.96。这是"换皮"之外的另一层结论——OSAP 交易类信号对我们现有换手 / 波动因子的增量是零。

## 9. 数据和口径上的坑

- **扩展报表的公告日偏晚**：利润表 FY2005–FY2009 的年报有 96.4% 公告日晚于次年 4 月 30 日，FY2024–FY2025 只有 1.1%。按公告日定可用性时，2008-03..2011-02 用的其实是上一财年的报表（陈旧，不是前视）；第十组剔除这段后结论不变。第十七、十八组改用日历规则（财年 y 从 y+1 年 6 月末起可用），不再依赖这些公告日。
- **研发费用披露晚**：池内股票月里能查到研发费用的比例 2017 年 0.4%、2018 年 64.6%、2025 年 92.3%（按公告日取最新年报）。RD（只算披露了研发费用的公司）和 RDIPO 从 2018 年前后才有样本；OperProfRD 的定义是缺失记 0，所以 2018-03 之前对绝大多数公司等于"经营利润 / 总资产"，第十组另做了只保留已披露公司的对照（104 个月，多空 +0.69（t 2.24）），结论不变。
- **生产池里没有上市不满 12 个月的股票**（占比 0.0%）：IndIPO（上市 6–36 个月）在池里只剩"12–36 个月"那一半，ExchSwitch 在池内恒为 0，RDIPO 凑不够事件组；第十四组另建了"全部上市 A 股"口径，结论见该组报告。
- **融券数据 2013-01 起，且 2023-10 后监管连续收紧**（保证金比例 50%→80%→100%、2024-01 暂停限售股出借、2024-07 暂停转融券），2024 年后的样本含义不同。
- **申万三级行业名的时点覆盖不足**：按月末当时有效的分类查，2006–2020 只有 30–47% 的池内股票有三级名，2022 年起才接近 100%；第十七组的 Herf 系列主口径是拿最新三级名回推，只能当参考。
- **美股口径在 A 股退化**：zerotrade 的零成交日恒为 0；ShareVol 的阈值（3 个月换手 > 10% / < 5%）让 88–99% 的股票落进同一档；DivOmit 的"漏付"多半是已公告未除权。
- **OSAP 源码到第十八组才拿到**（GitHub API 的 tarball，commit `9f05339`）；前十七组的定义来自 SignalDoc 的文字描述，第十八组据此纠正了三处假设。

## 10. 没测的 86 个和原因

| 类别 | 没测 |
|---|---|
| Accounting | 51 |
| Price | 3 |
| Analyst | 11 |
| Trading | 1 |
| Other | 8 |
| Options | 9 |
| 13F | 2 |
| Event | 1 |

### 10.1 会计类 51 个

- **11 个是我们现有 27 因子的 OSAP 原版**：BM（`bp`）、BMdec（`bp`）、CF（`cfp_ttm`）、DivYieldST（`dy_ttm`）、EP（`ep_ttm`）、GP（`gross_margin_ttm`）、Leverage（`leverage`）、RoE（`roe_ttm`）、SP（`sp_ttm`）、cfp（`cfp_ttm`）、roaq（`roa_ttm`）。
- **24 个是已测信号或现有因子的变体**：
  - `AM`：Leverage + BM（现有因子）之和：总资产 = 负债 + 权益
  - `AbnormalAccruals`：Accruals（已测）的截面回归残差
  - `AccrualsBM`：Accruals（已测）× BM（现有因子）的交互
  - `BookLeverage`：leverage（现有因子）的账面口径
  - `Cash`：tang（已测）的现金分量
  - `ChEQ`：DelEqu（已测）的比率口径
  - `ChInvIA`：grcapx（已测）的行业调整版
  - `DebtIssuance`：CompositeDebtIssuance（已测）的二值版
  - `DelCOL`：DelCOA（已测）的负债侧
  - `EarnSupBig`：EarningsSurprise（已测）的行业大市值均值
  - `EarningsConsistency`：ni_yoy（现有因子）的 48 个月均值
  - `Frontier`：bp（现有因子）的截面回归残差
  - `GrSaleToGrInv`：rev_yoy（现有因子）− 存货增速
  - `GrSaleToGrOverhead`：rev_yoy（现有因子）− 费用增速
  - `IntanBM`：bp（现有因子）的 5 年滞后残差
  - `IntanCFP`：cfp_ttm（现有因子）的 5 年滞后残差
  - `IntanEP`：ep_ttm（现有因子）的 5 年滞后残差
  - `IntanSP`：sp_ttm（现有因子）的 5 年滞后残差
  - `InvGrowth`：ChInv（已测）
  - `MeanRankRevGrowth`：rev_yoy（现有因子）的 5 年排名均值
  - `RDcap`：RD（已测，候选）的 5 年递延资本化
  - `SurpriseRD`：RD（已测，候选）的二值版
  - `VarCF`：cfp_ttm（现有因子）的滚动方差
  - `grcapx3y`：grcapx（已测）
- **15 个当时记为缺字段或"定义见源码"**：
  - `AdExp`：xad（广告费）
  - `BrandInvest`：xad（广告费）
  - `ConvDebt`：dc（递延费用）、cshrc（可转债预留股）
  - `EarningsStreak`：分析师一致预期（服务器 `earnings_forecast` 是业绩预告 / 快报，不是一致预期）
  - `EquityDuration`：定义是"see code"（库存阶段源码没下载）。第十八组拿到源码后已可读：Dechow–Sloan–Soliman (2004) 的权益久期，用年报的权益、净利润、营收、年末价和股数做 10 年现金流预测，参数是原文固定的美国数值（ROE 自相关 0.57、权益成本 12%、长期增长 6%）。按你 12-30 的决定没有再测。
  - `FR`：养老金资产 / 负债
  - `GrAdExp`：xad（广告费）
  - `MS`：定义是"see code"。源码是 Mohanram (2005) 的 G-score：最低 BM 五分位内 8 个指标和行业中位数比较，源码里缺失的广告费、研发费用按 0 处理。按你 12-30 的决定没有再测。
  - `NetPayoutYield`：prstkc（回购）、sstk（增发）、pstkrv（优先股）、dvt（股利）
  - `OrderBacklog`：ob（在手订单）
  - `OrderBacklogChg`：ob（在手订单）
  - `PayoutYield`：prstkc（回购）、sstk（增发）、pstkrv（优先股）、dvt（股利）
  - `PredictedFE`：Frankel–Lee (1998) 的预测误差，要 IBES 的 1 年、2 年 EPS 预测和长期增长率（源码已可读，数据仍然没有）
  - `RDS`：msa / recta / pcupsu / paddm（脏盈余项目）
  - `realestate`：fatb / fatl / ppenb / ppenl

  其中 `EquityDuration`、`MS`、`AnalystValue` / `AOP` / `PredictedFE` 的"see code"在 12-30 拿到源码后已经不成立：前两个的输入字段我们年报里就有（源码里缺失的广告费、研发费用按 0 处理），后三个要 IBES 预测。按你 12-30 的决定，这几个都没有再验证。第十七组报告里"会计类我们数据能做的约 30 个"是第十三组的估计，12-30 的逐个核对（`exp29_inventory.py`）才是这里的口径。
- **1 个样本内做不了**：`RDAbility`——销售增速对研发强度 1–5 年滞后的 5 个回归系数均值；要研发费用 8 年窗口，FY2027 才够、2028-06 才可用。

### 10.2 分析师类 11 个

| 信号 | 缺什么 |
|---|---|
| AOP | AnalystValue 减去 IntrinsicValue（用历史 ROE 算的 placebo），两者都要 IBES 预测 |
| AnalystValue | Frankel–Lee (1998) 的三阶段估值，要 IBES 的 1 年、2 年 EPS 预测和长期增长率（源码已可读） |
| ChNAnalyst | 要 IBES 的分析师覆盖数（我们只有 2017-01 起的研报列表，评级 99.1% 是买入 / 增持） |
| ConsRecomm | 定义退化（评级几乎全是买入 / 增持，均值不会大于 3） |
| CredRatDG | 要信用评级 |
| EarningsForecastDisparity | 要 5 年增长预测和 IBES 实际 EPS |
| ExclExp | 要 IBES 未调整的实际 EPS |
| REV6 | 要下一季 EPS 一致预期（2024-03 起才有，只有 8 个可评估月） |
| Recomm_ShortInterest | 要卖空数据和评级共识 |
| fgr5yrLag | 要 5 年长期增长预测 |
| sfe | 要次年 EPS 一致预期（2025-03 起才有） |

要正经测这一类需要一致预期历史（朝阳永续 / Wind / Choice）；你 12-29 定：先不买。

### 10.3 期权类 9 个

`CPVolSpread`、`OptionVolume1`、`OptionVolume2`、`RIVolSpread`、`SmileSlope`、`dCPVolSpread`、`dVolCall`、`dVolPut`、`skew1`：全部是个股期权信号（个股认购 / 认沽隐含波动率、个股期权成交量 ÷ 股票成交量），A 股场内没有个股期权（上交所 5 只 ETF、深交所 4 只 ETF、中金所 3 个股指产品），ETF 期权不能替代。

### 10.4 小类别 15 个

| 信号 | 类别 | 缺什么 |
|---|---|---|
| Activism1 | 13F | 要 IRRC 治理指数和双重股权标记 |
| Activism2 | 13F | 要 IRRC 治理指数和双重股权标记 |
| BetaLiquidityPS | Price | 要 Pastor 的流动性创新序列 |
| CitationsRD | Other | 要专利引用数 |
| CustomerMomentum | Other | 要分部数据里的主要客户 |
| Governance | Other | 要 Metrick 的治理指数 |
| Mom6mJunk | Price | 要信用评级（BBB 及以下） |
| PatentsRD | Other | 要专利数 |
| ProbInformedTrading | Trading | 要从已存档的网站下载参数估计 |
| Spinoff | Event | 要分拆上市事件清单 |
| hire | Other | 要员工人数（服务器没有这个字段） |
| iomom_cust | Other | 要 BEA 投入产出表 |
| iomom_supp | Other | 要 BEA 投入产出表 |
| retConglomerate | Price | 要分部数据（多元化公司） |
| sinAlgo | Other | 要分部数据里的烟酒博彩行业 |

## 11. 局限和没做的

- 全部是生产池等权多空的**原始信号**；加工版（生产口径）只对 RD、RevenueSurprise、ChTax、DelDRC、OperProfRD、MomSeason06YrPlus 六个做过。
- 残差检验是探索性的，不在 ADR-009 闸门里；OLS 用秩做，结果对选哪些因子敏感。取值很少的信号不能用它：组内的残差排序正好是拟合值排序的镜像（这次复核时逐月逐组算过，不在生成脚本里：OScore、ShareVol、RIO_MB、RIO_Turnover、RIO_Volatility、PS、MomVol 的组内秩相关全部是 −1.0000；ShareRepurchase 是第十八组报告里算的，也是 −1.0000），量的其实是因子。ShareRepurchase 改用"把因子效应从收益里扣掉"的口径，RIO_MB 改用连续口径；OScore、ShareVol、PS、MomVol、RIO_Turnover、RIO_Volatility 没有另做，所以这几行的"残差"一栏不能当增量读。
- 会计类 46 行里 22 行只有 56–106 个月（13 行是 104 个月，从 2018-03 起；CompositeDebtIssuance 56、ChAssetTurnover 92、PS 102；CompEquIss / EntMult / OPLeverage / ShareIss1Y / ShareIss5Y / XFIN 是 106），另外 24 行有 185–245 个月（第十、十八组用扩展报表）。和美国原文的 30–50 年样本不能比。
- 收益口径是开盘到开盘（`ret_1m_oo`），OSAP 原文是收盘到收盘。
- 闸门用在多空 t 上。ADR-009 把"顶部分位 − 股票池等权收益"列为纯多头的主指标；按它算，家族 121 行里 |t| > 3 的只有 9 行：正向 2 行（RIO_MB +0.50（t 3.64）、MomSeason06YrPlus +0.44（t 3.14）），反向 7 行（DelEqu −0.72（t −3.12）、AssetGrowth −0.73（t −3.52）、grcapx −0.38（t −3.64）、zerotrade12M −0.77（t −4.65）、BidAskSpread −0.80（t −4.75）、zerotrade6M −1.00（t −5.64）、zerotrade1M −1.62（t −8.71））；两个候选也都没到 3（见 §7 的表）。
- 这些回测没有登记到 ADR-009 的实验登记（`artifacts/registry.sqlite` 里是 9 月和 12-26 的因子评估）；IS / OOS 的划分是各批自己定的 2021-2023 / 2024-2026，不是登记的样本内 / 样本外区间。
- 家族里有两行不满足第十二组起才写进脚本的样本规则：ResidualMomentum（80 个月，2021 年前 10 个月）和 CompositeDebtIssuance（56 个月，2021 年前 0 个月）。两行都不显著（+0.39（t 0.60）、−0.86（t −1.50）），不影响结论。
- 没有测的 86 个按 12-30 的决定不再验证；分析师类要买数据才能测。
- 候选因子 RD、RevenueSurprise 没有实现成 `FactorSpec`，没有评估配置。

## 12. 文件索引

| 组 | 日期 | 内容 | 报告 | 脚本（`research/factor_check/`） |
|---|---|---|---|---|
| 第五组 | 12-27 | 价格类第一批 7 个（动量 / 反转 / 行业） | `docs/research/factor-check5-2026-12.md` | `exp14_diag.py`、`exp14_osap_price.py` |
| 第六组 | 12-27 | 会计类第一批 8 个（投资 / 扩张 / 应计） | `docs/research/factor-check6-2026-12.md` | `exp15_diag.py`、`exp15_osap_accounting.py` |
| 第七组 | 12-27 | 会计类第二批 10 个（外部融资 / 质量 / 估值 / 困境） | `docs/research/factor-check7-2026-12.md` | `exp16_diag.py`、`exp16_incr.py`、`exp16_osap_accounting2.py` |
| 第八组 | 12-27 | RD 加工版重测 | `docs/research/factor-check8-2026-12.md` | `exp17_rd_processed.py` |
| 第八组 | 12-27 | 可选 6 个（EarningsSurprise、RevenueSurprise、ChTax 等） | `docs/research/factor-check8-2026-12.md` | `exp18_diag.py`、`exp18_incr.py`、`exp18_osap_optional.py` |
| 第八组 | 12-27 晚 | RevenueSurprise / ChTax 加工版重测、ChTax 3 个月持有 | `docs/research/factor-check8-2026-12.md` | `exp19_incr.py`、`exp19_processed.py` |
| 第九组 | 12-27 | 风险 / 偏度 7 个 | `docs/research/factor-check9-2026-12.md` | `exp20_bh_combined.py`、`exp20_diag.py`、`exp20_incr.py`、`exp20_osap_risk.py` |
| 第十组 | 12-28 | 会计类第三簇 20 个（应计 / 投资 / 盈利 / 企业价值） | `docs/research/factor-check10-2026-12.md` | `exp21_bh_combined.py`、`exp21_bh_processed.py`、`exp21_diag.py`、`exp21_incr.py`、`exp21_osap_accounting3.py`、`exp21_processed.py`、`exp21_robust.py` |
| 第十一组 | 12-28 | 交易类 10 个 | `docs/research/factor-check11-2026-12.md` | `exp22_bh_combined.py`、`exp22_diag.py`、`exp22_hold.py`、`exp22_incr.py`、`exp22_osap_trading.py` |
| 第十二组 | 12-28 | 价格类 27 个（季节性 10 + 动量与简单价格 17） | `docs/research/factor-check12-2026-12.md` | `exp23_bh_combined.py`、`exp23_bh_processed.py`、`exp23_cost.py`、`exp23_diag.py`、`exp23_eval.py`、`exp23_existing.py`、`exp23_incr.py`、`exp23_osap_price.py`、`exp23_processed.py`、`exp23_processed_decomp.py`、`exp23_season.py`、`exp23_tables.py` |
| 第十二组补充 | 12-28 | 高换手硬排除测试（不是因子，不进家族） | `docs/research/factor-check11-2026-12.md` 10 | `exp24_exclusion.py` |
| 第十三组 | 12-28 | 分析师类 18 个 | `docs/research/factor-check13-2026-12.md` | `exp25_diag.py`、`exp25_osap_analyst.py`、`exp25_report.py` |
| 第十四组 | 12-29 | 事件类 8 个 | `docs/research/factor-check14-2026-12.md` | `exp26_bh_combined.py`、`exp26_diag.py`、`exp26_exch_check.py`、`exp26_osap_event.py`、`exp26_report.py` |
| 第十五组 | 12-29 | 期权类 9 个（只核对，没有回测） | `docs/research/factor-check15-2026-12.md` | `exp27_exchange_check.py`、`exp27_export_options.py`、`exp27_report.py` |
| 第十六组 | 12-29 | 13F 类 8 个 | `docs/research/factor-check16-2026-12.md` | `exp28_bh_combined.py`、`exp28_checks.py`、`exp28_cont.py`、`exp28_dates_check.py`、`exp28_diag.py`、`exp28_examples.py`、`exp28_incr.py`、`exp28_osap_13f.py`、`exp28_report.py`、`exp28_season.py` |
| 第十七组 | 12-29 | 零散类别 6 个 | `docs/research/factor-check17-2026-12.md` | `exp29_bh_combined.py`、`exp29_checks.py`、`exp29_diag.py`、`exp29_incr.py`、`exp29_inventory.py`、`exp29_osap_misc.py`、`exp29_report.py` |
| 第十八组 | 12-30 | 收尾批 5 个 | `docs/research/factor-check18-2026-12.md` | `exp30_bh_combined.py`、`exp30_checks.py`、`exp30_diag.py`、`exp30_incr.py`、`exp30_osap_final.py`、`exp30_rawprice.py`、`exp30_report.py` |

其他：`docs/research/factor-check4-2026-12.md`（方法移植）、`factor-check-data-supplement-2026-12.md`（12-28 数据补齐）、`research/osap/SignalDoc.csv`；服务器只读导出脚本 `export_group3.py`–`export_group9.py`，外部数据抓取 / 转换脚本 `fetch_*.py`、`convert_*.py`。结果文件都在 `research/factor_check/data/`（不入 git）。

入库：第四组及之前 `468beb3`，第五至十三组 `dcdd5d6`，第十四至十六组 `56055d4`；第十七、十八组和本总结随 12-30 的提交入库。
